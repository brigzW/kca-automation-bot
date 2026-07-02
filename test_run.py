"""
test_run.py
===========
Tests the Gemini dual-model pipeline locally.
No portal login required — uses a mock assignment.

Run:  python test_run.py
"""

import asyncio
import logging
from async_pipeline import process_assignment, process_batch

log = logging.getLogger(__name__)

# ── Mock assignments (simulating what checker.py would send) ──────────────────

MOCK_SINGLE = {
    "title":  "Introduction to Business Ethics — Case Study",
    "course": "BUS 201",
    "text": """
    Read the following scenario and answer ALL questions:

    A pharmaceutical company discovers that one of its drugs has minor side effects 
    that were not disclosed in the initial trials. Revealing this information would 
    cost the company $2 million in recalls but could affect 500 patients annually.

    Question 1:
    Define business ethics and explain why it is important in corporate decision-making. (10 marks)

    Question 2:
    Using the Utilitarian and Kantian ethical frameworks, analyze the company's dilemma.
    Which course of action would each framework recommend? (20 marks)

    Question 3:
    As the company's Ethics Officer, write a 300-word recommendation memo to the CEO
    advising on the best course of action. Justify your recommendation. (20 marks)
    """,
}

MOCK_BATCH = [
    {
        "title":  "Data Structures — Stack Implementation",
        "course": "BIT 203",
        "text": """
        Question 1: Define a stack and list its four main operations. (5 marks)
        Question 2: Implement a Stack class in Python using a list.
                    Include push(), pop(), peek(), is_empty(), and size() methods. (15 marks)
        Question 3: Using your implementation, write a function that checks if a 
                    string of brackets is balanced e.g. "{[()]}" is balanced. (10 marks)
        """,
    },
    {
        "title":  "Marketing Principles — SWOT Analysis",
        "course": "MKT 101",
        "text": """
        Select ANY well-known Kenyan company and:
        1. Conduct a full SWOT analysis (Strengths, Weaknesses, Opportunities, Threats). (20 marks)
        2. Based on your SWOT, recommend TWO marketing strategies the company should adopt. (10 marks)
        3. Explain how digital marketing could improve their market reach. (10 marks)
        """,
    },
]


# ══════════════════════════════════════════════════════════════════════════════
# TESTS
# ══════════════════════════════════════════════════════════════════════════════

async def test_single():
    """Test the pipeline with one assignment."""
    print("\n" + "═" * 60)
    print("TEST: Single Assignment")
    print("═" * 60)

    result = await process_assignment(
        title           = MOCK_SINGLE["title"],
        assignment_text = MOCK_SINGLE["text"],
        course          = MOCK_SINGLE["course"],
    )
    print(f"\n✓ Draft saved to: {result['path']}")
    print("\n--- PREVIEW (first 500 chars) ---")
    print(result["path"].read_text(encoding="utf-8")[:500])
    print("...")


async def test_batch():
    """Test the pipeline with multiple assignments running concurrently."""
    print("\n" + "═" * 60)
    print("TEST: Batch (2 assignments concurrently)")
    print("═" * 60)

    results = await process_batch(MOCK_BATCH)
    for res in results:
        print(f"\n✓ Draft saved to: {res['path']}")


async def test_api_connection():
    """Quick test to verify your Gemini API key works."""
    print("\n" + "═" * 60)
    print("TEST: API Connection Check")
    print("═" * 60)

    import os
    from dotenv import load_dotenv
    from google import genai

    load_dotenv()
    key = os.getenv("GEMINI_API_KEY")

    if not key or key == "your_key_here":
        print("✗ GEMINI_API_KEY not set in .env file!")
        return False

    try:
        client = genai.Client(api_key=key)
        
        response = client.models.generate_content(model="gemini-2.5-flash", contents="Reply with exactly: API connection successful")
        print(f"✓ {response.text.strip()}")
        print(f"✓ Using model: gemini-2.5-flash")
        return True
    except Exception as e:
        print(f"✗ API error: {e}")
        return False


# ══════════════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

async def main():
    print("╔══════════════════════════════════════════╗")
    print("║   KCA Auto-Drafter — Local Test Run      ║")
    print("╚══════════════════════════════════════════╝")

    # Step 1: Check API connection first
    ok = await test_api_connection()
    if not ok:
        print("\n⚠ Fix your .env file before continuing.")
        return

    print("\nWhich test do you want to run?")
    print("  1 — Single assignment (Business Ethics case study)")
    print("  2 — Batch (2 assignments at once)")
    print("  3 — Both")
    choice = input("\nEnter 1, 2, or 3: ").strip()

    if choice == "1":
        await test_single()
    elif choice == "2":
        await test_batch()
    elif choice == "3":
        await test_single()
        await test_batch()
    else:
        print("Invalid choice — running single test by default.")
        await test_single()

    print("\n" + "═" * 60)
    print("✓ Test complete! Check the drafts/ folder for output files.")
    print("═" * 60)


if __name__ == "__main__":
    asyncio.run(main())
