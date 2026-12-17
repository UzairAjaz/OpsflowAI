from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from db.tenant_context import get_tenant_context

engine: Engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


@event.listens_for(Session, "after_begin")
def _apply_tenant_context(session: Session, transaction, connection) -> None:
    """Apply the request tenant to PostgreSQL for RLS-aware roles.

    Always sets both ``app.current_tenant_id`` and legacy ``app.tenant_id``
    (empty when unset) and resets the platform-admin flag for the transaction,
    so pooled connections can never inherit a previous tenant's context and
    RLS policies fail closed when no tenant is active.
    """
    tenant_id, platform_admin = get_tenant_context()
    connection.execute(
        text(
            "SELECT set_config('app.current_tenant_id', :tenant_id, true), "
            "set_config('app.tenant_id', :tenant_id, true), "
            "set_config('app.is_platform_admin', :platform_admin, true)"
        ),
        {
            "tenant_id": tenant_id or "",
            "platform_admin": "true" if platform_admin else "false",
        },
    )


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
