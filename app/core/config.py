from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    APP_NAME:str = "EnterpriseIQ"
    APP_VERSION: str = '0.1.0'
    DEBUG: bool = True
    ENVIRONMENT: str = "development"
    DATABASE_URL:str
    REDIS_URL:str
    TEST_DATABASE_URL:str |None = None
    JWT_SECRET_KEY:str
    JWT_ALGORITHM:str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES : int = 15
    DOCUMENT_STORAGE_DIR:str = "storage/documents"
    MAX_DOCUMENT_SIZE_BYTES:int = 10 * 1024 * 1024 
    OUTBOX_BATCH_SIZE: int = 20
    OUTBOX_MAX_ATTEMPTS: int = 5
    OUTBOX_LEASE_SECONDS: int = 60
    OUTBOX_POLL_INTERVAL_SECONDS: int = 5
    OUTBOX_RETRY_BASE_SECONDS: int = 5
    OUTBOX_RETRY_MAX_SECONDS: int = 300
    OUTBOX_REDIS_STREAM: str = "enterpriseiq:document-processing"
    OUTBOX_REDIS_CONSUMER_GROUP: str = "document-processors"
    # Redis document worker configuration
    OUTBOX_CONSUMER_NAME: str = "document-worker-1"
    OUTBOX_CONSUMER_BATCH_SIZE: int = 5
    OUTBOX_CONSUMER_BLOCK_MS: int = 5000
    OUTBOX_CONSUMER_CLAIM_IDLE_MS: int = 60000
    DOCUMENT_PROCESSING_LEASE_SECONDS: int = 300
    DOCUMENT_PROCESSING_HEARTBEAT_SECONDS: int = 60
        # Document worker retry configuration
    DOCUMENT_WORKER_MAX_DELIVERIES: int = 5
    DOCUMENT_WORKER_RETRY_BASE_SECONDS: int = 5
    DOCUMENT_WORKER_RETRY_MAX_SECONDS: int = 300

    # Dead Letter Queue configuration
    DOCUMENT_WORKER_DLQ_STREAM: str = (
        "enterpriseiq:document-processing:dlq"
    )
    DOCUMENT_WORKER_DLQ_DEDUP_TTL_SECONDS: int = 2592000
    model_config =  SettingsConfigDict(
        env_file=".env",
        env_file_encoding= "utf-8",
        case_sensitive= False,
        extra= "ignore",
    )
    DOCUMENT_WORKER_RETRY_ZSET: str = (
    "enterpriseiq:document-processing:retry"
    )
settings = Settings()  # type: ignore[call-arg]