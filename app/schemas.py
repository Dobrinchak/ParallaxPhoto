from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Label = Annotated[str, Field(min_length=1, max_length=200)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ThemeUpdate(Input):
    theme: Label


class ShootCreate(Input):
    title: Label
    client_email: EmailStr
    shoot_datetime: datetime
    theme: Label = "default"

    @field_validator("shoot_datetime")
    @classmethod
    def normalize_time(cls, value):
        if value and value.tzinfo:
            return value.astimezone(UTC).replace(tzinfo=None)
        return value


class ShootUpdate(ShootCreate):
    title: Label | None = None
    client_email: EmailStr | None = None
    shoot_datetime: datetime | None = None

    @field_validator("title", "client_email", "shoot_datetime")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")
        return value


class ShootOut(ShootCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    admin_id: UUID
    created_at: datetime
    public_token: str
    expires_at: datetime | None
    status: str


class PhotoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    photoshoot_id: UUID
    original_filename: str
    content_type: str
    file_size: int
    uploaded_at: datetime


class ShootDetail(ShootOut):
    photos: list[PhotoOut]


class Unlock(Input):
    code: str = Field(pattern=r"^[a-zA-Z0-9]{6}$")


class GalleryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str
    theme: str
    shoot_datetime: datetime
    expires_at: datetime
    photos: list[PhotoOut]
