"""Settings, read from environment variables starting with HR_."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HR_", extra="ignore")

    # The connecting user owns the tables and runs migrations; the app then switches to the
    # hr_app role, which row-level security applies to.
    database_url: str = "postgresql+psycopg://hr:hr@hr-db:5432/hr"
    # Signs the session cookie. Must be long and random in every real environment.
    secret_key: str = ""
    cookie_secure: bool = False

    # Addresses are hr.<business>.<base_domain>, e.g. hr.kasha.nezal.com
    base_domain: str = "localhost"
    public_scheme: str = "http"

    # Nezal sign-in. Browsers go to the public address; this service talks to the internal one.
    identity_public_url: str = "http://account.localhost"
    identity_internal_url: str = "http://identity:8000"
    # Reads the person's Nezal calendar from the account service (server to server). Empty: no calendar shown.
    internal_key: str = ""
    rabbitmq_url: str = ""  # amqp://user:password@broker:5672/ ; empty = events wait in the outbox
    client_id: str = "hr-web"
    application_code: str = "hr"

    # Email: "smtp" sends real mail (Mailpit locally); "memory" keeps it in a list (tests); "off" sends nothing.
    mail_backend: str = "smtp"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    mail_from: str = "Nezal HR <no-reply@nezal.localhost>"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if len(settings.secret_key) < 32:
        raise RuntimeError("HR_SECRET_KEY must be at least 32 random characters (see .env.example).")
    return settings
