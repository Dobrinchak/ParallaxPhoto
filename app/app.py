from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI

from app.db import create_db_and_tables, engine
from app.gallery import router as gallery_router
from app.photoshoots import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv()
    try:
        await create_db_and_tables()
        yield
    finally:
        await engine.dispose()


app = FastAPI(lifespan=lifespan)
app.include_router(router)

app.include_router(gallery_router)
