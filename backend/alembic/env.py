from alembic import context
from app.core.config import get_settings
from app.core.database import build_engine
from app.models import Base

target_metadata = Base.metadata


def run() -> None:
    # Same engine factory as the app, so DB_HOSTADDR and DB_SCHEMA apply to migrations too.
    engine = build_engine(get_settings())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run()
