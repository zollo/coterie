"""Application settings, loaded from environment variables."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

# Placeholder signing keys shipped in examples; refused in production.
_PLACEHOLDER_SECRETS = {
    "",
    "change-me",
    "change-me-to-a-long-random-string",
    "CHANGE_ME_openssl_rand_hex_32",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Core
    env: str = Field(default="development", alias="COTERIE_ENV")
    secret_key: str = Field(default="change-me", alias="SECRET_KEY")
    cors_origins: str = Field(default="http://localhost:5173", alias="CORS_ORIGINS")
    # Public URL people reach Coterie on; used to build magic links.
    public_url: str = Field(default="http://localhost:8080", alias="COTERIE_PUBLIC_URL")

    # Build metadata (baked into the image at build time)
    app_version: str = Field(default="dev", alias="COTERIE_VERSION")
    git_commit: str = Field(default="unknown", alias="COTERIE_GIT_COMMIT")
    build_time: str = Field(default="unknown", alias="COTERIE_BUILD_TIME")

    # Database
    postgres_user: str = Field(default="coterie", alias="POSTGRES_USER")
    postgres_password: str = Field(default="coterie", alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="coterie", alias="POSTGRES_DB")
    postgres_host: str = Field(default="localhost", alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, alias="POSTGRES_PORT")
    database_url_override: str | None = Field(default=None, alias="DATABASE_URL")
    # Open a fresh connection per session instead of pooling (tests; always on for SQLite).
    db_null_pool: bool = Field(default=False, alias="DB_NULL_POOL")

    # Auth
    access_token_expire_minutes: int = Field(default=1440, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    # Let anyone create an account from the sign-up page.
    allow_registration: bool = Field(default=True, alias="ALLOW_REGISTRATION")
    # Comma-separated emails that are always admins (granted on sign-in and API use).
    admin_emails: str = Field(default="", alias="ADMIN_EMAILS")
    # Bootstrap admin: created (or made an admin) when the backend starts. The password
    # is only used to create the account; change it in the app afterwards.
    bootstrap_admin_email: str = Field(default="", alias="COTERIE_ADMIN_EMAIL")
    bootstrap_admin_password: str = Field(default="", alias="COTERIE_ADMIN_PASSWORD")
    bootstrap_admin_name: str = Field(default="", alias="COTERIE_ADMIN_NAME")

    # Notion import straight from the Notion API (optional): an internal integration
    # token with access to the database. File imports (CSV/JSON) work without it.
    notion_token: str = Field(default="", alias="NOTION_TOKEN")
    # TMDB (optional): title search, posters and "something new" picks filtered by
    # the party's streaming services. A v3 API key or a v4 read access token.
    tmdb_api_key: str = Field(default="", alias="TMDB_API_KEY")
    tmdb_region: str = Field(default="US", alias="TMDB_REGION")
    # A server-wide Plex Media Server for parties that don't connect their own.
    plex_url: str = Field(default="", alias="PLEX_URL")
    plex_token: str = Field(default="", alias="PLEX_TOKEN")
    # Largest Notion export (CSV/JSON) the import accepts.
    max_import_kb: int = Field(default=2048, alias="MAX_IMPORT_KB")
    # Longest a guest magic link may stay valid. Admins can change this, registration,
    # TMDB, Notion and the server-wide Plex in the dashboard; those values win.
    max_guest_link_hours: int = Field(default=24 * 14, alias="MAX_GUEST_LINK_HOURS")

    @model_validator(mode="after")
    def _require_real_secret(self) -> Settings:
        if self.env == "production" and self.secret_key.strip() in _PLACEHOLDER_SECRETS:
            raise ValueError("SECRET_KEY must be set to a random value in production")
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        """Async SQLAlchemy URL used by the app."""
        if self.database_url_override:
            return self.database_url_override
        # URL.create escapes credentials, so passwords may contain @, : or /.
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sync_database_url(self) -> str:
        """Sync URL used by Alembic migrations."""
        return self.database_url.replace("+asyncpg", "+psycopg2")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_import_bytes(self) -> int:
        return self.max_import_kb * 1024

    @property
    def admin_email_set(self) -> frozenset[str]:
        """ADMIN_EMAILS plus the bootstrap admin: they always have the admin role (it's
        granted again whenever they sign in or use the API), so it's taken away there."""
        emails = {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}
        if self.bootstrap_admin_email.strip():
            emails.add(self.bootstrap_admin_email.strip().lower())
        return frozenset(emails)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
