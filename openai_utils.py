from dotenv import load_dotenv
load_dotenv()
import os
import openai
from typing import List
import tiktoken

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY not set in environment. Please add it to your .env file.")

openai.api_key = OPENAI_API_KEY

def gpt_analyze_bank_statement(text_pages: List[str]) -> str:
    """
    Send the first two pages of the PDF (as text) to GPT and get analysis.
    Returns the GPT response (str).
    """
    prompt = (
        "You are a financial document analysis assistant. "
        "Given the following bank statement pages, answer these questions:\n"
        "1. Which bank is this statement from?\n"
        "2. What are the column headers of the main transaction table?\n"
        "3. Based on the layout and content, which extraction method is best: 'camelot-lattice', 'camelot-stream', 'tabula', or 'ocr'?\n"
        "4. If possible, provide a short reason for your extraction method choice.\n"
        "\n---\n\n"
        + "\n\n---\n\n".join(text_pages)
    )
    # Count tokens sent
    try:
        enc = tiktoken.encoding_for_model("gpt-3.5-turbo")
        tokens_sent = len(enc.encode(prompt))
    except Exception:
        tokens_sent = 'unknown'
    response = openai.ChatCompletion.create(
        model="gpt-3.5-turbo",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=512,
        temperature=0.2,
    )
    # Count tokens received
    try:
        tokens_received = response['usage']['completion_tokens']
    except Exception:
        tokens_received = 'unknown'
    print(f"[OpenAI] Tokens sent: {tokens_sent}, Tokens received: {tokens_received}")
    return response['choices'][0]['message']['content'].strip()
