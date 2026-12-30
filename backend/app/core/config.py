
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central application configuration.
    Values can be loaded from environment variables or .env.
    """

    APP_NAME: str = "DataFlow Intelligence"
    APP_VERSION: str = "0.1.0"
    APP_DESCRIPTION: str = (
        "Real-Time Data Intelligence Platform "
        "with an AI Workflow Automation Engine."
    )

    DEBUG: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )


settings = Settings()
