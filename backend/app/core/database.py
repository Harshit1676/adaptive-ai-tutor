"""
Database configuration and session management
"""
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from app.core.config import settings
from typing import Generator

# Create database engine
is_sqlite = settings.DATABASE_URL.startswith("sqlite")
connect_args = {"check_same_thread": False} if is_sqlite else {}
engine = create_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_pre_ping=True,
    connect_args=connect_args
)

# Enable foreign keys for SQLite
if is_sqlite:
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

# Session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base class for models
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """Dependency for getting database session in FastAPI routes"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def init_db():
    """Initialize database - create tables"""
    from app.models.document import Document, DocumentStatus

    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        columns = inspect(connection).get_columns("documents")
        if not any(column["name"] == "embedding_provider" for column in columns):
            connection.execute(text(
                "ALTER TABLE documents ADD COLUMN embedding_provider VARCHAR DEFAULT 'local' NOT NULL"
            ))
    # The app runs one indexing process. Jobs in progress cannot survive a restart.
    with SessionLocal.begin() as db:
        db.query(Document).filter(
            Document.status.in_([DocumentStatus.PENDING, DocumentStatus.PROCESSING])
        ).update({Document.status: DocumentStatus.FAILED})
