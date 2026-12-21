from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def build_engine(settings: Settings) -> Engine:
    connect_args: dict[str, object] = {
        # PgBouncer (Neon pooler) runs in transaction mode: no server-side prepared statements.
        "prepare_threshold": None,
    }
    if settings.db_hostaddr:
        connect_args["hostaddr"] = settings.db_hostaddr
    if settings.db_schema:
        connect_args["options"] = f"-csearch_path={settings.db_schema}"
    return create_engine(
        settings.database_url, connect_args=connect_args, pool_pre_ping=True, pool_size=10
    )


def get_engine() -> Engine:
    global _engine, _factory
    if _engine is None:
        _engine = build_engine(get_settings())
        _factory = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def reset_engine() -> None:
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _factory = None


def new_session() -> Session:
    get_engine()
    assert _factory is not None
    return _factory()


@contextmanager
def independent_session() -> Iterator[Session]:
    """A short transaction committed on its own, for records that must survive a rolled-back request
    (failed-login audit, missing-list email log, token-reuse revocation)."""
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
