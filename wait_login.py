import asyncio
import os
from playwright.async_api import async_playwright

MOODLE_BASE = "https://virtualcampus.kcau.ac.ke"

async def wait_for_login():
    async with async_playwright() as p:
        user_data_dir = os.path.join(os.getcwd(), "playwright_data")
        browser = await p.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=True,
        )
        page = browser.pages[0] if browser.pages else await browser.new_page()
        while True:
            await page.goto(f"{MOODLE_BASE}/my/", wait_until="networkidle")
            await asyncio.sleep(2)
            body_text = await page.locator("body").inner_text()
            if "you are currently using guest access" not in body_text.lower():
                print("Logged in successfully.")
                await browser.close()
                return True
            else:
                print("Still guest, waiting...")
                await asyncio.sleep(5)  # wait 5 seconds before checking again
        await browser.close()

async def main():
    await wait_for_login()

if __name__ == "__main__":
    asyncio.run(main())