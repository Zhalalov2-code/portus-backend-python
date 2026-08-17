from typing import List
from urllib.parse import quote_plus
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    APP_NAME: str = "Portus API"
    APP_ENV: str = "development"
    DEBUG: bool = False

    # Database
    DB_HOST: str = "localhost"
    DB_PORT: int = 3306
    DB_USER: str = "root"
    DB_PASS: str = ""
    DB_NAME: str = "portusapp1"

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379

    # CORS
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000,https://portus-management.netlify.app"
    ALLOWED_ORIGIN: str = ""

    # Inactivity TTL for User Tokens (4 hours = 14400s)
    USER_INACTIVITY_TTL: int = 14400
    # Driver Token TTL (7 days = 604800s)
    DRIVER_TOKEN_TTL: int = 604800

    # Legacy accounts may still store plaintext passwords migrated from PHP.
    # When enabled, a plaintext match transparently upgrades to bcrypt. Disable
    # once all accounts have been re-hashed.
    ALLOW_PLAINTEXT_LOGIN: bool = True

    @property
    def cors_origins(self) -> List[str]:
        origins_str = self.ALLOWED_ORIGINS
        if self.ALLOWED_ORIGIN:
            origins_str += "," + self.ALLOWED_ORIGIN
        return [origin.strip() for origin in origins_str.split(",") if origin.strip()]

    @property
    def database_url(self) -> str:
        # Using PyMySQL for MySQL connection. Credentials are URL-encoded so
        # passwords containing reserved characters don't break the DSN.
        return (
            f"mysql+pymysql://{quote_plus(self.DB_USER)}:{quote_plus(self.DB_PASS)}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}?charset=utf8mb4"
        )

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
