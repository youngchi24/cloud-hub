import os
import time
import threading
import qrcode
import requests
from neonize.client import NewClient
from neonize.events import MessageEv, QREv
from neonize.utils.jid import build_jid
from dotenv import load_dotenv

load_dotenv()
API_SECRET = os.getenv("API_SECRET", "secret123")
BASE_URL = f"http://127.0.0.1:{os.getenv('PORT', '7860')}"

client = NewClient("whatsapp_session.db")

@client.event(QREv)
def on_qr(client: NewClient, qr: QREv):
    img = qrcode.make(qr.Codes[0])
    img.save("whatsapp_qr.png")

@client.event(MessageEv)
def on_message(client: NewClient, event: MessageEv):
    if event.Info.MessageSource.IsFromMe:
        return
    sender_num = event.Info.MessageSource.Sender.User
    sender_name = event.Info.Pushname or sender_num
    msg = event.Message
    text = msg.conversation or (msg.extendedTextMessage.text if msg.extendedTextMessage else "[Media]")

    try:
        requests.post(
            f"{BASE_URL}/api/ingest",
            json={"platform": "WhatsApp", "chat_id": sender_num, "sender": sender_name, "body": text},
            headers={"x-api-key": API_SECRET},
            timeout=5
        )
    except Exception:
        pass

def poll_outbox():
    while True:
        try:
            res = requests.get(
                f"{BASE_URL}/api/outbox",
                params={"platform": "WhatsApp"},
                headers={"x-api-key": API_SECRET},
                timeout=5
            ).json()
            for item in res:
                jid = build_jid(item["chat_id"])
                client.send_message(jid, item["text"])
        except Exception:
            pass
        time.sleep(2)

threading.Thread(target=poll_outbox, daemon=True).start()
client.connect()
