"""
checker.py
==========
KCAU Moodle Automator & Deep Notes Scraper with Continuous Loop
"""

import asyncio
import hashlib
import os
import re
import sqlite3
import logging
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse, parse_qs

from auth_manager import ensure_logged_in, save_debug_snapshot
from moodle_utils import MOODLE_BASE, _sanitize_dir_name, _resolve_url, discover_courses

from loader import load_env_encrypted
load_env_encrypted()

from async_pipeline import process_assignment
from librarian import scrape_course_notes, compile_markdown_context
from notifier import send_whatsapp
from playwright.async_api import async_playwright, Page

# ─── Setup Logging ─────────────────────────────────────────────────────────────
log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(message)s")

# ─── Configuration ─────────────────────────────────────────────────────────────
DB_FILE       = "bot_logs.db"
DOWNLOADS_DIR = Path("downloads")
DOWNLOADS_DIR.mkdir(exist_ok=True)
DEBUG_DIR     = Path("debug")
DEBUG_DIR.mkdir(exist_ok=True)

CHECK_INTERVAL      = int(os.getenv("CHECK_INTERVAL_SECONDS", 300))
HEADLESS            = os.getenv("HEADLESS", "true").lower() in ("true", "1", "yes")

DASHBOARD_URL = f"{MOODLE_BASE}/my/"
COURSES_URL   = f"{MOODLE_BASE}/my/courses.php"
ASSIGNMENT_PREFIX = "mod/assign"

# ─── DB Helpers ────────────────────────────────────────────────────────────────

def init_db():
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS seen_tasks (task_id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE IF NOT EXISTS downloaded_files (file_hash TEXT PRIMARY KEY, filename TEXT)")
        conn.commit()

def is_seen(task_id: str) -> bool:
    with sqlite3.connect(DB_FILE) as conn:
        return conn.execute("SELECT 1 FROM seen_tasks WHERE task_id = ?", (task_id,)).fetchone() is not None

def mark_seen(task_id: str):
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("INSERT OR IGNORE INTO seen_tasks (task_id) VALUES (?)", (task_id,))
        conn.commit()

# ─── Debug Helper ──────────────────────────────────────────────────────────────



# ─── Login Helper ─────────────────────────────────────────────────────────────


# ─── Course Discovery (copied from notes_scraper.py) ──────────────────────────




# ─── Assignment Discovery & Processing ────────────────────────────────────────────────────

async def get_assignments_in_course(page: Page, course_url: str) -> list[dict]:
    """
    Given a course URL, find all assignment activities in the course.
    Returns a list of dicts: {name, url, id}
    """
    assignments = []
    try:
        await page.goto(course_url, wait_until="networkidle")
        await asyncio.sleep(3)

        # Find all links that point to assignments and quizzes (CATs)
        assignment_links = await page.locator("a[href*='mod/assign'], a[href*='mod/quiz']").all()
        log.info(f"Found {len(assignment_links)} potential assignment/CAT links in course {course_url}")

        for link in assignment_links:
            href = await link.get_attribute("href")
            name = await link.inner_text()
            if not href or not name:
                continue

            # Normalize the URL
            if href.startswith(MOODLE_BASE):
                assignment_url = href
            else:
                assignment_url = _resolve_url(course_url, href)

            # Extract assignment ID from URL (mod/assign/view.php?id=123456)
            parsed = urlparse(assignment_url)
            query_params = parse_qs(parsed.query)
            assignment_id = query_params.get('id', [None])[0]

            if assignment_id:
                assignments.append({
                    "name": name.strip(),
                    "url": assignment_url,
                    "id": assignment_id
                })
            else:
                # Fallback: use hash of name and URL as ID
                import hashlib
                assignment_id = hashlib.md5((name + assignment_url).encode()).hexdigest()
                assignments.append({
                    "name": name.strip(),
                    "url": assignment_url,
                    "id": assignment_id
                })
    except Exception as e:
        log.error(f"Error scanning course {course_url} for assignments: {e}")
        await save_debug_snapshot(page, f"assignment_scan_error_{course_url}")

    return assignments

async def scrape_assignment_description(page: Page, assignment_url: str) -> str:
    """
    Scrape the description/text from an assignment page.
    Returns the cleaned text description.
    """
    try:
        await page.goto(assignment_url, wait_until="networkidle")
        await asyncio.sleep(3)

        # Try common selectors for assignment description in Moodle
        description_selectors = [
            "#intro",  # Common intro div
            ".activitydescription",  # Activity description
            ".gnorm",  # Fallback to main content
        ]

        description_text = ""
        for selector in description_selectors:
            try:
                element = page.locator(selector)
                if await element.count() > 0:
                    text = await element.inner_text()
                    if text and len(text.strip()) > 50:  # Reasonable minimum length
                        description_text = text.strip()
                        break
            except Exception:
                continue

        # If no specific descriptor found, get main content (avoiding navigation)
        if not description_text:
            # Try to get the main content area
            main_content = page.locator("#region-main, .region-main")
            if await main_content.count() > 0:
                description_text = await main_content.inner_text()
            else:
                # Last resort: get body text and try to clean
                description_text = await page.locator("body").inner_text()

        # Extract due date if available
        due_date = "Unknown"
        try:
            # Look for a table row where the header contains "Due date"
            rows = await page.locator("tr").all()
            for row in rows:
                try:
                    header = await row.locator("th, td.c0").first.inner_text()
                    if "due date" in header.lower() or "deadline" in header.lower():
                        due_date = await row.locator("td.c1, td.lastcol").last.inner_text()
                        break
                except Exception:
                    continue
        except Exception:
            pass

        # Basic cleaning
        lines = [line.strip() for line in description_text.split('\n') if line.strip()]
        cleaned = '\n'.join(lines)

        # Remove common boilerplate
        lines_to_remove = [
            "Skip to main content",
            "Dashboard",
            "Site home",
            "My courses",
            "You are logged in as",
            "Log out"
        ]
        cleaned_lines = [line for line in cleaned.split('\n') if not any(phrase in line for phrase in lines_to_remove)]
        cleaned = '\n'.join(cleaned_lines)
        
        final_text = cleaned if len(cleaned) > 20 else "Assignment description not found. Please check the assignment page directly."

        return {
            "text": final_text,
            "deadline": due_date.strip() if due_date else "Unknown"
        }

    except Exception as e:
        log.error(f"Error scraping assignment description from {assignment_url}: {e}")
        await save_debug_snapshot(page, f"assignment_scrape_error_{assignment_url}")
        return {"text": f"Error retrieving assignment description: {str(e)}", "deadline": "Unknown"}

async def process_assignment_with_pipeline(assignment_title: str, assignment_text: str, course_name: str = None, deadline: str = None):
    """
    Process an assignment using the async_pipeline.
    Saves the draft and sends a notification.
    """
    try:
        log.info(f"Processing assignment: {assignment_title} (Due: {deadline})")
        
        # We can pass course context directly
        result = await process_assignment(
            title=assignment_title,
            assignment_text=assignment_text,
            course=course_name,
            deadline=deadline
        )
        
        if result.get("failed"):
            log.error(f"Failed to generate draft for '{assignment_title}': {result.get('summary')}")
            return False

        # Save the draft to a file (the pipeline already does this, but we can log the path)
        draft_path = result.get("path")
        if draft_path:
            log.info(f"Draft saved to: {draft_path}")

            # Send WhatsApp notification if configured
            try:
                await send_whatsapp(
                    f"📝 Assignment draft ready: {assignment_title}\n"
                    f"Course: {course_name or 'Unknown'}\n"
                    f"Score: {result.get('score', 'N/A')}/10\n"
                    f"Saved to: {draft_path}"
                )
                log.info("WhatsApp notification sent.")
            except Exception as e:
                log.warning(f"Failed to send WhatsApp notification: {e}")

            return True
        else:
            log.error("No draft path returned from pipeline.")
            return False

    except Exception as e:
        log.error(f"Error processing assignment '{assignment_title}': {e}")
        return False

# ─── Main Loop ───────────────────────────────────────────────────────────────

async def main_loop():
    """Main bot loop that runs continuously."""
    init_db()
    DOWNLOADS_DIR.mkdir(exist_ok=True)
    DEBUG_DIR.mkdir(exist_ok=True)

    log.info("Starting KCAU Moodle Automator...")
    log.info(f"Check interval: {CHECK_INTERVAL} seconds")

    async with async_playwright() as p:
        # Launch headless browser with explicit saved state
        browser = await p.chromium.launch(
            headless=HEADLESS,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox"
            ]
        )
        context = await browser.new_context(storage_state="state.json")

        try:
            max_runs = 1
            runs = 0

            while runs < max_runs:
                runs += 1
                loop_start = asyncio.get_running_loop().time()
                log.info(f"=== Starting new check cycle (Run {runs}/{max_runs}) ===")

                # Open a new page for this iteration
                page = await context.new_page()
                try:
                    # Step 1: Ensure we're logged in
                    if not await ensure_logged_in(page):
                        log.error("Failed to establish valid session. Skipping this cycle.")
                        await asyncio.sleep(60)  # Wait a minute before retrying
                        continue

                    log.info("Session verified. Discovering courses...")

                    # Step 2: Discover courses
                    courses = await discover_courses(page)
                    
                    # Close the discovery page
                    await page.close()
                    
                    if not courses:
                        log.warning("No courses found. Skipping assignment check.")
                        await asyncio.sleep(CHECK_INTERVAL)
                        continue

                    log.info(f"Found {len(courses)} courses to check.")

                    # Step 3: For each course, scrape notes and find new assignments
                    new_assignments_found = 0
                    for course in courses:
                        course_name = course["name"]
                        course_url = course["url"]
                        log.info(f"Checking course: {course_name}")

                        # Create a fresh page for each course to prevent memory crashes
                        course_page = await context.new_page()
                        try:
                            # 3a. ALWAYS scrape/update course notes first!
                            log.info(f"Updating notes for course: {course_name}")
                            await scrape_course_notes(course_page, course_url, course_name)

                            # 3b. Check for assignments
                            assignments = await get_assignments_in_course(course_page, course_url)
                            log.info(f"Found {len(assignments)} assignments in {course_name}")

                            for assignment in assignments:
                                assignment_id = assignment["id"]
                                assignment_name = assignment["name"]
                                assignment_url = assignment["url"]

                                # Skip if we've already processed this assignment
                                if is_seen(assignment_id):
                                    continue

                                log.info(f"New assignment found: {assignment_name} (ID: {assignment_id})")

                                # Step 4: Scrape the assignment description and deadline
                                assignment_info = await scrape_assignment_description(course_page, assignment_url)
                                assignment_text = assignment_info.get("text", "")
                                deadline = assignment_info.get("deadline", "Unknown")

                                # Step 5: Process the assignment with the AI pipeline
                                success = await process_assignment_with_pipeline(
                                    assignment_title=assignment_name,
                                    assignment_text=assignment_text,
                                    course_name=course_name,
                                    deadline=deadline
                                )

                                if success:
                                    # Mark as seen only if processing succeeded
                                    mark_seen(assignment_id)
                                    new_assignments_found += 1
                                    log.info(f"Successfully processed and marked as seen: {assignment_name}")
                                else:
                                    log.error(f"Failed to process assignment: {assignment_name}")

                        except Exception as e:
                            log.error(f"Error processing course {course_name}: {e}")
                            try:
                                await save_debug_snapshot(course_page, f"course_process_error_{course_name}")
                            except Exception:
                                pass
                        finally:
                            await course_page.close()

                    log.info(f"Cycle complete. Found and processed {new_assignments_found} new assignments.")

                except Exception as e:
                    log.error(f"Unexpected error in main loop: {e}")
                    try:
                        await save_debug_snapshot(page, "main_loop_error")
                    except Exception:
                        pass
                finally:
                    # Make sure the discovery page is closed if an error happened early
                    try:
                        if not page.is_closed():
                            await page.close()
                    except Exception:
                        pass

                if runs >= max_runs:
                    log.info("Max daily runs reached. Exiting script until next startup.")
                    break

                # Calculate sleep time to maintain the interval
                elapsed = asyncio.get_running_loop().time() - loop_start
                sleep_time = max(0, CHECK_INTERVAL - elapsed)
                if sleep_time > 0:
                    log.info(f"Sleeping for {sleep_time:.1f} seconds until next check...")
                    await asyncio.sleep(sleep_time)
                else:
                    log.warning(f"Cycle took {elapsed:.1f}s, which is longer than the interval ({CHECK_INTERVAL}s).")

        except Exception as e:
            log.error(f"Fatal error in browser context: {e}")
        finally:
            await browser.close()
            log.info("Browser closed. Shutting down.")

# ─── Entry Point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    try:
        asyncio.run(main_loop())
    except KeyboardInterrupt:
        log.info("Received shutdown signal. Stopping gracefully...")
    except Exception as e:
        log.error(f"Fatal error in main: {e}")
        raise