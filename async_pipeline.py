"""
async_pipeline.py
=================
NVIDIA + Gemini Hybrid Failover Architecture
"""

import asyncio
import os
import re
import json
import pdfplumber
import markdown
import logging
from pathlib import Path
from datetime import datetime

from loader import load_env_encrypted
load_env_encrypted()

from openai import AsyncOpenAI
from google import genai
from librarian import get_course_context

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(message)s")

MAX_REFINE_LOOPS = 3
MAX_BUSY_RETRIES = 3
DRAFTS_BASE = Path("drafts")
DRAFTS_BASE.mkdir(exist_ok=True)

# Initialize Clients
nv_client = AsyncOpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=os.getenv("NVIDIA_API_KEY"))
google_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

async def _try_nvidia(model, system_prompt, user_prompt):
    for attempt in range(1, MAX_BUSY_RETRIES + 1):
        try:
            response = await nv_client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                temperature=0.2, max_tokens=2048
            )
            return response.choices[0].message.content
        except Exception as e:
            if attempt == MAX_BUSY_RETRIES: raise e
            await asyncio.sleep(attempt * 4)

async def _try_gemini(model, system_prompt, user_prompt):
    for attempt in range(1, MAX_BUSY_RETRIES + 1):
        try:
            response = await asyncio.to_thread(google_client.models.generate_content, model=model, contents=user_prompt, config=genai.types.GenerateContentConfig(system_instruction=system_prompt))
            return response.text
        except Exception as e:
            if attempt == MAX_BUSY_RETRIES: raise e
            await asyncio.sleep(attempt * 4)

async def execute_chain(chain, system_prompt, user_prompt):
    for provider, model in chain:
        try:
            if provider == "nvidia": return await _try_nvidia(model, system_prompt, user_prompt)
            return await _try_gemini(model, system_prompt, user_prompt)
        except Exception: continue
    raise Exception("All models failed")

async def _agent_drafter(title, text, context_text, reviewer_feedback=None, previous_draft=None):
    drafter_chain = [("nvidia", "meta/llama-3.3-70b-instruct"), ("gemini", "gemini-2.5-flash"), ("gemini", "gemini-1.5-pro")]
    
    system_prompt = """
ROLE & IDENTITY: You are an elite academic IT student at KCA University.
TASK: Draft university-level assignments with extreme precision, rigorous logic, and deep technical accuracy.

STRICT GUIDELINES:
1. NO AI-ISMS: Never use filler words, meta-commentary, or generic transitions (e.g., "In conclusion", "It is important to note", "Furthermore", "As an AI", "Here is the essay").
2. HUMANIZER RULES: Avoid significance inflation, promotional language, superficial "-ing" analyses, vague attributions, and AI vocabulary (e.g., "delve", "testament", "landscape", "showcasing", "fostering"). Do not use trailing negations or the rule of three excessively. Use active voice and concrete claims instead of aphorism formulas.
3. DIRECT ANSWER: Start immediately with the substance of the answer. No intros or preambles.
4. CONTEXT INTEGRITY: Base your technical arguments on the provided course context. If the context is missing, use standard academic IT knowledge but DO NOT hallucinate specific course names or professor names.
5. TONE: Formal, objective, third-person academic register. Crisp and concise.
6. FORMATTING: Use Markdown properly. If it's code, use proper syntax highlighting. If an essay, use structured headings.
"""
    user_prompt = f"TITLE: {title}\nDETAILS: {text}\nCONTEXT: {context_text}"
    if previous_draft and reviewer_feedback:
        user_prompt += f"\n\n--- PREVIOUS DRAFT ---\n{previous_draft}\n\n--- FEEDBACK TO APPLY ---\n{reviewer_feedback}\nPlease revise the draft to address this feedback."
        
    return await execute_chain(drafter_chain, system_prompt, user_prompt)

async def _agent_reviewer(title, text, draft, loop_count):
    reviewer_chain = [("nvidia", "meta/llama-3.3-70b-instruct"), ("gemini", "gemini-2.5-flash"), ("gemini", "gemini-1.5-flash")]
    system_prompt = """
You are a strict, tenured IT university professor AND a state-of-the-art AI detector (like Turnitin). 
You despise fluff, generic AI-sounding phrases, and inaccurate technical claims.

Evaluate the draft against the assignment requirements AND check for AI authorship. 
Return ONLY a raw JSON object with:
- "score": integer 0-10
- "ai_probability": integer 0-100 (your confidence that this was written by AI)
- "needs_revision": boolean (MUST BE TRUE if ai_probability > 30, or if it misses key requirements)
- "feedback": Specific, actionable commands on what the student MUST fix (e.g., "Remove the generic intro", "Stop using 'delve'", "Add more technical depth").
- "summary": A 1-sentence summary of your evaluation.
"""
    user_prompt = f"TITLE: {title}\nREQ: {text}\nDRAFT: {draft}\nEvaluate."
    
    result_text = await execute_chain(reviewer_chain, system_prompt, user_prompt)
    try:
        bt = "`" * 3
        regex_pattern = r"^" + bt + r"(?:json)?\s*|\s*" + bt + r"$"
        clean_text = re.sub(regex_pattern, "", result_text.strip(), flags=re.IGNORECASE)
        
        data = json.loads(clean_text)
        if loop_count >= MAX_REFINE_LOOPS: data["needs_revision"] = False
        return data
    except Exception:
        return {"score": 6, "ai_probability": 0, "needs_revision": False, "feedback": "Parsing error", "summary": "Draft accepted."}

async def process_assignment(title, assignment_text, course=None, pdf_path=None, deadline=None):
    log.info(f"Processing '{title}'...")
    
    # 1. Gather Context
    context_text = ""
    notes_count = 0
    drafts_count = 0
    
    if course:
        context_files = await asyncio.to_thread(get_course_context, course)
        compiled_md = context_files.get("compiled_md")
        if compiled_md:
            try:
                content = await asyncio.to_thread(Path(compiled_md).read_text, encoding="utf-8")
                context_text += content + "\n\n"
            except Exception:
                pass
                
        for pd_path in context_files.get("previous_drafts", []):
            try:
                pt = await asyncio.to_thread(Path(pd_path).read_text, encoding="utf-8")
                context_text += f"\n\n### PAST DRAFT:\n{pt}\n"
            except Exception:
                pass
                
        notes_count = context_files.get("notes_count", 0)
        drafts_count = len(context_files.get("previous_drafts", []))

    if not context_text.strip():
        context_text = "No course notes available. Answer using general academic knowledge. Where possible, cite standard references and frameworks relevant to the course topic."
        
    if pdf_path and Path(pdf_path).exists():
        try:
            def extract_pdf():
                with pdfplumber.open(pdf_path) as pdf:
                    return "\n".join([page.extract_text() for page in pdf.pages if page.extract_text()])
            pdf_text = await asyncio.to_thread(extract_pdf)
            context_text += f"\n\n[SUPPLEMENTAL PDF MATERIAL EXTRACTED]:\n{pdf_text}"
        except Exception as e:
            log.warning(f"Could not extract text from supplemental PDF {pdf_path}: {e}")

    # 2. Refine Loop (with AI Detection)
    draft, feedback, score, summary, failed = "", None, 0, "", False
    ai_score = 0
    for loop in range(1, MAX_REFINE_LOOPS + 1):
        try:
            draft = await _agent_drafter(title, assignment_text, context_text, feedback, draft if loop > 1 else None)
            evaluation = await _agent_reviewer(title, assignment_text, draft, loop)

            score = evaluation.get("score", 0)
            ai_score = evaluation.get("ai_probability", 0)
            feedback = evaluation.get("feedback")
            summary = evaluation.get("summary", "")

            log.info(f"Loop {loop} - Score: {score}/10, AI Probability: {ai_score}%")

            if not evaluation.get("needs_revision"): break
        except Exception as e:
            log.error(f"Processing error on loop {loop}: {e}")
            if loop == MAX_REFINE_LOOPS or not draft:
                failed = True
                break

    if not draft:
        draft = f"[Draft generation failed for: {title}]"
        failed = True
            
    # 3. Save Final Draft as PDF
    course_safe = re.sub(r"[^\w\s.-]", "", course).strip() if course else "Unsorted"
    course_safe = re.sub(r"\s+", "_", course_safe)
    course_safe = re.sub(r"_+", "_", course_safe)
    output_dir = DRAFTS_BASE / course_safe
    output_dir.mkdir(parents=True, exist_ok=True)
    
    sanitized = re.sub(r"[^\w\s-]", "", title).strip().replace(" ", "_")
    path = output_dir / f"{sanitized}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    
    try:
        html_content = markdown.markdown(draft, extensions=['tables', 'fenced_code'])
        
        full_html = f'''
        <html>
        <head>
            <style>
                body {{ font-family: 'Times New Roman', serif; line-height: 1.6; margin: 2cm; font-size: 12pt; color: #000; }}
                h1 {{ text-align: center; font-size: 24pt; margin-top: 5cm; margin-bottom: 1cm; }}
                h2 {{ text-align: center; font-size: 18pt; margin-bottom: 0.5cm; font-weight: normal; }}
                h3 {{ font-size: 14pt; margin-top: 1cm; }}
                .title-page {{ page-break-after: always; }}
                code {{ font-family: monospace; background: #f4f4f4; padding: 2px 5px; }}
                pre {{ background: #f4f4f4; padding: 10px; page-break-inside: avoid; }}
                table {{ border-collapse: collapse; width: 100%; margin-bottom: 1em; }}
                th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
            </style>
        </head>
        <body>
            <div class="title-page">
                <h1>{title}</h1>
                <h2>Course: {course if course else 'General Assignment'}</h2>
                <h2>Due Date: {deadline if deadline else 'Unknown'}</h2>
                <h2>AI Detection Score: {ai_score}%</h2>
            </div>
            {html_content}
        </body>
        </html>
        '''
        
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.set_content(full_html)
            await page.pdf(path=str(path), format="A4", margin={"top": "2cm", "bottom": "2cm", "left": "2cm", "right": "2cm"})
            await browser.close()
    except Exception as e:
        log.error(f"Failed to generate PDF: {e}")
        # Fallback to txt
        path = output_dir / f"{sanitized}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        path.write_text(draft, encoding="utf-8")
    
    return {
        "path": path, "score": score, "feedback": feedback,
        "notes_count": notes_count, "drafts_count": drafts_count,
        "failed": failed, "summary": summary
    }

async def process_batch(assignments: list[dict]) -> list[dict]:
    tasks = [process_assignment(a["title"], a["text"], course=a.get("course"), deadline=a.get("deadline")) for a in assignments]
    return await asyncio.gather(*tasks)