import calendar
import hmac
import os
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit

from fastapi import HTTPException


def next_month(now):
    year = now.year + (now.month == 12)
    month = now.month % 12 + 1
    return now.replace(
        year=year, month=month, day=min(now.day, calendar.monthrange(year, month)[1])
    )


def sign(value):
    key = os.getenv("GALLERY_SECRET", "")
    if len(key) < 32:
        raise HTTPException(
            503, "Configure GALLERY_SECRET with at least 32 random characters"
        )
    return hmac.digest(key.encode(), value.encode(), "sha256").hex()


def generate_code():
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))


def send_invitation(recipient, token, code, expires):
    base = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    url = urlsplit(base)
    host = os.getenv("SMTP_HOST")
    sender = os.getenv("SMTP_FROM")
    if (
        not host
        or not sender
        or not url.hostname
        or url.scheme not in ("http", "https")
    ):
        raise HTTPException(503, "Configure PUBLIC_BASE_URL, SMTP_HOST and SMTP_FROM")
    if url.scheme != "https" and url.hostname not in ("localhost", "127.0.0.1"):
        raise HTTPException(503, "Use HTTPS for the public gallery URL")
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = "Your private photo gallery is ready"
    message.set_content(
        f"Gallery API: {base}/galleries/{token}\n\n"
        f"Your access code: {code}\n\n"
        f"View or download your photographs until {expires:%Y-%m-%d %H:%M} UTC."
    )
    port = int(os.getenv("SMTP_PORT", "587"))
    context = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=10, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=10)
    with server:
        if port != 465:
            server.starttls(context=context)
        if os.getenv("SMTP_USER"):
            server.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
        server.send_message(message)
