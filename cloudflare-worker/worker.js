export default {
  async fetch(request, env) {
    const url = new URL(request.url)

    // Health check
    if (request.method === 'GET' && url.pathname === '/health') {
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      })
    }

    if (request.method !== 'POST') {
      return new Response('Method Not Allowed', { status: 405 })
    }

    const incomingSecret = request.headers.get('x-telegram-bot-api-secret-token')

    // Route to the correct backend based on URL path
    let expectedSecret
    let targetUrl

    if (url.pathname === '/user/webhook') {
      expectedSecret = env.USER_TELEGRAM_SECRET
      targetUrl = env.USER_WEBHOOK_TARGET
    } else if (url.pathname === '/admin/webhook') {
      expectedSecret = env.ADMIN_TELEGRAM_SECRET
      targetUrl = env.ADMIN_WEBHOOK_TARGET
    } else {
      return new Response('Not Found', { status: 404 })
    }

    // Validate Telegram secret token
    if (expectedSecret && incomingSecret !== expectedSecret) {
      return new Response('Forbidden', { status: 403 })
    }

    if (!targetUrl) {
      console.error('Missing target URL for path:', url.pathname)
      return new Response('Internal Server Error', { status: 500 })
    }

    const body = await request.text()

    // Forward to Python backend, passing along the secret header
    try {
      const resp = await fetch(targetUrl, {
        method: 'POST',
        headers: {
          'content-type': 'application/json',
          'x-telegram-bot-api-secret-token': incomingSecret || '',
        },
        body,
      })
      if (!resp.ok) {
        console.error(`Backend returned ${resp.status} for ${url.pathname}`)
      }
    } catch (err) {
      // Always return 200 to Telegram to prevent retries
      console.error('Failed to forward update:', err)
    }

    return new Response('OK', { status: 200 })
  },
}
