from base64 import b64decode
from dataclasses import dataclass
from functools import lru_cache
import json
from os import getenv

import boto3
from botocore.exceptions import BotoCoreError, ClientError


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration."""

    aws_region: str
    user_table: str
    user_bucket: str
    api_bearer_token: str


def _required(name: str) -> str:
    """Get env value or raise RuntimeError."""
    value = getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _load_api_bearer_token(aws_region: str) -> str:
    """Load bearer token directly or fetch it from AWS Secrets Manager."""
    # Prefer a directly injected token for local development and simple deployments.
    token = getenv("API_BEARER_TOKEN")
    if token:
        return token

    secret_name = getenv("API_BEARER_TOKEN_SECRET_NAME")
    if not secret_name:
        raise RuntimeError(
            "Missing required environment variable: "
            "API_BEARER_TOKEN or API_BEARER_TOKEN_SECRET_NAME"
        )

    client = boto3.client("secretsmanager", region_name=aws_region)

    try:
        response = client.get_secret_value(SecretId=secret_name)
    except (ClientError, BotoCoreError) as exc:
        raise RuntimeError(
            f"Failed to load API bearer token from Secrets Manager secret: {secret_name}"
        ) from exc

    token = response.get("SecretString")
    if token is None:
        secret_binary = response.get("SecretBinary")
        if secret_binary is None:
            raise RuntimeError(
                f"Secrets Manager secret {secret_name} did not contain a string or binary value"
            )
        if isinstance(secret_binary, str):
            token = b64decode(secret_binary).decode()
        else:
            token = secret_binary.decode()

    # Allow one JSON secret to carry multiple values without changing app code.
    secret_key = getenv("API_BEARER_TOKEN_SECRET_KEY")
    if secret_key:
        try:
            payload = json.loads(token)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Secrets Manager secret {secret_name} is not valid JSON for key lookup"
            ) from exc

        try:
            token = payload[secret_key]
        except KeyError as exc:
            raise RuntimeError(
                f"Secrets Manager secret {secret_name} does not contain key: {secret_key}"
            ) from exc

        if not isinstance(token, str):
            raise RuntimeError(
                f"Secrets Manager secret {secret_name} key {secret_key} must be a string"
            )

    if not token:
        raise RuntimeError(
            f"Secrets Manager secret {secret_name} returned an empty API bearer token"
        )

    return token


# Settings are immutable for the process lifetime, so cache them once per worker.
@lru_cache
def get_settings() -> Settings:
    """Get application settings from env vars."""
    aws_region = _required("AWS_REGION")
    return Settings(
        aws_region=aws_region,
        user_table=_required("USER_TABLE"),
        user_bucket=_required("USER_BUCKET"),
        api_bearer_token=_load_api_bearer_token(aws_region),
    )
