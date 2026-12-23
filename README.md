# ParallaxPhoto

A FastAPI photo gallery with SQLite and local photo storage. GitHub hosts the source. Run the server locally to test it with Postman.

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

## Postman

1. Import [ParallaxPhoto.postman_collection.json](ParallaxPhoto.postman_collection.json) into Postman Desktop.
2. In a local Postman environment, set `adminEmail` and `adminPassword` to your local admin credentials and `clientEmail` to a test mailbox you control. Keep credentials and codes private.
3. Send **Create draft**. The collection saves the shoot ID and token. Try listing, editing and changing its theme.
4. In **Upload photo**, choose a JPEG, PNG or WebP under Body > form-data > file. Send the request and try **View original**. The upload saves the photo ID.

The steps above work without email. To test publishing, copy `.env.example` to `.env` in the project root. Set PUBLIC_BASE_URL to http://127.0.0.1:8000 and fill in SMTP_HOST, SMTP_FROM and any required SMTP_USER and SMTP_PASSWORD. Use port 587 for STARTTLS or 465 for implicit TLS. Generate a private GALLERY_SECRET with `uv run python -c "import secrets; print(secrets.token_urlsafe(48))"`. Restart the server.

5. **Publish** sends a real email to the draft's client address. Set the private Postman variable `code` to the six characters in that email.
6. Send **Unlock** with cookies enabled, then try the gallery requests. Use Send and Download for the ZIP. **Unpublish** invalidates the link.

For offline checks, run `uv run python -m unittest discover -v`. The tests use temporary storage and mock email delivery.
