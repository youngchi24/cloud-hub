import os
import asyncio
import requests
from telethon import TelegramClient, events
from dotenv import load_dotenv

load_dotenv()
API_ID = os.getenv("TELEGRAM_API_ID")
API_HASH = os.getenv("TELEGRAM_API_HASH")
PHONE = os.getenv("TELEGRAM_PHONE")
API_SECRET = os.getenv("API_SECRET", "secret123")
BASE_URL = f"http://127.0.0.1:{os.getenv('PORT', '7860')}"

if not API_ID or not API_HASH:
    exit(0)

client = TelegramClient("telegram_session", int(API_ID), API_HASH)

async def web_code_callback():
    open("tg_waiting_code.flag", "w").close()
    while not os.path.exists("tg_code.txt"):
        await asyncio.sleep(2)
    with open("tg_code.txt", "r") as f:
        code = f.read().strip()
    os.remove("tg_code.txt")
    if os.path.exists("tg_waiting_code.flag"):
        os.remove("tg_waiting_code.flag")
    return code

@client.on(events.NewMessage(incoming=True))
async def handle_new_message(event):
    sender = await event.get_sender()
    sender_name = getattr(sender, "first_name", None) or getattr(sender, "title", "Unknown")
    text = event.raw_text or "[Media]"
    try:
        requests.post(
            f"{BASE_URL}/api/ingest",
            json={"platform": "Telegram", "chat_id": str(event.chat_id), "sender": sender_name, "body": text},
            headers={"x-api-key": API_SECRET},
            timeout=5
        )
    except Exception:
        pass

async def outbox_loop():
    while True:
        try:
            res = requests.get(
                f"{BASE_URL}/api/outbox",
                params={"platform": "Telegram"},
                headers={"x-api-key": API_SECRET},
                timeout=5
            ).json()
            for item in res:
                await client.send_message(int(item["chat_id"]), item["text"])
        except Exception:
            pass
        await asyncio.sleep(2)

async def main():
    await client.start(phone=PHONE, code_callback=web_code_callback)
    asyncio.create_task(outbox_loop())
    await client.run_until_disconnected()

asyncio.run(main())
