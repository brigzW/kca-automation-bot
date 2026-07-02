"""
find_courses_api.py
===================
Intercepts all network requests on the My Courses page to find
which URL actually returns your enrolled course data.

Run: python find_courses_api.py
"""

import asyncio
import json
from pathlib import Path
from playwright.async_api import async_playwright

SESSION_FILE = "playwright_data/session.json"
MOODLE_BASE  = "https://virtualcampus.kcau.ac.ke"

captured = []

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, args=["--no-sandbox"])
        context = await browser.new_context(
            storage_state=SESSION_FILE,
            viewport={"width": 1280, "height": 800},
        )

        page = await context.new_page()

        # Intercept every response
        async def handle_response(response):
            url = response.url
            # Only capture KCAU domain requests
            if "kcau.ac.ke" not in url:
                return
            try:
                ct = response.headers.get("content-type", "")
                if "json" in ct or "javascript" in ct or "text" in ct:
                    body = await response.text()
                    # Only keep responses that mention courses
                    if any(x in body.lower() for x in ["courseid", "course_id", "fullname", "shortname", "enrol"]):
                        captured.append({
                            "url":    url,
                            "status": response.status,
                            "ct":     ct,
                            "body":   body[:2000],
                        })
            except Exception:
                pass

        page.on("response", handle_response)

        print("Loading dashboard and courses pages — intercepting all requests...")
        await page.goto(f"{MOODLE_BASE}/my/", wait_until="networkidle")
        await asyncio.sleep(3)
        await page.goto(f"{MOODLE_BASE}/my/courses.php", wait_until="networkidle")
        await asyncio.sleep(5)

        print(f"\nCaptured {len(captured)} relevant responses:")
        print("=" * 60)

        for i, r in enumerate(captured):
            print(f"\n[{i+1}] {r['status']} {r['url']}")
            print(f"     Content-Type: {r['ct']}")
            print(f"     Body preview: {r['body'][:300]!r}")

        # Save full responses for inspection
        out = Path("api_responses.json")
        out.write_text(json.dumps(captured, indent=2), encoding="utf-8")
        print(f"\nFull responses saved → {out}")

        # Also check if the dashboard page itself has the course data
        print("\n" + "=" * 60)
        print("Checking /my/ (dashboard) for course links...")
        await page.goto(f"{MOODLE_BASE}/my/", wait_until="networkidle")
        await asyncio.sleep(3)

        links = await page.query_selector_all("a[href*='/course/view.php']")
        print(f"Course links on dashboard: {len(links)}")
        for link in links:
            text = (await link.inner_text()).strip()
            href = await link.get_attribute("href") or ""
            cls  = await link.get_attribute("class") or ""
            if text and text not in ("Student Guide", "Faculty Guide", "FAQs"):
                print(f"  {text!r:50s} | {cls!r}")

        input("\nPress Enter to close...")
        await browser.close()

asyncio.run(main())
