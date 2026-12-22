"""Check credentials and webhook without consuming updates or sending messages."""
import asyncio
import os

from telegram import Bot


async def check():
    try:
        async with Bot(os.environ['TELEGRAM_BOT_TOKEN']) as bot:
            me = await bot.get_me()
            webhook = await bot.get_webhook_info()
            print(f'Bot: @{me.username}; id={me.id}')
            print(f'Webhook configured: {bool(webhook.url)}; pending updates: {webhook.pending_update_count}')
            if webhook.url:
                raise SystemExit('Webhook is active; check the existing deployment before starting polling.')
    except Exception as exc:
        raise SystemExit(f'Telegram check failed: {type(exc).__name__}') from None


asyncio.run(check())
