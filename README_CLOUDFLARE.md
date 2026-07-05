# Cloudflare Worker Telegram Proxy

This repository includes a minimal Cloudflare Worker proxy to forward Telegram webhook updates to a Python backend.

## How it works

- Telegram sends webhook updates to the Worker URL.
- The Worker validates a secret token and forwards the raw JSON update to your Python webhook endpoint.
- The Python backend accepts the forwarded update and passes it to `user_bot.dp.process_update`.

## Files

- `cloudflare-worker/worker.js` — the Cloudflare Worker proxy.
- `cloudflare-worker/wrangler.toml` — Worker configuration placeholder.
- `webhook_server.py` — minimal FastAPI receiver to process forwarded updates.

## Deployment steps

1. Install Cloudflare Wrangler:

```bash
npm install -g wrangler
```

2. Configure `cloudflare-worker/wrangler.toml`:
- Replace `YOUR_CLOUDFLARE_ACCOUNT_ID` with your Cloudflare account ID.
- Replace `WEBHOOK_TARGET_URL` with your Python webhook endpoint, e.g. `https://example.com/telegram/webhook`.

3. Set the webhook secret token:

```bash
cd cloudflare-worker
wrangler secret put TELEGRAM_SECRET
```

4. Deploy the Worker:

```bash
cd cloudflare-worker
wrangler publish
```

5. Start the Python backend:

```bash
pip install -r requirements.txt
uvicorn webhook_server:app --host 0.0.0.0 --port 8000
```

6. Register the Telegram webhook with your Worker URL:

```bash
curl -s -X POST "https://api.telegram.org/bot<USER_BOT_TOKEN>/setWebhook" \
  -F "url=https://<your-worker-host>/telegram/webhook" \
  -F "secret_token=<your-secret-value>"
```

## Notes

- The Worker returns `200 OK` to Telegram even if the Python backend fails, preventing repeated retries.
- The secret token is used to validate that requests to the Worker come from Telegram.
- If you want the same backend to handle multiple bots, you can add routing logic in `webhook_server.py`.
