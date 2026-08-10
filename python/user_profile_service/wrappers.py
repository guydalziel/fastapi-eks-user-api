from typing import Any, BinaryIO

import boto3
from botocore.client import BaseClient
from botocore.exceptions import BotoCoreError, ClientError

from .config import Settings
from .models import User


class DynamoDBTable:
    """Small wrapper class around the DynamoDB table."""

    def __init__(self, settings: Settings):
        self.table = boto3.resource(
            "dynamodb",
            region_name=settings.aws_region,
        ).Table(settings.user_table)

    def get_users(self) -> list[dict[str, Any]]:
        """Read every user from DynamoDB.

        Scan returns at most 1 MB of items per call. A single call therefore
        truncates any table larger than that and reports success, so follow
        LastEvaluatedKey to the end rather than trusting the first page.
        """
        users: list[dict[str, Any]] = []
        scan_kwargs: dict[str, Any] = {}

        while True:
            response = self.table.scan(**scan_kwargs)
            # Response validation keeps the API contract strict even if table contents drift.
            users.extend(
                User.model_validate(item).model_dump(mode="json")
                for item in response.get("Items", [])
            )

            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                return users
            scan_kwargs["ExclusiveStartKey"] = last_key

    def create_user(self, user: User) -> dict[str, Any]:
        """Write validated user object to DynamoDB."""
        item = user.model_dump(mode="json")
        self.table.put_item(
            Item=item,
            # UUID collisions are extremely unlikely, but the conditional write keeps the
            # persistence contract explicit.
            ConditionExpression="attribute_not_exists(id)",
        )
        return item

    def readiness_check(self) -> tuple[bool, dict[str, str]]:
        """Verify that the table exists and is ready to serve traffic."""
        table_name = self.table.name

        try:
            # load() performs a DescribeTable-style read, which also proves IAM and region
            # wiring for the dependency the API actually needs.
            self.table.load()
        except ClientError as exc:
            error = exc.response.get("Error", {})
            return False, {
                "status": "error",
                "table": table_name,
                "reason": error.get("Code", "ClientError"),
                "detail": error.get("Message", "Failed to describe DynamoDB table"),
            }
        except BotoCoreError as exc:
            return False, {
                "status": "error",
                "table": table_name,
                "reason": type(exc).__name__,
                "detail": str(exc) or "Failed to reach DynamoDB",
            }

        table_status = getattr(self.table, "table_status", "UNKNOWN")
        if table_status != "ACTIVE":
            return False, {
                "status": "error",
                "table": table_name,
                "reason": "TableNotActive",
                "detail": f"table status is {table_status}",
            }

        return True, {
            "status": "ok",
            "table": table_name,
            "table_status": table_status,
        }


class S3Bucket:
    """Small wrapper class around an S3 bucket."""

    def __init__(self, settings: Settings):
        self.bucket_name = settings.user_bucket
        self.client: BaseClient = boto3.client(
            "s3",
            region_name=settings.aws_region,
        )

    def _object_url(self, key: str) -> str:
        return (
            f"https://{self.bucket_name}.s3."
            f"{self.client.meta.region_name}.amazonaws.com/{key}"
        )

    def put_object(
        self,
        key: str,
        body: str | bytes | BinaryIO,
        content_type: str | None = None,
        metadata: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Write an object to S3."""
        # Build the request incrementally so callers can opt into extra S3 features without
        # every callsite having to know the full boto3 shape.
        params: dict[str, Any] = {
            "Bucket": self.bucket_name,
            "Key": key,
            "Body": body,
        }

        if content_type:
            params["ContentType"] = content_type

        if metadata:
            params["Metadata"] = metadata

        params.update(kwargs)

        response = self.client.put_object(**params)
        return {
            "bucket": self.bucket_name,
            "key": key,
            "etag": response.get("ETag"),
            "version_id": response.get("VersionId"),
            "object_url": self._object_url(key),
        }

    def delete_object(self, key: str) -> None:
        """Delete an object from S3."""
        self.client.delete_object(Bucket=self.bucket_name, Key=key)
