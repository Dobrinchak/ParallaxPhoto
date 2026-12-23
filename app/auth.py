import asyncio
from getpass import getpass
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pwdlib import PasswordHash
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import (
    Admin,
    async_session_maker,
    create_db_and_tables,
    engine,
    get_async_session,
)

passwords = PasswordHash.recommended()
Session = Annotated[AsyncSession, Depends(get_async_session)]


async def current_admin(
    session: Session, credentials: Annotated[HTTPBasicCredentials, Depends(HTTPBasic())]
):
    admin = await session.scalar(
        select(Admin).where(Admin.email == credentials.username)
    )
    if not admin or not await run_in_threadpool(
        passwords.verify, credentials.password, admin.password_hash
    ):
        raise HTTPException(
            401, "Invalid credentials", headers={"WWW-Authenticate": "Basic"}
        )
    return admin


async def create_admin():
    email = TypeAdapter(EmailStr).validate_python(input("Email: "))
    password = getpass("Password: ")
    if not password or password != getpass("Confirm password: "):
        raise SystemExit("Passwords must match and cannot be empty.")
    try:
        await create_db_and_tables()
        async with async_session_maker() as session:
            if await session.scalar(select(Admin.id).limit(1)):
                raise SystemExit("The single admin account already exists.")
            admin = Admin(email=email, password_hash=passwords.hash(password))
            session.add(admin)
            await session.commit()
            print("Created admin", admin.email)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(create_admin())
