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

    model_config =  SettingsConfigDict(
        env_file=".env",
        env_file_encoding= "utf-8",
        case_sensitive= False,
        extra= "ignore",
    )
settings = Settings()  # type: ignore[call-arg]