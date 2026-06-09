from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, HttpUrl, StringConstraints, UUID4

AVATAR_MAX_SIZE = 4 * 1024 * 1024  # 4 MiB
USER_NAME_MAX_LENGTH = 100

UserName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=USER_NAME_MAX_LENGTH),
]


class User(BaseModel):
    """Stored and returned user record."""

    id: UUID4
    email: EmailStr
    name: UserName
    avatar_url: HttpUrl

    model_config = ConfigDict(extra="ignore")
