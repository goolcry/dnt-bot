"""
DNT ELITE — Webhook Server
Receives Telegram updates forwarded from the Cloudflare Worker proxy and
dispatches them to the correct aiogram Dispatcher (user bot or admin bot).

Run with:
    uvicorn webhook_server:app --host 0.0.0.0 --port 8000
"""

import logging
import os
from typing import Optional

from a2wsgi import ASGIMiddleware
from fastapi import FastAPI, Header, HTTPException, Request
from aiogram.types import Update

# Import both bot dispatchers and their Bot instances.
# Neither module starts polling when imported — the polling/webhook
# entrypoint is guarded by `if __name__ == "__main__"` in each file.
import user_bot as ub
import admin_bot as ab

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="DNT Elite Webhook Server")
application = ASGIMiddleware(app)

# These must match the values you pass as `secret_token` to Telegram's
# setWebhook call, and the secrets you set in the Cloudflare Worker via
# `wrangler secret put USER_TELEGRAM_SECRET` and `ADMIN_TELEGRAM_SECRET`.
USER_WEBHOOK_SECRET  = os.getenv("USER_WEBHOOK_SECRET", "")
ADMIN_WEBHOOK_SECRET = os.getenv("ADMIN_WEBHOOK_SECRET", "")


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/user/webhook")
async def user_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: Optional[str] = Header(None),
):
    if USER_WEBHOOK_SECRET and x_telegram_bot_api_secret_token != USER_WEBHOOK_SECRET:
        logger.warning("Invalid secret token on /user/webhook")
        raise HTTPException(status_code=403, detail="Forbidden")

    try:
        payload = await request.json()
        update = Update.model_validate(payload)
        await ub.dp.feed_update(ub.bot, update)
    except Exception:
        logger.exception("Error processing user bot update")
        raise HTTPException(status_code=500, detail="Update processing failed")

    return {"ok": True}


@app.post("/admin/webhook")
async def admin_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: Optional[str] = Header(None),
):
    if ADMIN_WEBHOOK_SECRET and x_telegram_bot_api_secret_token != ADMIN_WEBHOOK_SECRET:
        logger.warning("Invalid secret token on /admin/webhook")
        raise HTTPException(status_code=403, detail="Forbidden")

    try:
        payload = await request.json()
        update = Update.model_validate(payload)
        await ab.dp.feed_update(ab.bot, update)
    except Exception:
        logger.exception("Error processing admin bot update")
        raise HTTPException(status_code=500, detail="Update processing failed")

    return {"ok": True}
