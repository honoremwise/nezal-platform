"""Settings, read from environment variables starting with TASKS_."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TASKS_", extra="ignore")

    # The connecting user owns the tables and runs migrations; the app then switches to the
    # tasks_app role, which row-level security applies to.
    database_url: str = "postgresql+psycopg://tasks:tasks@tasks-db:5432/tasks"
    # Signs the session cookie. Must be long and random in every real environment.
    secret_key: str = ""
    cookie_secure: bool = False

    # Addresses are tasks.<business>.<base_domain>, e.g. tasks.kasha.nezal.com
    base_domain: str = "localhost"
    public_scheme: str = "http"

    # Nezal sign-in. Browsers go to the public address; this service talks to the internal one.
    identity_public_url: str = "http://account.localhost"
    identity_internal_url: str = "http://identity:8000"
    # Reads the person's Nezal calendar from the account service (server to server). Empty: no calendar shown.
    internal_key: str = ""
    # Events between Nezal applications (python -m app.cli events): empty = events wait in the outbox.
    rabbitmq_url: str = ""
    client_id: str = "tasks-web"
    application_code: str = "tasks"

    # Email: "smtp" sends real mail (Mailpit locally); "memory" keeps it in a list (tests); "off" sends nothing.
    mail_backend: str = "smtp"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    mail_from: str = "Nezal Tasks <no-reply@nezal.localhost>"

    # Deadline reminders (python -m app.cli worker): "today" is counted in this time zone; people on a card hear
    # when this many days or fewer are left before its due date, and again once it is late.
    timezone: str = "Africa/Kigali"
    due_warning_days: int = 2
    worker_every_seconds: int = 600


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if len(settings.secret_key) < 32:
        raise RuntimeError("TASKS_SECRET_KEY must be at least 32 random characters (see .env.example).")
    return settings
