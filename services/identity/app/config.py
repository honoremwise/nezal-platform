"""Settings, read from environment variables (see .env.example at the repository root)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IDENTITY_", extra="ignore")

    database_url: str = "postgresql+psycopg://identity:identity@identity-db:5432/identity"
    # Signs cookies and hashes one-time codes. Must be long and random in every real environment.
    secret_key: str = ""
    # Where people reach this service, used in emailed links.
    public_url: str = "http://account.localhost"
    # True behind HTTPS: cookies are then only sent over HTTPS.
    cookie_secure: bool = False

    # "smtp" sends real mail (Mailpit locally); "memory" keeps it in a list (tests).
    mail_backend: str = "smtp"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False  # a real email provider: port 587 with STARTTLS
    mail_from: str = "Nezal <no-reply@nezal.localhost>"

    # Rules
    min_password_length: int = 12
    code_minutes: int = 10
    code_max_attempts: int = 5
    resend_after_seconds: int = 45
    login_max_failures: int = 5
    lock_minutes: int = 15
    reset_minutes: int = 30
    session_hours: int = 12
    remember_days: int = 30
    trusted_device_days: int = 30

    # Business choices offered at sign-up
    countries: list[str] = ["RW"]
    trial_days: int = 30
    invitation_days: int = 3
    # Where "Request access" messages go (Mailpit locally).
    sales_email: str = "sales@nezal.localhost"
    # Time zone for greetings, "today" and due dates (a due date ends at midnight here).
    admin_timezone: str = "Africa/Kigali"
    # Nezal's own company on the platform: its Nezal Finance keeps the books of the subscriptions it bills.
    platform_slug: str = "nezal"
    # The status page (/status, /status.json for an uptime monitor): each application's health address inside the
    # platform, "Name=url" separated by commas.
    status_targets: str = ("Nezal POS=http://pos-api:8000/api/health,Nezal HR=http://hr-api:8000/api/health,"
                           "Nezal Service Desk=http://desk-api:8000/api/health,Nezal Campus=http://campus-api:8000/api/health,"
                           "Nezal Tasks=http://tasks-api:8000/api/health,Nezal Projects=http://projects-api:8000/api/health,"
                           "Nezal Finance=http://finance-api:8000/api/health")

    # Billing: the invoice is emailed this many days before payment is due; after the due date
    # the company keeps access for the grace period, then it is locked until payment is confirmed.
    invoice_days_before: int = 5
    grace_days: int = 5
    # Shown in invoice emails. Set the real payment details (mobile money, bank) in .env.
    payment_instructions: str = "For payment details, reply to this email or write to sales@nezal.localhost."

    # Product addresses are <application>.<business>.<base_domain>, e.g. pos.kasha.nezal.com
    base_domain: str = "localhost"
    public_scheme: str = "http"

    # Calendar meetings on Nezal's own meeting server (Jitsi with JWT sign-in). Empty meet_url: only Google Meet,
    # Zoom or Teams links are offered. The secret is shared with the meeting server (JWT_APP_SECRET there).
    meet_url: str = ""
    meet_app_id: str = "nezal"
    meet_app_secret: str = ""
    meet_xmpp_domain: str = "meet.jitsi"
    # Reminders on devices even when Nezal is closed (Web Push). Make the pair with: python -m app.cli push-keys
    push_public_key: str = ""
    push_private_key: str = ""
    push_contact: str = "mailto:ops@nezal.localhost"
    # The Nezal applications (HR, POS, Service Desk) ask for a person's calendar with this key (server to server).
    internal_key: str = ""
    rabbitmq_url: str = ""  # amqp://user:password@broker:5672/ ; empty = events wait in the outbox

    # Product sign-in (OpenID Connect)
    signing_key_path: str = "/data/signing-key.pem"
    access_token_minutes: int = 15
    authorization_code_seconds: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
