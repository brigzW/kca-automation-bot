import asyncio
import os
import logging
from pathlib import Path
from playwright.async_api import Page
from moodle_utils import MOODLE_BASE

log = logging.getLogger(__name__)

DASHBOARD_URL = f"{MOODLE_BASE}/my/"
DEBUG_DIR = Path("debug")
DEBUG_DIR.mkdir(exist_ok=True)

async def save_debug_snapshot(page: Page, label: str):
    try:
        shot_path = DEBUG_DIR / f"{label}.png"
        await page.screenshot(path=str(shot_path), full_page=True)
        log.warning(f"[DEBUG] Snapshot saved → {shot_path}  |  URL: {page.url}")
    except Exception as e:
        log.warning(f"[DEBUG] Could not save snapshot '{label}': {e}")

def is_guest_session(page_text: str) -> bool:
    markers = ["you are currently using guest access", "dashboard (guest)", "log in as a guest"]
    lowered = page_text.lower()
    return any(m in lowered for m in markers)

async def get_oauth_url(page: Page) -> str | None:
    try:
        await page.goto(f"{MOODLE_BASE}/login/index.php", wait_until="networkidle", timeout=30000)
        oauth_btn = page.locator("a[href*='auth/oauth2/login.php']")
        if await oauth_btn.count() == 0:
            return None
        return await oauth_btn.first.get_attribute("href")
    except Exception as exc:
        log.debug(f"get_oauth_url failed: {exc}")
        return None

async def poll_until_authenticated(page: Page, timeout_s: int = 45) -> bool:
    deadline = asyncio.get_running_loop().time() + timeout_s
    attempt  = 0
    while asyncio.get_running_loop().time() < deadline:
        attempt += 1
        try:
            await page.goto(DASHBOARD_URL, wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(2)
            body_text = await page.locator("body").inner_text()
            if not is_guest_session(body_text) and "login" not in page.url.lower():
                return True
        except Exception as exc:
            log.debug(f"  [poll {attempt}] exception: {exc}")
        await asyncio.sleep(4)
    return False

async def handle_google_login_form(page: Page) -> bool:
    email    = os.getenv("GOOGLE_EMAIL", "")
    password = os.getenv("GOOGLE_PASSWORD", "")

    if not email or not password:
        log.error("GOOGLE_EMAIL / GOOGLE_PASSWORD not set in .env — cannot auto-login.")
        return False

    deadline   = asyncio.get_running_loop().time() + 90
    step       = 0
    last_url   = ""

    while asyncio.get_running_loop().time() < deadline:
        step       += 1
        current_url = page.url
        log.info(f"  [google step {step}] url={current_url[:80]}...")

        if "google.com" not in current_url and "accounts.google" not in current_url:
            log.info("  Left Google — redirect to Moodle complete.")
            return True

        if current_url == last_url:
            await page.wait_for_timeout(3000)
        last_url = current_url
        await page.wait_for_timeout(1000)

        if "challenge/pwd" in current_url:
            pass_input = page.locator("input[type='password']")
            if await pass_input.count() > 0 and await pass_input.first.is_visible():
                await pass_input.first.click()
                await pass_input.first.fill(password)
                await page.keyboard.press("Enter")
                try: await page.wait_for_url(lambda u: "challenge/pwd" not in u, timeout=10000)
                except Exception: pass
                await page.wait_for_timeout(2000)
                continue

        if "challenge/" in current_url:
            start = asyncio.get_running_loop().time()
            while asyncio.get_running_loop().time() - start < 30:
                await asyncio.sleep(2)
                if "challenge/" not in page.url: break
            continue

        if "identifier" in current_url or "signin/v3/signin" in current_url:
            email_input = page.locator("input[type='email']")
            if await email_input.count() > 0 and await email_input.first.is_visible():
                await email_input.first.click()
                await email_input.first.fill(email)
                await page.keyboard.press("Enter")
                try: await page.wait_for_url(lambda u: "identifier" not in u, timeout=10000)
                except Exception: pass
                await page.wait_for_timeout(2000)
                continue

        account = page.locator(f"div[data-email='{email}'], li[data-email='{email}'], [data-identifier='{email}']")
        if await account.count() > 0:
            await account.first.click()
            await page.wait_for_timeout(2500)
            continue

        if "consent" in current_url or "oauth" in current_url:
            allow_btn = page.locator("button:has-text('Allow'), button:has-text('Continue')")
            if await allow_btn.count() > 0:
                await allow_btn.first.click()
                await page.wait_for_timeout(3000)
                continue
            else:
                await page.wait_for_timeout(2000)
                continue

        await save_debug_snapshot(page, f"google_unknown_step_{step}")
        await page.wait_for_timeout(4000)

    log.error("Google login flow timed out.")
    await save_debug_snapshot(page, "google_login_timeout")
    return False

async def attempt_sso_login(page: Page) -> bool:
    oauth_url = await get_oauth_url(page)
    if not oauth_url: return False
    await page.goto(oauth_url, wait_until="domcontentloaded", timeout=30000)
    await page.wait_for_timeout(3000)

    if "google.com" in page.url or "accounts.google" in page.url:
        google_ok = await handle_google_login_form(page)
        if not google_ok:
            await save_debug_snapshot(page, "google_handler_failed")
            return False
    return await poll_until_authenticated(page, timeout_s=45)

async def ensure_logged_in(page: Page) -> bool:
    await page.goto(DASHBOARD_URL, wait_until="domcontentloaded")
    await asyncio.sleep(2)
    body_text = await page.locator("body").inner_text()
    if is_guest_session(body_text) or await page.locator("a[href*='login/index.php']").count() > 0:
        return await attempt_sso_login(page)
    return True
