"""
manual_login.py
===============
Robust manual login helper. Opens a Chromium browser, waits for you to
log in, and saves the authentication cookies explicitly to state.json.
"""

import asyncio
import os
import sys
from playwright.async_api import async_playwright

MOODLE_BASE = "https://virtualcampus.kcau.ac.ke"

async def main():
    print("=" * 60)
    print("MANUAL LOGIN — Saving state reliably")
    print("1. Log in using the Google SSO button.")
    print("2. Navigate to your dashboard.")
    print("3. Come back to this console and press ENTER to save.")
    print("=" * 60)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            channel="chrome",
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 800}
        )
        page = await context.new_page()

        print("Opening KCAU login page...")
        await page.goto(f"{MOODLE_BASE}/login/index.php")
        
        try:
            btn = await page.wait_for_selector(
                "a[href*='/auth/oauth2/login.php'], a.btn:has-text('Google')",
                timeout=8000
            )
            await btn.click()
            print("Auto-clicked 'Sign in with Google' button.")
        except:
            print("Please click the Google button manually.")

        print("\n>>> Please complete the login process...")
        print(">>> Once your courses load on the dashboard, press ENTER here.")
        
        # Run input() in a separate thread so it doesn't block the asyncio event loop
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, sys.stdin.readline)

        print("\n✅ Saving session to state.json...")
        
        # Explicitly save the cookies to state.json
        await context.storage_state(path="state.json")
        print("✅ Session saved successfully to state.json!")
        
        await browser.close()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
