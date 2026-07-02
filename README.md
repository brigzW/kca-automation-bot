# KCA Auto Drafter 🤖📝

An automated student assistant bot that logs into Moodle portals, checks for new assignments, uses AI (Google Gemini/Nvidia) to draft high-quality answers, and instantly notifies you via WhatsApp.

## Features
- **Headless Moodle Scraping**: Uses Playwright to securely log into the university portal and fetch course data and assignments.
- **AI Drafting Pipeline**: Automatically routes assignments to Gemini or Nvidia APIs for immediate drafting.
- **WhatsApp Notifications**: Sends instant alerts to your phone via CallMeBot when a new assignment draft is ready.
- **Invisible Background Execution**: Configured to run silently in the background on Windows startup, checking your courses up to 4 times a day without interrupting your workflow.

## Installation & Setup

1. **Clone the repository:**
   ```bash
   git clone <your-repo-url>
   cd kca-auto-drafter
   ```

2. **Set up your Python environment:**
   ```bash
   python -m venv venv
   # On Windows:
   venv\Scripts\activate
   # On Mac/Linux:
   source venv/bin/activate
   ```

3. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```

4. **Configure Secrets:**
   - Copy `.env.template` to a new file named `.env`
   - Fill in your Google/Moodle SSO credentials (`GOOGLE_EMAIL`, `GOOGLE_PASSWORD`)
   - Add your `GEMINI_API_KEY` 
   - Add your CallMeBot API key and WhatsApp phone number

## How to Run

**Option 1: Manual Run**
Simply execute the checker script in your terminal:
```bash
python checker.py
```

**Option 2: Silent Background Mode (Windows)**
If you want the bot to run completely invisibly every time you turn on your PC:
1. Open the Run dialog (`Win + R`), type `shell:startup`, and hit Enter.
2. Create a shortcut to `run_hidden.vbs` inside that Startup folder.
3. Every time you log in, the bot will wait 10 minutes, execute a quick check, and go back to sleep. It repeats this 4 times a day.

## Disclaimer
This project is for educational purposes. Please use responsibly and abide by your institution's terms of service.
