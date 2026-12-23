import hmac
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryFile
from typing import Annotated
from uuid import UUID
from zipfile import ZipFile

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import case, select
from sqlalchemy.dialects.sqlite import insert
from starlette.background import BackgroundTask

from app.auth import Session
from app.db import Photo, Photoshoot, UnlockWindow, utc_now
from app.invitations import sign
from app.photoshoots import photo_path
from app.schemas import GalleryOut, Unlock

router = APIRouter(tags=["Client gallery"])
PRIVATE = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


async def active(token: str, session: Session):
    shoot = await session.scalar(
        select(Photoshoot).where(
            Photoshoot.public_token == token, Photoshoot.status == "published"
        )
    )
    if not shoot or not shoot.expires_at:
        raise HTTPException(404, "Gallery unavailable")
    if utc_now() >= shoot.expires_at:
        raise HTTPException(410, "Gallery expired")
    return shoot


Active = Annotated[Photoshoot, Depends(active)]


def session_value(shoot):
    return sign(f"session:{shoot.public_token}:{shoot.access_code_hash}")


def authorized(request: Request, shoot: Active):
    value = request.cookies.get("gallery", "")
    if not hmac.compare_digest(value.encode(), session_value(shoot).encode()):
        raise HTTPException(401, "Enter the gallery code")
    return shoot


Gallery = Annotated[Photoshoot, Depends(authorized)]


@router.get("/g/{token}", response_class=FileResponse)
async def page(shoot: Active):
    return FileResponse(Path(__file__).with_name("gallery.html"), headers=PRIVATE)


@router.post("/galleries/{token}/unlock", status_code=204)
async def unlock(payload: Unlock, shoot: Active, session: Session, request: Request):
    now = utc_now()
    window = insert(UnlockWindow).values(
        photoshoot_id=shoot.id, attempts=1, until=now + timedelta(minutes=10)
    )
    await session.execute(
        window.on_conflict_do_update(
            index_elements=[UnlockWindow.photoshoot_id],
            set_={
                "attempts": case(
                    (UnlockWindow.until <= now, 1), else_=UnlockWindow.attempts + 1
                ),
                "until": case(
                    (UnlockWindow.until <= now, window.excluded.until),
                    else_=UnlockWindow.until,
                ),
            },
        )
    )
    counter = await session.get(UnlockWindow, shoot.id)
    if counter.attempts > 5:
        raise HTTPException(429, "Too many attempts. Try again in ten minutes.")
    if not hmac.compare_digest(
        sign("code:" + payload.code.upper()), shoot.access_code_hash
    ):
        await session.commit()
        raise HTTPException(403, "Incorrect code")
    await session.delete(counter)
    await session.commit()
    response = Response(status_code=204, headers=PRIVATE)
    response.set_cookie(
        "gallery",
        session_value(shoot),
        path=f"/galleries/{shoot.public_token}",
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        max_age=max(0, int((shoot.expires_at - now).total_seconds())),
    )
    return response


@router.get("/galleries/{token}", response_model=GalleryOut)
async def gallery(shoot: Gallery, session: Session, response: Response):
    response.headers.update(PRIVATE)
    await session.refresh(shoot, ["photos"])
    return shoot


@router.get("/galleries/{token}/photos/{photo_id}", response_class=FileResponse)
async def photo(
    photo_id: UUID, shoot: Gallery, session: Session, download: bool = False
):
    item = await session.get(Photo, photo_id)
    if not item or item.photoshoot_id != shoot.id:
        raise HTTPException(404, "Photo not found")
    return FileResponse(
        photo_path(item),
        media_type=item.content_type,
        headers=PRIVATE,
        filename=item.original_filename if download else None,
    )


def build_archive(photos):
    output = TemporaryFile()  # noqa: SIM115 - closed after the streaming response
    try:
        with ZipFile(output, "w") as archive:
            for index, item in enumerate(photos, 1):
                name = Path(item.original_filename.replace("\\", "/")).name.replace(
                    ":", "_"
                )
                archive.write(photo_path(item), f"{index:04d}-{name}")
        output.seek(0)
        return output
    except Exception:
        output.close()
        raise


@router.get("/galleries/{token}/download", response_class=StreamingResponse)
async def download(shoot: Gallery, session: Session):
    items = (
        await session.scalars(
            select(Photo)
            .where(Photo.photoshoot_id == shoot.id)
            .order_by(Photo.uploaded_at)
        )
    ).all()
    if not items:
        raise HTTPException(404, "No photos")
    archive = await run_in_threadpool(build_archive, items)
    return StreamingResponse(
        iter(lambda: archive.read(1024 * 1024), b""),
        media_type="application/zip",
        headers={**PRIVATE, "Content-Disposition": 'attachment; filename="photos.zip"'},
        background=BackgroundTask(archive.close),
    )
