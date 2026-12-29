"""Environment-based backend settings with strict production validation."""

from __future__ import annotations

from dataclasses import dataclass
import os

_DEV_FALLBACK_SECRET = "dev-only-insecure-secret-change-me"


@dataclass(frozen=True)
class BackendSettings:
    app_env: str
    database_url: str
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    go2rtc_url: str = "http://localhost:1984"
    go2rtc_public_url: str = "http://localhost:1984"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite:")

    def validate(self) -> None:
        if not self.database_url:
            raise ValueError("DATABASE_URL must be configured.")

        if self.is_production:
            if not (
                self.database_url.startswith("postgresql://")
                or self.database_url.startswith("postgresql+psycopg2://")
                or self.database_url.startswith("postgresql+psycopg://")
            ):
                raise ValueError(
                    "Production mode (APP_ENV=production) requires a PostgreSQL DATABASE_URL. "
                    "SQLite fallback is strictly forbidden in production."
                )
            if not self.jwt_secret_key or self.jwt_secret_key == _DEV_FALLBACK_SECRET:
                raise ValueError(
                    "Production mode (APP_ENV=production) requires a strong JWT_SECRET_KEY."
                )
        elif self.is_sqlite and self.app_env not in ("dev", "development", "test"):
            raise ValueError(
                f"SQLite DATABASE_URL is only allowed in dev/test environments, not APP_ENV='{self.app_env}'."
            )


def load_settings() -> BackendSettings:
    app_env = os.getenv("APP_ENV", "dev").strip().lower()
    raw_db = os.getenv("DATABASE_URL", "").strip()
    if not raw_db:
        if app_env == "production":
            raw_db = ""  # will fail loudly in validate()
        elif app_env == "test":
            raw_db = "sqlite:///./test_parking.db"
        else:
            raw_db = "sqlite:///./dev_parking.db"

    raw_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if not raw_secret and app_env != "production":
        raw_secret = _DEV_FALLBACK_SECRET

    cors_raw = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    cors_origins = tuple(o.strip() for o in cors_raw.split(",") if o.strip())

    settings = BackendSettings(
        app_env=app_env,
        database_url=raw_db,
        jwt_secret_key=raw_secret,
        jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256"),
        jwt_expire_minutes=int(os.getenv("JWT_EXPIRE_MINUTES", "120")),
        cors_origins=cors_origins,
        go2rtc_url=os.getenv("GO2RTC_URL", "http://localhost:1984").strip(),
        go2rtc_public_url=os.getenv("GO2RTC_PUBLIC_URL", os.getenv("GO2RTC_URL", "http://localhost:1984")).strip(),
    )
    settings.validate()
    return settings
