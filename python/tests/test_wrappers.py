import unittest
from unittest.mock import patch

from pydantic import ValidationError

from user_profile_service.config import Settings
from user_profile_service.wrappers import DynamoDBTable, S3Bucket

SETTINGS = Settings(
    aws_region="us-east-1",
    user_table="sample-user-data-test",
    user_bucket="sample-user-images-test",
    api_bearer_token="test-token",
)


def _item(index: int) -> dict[str, str]:
    return {
        "id": f"{index:08d}-1111-4111-8111-111111111111",
        "email": f"user{index}@example.com",
        "name": f"User {index}",
        "avatar_url": f"https://example.com/{index}.png",
    }


class FakeBotoTable:
    """Stands in for a boto3 Table resource, paginating like DynamoDB does."""

    def __init__(self, pages):
        self.pages = pages
        self.scan_calls = []
        self.name = SETTINGS.user_table

    def scan(self, **kwargs):
        self.scan_calls.append(kwargs)
        page = self.pages[len(self.scan_calls) - 1]
        response = {"Items": page["items"]}
        if "last_key" in page:
            response["LastEvaluatedKey"] = page["last_key"]
        return response


def _table(pages) -> tuple[DynamoDBTable, FakeBotoTable]:
    fake = FakeBotoTable(pages)
    with patch("user_profile_service.wrappers.boto3.resource") as resource:
        resource.return_value.Table.return_value = fake
        return DynamoDBTable(SETTINGS), fake


class GetUsersPaginationTests(unittest.TestCase):
    def test_single_page_issues_one_scan(self):
        table, fake = _table([{"items": [_item(1), _item(2)]}])

        users = table.get_users()

        self.assertEqual(len(users), 2)
        self.assertEqual(len(fake.scan_calls), 1)
        self.assertEqual(fake.scan_calls[0], {})

    def test_follows_last_evaluated_key_across_pages(self):
        """A table larger than one Scan page must not be silently truncated."""
        last_key = {"id": _item(2)["id"]}
        table, fake = _table(
            [
                {"items": [_item(1), _item(2)], "last_key": last_key},
                {"items": [_item(3)]},
            ]
        )

        users = table.get_users()

        self.assertEqual(len(users), 3)
        self.assertEqual([user["email"] for user in users][-1], "user3@example.com")
        self.assertEqual(len(fake.scan_calls), 2)
        self.assertEqual(fake.scan_calls[1], {"ExclusiveStartKey": last_key})

    def test_empty_table_returns_empty_list(self):
        table, fake = _table([{"items": []}])

        self.assertEqual(table.get_users(), [])
        self.assertEqual(len(fake.scan_calls), 1)

    def test_malformed_item_raises_rather_than_being_dropped(self):
        """Documented in DESIGN.md: one bad record fails the whole listing."""
        table, _ = _table([{"items": [_item(1), {"id": "not-a-uuid"}]}])

        with self.assertRaises(ValidationError):
            table.get_users()


class ObjectUrlTests(unittest.TestCase):
    def test_object_url_uses_virtual_hosted_style(self):
        with patch("user_profile_service.wrappers.boto3.client") as client:
            client.return_value.meta.region_name = "us-east-1"
            bucket = S3Bucket(SETTINGS)

        self.assertEqual(
            bucket._object_url("avatars/abc.png"),
            "https://sample-user-images-test.s3.us-east-1.amazonaws.com/avatars/abc.png",
        )


if __name__ == "__main__":
    unittest.main()
