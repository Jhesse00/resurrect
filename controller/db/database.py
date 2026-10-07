from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from controller.db.models import Base


def database(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{(directory / 'controller.sqlite').as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def pragmas(connection, _):
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")

    # Version 1 is additive. Never silently accept a database from a newer release.
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        )
        version = connection.execute(text("SELECT version FROM schema_version")).scalar()
        if version not in (None, 1):
            raise RuntimeError("Unsupported database schema; apply a reviewed migration")
        if version is None:
            connection.execute(text("INSERT INTO schema_version VALUES (1)"))
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
