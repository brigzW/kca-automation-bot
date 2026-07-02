import asyncio
from playwright.async_api import async_playwright

async def test():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto('https://www.google.com', timeout=10000)
            print('Title:', await page.title())
        except Exception as e:
            print('Error:', e)
        finally:
            await browser.close()

asyncio.run(test())