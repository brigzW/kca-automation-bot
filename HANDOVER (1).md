# 🚀 Project Handover: KCA Auto-Drafter & Virtual Campus Scraper
**Handover Date:** 2026-05-15  
**Status:** AI Pipeline ✅ Complete | Portal Scraper 🔄 Login fix applied, awaiting test

---

## 📋 Project Overview
Automated pipeline that:
1. Logs into KCAU Virtual Campus (Moodle + Google SSO) using Playwright
2. Detects new assignments and quizzes across all 6 enrolled courses
3. Downloads PDF assignments and sends them through a dual-model Gemini AI refinement loop
4. Saves drafted answers to the `drafts/` folder
5. Sends WhatsApp alerts via CallMeBot for quizzes and completed drafts

**Portal:** https://virtualcampus.kcau.ac.ke  
**Login:** Google SSO only (no username/password form)  
**LMS:** Moodle (PHP-based)

---

## 🎓 Enrolled Courses (TRIM2 26)
| Code | Course Name |
|------|-------------|
| CSN 3103 | Network Systems Administration |
| CSN 3206 | Firewalls and Network Security |
| CSN 3207 | Network Supported Multimedia |
| ISS 3206 | Service-Oriented Computing |
| SEN 2201 | Human-Computer Interaction |
| STU 2101 | Database Systems Design and Development |

---

## 🏗️ Architecture & Tech Stack
| Component | Technology |
|-----------|-----------|
| Web Scraping | Playwright (Python) with persistent browser context |
| Database | SQLite3 (`bot_logs.db`) — deduplication & error logging |
| AI Drafter | `gemini-3-flash-preview` (primary) |
| AI Reviewer | `gemini-3.1-flash-lite` (primary) |
| Fallback Chain | Both chains fall back to `gemini-2.5-flash` → `gemini-2.5-flash-lite` |
| Concurrency | Python `asyncio` — parallel assignment processing |
| Notifications | CallMeBot WhatsApp API (free) |
| Environment | `python-dotenv` — `.env` file for all secrets |

---

## 📂 File Directory

| File | Status | Purpose |
|------|--------|---------|
| `checker.py` | 🔄 Login fix applied | Main entry point — Playwright scraper, course/assignment/quiz detection |
| `async_pipeline.py` | ✅ Tested & working | Dual-model AI drafting + refinement loop |
| `notifier.py` | ✅ Ready | CallMeBot WhatsApp alerts |
| `librarian.py` | ✅ Ready | Downloads & organizes PDFs into course folders |
| `test_run.py` | ✅ Tested & working | Local test — runs pipeline without hitting portal |
| `requirements.txt` | ✅ Ready | All dependencies |
| `.env.template` | ✅ Ready | Template for secrets (actual `.env` already configured) |
| `bot_logs.db` | Auto-created | SQLite — tracks seen items, logs errors |
| `playwright_data/` | ⏳ Pending login | Google SSO session cookies (created on first `--login`) |
| `drafts/` | ✅ Working | AI-drafted answers saved here |
| `downloads/` | ✅ Ready | PDFs organized by course code |

---

## 🤖 AI Pipeline Details

### Model Chains (with fallback)
```
Drafter:  gemini-3-flash-preview → gemini-2.5-flash → gemini-2.5-flash-lite
Reviewer: gemini-3.1-flash-lite  → gemini-2.5-flash → gemini-2.5-flash-lite
```

### Fallback Logic
- `429 RESOURCE_EXHAUSTED` (quota gone) → **skip immediately** to next model
- `503 Server Busy` (temporary) → **retry** up to 4x with exponential backoff
- `404 Not Found` (model deprecated) → **skip immediately** to next model
- All models fail → saves `[CONFIRMATION NEEDED]` placeholder file

### Refinement Loop
1. Drafter writes answer (gemini-3-flash-preview)
2. Reviewer scores 1–10 and gives feedback (gemini-3.1-flash-lite)
3. If score < 7 → drafter rewrites using feedback
4. Loops up to 3 times, then saves best result regardless of score
5. Test results: scored **9/10** and **8/10** on first loop — no rewrites needed

---

## 🔄 Execution Flow
1. `python checker.py --login` → browser opens → user logs in with KCAU Google account → session saved
2. `python checker.py` → headless browser reads portal every 5 minutes
3. New assignment found → `librarian.py` downloads PDF → `async_pipeline.py` drafts answer → `notifier.py` sends WhatsApp
4. New quiz found → `notifier.py` sends instant WhatsApp alert with link
5. All processed items stored in `bot_logs.db` to prevent duplicate processing

---

## ⚙️ Environment Variables (`.env`)
```
GEMINI_API_KEY=...          # Google AI Studio — already configured
CALLMEBOT_API_KEY=...       # CallMeBot WhatsApp — already configured  
WHATSAPP_PHONE=254XXXXXXX   # Phone number without + — already configured
CHECK_INTERVAL_SECONDS=300  # Check every 5 minutes
```

---

## ✅ What Was Tested & Confirmed Working
- [x] Gemini API connection (`gemini-2.5-flash` confirmed)
- [x] `gemini-3-flash-preview` drafting (9/10 score on Business Ethics case study)
- [x] `gemini-3.1-flash-lite` reviewing (fast, accurate JSON scoring)
- [x] Batch processing — 2 assignments concurrently, both scored 8–9/10
- [x] Fallback chain — quota exhausted triggers immediate skip to next model
- [x] Draft files saved correctly to `drafts/` folder
- [x] `google-genai` SDK (new) confirmed working — old `google.generativeai` removed

---

## 🔄 What Still Needs Testing
- [ ] **Portal login** — `python checker.py --login` (sesskey fix applied, not yet tested)
- [ ] **Course detection** — CSS selectors in `get_course_links()` need verification against live portal HTML
- [ ] **Assignment scraping** — `.event-name`, `mod/assign` selectors need live verification
- [ ] **Quiz detection** — `mod/quiz` selectors need live verification
- [ ] **PDF download** — `librarian.py` download flow needs live test
- [ ] **End-to-end** — full flow from portal → AI draft → WhatsApp

---

## 🐛 Known Issues & Fixes Applied

### 1. `sesskey` missing error (FIXED)
- **Error:** `A required parameter (sesskey) was missing`
- **Cause:** Bot was navigating directly to `/auth/oauth2/login.php` — Moodle needs to load the login page first to generate a sesskey
- **Fix:** `do_google_login()` now goes to `/login/index.php` first, then auto-clicks the Google button

### 2. `gemini-2.0-flash-lite` quota (FIXED)
- **Error:** `429 RESOURCE_EXHAUSTED, limit: 0`
- **Cause:** Daily free tier quota exhausted from testing
- **Fix:** Removed from chains. New reviewer is `gemini-3.1-flash-lite`. Resets every 24h.

### 3. Deprecated SDK warning (FIXED)
- **Error:** `FutureWarning: google.generativeai package deprecated`
- **Fix:** Fully migrated to `google-genai` SDK (`from google import genai`)

---

## 🚀 Next Steps (in order)

### Immediate
1. Run `python checker.py --login` — complete Google login in browser window
2. Run `python checker.py` — verify course detection works (check logs for course names)
3. Inspect `bot_logs.db` with DB Browser for SQLite to confirm items are being tracked

### If course selectors fail
- Open Chrome DevTools on `virtualcampus.kcau.ac.ke/my/courses.php` while logged in
- Inspect a course card link and find its CSS class
- Update `get_course_links()` in `checker.py` with the correct selector
- Common Moodle selectors to try: `.coursename a`, `.course-card-title a`, `.multiline a`

### After portal is confirmed working
1. Build `security.py` — Fernet encryption vault for `.env` file
2. Set up GitHub Actions CRON deployment (see Deployment section below)

---

## 🌐 Deployment: GitHub Actions (Zero-Cost Cloud)

### Plan
- Push to **private** GitHub repo
- GitHub Actions runs `python checker.py` on a CRON schedule (every 6 hours)
- `bot_logs.db` persisted as a GitHub Actions artifact between runs
- `playwright_data/` (session cookies) committed to repo and refreshed every 14–30 days

### Workflow file location
`.github/workflows/run_bot.yml`

### Key considerations
- Session cookies expire — refresh `playwright_data/` locally and push every ~2 weeks
- GitHub Actions free tier: 2,000 minutes/month — more than enough for 4x daily checks
- Use GitHub Secrets for all `.env` values (never commit `.env` directly)

---

## 📦 Dependencies
```
google-genai>=1.0.0       # Gemini AI SDK (new)
playwright>=1.44.0        # Browser automation
python-dotenv>=1.0.0      # .env file loading
httpx>=0.27.0             # Async HTTP for CallMeBot
```

Install: `pip install -r requirements.txt && python -m playwright install chromium`

---

## 📱 WhatsApp Alert Formats

**New Assignment (PDF drafted):**
```
📄 New Assignment — Draft Ready
📚 CSN_3103: Assignment Title
💾 Draft: Assignment_Title_20260515_143022.txt
⚠️ Review before submitting!
```

**New Quiz:**
```
🚨 NEW QUIZ POSTED!
📚 CSN_3206: Quiz Title
🔗 https://virtualcampus.kcau.ac.ke/mod/quiz/view.php?id=123
⏰ Open it now before it closes!
```

---

## 🔐 Security Notes
- Never commit `.env` to GitHub — use GitHub Secrets instead
- `playwright_data/` contains active Google session — keep private, add to `.gitignore` locally
- `bot_logs.db` contains course/assignment metadata — not sensitive but keep private
