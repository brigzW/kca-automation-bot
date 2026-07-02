import asyncio
import logging
import os
import sys

# Configure logging to see the output
logging.basicConfig(level=logging.INFO, stream=sys.stdout)

from notifier import send_whatsapp, CALLMEBOT_API_KEY, WHATSAPP_PHONE

async def main():
    print(f"API Key configured: {bool(CALLMEBOT_API_KEY)}")
    print(f"Phone configured: {bool(WHATSAPP_PHONE)}")
    
    if CALLMEBOT_API_KEY and WHATSAPP_PHONE:
        print("Attempting to send a test message...")
        await send_whatsapp("Test message from KCA Auto Drafter to check if the notifier works.")
    else:
        print("Notifier is not configured in the environment variables.")

if __name__ == "__main__":
    asyncio.run(main())
