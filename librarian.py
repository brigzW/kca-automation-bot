"""
librarian.py
============
Downloads and organizes course files into structured folders:

    downloads/
        CSN 3103-NETWORK SYSTEMS ADMINISTRATION.../
            notes/        ← lecture notes, slides, readings (auto-scraped)
            assignments/  ← PDFs attached to assignment pages

Tracked in bot_logs.db to avoid re-downloading.
"""

import hashlib
import logging
import re
import sqlite3
import asyncio
import pdfplumber
from moodle_utils import _sanitize_dir_name
from pathlib import Path

# Optional: PPT and DOCX text extraction (gracefully skip if not installed)
try:
    from pptx import Presentation as PptxPresentation
    HAS_PPTX = True
except ImportError:
    HAS_PPTX = False
try:
    from docx import Document as DocxDocument
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False
from datetime import datetime
from playwright.async_api import Page

log = logging.getLogger(__name__)

DOWNLOADS_BASE = Path("downloads")
DOWNLOADS_BASE.mkdir(exist_ok=True)



DB_PATH = Path("bot_logs.db")


# ══════════════════════════════════════════════════════════════════════════════
# DATABASE & DOWNLOAD LOGIC (Unchanged)
# ══════════════════════════════════════════════════════════════════════════════

def _init_downloads_table():
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS downloads (
            url         TEXT PRIMARY KEY,
            path        TEXT,
            course      TEXT,
            category    TEXT,
            downloaded_at TEXT
        )
    """)
    con.commit()
    con.close()

def _is_downloaded(url: str) -> str | None:
    con = sqlite3.connect(DB_PATH)
    cur = con.execute("SELECT path FROM downloads WHERE url = ?", (url,))
    row = cur.fetchone()
    con.close()
    return row[0] if row else None

def _mark_downloaded(url: str, path: str, course: str, category: str):
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "INSERT OR REPLACE INTO downloads VALUES (?, ?, ?, ?, ?)",
        (url, path, course, category, datetime.now().isoformat())
    )
    con.commit()
    con.close()

_init_downloads_table()


# ══════════════════════════════════════════════════════════════════════════════
# CONTENT-HASH DEDUP (ported from checker.py)
# Catches re-uploaded files that have the same content but different URLs.
# ══════════════════════════════════════════════════════════════════════════════

def _init_files_table():
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS downloaded_files (
            file_hash TEXT PRIMARY KEY,
            filename  TEXT
        )
    """)
    con.commit()
    con.close()

_init_files_table()


def _hash_file(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha.update(chunk)
    return sha.hexdigest()


def _is_file_downloaded(file_hash: str) -> bool:
    con = sqlite3.connect(DB_PATH)
    row = con.execute("SELECT 1 FROM downloaded_files WHERE file_hash = ?", (file_hash,)).fetchone()
    con.close()
    return row is not None


def _mark_file_downloaded(file_hash: str, filename: str):
    con = sqlite3.connect(DB_PATH)
    con.execute("INSERT OR IGNORE INTO downloaded_files (file_hash, filename) VALUES (?, ?)", (file_hash, filename))
    con.commit()
    con.close()


# ══════════════════════════════════════════════════════════════════════════════
# DOWNLOAD LOGIC
# ══════════════════════════════════════════════════════════════════════════════


async def _download_file(page: Page, url: str, dest_dir: Path, fallback_name: str) -> tuple[str | None, bool]:
    """
    Download a file via Playwright's download handler, with a direct-fetch
    fallback.  After saving, runs content-hash dedup to skip files we
    already have (even if they came from a different URL).

    Returns (path, is_new):
      - (path, True)  = newly saved file
      - (None,  False) = hash dedup caught a duplicate (file deleted)
      - (None,  True)  = both download methods failed
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    log.info("Downloading -> %s", url)

    try:
        async with page.expect_download(timeout=30_000) as dl_info:
            await page.evaluate(f"window.open('{url}', '_blank')")
        download = await dl_info.value

        real_name = download.suggested_filename or fallback_name
        dest = dest_dir / real_name

        stem, suffix = dest.stem, dest.suffix
        count = 1
        while dest.exists():
            dest = dest_dir / f"{stem}_{count}{suffix}"
            count += 1

        await download.save_as(str(dest))
        file_hash = _hash_file(dest)
        if _is_file_downloaded(file_hash):
            log.info("Content-hash dedup: %s already downloaded, removing duplicate", dest.name)
            dest.unlink(missing_ok=True)
            return None, False      # duplicate content
        _mark_file_downloaded(file_hash, dest.name)
        log.info("Saved (download handler): %s", dest)
        return str(dest), True      # new file
    except Exception as e:
        log.debug("Download handler failed: %s -- trying direct fetch", e)

    try:
        response = await page.request.get(url)
        if response.ok:
            cd = response.headers.get("content-disposition", "")
            real_name = fallback_name
            m = re.search(r'filename="?([^"]+)"?', cd)
            if m:
                real_name = m.group(1)

            dest = dest_dir / real_name
            stem, suffix = dest.stem, dest.suffix
            count = 1
            while dest.exists():
                dest = dest_dir / f"{stem}_{count}{suffix}"
                count += 1

            dest.write_bytes(await response.body())
            file_hash = _hash_file(dest)
            if _is_file_downloaded(file_hash):
                log.info("Content-hash dedup: %s already downloaded, removing duplicate", dest.name)
                dest.unlink(missing_ok=True)
                return None, False      # duplicate content
            _mark_file_downloaded(file_hash, dest.name)
            log.info("Saved (direct fetch): %s", dest)
            return str(dest), True       # new file
        else:
            log.warning("Direct fetch failed: HTTP %d", response.status)
    except Exception as e:
        log.error("Both download methods failed for %s: %s", url, e)

    return None, True   # download failed (not a dedup case)


async def scrape_course_notes(page: Page, course_url: str, course_code: str) -> list[str]:
    """
    Scrapes all downloadable notes + text content from Moodle modules

    Covers: direct file links (PDF/PPT/DOC/XLS), mod/resource,
    mod/folder (recursive dive), mod/page, mod/book, mod/lesson,
    and mod/url (logged, not downloaded).

    Returns list of saved file paths.
    """
    safe_code = _sanitize_dir_name(course_code)
    notes_dir = DOWNLOADS_BASE / safe_code / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)

    log.info("[%s] Scraping course notes from %s", course_code, course_url)
    await page.goto(course_url, wait_until="domcontentloaded")

    saved = []
    discovered_files = {}  # href -> (link_text, subfolder_path)
    folder_urls = {}
    page_urls = {}       # mod/page  -> link text
    book_urls = {}       # mod/book  -> link text
    lesson_urls = {}     # mod/lesson -> link text
    ext_urls = {}        # mod/url   -> link text
    section_urls = {}    # course sections -> link text

    current_subfolder = ""   # tracks which Moodle folder we're inside

    def _safe_subfolder(name: str) -> str:
        """Sanitize a Moodle folder name for use as a subfolder on disk."""
        clean = name.replace(":", "-").replace("/", "-")
        clean = re.sub(r"[^\w\s.-]", "", clean).strip()
        clean = re.sub(r"\s+", "_", clean)
        clean = re.sub(r"_+", "_", clean)
        return clean

    async def scan_current_page():
        nonlocal current_subfolder
        try:
            links = await page.evaluate('''() => {
                return Array.from(document.querySelectorAll("a[href]")).map(a => ({
                    href: a.href,
                    text: a.innerText.trim()
                }));
            }''')
        except Exception as e:
            log.warning("Failed to extract links via evaluate: %s", e)
            return

        for link in links:
            href = link['href']
            text = link['text']

            if "/mod/folder/view.php" in href:
                folder_urls[href] = text       # text = folder name
            elif "/mod/page/view.php" in href:
                page_urls[href] = text
            elif "/mod/book/view.php" in href:
                book_urls[href] = text
            elif "/mod/lesson/view.php" in href:
                lesson_urls[href] = text
            elif "/mod/url/view.php" in href:
                ext_urls[href] = text
            elif "course/view.php" in href and "section=" in href:
                section_urls[href] = text
            elif "course/section.php" in href:
                section_urls[href] = text
            elif any(ext in href.lower() for ext in [".pdf", ".ppt", ".doc", ".xls", "pluginfile.php", "/mod/resource/"]):
                discovered_files[href] = (text, current_subfolder)

    await scan_current_page()

    # ── Dive into sections (One section per page layout) ──
    visited_sections = set()
    for sec_url in list(section_urls):
        if sec_url not in visited_sections:
            visited_sections.add(sec_url)
            sec_name = section_urls[sec_url] or sec_url
            log.info("[%s] Diving into section: %s", course_code, sec_name)
            try:
                current_subfolder = _safe_subfolder(sec_name)
                await page.goto(sec_url, wait_until="domcontentloaded", timeout=20_000)
                await asyncio.sleep(2)
                await scan_current_page()
            except Exception as e:
                log.warning("[%s] Failed to read section %s: %s", course_code, sec_url, e)
            finally:
                current_subfolder = ""

    # ── Dive into folders (recursive, max depth 3) ──
    visited_folders: set[str] = set()

    async def dive_folder(url: str, parent_path: str = "", depth: int = 0):
        nonlocal current_subfolder
        if depth > 3 or url in visited_folders:
            return
        visited_folders.add(url)

        folder_name = folder_urls.get(url, "")
        subfolder = _safe_subfolder(folder_name) if folder_name else ""
        my_path = f"{parent_path}/{subfolder}" if parent_path and subfolder else (parent_path or subfolder)

        log.info("[%s] Diving into folder (depth %d): %s  ->  %s", course_code, depth, folder_name or url, my_path or "(root)")
        try:
            current_subfolder = my_path
            await page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(2)
            await scan_current_page()
            # Dive any newly discovered sub-folders
            for new_url in list(folder_urls):
                if new_url not in visited_folders:
                    await dive_folder(new_url, parent_path=my_path, depth=depth + 1)
        except Exception as e:
            log.warning("[%s] Failed to read folder %s: %s", course_code, url, e)
        finally:
            current_subfolder = parent_path  # restore parent context on way back up

    for folder_url in list(folder_urls):
        await dive_folder(folder_url, parent_path="", depth=0)

    # ── Download discovered files (PDFs, PPTs, DOCs, etc.) ──
    for href, (link_text, subfolder) in discovered_files.items():
        link_text = re.sub(r"\s+", " ", link_text).strip()
        if not link_text or link_text.lower() in ("click here", "download", "file", "folder", ""):
            link_text = href.split("/")[-1].split("?")[0] or "resource"

        existing = _is_downloaded(href)
        if existing and Path(existing).exists():
            # Already seen this URL — no need to re-download
            continue

        safe_fallback = re.sub(r"[^\w\s.-]", "", link_text).strip().replace(" ", "_")
        if not safe_fallback:
            safe_fallback = "course_material"

        # Save into the right subfolder so the directory structure mirrors Moodle
        target_dir = notes_dir / subfolder if subfolder else notes_dir
        saved_path, _ = await _download_file(page, href, target_dir, safe_fallback)
        # Always mark the URL so we don't re-download next cycle,
        # even if content-hash dedup discarded the file as a duplicate.
        if saved_path:
            _mark_downloaded(href, saved_path, course_code, "notes")
            saved.append(saved_path)
        else:
            # Hash dedup or download failure — mark URL to avoid repeated attempts.
            _mark_downloaded(href, href, course_code, "notes")

    # ── Scrape text from mod/page modules ──
    for page_url, link_text in page_urls.items():
        path = await _scrape_text_module(page, page_url, link_text, notes_dir, course_code)
        if path:
            saved.append(path)

    # ── Scrape text from mod/book modules ──
    for book_url, link_text in book_urls.items():
        path = await _scrape_book_module(page, book_url, link_text, notes_dir, course_code)
        if path:
            saved.append(path)

    # ── Scrape text from mod/lesson modules ──
    for lesson_url, link_text in lesson_urls.items():
        path = await _scrape_text_module(page, lesson_url, link_text, notes_dir, course_code)
        if path:
            saved.append(path)

    # ── Log external URLs from mod/url modules ──
    if ext_urls:
        await _log_external_urls(ext_urls, notes_dir, course_code)

    # Return to course page for subsequent scanning
    await page.goto(course_url, wait_until="domcontentloaded")

    if saved:
        log.info("[%s] Notes scraped: %d files verified/saved", course_code, len(saved))
    return saved


# ══════════════════════════════════════════════════════════════════════════════
# MOODLE MODULE SCRAPERS (page, book, lesson, url)
# ══════════════════════════════════════════════════════════════════════════════


def _safe_txt_name(title: str) -> str:
    """Sanitize a module title into a safe .txt filename."""
    clean = re.sub(r"[^\w\s.-]", "", title).strip().replace(" ", "_")
    return clean + ".txt" if clean else "module_content.txt"


async def _scrape_text_module(page: Page, url: str, title: str, notes_dir: Path, course_code: str) -> str | None:
    """
    Navigate to a mod/page or mod/lesson URL, extract the main content
    text, and save it as a .txt file.  Uses URL-based dedup to skip
    pages we have already scraped.  Returns path only for NEW scrapes.
    """
    existing = _is_downloaded(url)
    if existing and Path(existing).exists():
        return None  # already scraped — don't inflate saved count

    log.info("[%s] Scraping text module: %s", course_code, title or url)
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=20_000)
        await asyncio.sleep(2)

        # Moodle pages put content in div[role='main'] or #region-main
        content_el = await page.query_selector("div[role='main']") or await page.query_selector("#region-main")
        if not content_el:
            log.debug("[%s] No main content container found at %s", course_code, url)
            _mark_downloaded(url, url, course_code, "notes")  # mark to avoid retrying
            return None

        body_text = (await content_el.inner_text()).strip()
        if not body_text:
            _mark_downloaded(url, url, course_code, "notes")
            return None

        # Content-hash dedup for text
        content_hash = hashlib.sha256(body_text.encode("utf-8")).hexdigest()
        if _is_file_downloaded(content_hash):
            log.info("[%s] Content-hash dedup: text module already saved", course_code)
            _mark_downloaded(url, url, course_code, "notes")
            return None

        dest = notes_dir / _safe_txt_name(title)
        # Avoid overwriting
        stem, suffix = dest.stem, dest.suffix
        count = 1
        while dest.exists():
            dest = notes_dir / f"{stem}_{count}{suffix}"
            count += 1

        dest.write_text(body_text, encoding="utf-8")
        _mark_file_downloaded(content_hash, dest.name)
        _mark_downloaded(url, str(dest), course_code, "notes")
        log.info("[%s] Saved text module: %s", course_code, dest.name)
        return str(dest)
    except Exception as e:
        log.warning("[%s] Failed to scrape text module %s: %s", course_code, url, e)
        _mark_downloaded(url, url, course_code, "notes")  # mark to avoid retrying every cycle
        return None


async def _scrape_book_module(page: Page, url: str, title: str, notes_dir: Path, course_code: str) -> str | None:
    """
    Navigate to a mod/book URL, iterate through all chapters via the
    table of contents, and concatenate the text into a single .txt.
    Uses URL-based dedup to skip books we have already scraped.
    Returns path only for NEW scrapes.
    """
    existing = _is_downloaded(url)
    if existing and Path(existing).exists():
        return None  # already scraped — don't inflate saved count

    log.info("[%s] Scraping book module: %s", course_code, title or url)
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=20_000)
        await asyncio.sleep(2)

        # Collect all chapter links from the book TOC
        chapter_links: list[tuple[str, str]] = []  # (url, title)
        toc_selectors = [".book_toc a", ".tableofcontents a", "a[href*='mod/book/view.php']"]

        for sel in toc_selectors:
            try:
                toc_els = await page.query_selector_all(sel)
                for el in toc_els:
                    ch_href = await el.get_attribute("href") or ""
                    ch_text = (await el.inner_text()).strip()
                    if ch_href and ch_text:
                        chapter_links.append((ch_href, ch_text))
            except Exception:
                pass

        # If no TOC found, just grab the current page content
        if not chapter_links:
            content_el = await page.query_selector("div[role='main']") or await page.query_selector("#region-main")
            body_text = (await content_el.inner_text()).strip() if content_el else ""
            if not body_text:
                _mark_downloaded(url, url, course_code, "notes")
                return None

            content_hash = hashlib.sha256(body_text.encode("utf-8")).hexdigest()
            if _is_file_downloaded(content_hash):
                log.info("[%s] Content-hash dedup: book single-page already saved", course_code)
                _mark_downloaded(url, url, course_code, "notes")
                return None

            dest = notes_dir / _safe_txt_name(title)
            stem, suffix = dest.stem, dest.suffix
            count = 1
            while dest.exists():
                dest = notes_dir / f"{stem}_{count}{suffix}"
                count += 1

            dest.write_text(body_text, encoding="utf-8")
            _mark_file_downloaded(content_hash, dest.name)
            _mark_downloaded(url, str(dest), course_code, "notes")
            log.info("[%s] Saved book (single page): %s", course_code, dest.name)
            return str(dest)

        # Visit each chapter and concatenate text
        all_text = f"# {title}\n\n"
        for ch_url, ch_title in chapter_links:
            try:
                await page.goto(ch_url, wait_until="domcontentloaded", timeout=15_000)
                await asyncio.sleep(1)
                content_el = await page.query_selector("div[role='main']") or await page.query_selector("#region-main")
                if content_el:
                    ch_text = (await content_el.inner_text()).strip()
                    if ch_text:
                        all_text += f"## {ch_title}\n\n{ch_text}\n\n---\n\n"
            except Exception as e:
                log.debug("[%s] Skipped chapter %s: %s", course_code, ch_title, e)

        content_hash = hashlib.sha256(all_text.encode("utf-8")).hexdigest()
        if _is_file_downloaded(content_hash):
            log.info("[%s] Content-hash dedup: book already saved", course_code)
            _mark_downloaded(url, url, course_code, "notes")
            return None

        dest = notes_dir / _safe_txt_name(title)
        stem, suffix = dest.stem, dest.suffix
        count = 1
        while dest.exists():
            dest = notes_dir / f"{stem}_{count}{suffix}"
            count += 1

        dest.write_text(all_text.strip(), encoding="utf-8")
        _mark_file_downloaded(content_hash, dest.name)
        _mark_downloaded(url, str(dest), course_code, "notes")
        log.info("[%s] Saved book (%d chapters): %s", course_code, len(chapter_links), dest.name)
        return str(dest)
    except Exception as e:
        log.warning("[%s] Failed to scrape book module %s: %s", course_code, url, e)
        _mark_downloaded(url, url, course_code, "notes")
        return None


async def _log_external_urls(ext_urls: dict, notes_dir: Path, course_code: str):
    """
    Append discovered mod/url external links to _external_links.txt
    so the user has a reference of linked resources.
    """
    log.info("[%s] Logging %d external URL(s)", course_code, len(ext_urls))
    links_path = notes_dir / "_external_links.txt"

    existing_lines = set()
    if links_path.exists():
        existing_lines = set(links_path.read_text(encoding="utf-8").splitlines())

    new_lines = []
    for url, link_text in ext_urls.items():
        line = f"{link_text.strip()} -> {url}"
        if line not in existing_lines:
            new_lines.append(line)

    if new_lines:
        with open(links_path, "a", encoding="utf-8") as f:
            if existing_lines:
                f.write("\n")
            f.write("\n".join(new_lines) + "\n")
        log.info("[%s] Appended %d new external link(s) to %s", course_code, len(new_lines), links_path.name)


async def save_pdf(page: Page, url: str, title: str, course_code: str) -> str:
    safe_code = _sanitize_dir_name(course_code)
    assign_dir = DOWNLOADS_BASE / safe_code / "assignments"
    existing = _is_downloaded(url)
    if existing and Path(existing).exists():
        return existing
    safe_fallback = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_") + ".pdf"
    saved_path, _ = await _download_file(page, url, assign_dir, safe_fallback)
    if saved_path:
        _mark_downloaded(url, saved_path, course_code, "assignments")
        return saved_path
    else:
        raise Exception(f"Failed to download assignment file from {url}")


# ══════════════════════════════════════════════════════════════════════════════
# NEW: MARKDOWN COMPILER & CONTEXT LOADER
# ══════════════════════════════════════════════════════════════════════════════

def compile_markdown_context(course_code: str) -> Path | None:
    """Extracts text from all PDFs, .txt, .pptx, and .docx files,
    compiles into a single Markdown file for AI context AND individual MD files per unit.
    Original files stay in place for human browsing."""
    safe_code = _sanitize_dir_name(course_code)
    notes_dir = DOWNLOADS_BASE / safe_code / "notes"
    if not notes_dir.exists():
        return None

    compiled_path = notes_dir / "_compiled_course_context.md"
    
    def _compile_files(files_list, output_path, title):
        pdf_files  = [f for f in files_list if f.suffix.lower() == ".pdf" and "_compiled" not in f.name]
        txt_files  = [f for f in files_list if f.suffix.lower() == ".txt" and f.name not in ("_external_links.txt",)]
        pptx_files = [f for f in files_list if f.suffix.lower() in (".ppt", ".pptx") and not f.name.startswith("_")]
        docx_files = [f for f in files_list if f.suffix.lower() in (".doc", ".docx") and not f.name.startswith("_")]

        all_extractable = pdf_files + txt_files + pptx_files + docx_files
        if not all_extractable:
            return None

        # Check if up-to-date
        latest_mod = max(p.stat().st_mtime for p in all_extractable)
        if output_path.exists() and output_path.stat().st_mtime >= latest_mod:
            return output_path

        log.info("[%s] Compiling %s...", course_code, output_path.name)
        md_content = f"# {title}\n\n"

        for pdf in pdf_files:
            rel_path = pdf.relative_to(notes_dir)
            md_content += f"## Source Material: {rel_path}\n\n"
            try:
                with pdfplumber.open(pdf) as opened_pdf:
                    for page in opened_pdf.pages:
                        text = page.extract_text()
                        if text:
                            md_content += re.sub(r'\n+', '\n', text).strip() + "\n"
            except Exception as e:
                md_content += f"> [Error extracting text: {e}]\n"
            md_content += "\n---\n\n"

        for ppt in pptx_files:
            rel_path = ppt.relative_to(notes_dir)
            md_content += f"## Presentation: {rel_path}\n\n"
            if ppt.suffix.lower() == ".ppt":
                md_content += "> [Legacy .ppt format — not text-extractable.]\n"
            elif HAS_PPTX:
                try:
                    prs = PptxPresentation(str(ppt))
                    for i, slide in enumerate(prs.slides, 1):
                        md_content += f"### Slide {i}\n\n"
                        for shape in slide.shapes:
                            if shape.has_text_frame and shape.text_frame.text.strip():
                                md_content += shape.text_frame.text.strip() + "\n"
                        md_content += "\n"
                except Exception as e:
                    md_content += f"> [Error extracting text: {e}]\n"
            md_content += "\n---\n\n"

        for doc in docx_files:
            rel_path = doc.relative_to(notes_dir)
            md_content += f"## Document: {rel_path}\n\n"
            if doc.suffix.lower() == ".doc":
                md_content += "> [Legacy .doc format — not text-extractable.]\n"
            elif HAS_DOCX:
                try:
                    d = DocxDocument(str(doc))
                    for para in d.paragraphs:
                        if para.text.strip():
                            md_content += para.text.strip() + "\n"
                except Exception as e:
                    md_content += f"> [Error extracting text: {e}]\n"
            md_content += "\n---\n\n"

        for txt in txt_files:
            rel_path = txt.relative_to(notes_dir)
            md_content += f"## Text Module: {rel_path}\n\n"
            try:
                content = txt.read_text(encoding="utf-8").strip()
                if content:
                    md_content += re.sub(r'\n{3,}', '\n\n', content) + "\n"
            except Exception as e:
                md_content += f"> [Error reading text: {e}]\n"
            md_content += "\n---\n\n"

        output_path.write_text(md_content, encoding="utf-8")
        return output_path

    # Compile the Master file
    all_files = list(notes_dir.rglob("*.*"))
    master_path = _compile_files(all_files, compiled_path, f"Master Course Context: {course_code}")

    # Compile individual unit files
    for subfolder in notes_dir.iterdir():
        if subfolder.is_dir() and not subfolder.name.startswith("_"):
            unit_files = list(subfolder.rglob("*.*"))
            unit_md_path = notes_dir / f"_compiled_{subfolder.name}.md"
            _compile_files(unit_files, unit_md_path, f"Unit Context: {subfolder.name}")

    if master_path:
        log.info("[%s] All Markdown context compiled successfully!", course_code)
    return master_path


def get_course_context(course_code: str) -> dict:
    safe_code = _sanitize_dir_name(course_code)
    drafts_dir = Path("drafts") / safe_code
    compiled_md = compile_markdown_context(course_code)
    prev_drafts = sorted(drafts_dir.glob("*.txt")) if drafts_dir.exists() else []

    notes_dir = DOWNLOADS_BASE / safe_code / "notes"
    # Count only actual source files (recursive, excludes generated files)
    all_notes = list(notes_dir.rglob("*.*")) if notes_dir.exists() else []
    raw_files_count = len([f for f in all_notes if not f.name.startswith("_")])

    return {
        "compiled_md":     str(compiled_md) if compiled_md else None,
        "previous_drafts": [str(p) for p in prev_drafts],
        "notes_count":     raw_files_count
    }


def list_downloads() -> dict:
    result = {}
    for course_dir in DOWNLOADS_BASE.iterdir():
        if not course_dir.is_dir():
            continue
        notes       = list((course_dir / "notes").rglob("*.*"))       if (course_dir / "notes").exists()       else []
        assignments = list((course_dir / "assignments").rglob("*.*")) if (course_dir / "assignments").exists() else []
        if notes or assignments:
            result[course_dir.name] = {
                "notes":       [str(p) for p in notes],
                "assignments": [str(p) for p in assignments],
            }
    return result