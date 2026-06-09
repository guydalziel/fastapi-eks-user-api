import asyncio
import unittest
from unittest.mock import patch
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from user_profile_service.config import Settings
from user_profile_service.main import create_app
from user_profile_service.models import USER_NAME_MAX_LENGTH


class FakeTable:
    def __init__(self):
        self.table_name = "sample-user-data-test"
        self.is_ready = True
        self.fail_create = False
        self.users = [
            {
                "id": "11111111-1111-4111-8111-111111111111",
                "email": "alice@example.com",
                "name": "Alice",
                "avatar_url": "https://example.com/alice.png",
            },
            {
                "id": "22222222-2222-4222-9222-222222222222",
                "email": "mark@example.com",
                "name": "Mark",
                "avatar_url": "https://example.com/mark.png",
            },
            {
                "id": "33333333-3333-4333-8333-333333333333",
                "email": "john@example.com",
                "name": "John",
                "avatar_url": "https://example.com/john.png",
            },
        ]

    def get_users(self):
        return list(self.users)

    def create_user(self, user):
        if self.fail_create:
            raise RuntimeError("simulated dynamodb write failure")
        item = user.model_dump(mode="json")
        self.users.append(item)
        return item

    def readiness_check(self):
        if self.is_ready:
            return True, {
                "status": "ok",
                "table": self.table_name,
                "table_status": "ACTIVE",
            }

        return False, {
            "status": "error",
            "table": self.table_name,
            "reason": "ResourceNotFoundException",
            "detail": "Requested resource not found",
        }


class FakeBucket:
    def __init__(self):
        self.bucket_name = "sample-user-images-test"
        self.uploads = []
        self.deleted_keys = []

    def put_object(self, *, key, body, content_type=None, metadata=None, **kwargs):
        self.uploads.append(
            {
                "key": key,
                "body": body,
                "content_type": content_type,
                "metadata": metadata,
                "extra": kwargs,
            }
        )
        return {
            "bucket": self.bucket_name,
            "key": key,
            "etag": '"fake-etag"',
            "version_id": None,
            "object_url": f"https://{self.bucket_name}.s3.us-east-1.amazonaws.com/{key}",
        }

    def delete_object(self, key):
        self.deleted_keys.append(key)


class ApiTests(unittest.TestCase):
    def setUp(self):
        """Runs at the start of every test to create a clean environment."""
        self.settings = Settings(
            aws_region="us-east-1",
            user_table="sample-user-data-test",
            user_bucket="sample-user-images-test",
            api_bearer_token="a1b2c3d4e5f6",
        )
        self.table = FakeTable()
        self.bucket = FakeBucket()

        self.settings_patcher = patch(
            "user_profile_service.dependencies.get_settings",
            return_value=self.settings,
        )
        self.table_patcher = patch(
            "user_profile_service.dependencies.DynamoDBTable",
            return_value=self.table,
        )
        self.bucket_patcher = patch(
            "user_profile_service.dependencies.S3Bucket",
            return_value=self.bucket,
        )

        self.settings_patcher.start()
        self.table_patcher.start()
        self.bucket_patcher.start()

    def tearDown(self):
        """Runs at the end of every test to clean up."""
        self.bucket_patcher.stop()
        self.table_patcher.stop()
        self.settings_patcher.stop()

    def auth_headers(self, token=None):
        token = token or self.settings.api_bearer_token
        return {"Authorization": f"Bearer {token}"}

    def request(self, method, path, **kwargs):
        async def send():
            app = create_app()
            async with app.router.lifespan_context(app):
                transport = ASGITransport(
                    app=app,
                    raise_app_exceptions=False,
                )
                async with AsyncClient(
                    transport=transport,
                    base_url="http://testserver",
                ) as client:
                    return await client.request(method, path, **kwargs)

        return asyncio.run(send())

    def test_livez_returns_ok(self):
        response = self.request("GET", "/livez")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_readyz_returns_ok_when_dynamodb_is_ready(self):
        response = self.request("GET", "/readyz")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "status": "ok",
                "checks": {
                    "dynamodb": {
                        "status": "ok",
                        "table": "sample-user-data-test",
                        "table_status": "ACTIVE",
                    }
                },
            },
        )

    def test_readyz_returns_503_when_dynamodb_is_not_ready(self):
        self.table.is_ready = False

        response = self.request("GET", "/readyz")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "not ready")
        self.assertEqual(response.json()["checks"]["dynamodb"]["status"], "error")
        self.assertEqual(
            response.json()["checks"]["dynamodb"]["reason"],
            "ResourceNotFoundException",
        )

    def test_get_users_with_no_token(self):
        response = self.request("GET", "/users")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json(), {"detail": "Unauthorized"})
        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")

    def test_get_users_with_invalid_token(self):
        response = self.request(
            "GET",
            "/users",
            headers=self.auth_headers("wrong-token"),
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json(), {"detail": "Unauthorized"})

    def test_get_users_with_valid_token(self):
        response = self.request("GET", "/users", headers=self.auth_headers())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.table.users)

    def test_create_user_returns_created_user_with_uuid4_id(self):
        response = self.request(
            "POST",
            "/user",
            data={
                "email": "bob@example.com",
                "name": " Bob ",
            },
            files={
                "avatar": ("bob.png", b"\x89PNG\r\n\x1a\navatar-bytes", "image/png"),
            },
            headers=self.auth_headers(),
        )
        created_user = response.json()
        created_id = UUID(created_user["id"])

        self.assertEqual(response.status_code, 201)
        self.assertEqual(created_id.version, 4)
        self.assertEqual(created_user["email"], "bob@example.com")
        self.assertEqual(created_user["name"], "Bob")
        self.assertTrue(created_user["avatar_url"].endswith(".png"))
        self.assertEqual(self.table.users[-1], created_user)
        self.assertEqual(self.bucket.uploads[-1]["content_type"], "image/png")
        self.assertEqual(self.bucket.uploads[-1]["body"], b"\x89PNG\r\n\x1a\navatar-bytes")
        self.assertTrue(self.bucket.uploads[-1]["key"].startswith("avatars/"))

    def test_create_user_validates_required_fields(self):
        response = self.request(
            "POST",
            "/user",
            data={"name": "Bob"},
            files={
                "avatar": ("bob.png", b"\x89PNG\r\n\x1a\navatar-bytes", "image/png"),
            },
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 422)

    def test_create_user_rejects_overlong_name(self):
        response = self.request(
            "POST",
            "/user",
            data={
                "email": "bob@example.com",
                "name": "a" * (USER_NAME_MAX_LENGTH + 1),
            },
            files={
                "avatar": ("bob.png", b"\x89PNG\r\n\x1a\navatar-bytes", "image/png"),
            },
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 422)

    def test_create_user_rejects_unsupported_avatar_type(self):
        response = self.request(
            "POST",
            "/user",
            data={"email": "bob@example.com", "name": "Bob"},
            files={"avatar": ("avatar.txt", b"not an image", "text/plain")},
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"detail": "Unsupported avatar image type"})

    def test_create_user_rejects_mismatched_avatar_content(self):
        response = self.request(
            "POST",
            "/user",
            data={"email": "bob@example.com", "name": "Bob"},
            files={
                "avatar": ("avatar.jpg", b"\x89PNG\r\n\x1a\navatar-bytes", "image/jpeg"),
            },
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "detail": "Avatar image content does not match the declared content type"
            },
        )

    def test_create_user_rejects_oversized_avatar(self):
        with patch("user_profile_service.routes.AVATAR_MAX_SIZE", 8):
            response = self.request(
                "POST",
                "/user",
                data={"email": "bob@example.com", "name": "Bob"},
                files={
                    "avatar": (
                        "large.png",
                        b"\x89PNG\r\n\x1a\na",
                        "image/png",
                    ),
                },
                headers=self.auth_headers(),
            )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(
            response.json(),
            {"detail": "Avatar image exceeds maximum file size"},
        )

    def test_create_user_deletes_uploaded_avatar_when_dynamodb_write_fails(self):
        self.table.fail_create = True

        response = self.request(
            "POST",
            "/user",
            data={"email": "bob@example.com", "name": "Bob"},
            files={
                "avatar": ("bob.png", b"\x89PNG\r\n\x1a\navatar-bytes", "image/png"),
            },
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(len(self.bucket.uploads), 1)
        self.assertEqual(self.bucket.deleted_keys, [self.bucket.uploads[0]["key"]])


if __name__ == "__main__":
    unittest.main()
