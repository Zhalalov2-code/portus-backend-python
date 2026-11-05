from urllib.parse import quote_plus, urlparse

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "Portus API"
    # Prefer production-safe defaults: forgotten env must not open localhost CORS
    # or accept plaintext passwords from the PHP migration era.
    APP_ENV: str = "production"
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

    # Object storage — Backblaze B2 via its S3-compatible API. Uploads never
    # touch the app's disk, so the container stays stateless.
    B2_KEY_ID: str = ""
    B2_APPLICATION_KEY: str = ""
    B2_BUCKET_NAME: str = ""
    # e.g. https://s3.eu-central-003.backblazeb2.com
    B2_ENDPOINT_URL: str = ""
    # Derived from the endpoint host when left empty.
    B2_REGION: str = ""
    # Set only for a public bucket or a CDN in front of it. When empty, files
    # are handed out as presigned URLs, so the bucket can stay private.
    B2_PUBLIC_BASE_URL: str = ""
    B2_URL_TTL: int = 3600

    # Require a token to download an upload. The bucket is private, so this
    # endpoint is the only source of working links — leaving it open would let
    # anyone who knows a file name have one signed for them. Set to false only
    # while the dashboard and the mobile app are being updated to send a token.
    UPLOADS_REQUIRE_AUTH: bool = True

    # Legacy accounts may still store plaintext passwords migrated from PHP.
    # When enabled, a plaintext match transparently upgrades to bcrypt. Keep
    # disabled unless a migration is actively in progress.
    ALLOW_PLAINTEXT_LOGIN: bool = False

    @property
    def b2_region(self) -> str:
        # B2 endpoints look like s3.<region>.backblazeb2.com, and boto3 refuses to
        # sign without a region, so it's derived rather than required twice in .env.
        if self.B2_REGION:
            return self.B2_REGION
        host = urlparse(self.B2_ENDPOINT_URL).hostname or ""
        parts = host.split(".")
        if len(parts) >= 3 and parts[0] == "s3":
            return parts[1]
        return "us-east-1"

    @property
    def cors_origins(self) -> list[str]:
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
