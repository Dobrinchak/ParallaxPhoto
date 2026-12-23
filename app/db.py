import secrets
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
    event,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, relationship

DATABASE_URL = "sqlite+aiosqlite:///./gallery.db"


def utc_now():
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Admin(Base):
    __tablename__ = "admins"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    email = Column(String(collation="NOCASE"), nullable=False, unique=True)
    password_hash = Column(String, nullable=False)

    photoshoots = relationship("Photoshoot", back_populates="admin")


class Photoshoot(Base):
    __tablename__ = "photoshoots"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    admin_id = Column(ForeignKey("admins.id"), nullable=False, index=True)
    title = Column(String, nullable=False)
    client_email = Column(String, nullable=False)
    shoot_datetime = Column(DateTime, nullable=False)
    public_token = Column(
        String, nullable=False, unique=True, default=lambda: secrets.token_urlsafe(32)
    )
    access_code_hash = Column(String, nullable=False)
    theme = Column(String, nullable=False, default="default")
    status = Column(String, nullable=False, default="draft")
    expires_at = Column(DateTime)
    created_at = Column(DateTime, nullable=False, default=utc_now)

    admin = relationship("Admin", back_populates="photoshoots")
    photos = relationship("Photo", back_populates="photoshoot")


class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (CheckConstraint("file_size >= 0"),)

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    photoshoot_id = Column(ForeignKey("photoshoots.id"), nullable=False, index=True)
    storage_key = Column(String, nullable=False, unique=True)
    original_filename = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    file_size = Column(BigInteger, nullable=False)
    uploaded_at = Column(DateTime, nullable=False, default=utc_now)

    photoshoot = relationship("Photoshoot", back_populates="photos")


class UnlockWindow(Base):
    __tablename__ = "unlock_windows"
    photoshoot_id = Column(
        ForeignKey("photoshoots.id", ondelete="CASCADE"), primary_key=True
    )
    until = Column(DateTime, nullable=False)
    attempts = Column(Integer, nullable=False)


def create_engine(url):
    engine = create_async_engine(url)

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


engine = create_engine(DATABASE_URL)
async_session_maker = async_sessionmaker(engine, expire_on_commit=False)


async def create_db_and_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_maker() as session:
        yield session
