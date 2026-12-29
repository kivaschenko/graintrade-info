from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_user: str
    rabbitmq_pass: SecretStr
    rabbitmq_vhost: str = "/"
    redis_url: str = "redis://valkey:6379/0"

    minio_endpoint: str = ""
    minio_access_key: SecretStr = SecretStr("")
    minio_secret_key: SecretStr = SecretStr("")
    minio_bucket: str = "graintrade-data"
    minio_secure: bool = False
    minio_reconcile_interval_seconds: int = Field(default=300, ge=30)
    minio_processing_lease_seconds: int = Field(default=900, ge=60)

    tripoli_enabled: bool = False
    tripoli_base_url: str = "https://tripoli.land/"
    tripoli_interval_minutes: int = Field(default=60, ge=15)
    http_timeout_seconds: float = Field(default=20, gt=0, le=120)
    http_user_agent: str = (
        "GrainTradeDataPipeline/0.1 (+https://graintrade.info)"
    )
    max_retries: int = Field(default=5, ge=0, le=10)
    retry_base_delay_seconds: int = Field(default=5, ge=1)
    retry_max_delay_seconds: int = Field(default=300, ge=1)

    def require_tripoli_enabled(self) -> None:
        if not self.tripoli_enabled:
            raise RuntimeError(
                "Tripoli.land collection is disabled. Set TRIPOLI_ENABLED=true "
                "only after confirming the applicable collection and usage terms."
            )

    def require_storage(self) -> None:
        if not self.minio_endpoint:
            raise ValueError("MINIO_ENDPOINT must point to the MinIO S3 API.")
        if not self.minio_access_key.get_secret_value():
            raise ValueError("MINIO_ACCESS_KEY must be configured.")
        if not self.minio_secret_key.get_secret_value():
            raise ValueError("MINIO_SECRET_KEY must be configured.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
