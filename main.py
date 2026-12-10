import os
import sqlite3
import subprocess
from datetime import datetime
from fastapi import FastAPI, HTTPException, Header, Form, UploadFile, File, Request
from fastapi.responses import RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from dotenv import load_dotenv, set_key

ENV_FILE = ".env"
if not os.path.exists(ENV_FILE):
    open(ENV_FILE, "w").close()
load_dotenv(ENV_FILE)

os.makedirs("workers", exist_ok=True)
app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

HUB_PASSWORD = os.getenv("HUB_PASSWORD", "admin123")
API_SECRET = os.getenv("API_SECRET", "secret123")

conn = sqlite3.connect("hub_data.db", check_same_thread=False)
conn.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        platform TEXT, chat_id TEXT, sender TEXT, body TEXT, created_at TEXT
    )
""")
conn.execute("""
    CREATE TABLE IF NOT EXISTS outbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        platform TEXT, chat_id TEXT, reply_text TEXT, sent INTEGER DEFAULT 0
    )
""")
conn.commit()

@app.on_event("startup")
def start_workers():
    subprocess.Popen(["python3", "workers/whatsapp_bot.py"])
    subprocess.Popen(["python3", "workers/social_web.py"])
    if os.getenv("TELEGRAM_API_ID"):
        subprocess.Popen(["python3", "workers/telegram_bot.py"])

class IncomingMsg(BaseModel):
    platform: str
    chat_id: str
    sender: str
    body: str

@app.post("/api/ingest")
def ingest_message(msg: IncomingMsg, x_api_key: str = Header(None)):
    if x_api_key != API_SECRET:
        raise HTTPException(status_code=401, detail="Invalid API Key")
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    conn.execute(
        "INSERT INTO messages (platform, chat_id, sender, body, created_at) VALUES (?, ?, ?, ?, ?)",
        (msg.platform, msg.chat_id, msg.sender, msg.body, now)
    )
    conn.commit()
    return {"status": "ok"}

@app.get("/api/outbox")
def get_pending_replies(platform: str, x_api_key: str = Header(None)):
    if x_api_key != API_SECRET:
        raise HTTPException(status_code=401, detail="Invalid API Key")
    rows = conn.execute("SELECT id, chat_id, reply_text FROM outbox WHERE platform = ? AND sent = 0", (platform,)).fetchall()
    for r in rows:
        conn.execute("UPDATE outbox SET sent = 1 WHERE id = ?", (r[0],))
    conn.commit()
    return [{"chat_id": r[1], "text": r[2]} for r in rows]

@app.post("/send-reply")
def queue_reply(pw: str = Form(...), platform: str = Form(...), chat_id: str = Form(...), reply_text: str = Form(...)):
    if pw != HUB_PASSWORD:
        raise HTTPException(status_code=401, detail="Unauthorized")
    conn.execute("INSERT INTO outbox (platform, chat_id, reply_text, sent) VALUES (?, ?, ?, 0)", (platform, chat_id, reply_text))
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    conn.execute("INSERT INTO messages (platform, chat_id, sender, body, created_at) VALUES (?, ?, ?, ?, ?)", (platform, chat_id, "You (Sent)", reply_text, now))
    conn.commit()
    return RedirectResponse(url=f"/?pw={pw}", status_code=303)

@app.get("/qr.png")
def serve_qr():
    if os.path.exists("whatsapp_qr.png"):
        return FileResponse("whatsapp_qr.png")
    raise HTTPException(status_code=404, detail="QR not ready")

@app.post("/save-telegram")
def save_telegram(pw: str = Form(...), tg_id: str = Form(""), tg_hash: str = Form(""), tg_phone: str = Form(""), tg_code: str = Form("")):
    if pw != HUB_PASSWORD:
        raise HTTPException(status_code=401, detail="Unauthorized")
    if tg_id: set_key(ENV_FILE, "TELEGRAM_API_ID", tg_id.strip())
    if tg_hash: set_key(ENV_FILE, "TELEGRAM_API_HASH", tg_hash.strip())
    if tg_phone: set_key(ENV_FILE, "TELEGRAM_PHONE", tg_phone.strip())
    if tg_code:
        with open("tg_code.txt", "w") as f: f.write(tg_code.strip())
    else:
        subprocess.Popen(["python3", "workers/telegram_bot.py"])
    return RedirectResponse(url=f"/setup?pw={pw}&saved=1", status_code=303)

@app.post("/upload-cookies")
async def upload_cookies(pw: str = Form(...), fb_file: UploadFile = File(None), tiktok_file: UploadFile = File(None)):
    if pw != HUB_PASSWORD:
        raise HTTPException(status_code=401, detail="Unauthorized")
    if fb_file and fb_file.filename:
        with open("workers/fb_cookies.json", "wb") as f: f.write(await fb_file.read())
    if tiktok_file and tiktok_file.filename:
        with open("workers/tiktok_cookies.json", "wb") as f: f.write(await tiktok_file.read())
    return RedirectResponse(url=f"/setup?pw={pw}&saved=1", status_code=303)

@app.get("/setup")
def setup_page(request: Request, pw: str = "", saved: str = ""):
    if pw != HUB_PASSWORD:
        return RedirectResponse(url="/")
    tg_status = "Waiting for SMS code..." if os.path.exists("tg_waiting_code.flag") else "Ready / Connected"
    return templates.TemplateResponse("setup.html", {
        "request": request, "pw": pw, "saved": saved,
        "has_qr": os.path.exists("whatsapp_qr.png"), "tg_status": tg_status
    })

@app.get("/")
def dashboard(request: Request, pw: str = ""):
    if pw != HUB_PASSWORD:
        return templates.TemplateResponse("login.html", {"request": request})
    rows = conn.execute("SELECT platform, chat_id, sender, body, created_at FROM messages ORDER BY id DESC LIMIT 50").fetchall()
    messages = [{"platform": r[0], "chat_id": r[1], "sender": r[2], "body": r[3], "created_at": r[4]} for r in rows]
    return templates.TemplateResponse("index.html", {"request": request, "pw": pw, "messages": messages})
