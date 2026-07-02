import re
import asyncio
import logging
from urllib.parse import urlparse
from playwright.async_api import Page

log = logging.getLogger(__name__)

MOODLE_BASE = "https://virtualcampus.kcau.ac.ke"

def _sanitize_dir_name(name: str) -> str:
    """Sanitize a string for use as a directory or file name."""
    clean = name.replace(":", "-").replace("/", "-")
    clean = re.sub(r"[^\w\s.-]", "", clean).strip()
    clean = re.sub(r"\s+", "_", clean)
    clean = re.sub(r"_+", "_", clean)
    return clean

def _resolve_url(base: str, href: str) -> str:
    """Resolve a potentially relative href against a base URL."""
    if not href:
        return base
    if href.startswith("http://") or href.startswith("https://"):
        return href
    if href.startswith("/"):
        parsed = urlparse(base)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        return origin + href
    # Relative URL
    if base.endswith("/"):
        return base + href
    else:
        return base + "/" + href

async def discover_courses(page: Page) -> list[dict]:
    """Discover courses from the dashboard or courses page."""
    ignore_list = ["guide", "faq", "support", "help", "orientation", "dashboard", "site home", "calendar", "private files"]
    courses = []
    seen_urls = set()
    dash_urls = [f"{MOODLE_BASE}/my/", f"{MOODLE_BASE}/my/courses.php"]

    course_selectors = [
        "a[href*='course/view.php?id=']",
        ".coursename a",
        ".course-info-container a",
        "a[class*='coursename']",
    ]

    for dash_url in dash_urls:
        if courses:
            break
        log.info(f"Attempting course discovery on: {dash_url}")
        try:
            await page.goto(dash_url, wait_until="networkidle", timeout=60000)
            await asyncio.sleep(8)
        except Exception as e:
            log.warning(f"Could not load {dash_url}: {e}")
            continue

        log.info(f"  URL after nav : {page.url}")
        log.info(f"  Page title    : {await page.title()}")

        for selector in course_selectors:
            try:
                course_links = await page.locator(selector).all()
                log.info(f"  Selector '{selector}' → {len(course_links)} element(s)")

                for link in course_links:
                    href = await link.get_attribute("href")
                    name = (
                        await link.get_attribute("title")
                        or await link.get_attribute("aria-label")
                        or await link.inner_text()
                    )
                    if not name or not href:
                        continue

                    clean_name = " ".join(name.split()).strip()
                    if any(bad in clean_name.lower() for bad in ignore_list):
                        continue

                    if "course/view.php?id=" in href:
                        # Construct absolute URL correctly
                        if href.startswith(MOODLE_BASE):
                            base_url = href
                        else:
                            base_url = f"{MOODLE_BASE}/{href.lstrip('/')}"
                        if base_url not in seen_urls:
                            seen_urls.add(base_url)
                            courses.append({"name": clean_name, "url": base_url})
            except Exception as exc:
                log.debug(f"  Selector '{selector}' failed: {exc}")

        if not courses:
            log.warning(f"No courses found on {dash_url} — saving debug snapshot.")

    if courses:
        log.info(f"Discovered {len(courses)} course(s): {[c['name'] for c in courses]}")
    else:
        log.warning("Course discovery exhausted all URLs and selectors — no courses found.")
    return courses
