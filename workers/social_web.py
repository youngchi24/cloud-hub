import os
import json
import time
import requests
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv

load_dotenv()
API_SECRET = os.getenv("API_SECRET", "secret123")
BASE_URL = f"http://127.0.0.1:{os.getenv('PORT', '7860')}"
seen_messages = set()

def send_to_hub(platform, sender, body):
    msg_hash = f"{platform}:{sender}:{body}"
    if msg_hash not in seen_messages:
        seen_messages.add(msg_hash)
        try:
            requests.post(
                f"{BASE_URL}/api/ingest",
                json={"platform": platform, "chat_id": "web", "sender": sender, "body": body},
                headers={"x-api-key": API_SECRET},
                timeout=5
            )
        except Exception:
            pass

def run_scraper():
    while True:
        has_fb = os.path.exists("workers/fb_cookies.json")
        has_tt = os.path.exists("workers/tiktok_cookies.json")
        if not has_fb and not has_tt:
            time.sleep(15)
            continue

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context()

                if has_fb:
                    with open("workers/fb_cookies.json", "r") as f:
                        context.add_cookies(json.load(f))
                if has_tt:
                    with open("workers/tiktok_cookies.json", "r") as f:
                        context.add_cookies(json.load(f))

                page = context.new_page()

                if has_fb:
                    page.goto("https://messenger.com", timeout=30000)
                    page.wait_for_timeout(4000)
                    for row in page.locator("div[role='row']").all()[:5]:
                        text = row.inner_text().replace("\n", " - ")
                        if text:
                            send_to_hub("Facebook", "Messenger", text)

                if has_tt:
                    page.goto("https://tiktok.com", timeout=30000)
                    page.wait_for_timeout(4000)
                    for item in page.locator("div[data-e2e='chat-list-item']").all()[:5]:
                        text = item.inner_text().replace("\n", " - ")
                        if text:
                            send_to_hub("TikTok", "TikTok DM", text)

                browser.close()
        except Exception:
            pass

        time.sleep(30)

if __name__ == "__main__":
    run_scraper()
