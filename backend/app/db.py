import sqlite3

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from .models import Base


def connect(url: str) -> sessionmaker[Session]:
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def sqlite_settings(connection: sqlite3.Connection, _record) -> None:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 5000")

    return sessionmaker(engine, expire_on_commit=False)


def initialize(sessions: sessionmaker[Session]) -> None:
    with sessions() as session:
        Base.metadata.create_all(session.get_bind())
    upgrade(sessions)


# Columns added after the first release. create_all() never alters an existing table.
ADDED_COLUMNS = {"tasks": {"allocated_vehicle_id": "INTEGER REFERENCES vehicles(id)"}}


def upgrade(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as session:
        inspector = inspect(session.get_bind())
        for table, columns in ADDED_COLUMNS.items():
            present = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in columns.items():
                if name not in present:
                    session.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
