import os
import unittest
from unittest.mock import patch

import httpx
from imagekitio import ImageKit
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


class UploadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        with patch.dict(os.environ, IMAGEKIT_PRIVATE_KEY="test"):
            from app import app as api

        engine = create_async_engine("sqlite+aiosqlite://")
        self.addAsyncCleanup(engine.dispose)
        self.enterContext(patch("app.db.engine", engine))
        self.enterContext(patch("app.db.async_session_maker", async_sessionmaker(
            engine, expire_on_commit=False
        )))
        await self.enterAsyncContext(api.lifespan(api.app))

        def respond(request):
            self.assertIn(b"sample-data", request.content)
            return self.response

        sdk = ImageKit(private_key="test", max_retries=0,
                       http_client=httpx.Client(transport=httpx.MockTransport(respond)))
        self.addCleanup(sdk.close)
        self.enterContext(patch.object(api, "imagekit", sdk))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app), base_url="http://test"
        ))

    async def upload(self, mime):
        return await self.client.post(
            "/upload", files={"file": ("sample", b"sample-data", mime)},
            data={"caption": "Example"},
        )

    async def test_feed(self):
        for mime, kind in [("image/png", "photo"), ("video/mp4", "video")]:
            self.response = httpx.Response(200, json={"name": kind, "url": "https://example.org/file"})
            response = await self.upload(mime)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["file_type"], kind)
            posts = (await self.client.get("/feed")).json()["posts"]
            self.assertEqual(posts[0]["id"], response.json()["id"])
            self.assertEqual(posts[0]["caption"], "Example")
        self.assertEqual(len(posts), 2)

    async def test_failures_do_not_create_posts(self):
        self.assertEqual((await self.upload("text/plain")).status_code, 415)
        for status in (400, 200):
            self.response = httpx.Response(status, json={})
            self.assertEqual((await self.upload("image/png")).status_code, 502)
        self.assertEqual((await self.client.get("/feed")).json(), {"posts": []})
