"""
notes_scraper.py
================
Maps the entire Moodle structure (assignments, folders, quizzes, etc.)
and generates a site_map.json for inventory.
"""

import asyncio

from moodle_utils import MOODLE_BASE, _sanitize_dir_name, _resolve_url, discover_courses
import json
import logging
import os
import re
from pathlib import Path
from playwright.async_api import Page, async_playwright

from loader import load_env_encrypted
load_env_encrypted()

# ─── Setup Logging ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
    handlers=[
        logging.FileHandler("scraper.log"),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)



# Activity type mapping from URL prefix to type name
ACTIVITY_TYPES = {
    "mod/assign": "assignment",
    "mod/quiz": "quiz",
    "mod/forum": "forum",
    "mod/chat": "chat",
    "mod/choice": "choice",
    "mod/database": "database",
    "mod/glossary": "glossary",
    "mod/hotpot": "hotpot",
    "mod/lesson": "lesson",
    "mod/scorm": "scorm",
    "mod/survey": "survey",
    "mod/wiki": "wiki",
    "mod/workshop": "workshop",
    "mod/page": "page",
    "mod/book": "book",
    "mod/url": "url",
    "mod/resource": "resource",
    "mod/folder": "folder",
}



async def scan_page(page: Page, url: str, folder_path: str) -> dict:
    """
    Scan a given URL for folders, pages, books, lessons, files, external URLs, and other activities.
    Returns a dict with the discovered items.
    folder_path is the sanitized subfolder path where this page resides (empty for course root).
    """
    await page.goto(url, wait_until="networkidle")
    await asyncio.sleep(2)
    # We'll collect items by type
    items = {
        "folders": {},      # url -> name
        "files": {},        # url -> (name, folder_path)
        "activities": {},   # url -> (name, activity_type)
    }
    elements = await page.query_selector_all("a[href]")
    for el in elements:
        href = await el.get_attribute("href") or ""
        text = (await el.inner_text()).strip()
        if not href:
            continue
        # Skip links that point to the current page (to avoid treating course root as content)
        resolved_href = _resolve_url(url, href)
        if resolved_href == url:
            continue
        # Normalize href to relative to MOODLE_BASE for easier matching
        if href.startswith(MOODLE_BASE):
            href_rel = href[len(MOODLE_BASE):]
        else:
            href_rel = href
        # Check for known activity types
        found = False
        for prefix, act_type in ACTIVITY_TYPES.items():
            if prefix in href_rel:
                # Special handling: folder should be treated as folder, not activity (except we want to dive into it)
                if prefix == "mod/folder":
                    items["folders"][href] = text
                else:
                    items["activities"][href] = (text, act_type)
                found = True
                break
        if not found:
            # Check for direct file links
            if any(ext in href.lower() for ext in [".pdf", ".ppt", ".doc", ".xls", "pluginfile.php", "/mod/resource/"]):
                items["files"][href] = (text, folder_path)
            # Otherwise ignore (could be external links not in mod/url, etc.)
    return items

async def build_site_map_for_course(page: Page, course_url: str, course_name: str) -> dict:
    """
    Build a site map for a single course, returning a dictionary representing the course
    with a tree of contents (folders, files, pages, etc.).
    """
    # Helper to create a node
    def make_node(content_type, name, url, children=None):
        node = {
            "type": content_type,
            "name": name,
            "url": url,
        }
        if children is not None:
            node["children"] = children
        return node

    # Root folder node for the course
    root_node = make_node("folder", course_name, course_url, [])
    # Mapping from folder path (sanitized) to node
    path_to_node = {"": root_node}
    # Set of visited folder URLs to avoid cycles
    visited_folder_urls = set()

    async def process_folder(folder_url: str, folder_name: str, parent_path: str, depth: int):
        """Recursively process a folder and its contents."""
        if depth > 3 or folder_url in visited_folder_urls:
            return
        visited_folder_urls.add(folder_url)

        # Compute the sanitized folder path component
        safe_folder_name = _sanitize_dir_name(folder_name)
        if parent_path == "":
            my_path = safe_folder_name
        else:
            my_path = f"{parent_path}/{safe_folder_name}"

        # Create folder node for this folder
        folder_node = make_node("folder", folder_name, folder_url, [])
        # Add to parent's children
        parent_node = path_to_node[parent_path]
        parent_node["children"].append(folder_node)
        # Register this folder node by its path
        path_to_node[my_path] = folder_node

        # Scan the folder page
        scan_result = await scan_page(page, folder_url, folder_path=my_path)

        # Process files in this folder
        for file_href, (file_text, _) in scan_result["files"].items():
            file_node = make_node("file", file_text.strip(), file_href)
            folder_node["children"].append(file_node)

        # Process activities (pages, books, lessons, assignments, etc.)
        for act_href, (act_text, act_type) in scan_result["activities"].items():
            act_node = make_node(act_type, act_text.strip(), act_href)
            folder_node["children"].append(act_node)

        # Recursively process subfolders
        for sub_href, sub_name in scan_result["folders"].items():
            await process_folder(sub_href, sub_name, my_path, depth + 1)

    # Start by scanning the course root page
    log.info(f"Mapping course: {course_name}")
    root_scan = await scan_page(page, course_url, folder_path="")
    # Process items found at course root
    for file_href, (file_text, _) in root_scan["files"].items():
        file_node = make_node("file", file_text.strip(), file_href)
        root_node["children"].append(file_node)
    for act_href, (act_text, act_type) in root_scan["activities"].items():
        act_node = make_node(act_type, act_text.strip(), act_href)
        root_node["children"].append(act_node)
    # Process subfolders of the course root
    for sub_href, sub_name in root_scan["folders"].items():
        await process_folder(sub_href, sub_name, "", 0)

    return {"name": course_name, "url": course_url, "contents": root_node["children"]}

async def scrape_site_map(page) -> dict:
    """
    Main scraping logic: discover courses and build site map for each.
    Returns the site map dictionary.
    """
    log.info("Starting Moodle discovery for site map...")
    courses = await discover_courses(page)
    site_map = {"courses": []}

    for course in courses:
        log.info(f"Mapping course: {course['name']}")
        course_map = await build_site_map_for_course(page, course["url"], course["name"])
        site_map["courses"].append(course_map)

    return site_map

async def main():
    async with async_playwright() as p:
        user_data_dir = os.path.join(os.getcwd(), "playwright_data")
        browser = await p.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=True,
        )
        page = browser.pages[0] if browser.pages else await browser.new_page()

        # Ensure we are logged in by checking for guest session.
        await page.goto(f"{MOODLE_BASE}/my/", wait_until="networkidle")
        await asyncio.sleep(2)
        body_text = await page.locator("body").inner_text()
        if "you are currently using guest access" in body_text.lower():
            log.error("Guest session detected. Please log in manually first.")
            return

        site_map = await scrape_site_map(page)

        with open("site_map.json", "w", encoding="utf-8") as f:
            json.dump(site_map, f, indent=2)
        log.info("Discovery complete. Map saved to site_map.json")

if __name__ == "__main__":
    asyncio.run(main())