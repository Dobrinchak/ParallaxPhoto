import unittest
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import Admin, Base, Photo, Photoshoot, create_engine


class GalleryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_engine("sqlite+aiosqlite://")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.session = await self.enterAsyncContext(AsyncSession(engine))

    async def test_gallery(self):
        admin = Admin(email="admin@example.org", password_hash="hash")
        for title in ("Spring", "Summer"):
            shoot = Photoshoot(
                title=title,
                client_email="client@example.org",
                shoot_datetime=datetime(2026, 1, 1),
                access_code_hash="hash",
            )
            admin.photoshoots.append(shoot)
            for name in ("a.jpg", "b.jpg"):
                shoot.photos.append(
                    Photo(
                        storage_key=f"{title}/{name}",
                        original_filename=name,
                        content_type="image/jpeg",
                        file_size=20,
                    )
                )
        self.session.add(admin)
        await self.session.commit()
        rows = (
            await self.session.execute(
                select(Admin.email, Photoshoot.public_token, Photo.storage_key)
                .join(Admin.photoshoots)
                .join(Photoshoot.photos)
            )
        ).all()
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({row.public_token for row in rows}), 2)

    async def test_orphan_photo(self):
        self.session.add(
            Photo(
                photoshoot_id=uuid.uuid4(),
                storage_key="a",
                original_filename="a.jpg",
                content_type="image/jpeg",
                file_size=1,
            )
        )
        with self.assertRaisesRegex(IntegrityError, "FOREIGN KEY"):
            await self.session.commit()
