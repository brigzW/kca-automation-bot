# ... [Client Setup and Helpers remain same as provided] ...

def gemini_draft(title: str, feedback: str = None) -> str | None:
    """Sends the assignment to Gemini 3.1 Flash-Lite."""
    client = get_gemini()

    if feedback:
        prompt = f"""
You are an undergraduate ICT student at KCA University.
A reviewer gave the following feedback: {feedback}
Please rewrite your answer, addressing every point.

ASSIGNMENT: {title}
"""
    else:
        prompt = f"""
You are an undergraduate ICT student at KCA University.
Complete the following assignment thoroughly and accurately.
ASSIGNMENT: {title}
"""

    for attempt in range(3):
        try:
            # UPDATED: Swapped to 3.1 Flash-Lite
            response = client.models.generate_content(
                model='gemini-3.1-flash-lite',
                contents=prompt
            )
            return response.text
        except Exception as e:
            error_msg = str(e)
            if "503" in error_msg or "429" in error_msg:
                log_error(error_msg[:3], "gemini_draft", error_msg)
                time.sleep(attempt * 5 + 5)
            else:
                log_error("CRASH", "gemini_draft", error_msg)
                return None
    return None

# ... [Rest of the file remains same] ...