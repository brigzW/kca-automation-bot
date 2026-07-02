# 🚀 Project Handover: KCA Auto-Drafter & Virtual Campus Scraper

## 📋 Project Overview
The **KCA Auto-Drafter** is an automated, asynchronous AI pipeline designed to scrape the KCA University Virtual Campus (Moodle), detect new assignments or quizzes, draft high-quality academic responses using Google's Gemini AI models, and notify the user via WhatsApp. 

This system was engineered to bypass manual Google SSO authentication using persistent browser contexts and features a highly resilient, multi-model AI refinement loop that operates entirely on free-tier APIs.

---

## 🏗️ Architecture & Tech Stack
* **Web Scraping:** Playwright (Python) with Persistent Contexts.
* **Database:** SQLite3 (`bot_logs.db`) for state management, deduplication, and error tracking.
* **AI Engine:** Google GenAI SDK.
    * *Drafting Node:* `gemini-2.5-flash`
    * *Review/Refinement Node:* `gemini-3.1-flash-lite` (May 2026 Stable Release)
* **Concurrency:** Python `asyncio` for parallel assignment processing.
* **Security:** `cryptography.fernet` for local `.env` encryption.
* **Notifications:** CallMeBot WhatsApp API.

---

## 📂 Core File Directory

### 1. The Scraper Engine
* **`checker.py`**: The main entry point. Launches a headless Chromium instance, injects saved Google SSO session cookies, scrapes the KCAU Moodle timeline (`.event-name`) for quizzes, and detects new assignments (`mod/assign`). Triggers the AI pipeline for new discoveries.

### 2. The AI Pipeline
* **`async_pipeline.py`**: The brain of the operation. 
    * Takes assignment prompts and processes them asynchronously.
    * Uses a **Dual-Model Refinement Loop**: Drafts with 2.5 Flash, grades/reviews with 3.1 Flash-Lite, and loops up to 3 times if the score is below 7/10.
    * Features an **8-Attempt Exponential Backoff** (5s, 10s, 20s, etc.) to handle Google API `503` and `429` errors gracefully without crashing.
    * Outputs files to the `./drafts/` directory.

### 3. State & Security
* **`bot_logs.db`**: Local SQLite database tracking processed assignments to prevent duplicate runs, and logging API/System errors for debugging.
* **`security.py`**: A CLI vault manager that encrypts the `.env` file containing KCAU credentials and API keys, ensuring they aren't exposed in plaintext or pushed to GitHub accidentally.
* **`./playwright_data/`**: A hidden directory containing the authenticated Google SSO session cookies. **Must be preserved** for the scraper to bypass 2FA.

### 4. Utilities
* **`notifier.py`**: Sends WhatsApp alerts when a quiz is detected or a draft is completed.
* **`librarian.py`**: Organizes downloaded PDFs and course notes into specific unit folders (e.g., `BIT_203`).
* **`test_run.py`**: A mock script to test the Gemini async pipeline locally without needing to hit the live KCAU portal.

---

## 🔄 The Execution Flow
1.  **Authentication Handshake:** User logs in manually once via Playwright (`headless=False`) to capture Google SSO cookies.
2.  **Detection:** `checker.py` runs in the background, reading the KCAU portal.
3.  **Filtration:** Found tasks are checked against `bot_logs.db` to prevent duplicates.
4.  **Drafting:** Tasks are sent to `async_pipeline.py`.
5.  **Refinement:** Gemini 3.1 scores the draft. If `< 7/10`, Gemini 2.5 rewrites it based on 3.1's feedback.
6.  **Failsafe:** If the API fails 8 times consecutively, a `[CONFIRMATION NEEDED]` placeholder is saved.
7.  **Alert:** `notifier.py` pings the user's phone with the result.

---

## 🚀 Next Phase: Deployment (GitHub Actions)
To migrate this stack to a cloud-hosted, zero-cost environment:
1.  Push the codebase to a **Private** GitHub Repository.
2.  Commit the `./playwright_data/` folder containing the active Google session.
3.  Configure a GitHub Actions `.yml` workflow to execute `python checker.py` on a CRON schedule (e.g., every 6 hours).
4.  Implement an artifact upload/download step in the workflow to persist `bot_logs.db` across ephemeral GitHub runner instances.
5.  **Maintenance:** Refresh the `./playwright_data/` cookies locally and push to GitHub every 14-30 days before the IT session expires.
