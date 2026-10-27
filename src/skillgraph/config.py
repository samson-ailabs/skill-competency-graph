"""Settings read from environment variables and the .env file."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Connection settings for the services that the app uses."""

    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    neo4j_uri: str
    neo4j_password: SecretStr
    anthropic_api_key: SecretStr | None = None
    typesafe_api_key: SecretStr | None = None
