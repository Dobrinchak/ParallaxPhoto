import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import db, photoshoots
from app.app import app
from app.auth import passwords


class ApiTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(photoshoots, "ROOT", root))
        engine = db.create_engine("sqlite+aiosqlite://")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        self.enterContext(patch.object(db, "engine", engine))
        self.enterContext(patch.object(db, "async_session_maker", sessions))
        self.client = self.enterContext(TestClient(app))
        self.addCleanup(self.client.portal.call, engine.dispose)

        async def seed():
            async with sessions() as session:
                for name in ("one", "two"):
                    session.add(
                        db.Admin(
                            email=name + "@example.com",
                            password_hash=passwords.hash("secret"),
                        )
                    )
                await session.commit()

        self.client.portal.call(seed)
        self.client.auth = ("one@example.com", "secret")

    def test_gallery(self):
        c = self.client
        payload = {
            "title": "Wedding",
            "client_email": "client@example.com",
            "shoot_datetime": "2026-10-10T12:00:00+02:00",
        }
        response = c.post("/photoshoots", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        self.assertNotIn("access_code_hash", data)
        self.assertNotIn("access_code", data)
        url = "/photoshoots/" + data["id"]
        self.assertEqual(c.get("/photoshoots").json(), [data])
        self.assertEqual(
            c.patch(url + "/theme", json={"theme": "dark"}).json()["theme"], "dark"
        )
        edited = c.patch(url, json={"title": "New"}).json()
        self.assertEqual((edited["title"], edited["theme"]), ("New", "dark"))
        self.assertEqual(c.patch(url, json={"title": None}).status_code, 422)
        photos = url + "/photos"
        self.assertEqual(
            c.post(photos, files={"file": ("a.png", b"bad")}).status_code, 415
        )
        buf = BytesIO()
        Image.new("RGB", (2, 2)).save(buf, "PNG")
        upload = c.post(photos, files={"file": ("a.png", buf.getvalue())})
        self.assertEqual(upload.status_code, 201, upload.text)
        self.assertEqual(c.get(url).json()["photos"], [upload.json()])
        file_url = photos + "/" + upload.json()["id"]
        self.assertEqual(c.get(file_url).content, buf.getvalue())
        c.auth = ("two@example.com", "secret")
        self.assertEqual(c.get("/photoshoots").json(), [])
        self.assertEqual(c.get(file_url).status_code, 404)
        self.assertEqual(c.patch(url, json={"theme": "light"}).status_code, 404)
        c.auth = None
        self.assertEqual(c.get(url).status_code, 401)

    def draft(self):
        c = self.client
        data = c.post(
            "/photoshoots",
            json={
                "title": "Spring",
                "client_email": "client@example.com",
                "shoot_datetime": "2026-03-01T10:00:00",
                "theme": "dark",
            },
        ).json()
        url = "/photoshoots/" + data["id"]
        self.assertEqual(c.post(url + "/publish").status_code, 409)
        buf = BytesIO()
        Image.new("RGB", (2, 2)).save(buf, "PNG")
        self.original = buf.getvalue()
        self.photo = c.post(
            url + "/photos", files={"file": ("a.png", self.original)}
        ).json()["id"]
        self.enterContext(
            patch.dict(
                "os.environ",
                {
                    "GALLERY_SECRET": "s" * 32,
                    "SMTP_HOST": "smtp.example.com",
                    "SMTP_PORT": "587",
                    "SMTP_FROM": "admin@example.com",
                    "PUBLIC_BASE_URL": "https://gallery.example.com",
                },
            )
        )
        self.smtp = self.enterContext(
            patch("app.invitations.smtplib.SMTP")
        ).return_value
        return url, "/galleries/" + data["public_token"]

    def test_publish_and_download(self):
        from datetime import datetime
        from zipfile import ZipFile

        c = self.client
        url, api = self.draft()
        self.enterContext(
            patch("app.gallery.utc_now", return_value=datetime(2031, 1, 31, 10))
        )
        self.assertEqual(c.get(api).status_code, 404)
        self.smtp.send_message.side_effect = OSError()
        self.assertEqual(c.post(url + "/publish").status_code, 502)
        self.assertEqual(c.get(url).json()["status"], "draft")
        self.smtp.send_message.side_effect = None
        with patch("app.photoshoots.utc_now", return_value=datetime(2031, 1, 31, 10)):
            result = c.post(url + "/publish")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["expires_at"], "2031-02-28T10:00:00")
        self.assertEqual(c.post(url + "/publish").status_code, 409)
        self.assertEqual(
            c.patch(url, json={"client_email": "new@example.com"}).status_code, 409
        )
        message = self.smtp.send_message.call_args.args[0]
        self.assertEqual(message["To"], "client@example.com")
        body = message.get_content()
        page = api.replace("/galleries/", "/g/")
        self.assertIn("https://gallery.example.com" + page, body)
        code = body.split("access code: ")[1].split()[0]
        self.assertRegex(code, "^[A-Z0-9]{6}$")
        c.auth = None
        self.assertEqual(c.get(page).status_code, 200)
        photo = api + "/photos/" + self.photo
        for path in (api, photo, api + "/download"):
            self.assertEqual(c.get(path).status_code, 401)
        self.assertEqual(
            c.post(api + "/unlock", json={"code": "000000"}).status_code, 403
        )
        self.assertEqual(c.post(api + "/unlock", json={"code": code}).status_code, 204)
        data = c.get(api).json()
        self.assertNotIn("client_email", data)
        self.assertEqual(data["theme"], "dark")
        single = c.get(photo + "?download=true")
        self.assertIn("attachment", single.headers["content-disposition"])
        self.assertEqual(single.content, self.original)
        with ZipFile(BytesIO(c.get(api + "/download").content)) as archive:
            self.assertEqual(archive.read("0001-a.png"), self.original)
        with patch("app.gallery.utc_now", return_value=datetime(2031, 2, 28, 10)):
            for path in (page, api, photo, api + "/download"):
                self.assertEqual(c.get(path).status_code, 410)
        c.auth = ("one@example.com", "secret")
        self.assertEqual(c.post(url + "/unpublish").status_code, 200)
        self.assertEqual(c.get(photo).status_code, 404)

    def test_attempt_limit(self):
        url, api = self.draft()
        self.assertEqual(self.client.post(url + "/publish").status_code, 200)
        for expected in [403] * 5 + [429]:
            self.assertEqual(
                self.client.post(api + "/unlock", json={"code": "000000"}).status_code,
                expected,
            )
