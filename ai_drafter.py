import os
import time
import pdfplumber
from google import genai
from dotenv import load_dotenv

def setup_ai_client():
    """Configures the modern Google GenAI Client."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("❌ Error: Missing GEMINI_API_KEY in your .env file.")
        return None
    return genai.Client(api_key=api_key)

def extract_text_from_pdf(pdf_path):
    """Reads text from a PDF file."""
    if not os.path.exists(pdf_path):
        print(f"❌ Error: Cannot find PDF at {pdf_path}")
        return ""
    text = ""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text += page.extract_text() + "\n"
        return text
    except Exception as e:
        print(f"❌ Failed to read PDF: {e}")
        return ""

def draft_assignment(assignment_text, context_notes=""):
    """Sends the assignment to Gemini 3.1 Flash-Lite with Retry Logic."""
    client = setup_ai_client()
    if not client:
        return False
        
    print("🧠 Gemini 3.1 Flash-Lite is thinking... (Please wait)")
    
    prompt = f"""
    You are an undergraduate ICT student at university. 
    Complete the following assignment thoroughly. 
    If I provide lecture notes, base your answers strictly on those notes.
    
    LECTURE NOTES CONTEXT:
    {context_notes if context_notes else "No notes provided. Use general ICT knowledge."}
    
    ASSIGNMENT QUESTIONS:
    {assignment_text}
    """
    
    max_retries = 3
    for attempt in range(max_retries):
        try:
            # UPDATED: Using the stable 3.1 Flash-Lite release
            response = client.models.generate_content(
                model='gemini-3.1-flash-lite',
                contents=prompt
            )
            print("✅ AI finished drafting!")
            return response.text
            
        except Exception as e:
            error_msg = str(e)
            if "503" in error_msg or "429" in error_msg:
                print(f"⏳ Google is busy. Retrying in 5 seconds... (Attempt {attempt + 1}/{max_retries})")
                time.sleep(5) 
            else:
                print(f"❌ AI Generation Failed: {e}")
                return None
    return None