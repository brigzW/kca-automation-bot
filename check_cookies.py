import asyncio
from playwright.async_api import async_playwright

async def test():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir="playwright_data",
            headless=False,
            args=["--no-sandbox"],
        )
        page = await ctx.new_page()
        await page.goto("https://virtualcampus.kcau.ac.ke/my/")
        await asyncio.sleep(5)

        cookies = await ctx.cookies()
        print(f"Total cookies: {len(cookies)}")
        for c in cookies:
            print(f"  {c['domain']:45s}  {c['name']}")

        await ctx.close()

asyncio.run(test())
