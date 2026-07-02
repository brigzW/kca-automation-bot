"""
dump_courses.py
===============
Opens the My Courses page with the saved session and dumps:
1. The URL (confirms we're logged in)
2. All <a> tags that contain '/course/view.php' in their href
3. A snippet of the raw HTML around course links

Run: python dump_courses.py
"""

import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

MOODLE_BASE = "https://virtualcampus.kcau.ac.ke"

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        # Load the explicit state.json
        context = await browser.new_context(storage_state="state.json")
        page = await context.new_page()

        print("Loading courses page...")
        await page.goto(f"{MOODLE_BASE}/my/courses.php", wait_until="networkidle")

        print(f"URL: {page.url}")
        print(f"Title: {await page.title()}")
        print()

        # Find all course links
        links = await page.query_selector_all("a[href*='/course/view.php']")
        print(f"Found {len(links)} links containing '/course/view.php'")
        print()

        for i, link in enumerate(links[:10]):  # show first 10
            href    = await link.get_attribute("href") or ""
            text    = (await link.inner_text()).strip()
            classes = await link.get_attribute("class") or ""
            parent  = await link.evaluate("el => el.parentElement ? el.parentElement.className : ''")
            print(f"[{i+1}] Text:    {text[:80]!r}")
            print(f"     href:    {href[:80]}")
            print(f"     class:   {classes!r}")
            print(f"     parent:  {parent!r}")
            print()

        html = await page.content()
        Path("courses_dump.html").write_text(html, encoding="utf-8")
        print(f"Full HTML saved to courses_dump.html ({len(html):,} bytes)")

        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
