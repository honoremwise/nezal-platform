"""Settings, read from environment variables starting with FINANCE_."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FINANCE_", extra="ignore")

    # The connecting user owns the tables and runs migrations; the app then switches to the
    # finance_app role, which row-level security applies to.
    database_url: str = "postgresql+psycopg://finance:finance@finance-db:5432/finance"
    # Signs the session cookie. Must be long and random in every real environment.
    secret_key: str = ""
    cookie_secure: bool = False

    # Addresses are finance.<business>.<base_domain>, e.g. finance.kasha.nezal.com
    base_domain: str = "localhost"
    public_scheme: str = "http"

    # Nezal sign-in. Browsers go to the public address; this service talks to the internal one.
    identity_public_url: str = "http://account.localhost"
    identity_internal_url: str = "http://identity:8000"
    # Reads the person's Nezal calendar from the account service (server to server). Empty: no calendar shown.
    internal_key: str = ""
    # Events between Nezal applications (python -m app.cli events): empty = events wait in the outbox.
    rabbitmq_url: str = ""
    client_id: str = "finance-web"
    application_code: str = "finance"

    # Email: "smtp" sends real mail (Mailpit locally); "memory" keeps it in a list (tests); "off" sends nothing.
    mail_backend: str = "smtp"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    mail_from: str = "Nezal Finance <no-reply@nezal.localhost>"



@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if len(settings.secret_key) < 32:
        raise RuntimeError("FINANCE_SECRET_KEY must be at least 32 random characters (see .env.example).")
    return settings
