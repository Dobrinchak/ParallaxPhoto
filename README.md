# ParallaxPhoto

A FastAPI photo gallery with SQLite and local photo storage.

## Quick start

Install [uv](https://docs.astral.sh/uv/), then run these commands from a terminal.

```sh
git clone https://github.com/Dobrinchak/ParallaxPhoto.git
cd ParallaxPhoto
uv sync --locked
uv run python -m app.auth
uv run uvicorn app.app:app --host 127.0.0.1 --port 8000
```

Create your own admin email and password when prompted. Run the admin command only once. The server creates its local database automatically. Open http://127.0.0.1:8000/docs to inspect the API.

## Email configuration

To enable publishing, copy `.env.example` to `.env` in the project root. Set PUBLIC_BASE_URL to http://127.0.0.1:8000 and fill in SMTP_HOST, SMTP_FROM and any required SMTP_USER and SMTP_PASSWORD. Use port 587 for STARTTLS or 465 for implicit TLS. Generate a private GALLERY_SECRET with `uv run python -c "import secrets; print(secrets.token_urlsafe(48))"`. Restart the server.

Publishing sends a real email with the gallery API URL and access code. There is no browser gallery. Send the code as JSON to `POST /galleries/{token}/unlock` and keep the returned cookie for gallery and download requests.

## Tests

For offline checks, run `uv run python -m unittest discover -v`. The tests use temporary storage and mock email delivery.
