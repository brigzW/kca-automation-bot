"""
wait_for_courses.py
===================
Waits for JavaScript to finish rendering course cards,
then dumps what's actually in the DOM.

Run: python wait_for_courses.py
"""

import asyncio
import re
from pathlib import Path
from playwright.async_api import async_playwright

PLAYWRIGHT_DIR = "playwright_data"
MOODLE_BASE    = "https://virtualcampus.kcau.ac.ke"

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=PLAYWRIGHT_DIR,
            headless=False,           # visible so we can see what loads
            args=["--no-sandbox"],
        )
        page = await ctx.new_page()

        print("Loading courses page...")
        await page.goto(f"{MOODLE_BASE}/my/courses.php", wait_until="networkidle")
        print("networkidle reached — waiting 5 more seconds for JS cards...")
        await asyncio.sleep(5)

        print(f"URL:   {page.url}")
        print(f"Title: {await page.title()}")
        print()

        # ── All links with course/view.php ────────────────────────────────────
        links = await page.query_selector_all("a[href*='/course/view.php']")
        print(f"course/view.php links found: {len(links)}")
        for i, link in enumerate(links):
            href    = await link.get_attribute("href") or ""
            text    = (await link.inner_text()).strip()
            classes = await link.get_attribute("class") or ""
            # walk up to grandparent for context
            parent_html = await link.evaluate(
                "el => el.parentElement ? el.parentElement.outerHTML.slice(0, 300) : ''"
            )
            print(f"\n[{i+1}] text:    {text[:80]!r}")
            print(f"     href:    {href}")
            print(f"     class:   {classes!r}")
            print(f"     parent HTML snippet:")
            print(f"       {parent_html[:300]}")

        # ── Save the fully-rendered HTML ──────────────────────────────────────
        html = await page.content()
        out  = Path("courses_rendered.html")
        out.write_text(html, encoding="utf-8")
        print(f"\nFull rendered HTML saved to {out} ({len(html):,} bytes)")

        # ── Also check if there's an API call we can intercept ────────────────
        print("\nSearching rendered HTML for course names...")
        # Look for any text that looks like a trimester course code pattern
        codes = re.findall(r'[A-Z]{2,4}\s*\d{4}', html)
        if codes:
            print(f"Course-code-like strings found: {list(set(codes))}")
        else:
            print("No course-code patterns found in rendered HTML.")
            print("The page may be loading courses from a separate API endpoint.")
            print("Check the Network tab in DevTools (F12) for XHR/fetch calls.")

        input("\nPress Enter to close browser...")
        await ctx.close()

asyncio.run(main())
