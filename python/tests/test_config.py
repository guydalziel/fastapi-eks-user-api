import os
import unittest
from unittest.mock import Mock, patch

from user_profile_service import config


class ConfigTests(unittest.TestCase):
    def tearDown(self):
        config.get_settings.cache_clear()

    def test_get_settings_uses_direct_bearer_token_when_present(self):
        env = {
            "AWS_REGION": "us-east-1",
            "USER_TABLE": "sample-user-data-test",
            "USER_BUCKET": "sample-user-images-test",
            "API_BEARER_TOKEN": "local-token",
        }

        with patch.dict(os.environ, env, clear=True):
            with patch("user_profile_service.config.boto3.client") as client:
                settings = config.get_settings()

        self.assertEqual(settings.api_bearer_token, "local-token")
        client.assert_not_called()

    def test_get_settings_loads_bearer_token_from_secrets_manager(self):
        env = {
            "AWS_REGION": "us-east-1",
            "USER_TABLE": "sample-user-data-test",
            "USER_BUCKET": "sample-user-images-test",
            "API_BEARER_TOKEN_SECRET_NAME": "example/user-profile-service/api-bearer-token",
        }
        client = Mock()
        client.get_secret_value.return_value = {"SecretString": "remote-token"}

        with patch.dict(os.environ, env, clear=True):
            with patch("user_profile_service.config.boto3.client", return_value=client) as factory:
                settings = config.get_settings()

        self.assertEqual(settings.api_bearer_token, "remote-token")
        factory.assert_called_once_with("secretsmanager", region_name="us-east-1")
        client.get_secret_value.assert_called_once_with(
            SecretId="example/user-profile-service/api-bearer-token"
        )

    def test_get_settings_loads_json_key_from_secrets_manager(self):
        env = {
            "AWS_REGION": "us-east-1",
            "USER_TABLE": "sample-user-data-test",
            "USER_BUCKET": "sample-user-images-test",
            "API_BEARER_TOKEN_SECRET_NAME": "example/user-profile-service/api-bearer-token",
            "API_BEARER_TOKEN_SECRET_KEY": "API_BEARER_TOKEN",
        }
        client = Mock()
        client.get_secret_value.return_value = {
            "SecretString": '{"API_BEARER_TOKEN": "json-token"}'
        }

        with patch.dict(os.environ, env, clear=True):
            with patch("user_profile_service.config.boto3.client", return_value=client):
                settings = config.get_settings()

        self.assertEqual(settings.api_bearer_token, "json-token")

    def test_get_settings_loads_binary_secret_from_secrets_manager(self):
        env = {
            "AWS_REGION": "us-east-1",
            "USER_TABLE": "sample-user-data-test",
            "USER_BUCKET": "sample-user-images-test",
            "API_BEARER_TOKEN_SECRET_NAME": "example/user-profile-service/api-bearer-token",
        }
        client = Mock()
        client.get_secret_value.return_value = {"SecretBinary": b"binary-token"}

        with patch.dict(os.environ, env, clear=True):
            with patch("user_profile_service.config.boto3.client", return_value=client):
                settings = config.get_settings()

        self.assertEqual(settings.api_bearer_token, "binary-token")

    def test_get_settings_requires_direct_token_or_secret_name(self):
        env = {
            "AWS_REGION": "us-east-1",
            "USER_TABLE": "sample-user-data-test",
            "USER_BUCKET": "sample-user-images-test",
        }

        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(
                RuntimeError,
                "API_BEARER_TOKEN or API_BEARER_TOKEN_SECRET_NAME",
            ):
                config.get_settings()


if __name__ == "__main__":
    unittest.main()
