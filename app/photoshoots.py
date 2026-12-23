import secrets
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from PIL import Image
from sqlalchemy import delete, select, update

from app import invitations
from app.auth import Session, current_admin
from app.db import Admin, Photo, Photoshoot, UnlockWindow, utc_now
from app.schemas import (
    PhotoOut,
    ShootCreate,
    ShootDetail,
    ShootOut,
    ShootUpdate,
    ThemeUpdate,
)

router = APIRouter(prefix="/photoshoots", tags=["Photoshoots"])
Owner = Annotated[Admin, Depends(current_admin)]
ROOT = Path(__file__).resolve().parents[1] / "uploads"
MAX_BYTES = 50 * 1024 * 1024


async def owned_shoot(photoshoot_id: UUID, session: Session, admin: Owner):
    shoot = await session.scalar(
        select(Photoshoot).where(
            Photoshoot.id == photoshoot_id, Photoshoot.admin_id == admin.id
        )
    )
    if shoot is None:
        raise HTTPException(404, "Photoshoot not found")
    return shoot


Shoot = Annotated[Photoshoot, Depends(owned_shoot)]


async def save(session, shoot, payload):
    changes = payload.model_dump(exclude_unset=True)
    if (
        shoot.id
        and "client_email" in changes
        and changes["client_email"] != shoot.client_email
    ):
        changed = await session.execute(
            update(Photoshoot)
            .where(Photoshoot.id == shoot.id, Photoshoot.status == "draft")
            .values(client_email=changes.pop("client_email"))
        )
        if not changed.rowcount:
            raise HTTPException(409, "Unpublish before changing the recipient")
    for key, value in changes.items():
        setattr(shoot, key, value)
    session.add(shoot)
    await session.commit()
    return shoot


@router.post("", response_model=ShootOut, status_code=201)
async def create_shoot(payload: ShootCreate, session: Session, admin: Owner):
    return await save(
        session, Photoshoot(admin_id=admin.id, access_code_hash="!"), payload
    )


@router.get("", response_model=list[ShootOut])
async def list_shoots(session: Session, admin: Owner):
    return (
        await session.scalars(
            select(Photoshoot)
            .where(Photoshoot.admin_id == admin.id)
            .order_by(Photoshoot.created_at.desc())
        )
    ).all()


@router.get("/{photoshoot_id}", response_model=ShootDetail)
async def get_shoot(shoot: Shoot, session: Session):
    await session.refresh(shoot, ["photos"])
    return shoot


@router.patch("/{photoshoot_id}", response_model=ShootOut)
async def update_shoot(payload: ShootUpdate, shoot: Shoot, session: Session):
    return await save(session, shoot, payload)


@router.patch("/{photoshoot_id}/theme", response_model=ShootOut)
async def update_theme(payload: ThemeUpdate, shoot: Shoot, session: Session):
    return await save(session, shoot, payload)


def store_image(file, path):
    try:
        with Image.open(file, formats=["JPEG", "PNG", "WEBP"]) as image:
            mime = Image.MIME[image.format]
            image.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(415, "Expected JPEG, PNG or WebP") from exc
    file.seek(0)
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with path.open("xb") as output:
        while chunk := file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_BYTES:
                raise HTTPException(413, "Maximum photo size is 50 MiB")
            output.write(chunk)
    return mime, size


@router.post("/{photoshoot_id}/photos", response_model=PhotoOut, status_code=201)
async def upload_photo(shoot: Shoot, session: Session, file: UploadFile):
    if file.size and file.size > MAX_BYTES:
        raise HTTPException(413, "Maximum photo size is 50 MiB")
    key = f"{shoot.id}/{uuid4()}"
    path = ROOT / key
    try:
        mime, size = await run_in_threadpool(store_image, file.file, path)
        photo = Photo(
            photoshoot_id=shoot.id,
            storage_key=key,
            original_filename=Path(file.filename or "photo").name,
            content_type=mime,
            file_size=size,
        )
        session.add(photo)
        await session.commit()
    except FileExistsError:
        raise
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return photo


@router.get("/{photoshoot_id}/photos/{photo_id}", response_class=FileResponse)
async def get_photo(photo_id: UUID, shoot: Shoot, session: Session):
    photo = await session.get(Photo, photo_id)
    if not photo or photo.photoshoot_id != shoot.id:
        raise HTTPException(404, "Photo not found")
    return FileResponse(
        photo_path(photo),
        media_type=photo.content_type,
        headers={"Cache-Control": "private, no-store"},
    )


def photo_path(photo):
    path = (ROOT / photo.storage_key).resolve()
    if (
        not path.is_relative_to(ROOT.resolve() / str(photo.photoshoot_id))
        or not path.is_file()
    ):
        raise HTTPException(404, "Photo not found")
    return path


@router.post("/{photoshoot_id}/publish", response_model=ShootOut)
async def publish(shoot: Shoot, session: Session):
    # Claim the draft before sending so concurrent requests cannot send twice.
    claimed = await session.execute(
        update(Photoshoot)
        .where(
            Photoshoot.id == shoot.id,
            Photoshoot.status == "draft",
            Photoshoot.client_email == shoot.client_email,
            Photoshoot.public_token == shoot.public_token,
        )
        .values(status="published")
    )
    if not claimed.rowcount:
        raise HTTPException(409, "Only a current draft can be published")
    if not await session.scalar(
        select(Photo.id).where(Photo.photoshoot_id == shoot.id).limit(1)
    ):
        raise HTTPException(409, "Upload at least one photo first")
    while True:
        code = invitations.generate_code()
        digest = invitations.sign("code:" + code)
        if not await session.scalar(
            select(Photoshoot.id).where(Photoshoot.access_code_hash == digest)
        ):
            break
    shoot.access_code_hash = digest
    shoot.expires_at = invitations.next_month(utc_now())
    await session.flush()
    try:
        await run_in_threadpool(
            invitations.send_invitation,
            shoot.client_email,
            shoot.public_token,
            code,
            shoot.expires_at,
        )
    except (OSError, ValueError) as exc:
        raise HTTPException(
            502, "Invitation failed. Check SMTP settings and retry."
        ) from exc
    await session.commit()
    return shoot


@router.post("/{photoshoot_id}/unpublish", response_model=ShootOut)
async def unpublish(shoot: Shoot, session: Session):
    shoot.status = "draft"
    shoot.access_code_hash = "!"
    shoot.public_token = secrets.token_urlsafe(32)
    shoot.expires_at = None
    await session.execute(
        delete(UnlockWindow).where(UnlockWindow.photoshoot_id == shoot.id)
    )
    await session.commit()
    return shoot
