from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    # Application configuration
    APP_NAME: str = "DataFlow Intelligence"
    APP_VERSION: str = "0.1.0"
    APP_DESCRIPTION: str = "Real-Time Data Intelligence Platform"
    DEBUG: bool = False

    # Database configuration
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "dataflow_intelligence"
    DB_USER: str = "dataflow_user"
    DB_PASSWORD: str = ""

    # Connection pool configuration
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()