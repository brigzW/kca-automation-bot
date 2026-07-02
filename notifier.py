"""
notifier.py
===========
Sends WhatsApp alerts via CallMeBot API (free, no Twilio needed).

Setup (one time):
  1. Save this number on your phone: +34 644 60 49 16
  2. Send this WhatsApp message to it: I allow callmebot to send me messages
  3. You'll receive your API key via WhatsApp
  4. Add to .env:
       CALLMEBOT_API_KEY=your_key
       WHATSAPP_PHONE=254XXXXXXXXX  (no + sign)

Notes:
  - CallMeBot silently drops messages over ~1600 characters
  - This module auto-truncates long messages with a summary suffix
  - Retries up to 3 times with backoff on failure
"""

import os
import logging
import asyncio
import urllib.parse
import httpx

from loader import load_env_encrypted
load_env_encrypted()

log = logging.getLogger(__name__)

CALLMEBOT_API_KEY = os.getenv("CALLMEBOT_API_KEY")
WHATSAPP_PHONE    = os.getenv("WHATSAPP_PHONE")
CALLMEBOT_URL     = "https://api.callmebot.com/whatsapp.php"
MAX_MSG_LENGTH    = 1500


def _truncate(message: str) -> str:
    if len(message) <= MAX_MSG_LENGTH:
        return message
    cutoff = MAX_MSG_LENGTH - 40
    return message[:cutoff] + "\n...\n_(message truncated — check drafts/)_"


async def send_whatsapp(message: str):
    """
    Sends a WhatsApp message via CallMeBot.
    Retries up to 3 times with exponential backoff.
    Logs the message locally if CallMeBot is not configured.
    """
    if not CALLMEBOT_API_KEY or not WHATSAPP_PHONE:
        log.warning("CallMeBot not configured — skipping WhatsApp alert.")
        log.info("MESSAGE (not sent):\n%s", message)
        return

    message = _truncate(message)
    url     = (
        f"{CALLMEBOT_URL}"
        f"?phone={WHATSAPP_PHONE}"
        f"&text={urllib.parse.quote(message)}"
        f"&apikey={CALLMEBOT_API_KEY}"
    )

    delay = 5
    for attempt in range(1, 4):
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    log.info("✅ WhatsApp sent (attempt %d)", attempt)
                    return
                else:
                    log.warning("CallMeBot HTTP %d (attempt %d/3)", resp.status_code, attempt)
        except Exception as e:
            log.warning("WhatsApp attempt %d/3 failed: %s", attempt, e)

        if attempt < 3:
            await asyncio.sleep(delay)
            delay *= 2

    log.error("❌ WhatsApp failed after 3 attempts — message logged below:")
    log.error(message)
