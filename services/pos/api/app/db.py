"""Database sessions, always for one business.

The app connects, then switches to the pos_app role (SET ROLE), which row-level security
applies to. Every transaction of a session made by tenant_session() starts by telling
PostgreSQL which business it is for, so a forgotten filter can never show another business's rows.
"""

from collections.abc import Iterator
from uuid import UUID

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

APP_ROLE = "pos_app"

engine = create_engine(get_settings().database_url, pool_pre_ping=True)


@event.listens_for(engine, "connect")
def _use_app_role(dbapi_connection, _record):
    with dbapi_connection.cursor() as cursor:
        cursor.execute(f"SET ROLE {APP_ROLE}")
    dbapi_connection.commit()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(SessionLocal, "after_begin")
def _set_business(session: Session, _transaction, connection):
    # Transaction-local: it ends with the transaction and is set again for the next one.
    connection.exec_driver_sql(
        "SELECT set_config('app.org_id', %s, true)", (str(session.info.get("org_id") or ""),)
    )


def tenant_session(org_id: UUID | str) -> Session:
    session = SessionLocal()
    session.info["org_id"] = str(org_id)
    return session


def session_for(org_id: UUID | str) -> Iterator[Session]:
    session = tenant_session(org_id)
    try:
        yield session
    finally:
        session.close()
