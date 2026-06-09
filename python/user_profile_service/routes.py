from typing import Annotated, Any
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from pydantic import EmailStr

from .auth import require_bearer_token
from .dependencies import get_bucket, get_table
from .models import AVATAR_MAX_SIZE, USER_NAME_MAX_LENGTH, User
from .wrappers import DynamoDBTable, S3Bucket

ALLOWED_AVATAR_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
UPLOAD_CHUNK_SIZE = 64 * 1024
if hasattr(status, "HTTP_413_CONTENT_TOO_LARGE"):
    HTTP_413_CONTENT_TOO_LARGE = status.HTTP_413_CONTENT_TOO_LARGE
else:
    HTTP_413_CONTENT_TOO_LARGE = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE

app_health = APIRouter()
users_router = APIRouter(dependencies=[Depends(require_bearer_token)])


@app_health.get("/livez", include_in_schema=False)
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app_health.get("/readyz", include_in_schema=False)
async def readiness(
    response: Response,
    table: Annotated[DynamoDBTable, Depends(get_table)],
) -> dict[str, Any]:
    ready, dynamodb = table.readiness_check()
    response.status_code = (
        status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    return {
        "status": "ok" if ready else "not ready",
        "checks": {
            "dynamodb": dynamodb,
        },
    }


@users_router.get("/users", response_model=list[User])
async def get_users(
    table: Annotated[DynamoDBTable, Depends(get_table)],
) -> list[dict[str, Any]]:
    return table.get_users()


def _detect_avatar_type(content: bytes) -> str | None:
    # Check the file signature instead of trusting the multipart content type alone.
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    return None


async def _read_avatar_content(avatar: UploadFile) -> bytes:
    content = bytearray()

    # Read in bounded chunks so oversized uploads fail before any S3 write happens.
    while chunk := await avatar.read(UPLOAD_CHUNK_SIZE):
        content.extend(chunk)
        if len(content) > AVATAR_MAX_SIZE:
            # Drain the remaining upload stream before returning so request handling
            # completes cleanly even when the client sent a larger multipart body.
            while await avatar.read(UPLOAD_CHUNK_SIZE):
                pass
            raise HTTPException(
                status_code=HTTP_413_CONTENT_TOO_LARGE,
                detail="Avatar image exceeds maximum file size",
            )

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Avatar image is empty",
        )

    return bytes(content)


@users_router.post("/user", status_code=201, response_model=User)
async def create_user(
    email: Annotated[EmailStr, Form(...)],
    name: Annotated[str, Form(max_length=USER_NAME_MAX_LENGTH)],
    avatar: Annotated[UploadFile, File(...)],
    table: Annotated[DynamoDBTable, Depends(get_table)],
    bucket: Annotated[S3Bucket, Depends(get_bucket)],
) -> dict[str, Any]:
    content_type = avatar.content_type or ""
    if content_type not in ALLOWED_AVATAR_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported avatar image type",
        )

    try:
        content = await _read_avatar_content(avatar)
    finally:
        await avatar.close()

    detected_type = _detect_avatar_type(content)
    if detected_type is None or detected_type != content_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Avatar image content does not match the declared content type",
        )

    cleaned_name = name.strip()
    if not cleaned_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Name must not be blank",
        )

    # Generate the S3 key server-side so the client never controls storage paths.
    user_id = uuid4()
    key = f"avatars/{user_id}.{ALLOWED_AVATAR_TYPES[detected_type]}"
    upload = bucket.put_object(
        key=key,
        body=content,
        content_type=detected_type,
    )

    user = User(
        id=user_id,
        email=email,
        name=cleaned_name,
        avatar_url=upload["object_url"],
    )

    try:
        return table.create_user(user)
    except Exception:
        # Best-effort cleanup keeps S3 and DynamoDB from drifting on partial failure.
        try:
            bucket.delete_object(key)
        except Exception:
            pass
        raise
