"""
inspect_courses.py
==================
Searches the courses page HTML for anything that looks like a real
enrolled course — course codes, card elements, data attributes, etc.

Run: python inspect_courses.py
"""

import asyncio
import re
from pathlib import Path
from playwright.async_api import async_playwright

PLAYWRIGHT_DIR = "playwright_data"
MOODLE_BASE    = "https://virtualcampus.kcau.ac.ke"

# Your 6 course codes — used to search the raw HTML
COURSE_CODES = ["CSN 3103", "CSN 3206", "CSN 3207", "ISS 3206", "SEN 2201", "STU 2101"]

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=PLAYWRIGHT_DIR,
            headless=True,
            args=["--no-sandbox"],
        )
        page = await ctx.new_page()

        print("Loading courses page...")
        await page.goto(f"{MOODLE_BASE}/my/courses.php", wait_until="domcontentloaded")
        await asyncio.sleep(3)  # wait for JS-rendered cards

        html = await page.content()

        # ── 1. Check if course codes appear in the HTML at all ────────────────
        print("=== Course code search ===")
        for code in COURSE_CODES:
            found = code in html
            print(f"  {code}: {'✅ FOUND' if found else '❌ NOT FOUND'}")
        print()

        # ── 2. Find all elements with 'course' in their class ─────────────────
        print("=== Elements with 'course' in class ===")
        els = await page.query_selector_all("[class*='course']")
        seen = set()
        for el in els[:20]:
            tag     = await el.evaluate("el => el.tagName")
            classes = await el.get_attribute("class") or ""
            text    = (await el.inner_text()).strip()[:60]
            key     = classes.strip()
            if key not in seen:
                seen.add(key)
                print(f"  <{tag.lower()} class={classes.strip()!r}>")
                if text:
                    print(f"    text: {text!r}")
        print()

        # ── 3. Find all data-attributes that mention course ───────────────────
        print("=== data-* attributes mentioning 'course' ===")
        matches = re.findall(r'data-[\w-]*course[\w-]*="[^"]*"', html, re.IGNORECASE)
        for m in set(matches[:20]):
            print(f"  {m}")
        print()

        # ── 4. Extract 40-char context around each course code hit ────────────
        print("=== HTML context around course codes ===")
        for code in COURSE_CODES:
            idx = html.find(code)
            if idx != -1:
                snippet = html[max(0, idx-200):idx+200]
                # strip tags for readability
                clean = re.sub(r"<[^>]+>", " ", snippet)
                clean = re.sub(r"\s+", " ", clean).strip()
                print(f"\n  [{code}]")
                print(f"  {clean}")

        # ── 5. Try waiting for dynamic content and recheck ────────────────────
        print("\n=== Trying alternate course pages ===")
        for path in ["/my/", "/dashboard/"]:
            await page.goto(f"{MOODLE_BASE}{path}", wait_until="domcontentloaded")
            await asyncio.sleep(2)
            links = await page.query_selector_all("a[href*='/course/view.php']")
            texts = []
            for l in links:
                t = (await l.inner_text()).strip()
                if t:
                    texts.append(t)
            print(f"  {path} — course links with text: {texts}")

        await ctx.close()

asyncio.run(main())
