"""
analyzer.py — Meeting Analysis with Google Gemini 1.5 Flash (Free Tier)
Sends the transcript to Gemini and returns structured topics,
decisions, action items, and a summary.
"""

import json
import logging
import os

import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

# ── Configure Gemini ──────────────────────────────────────────────────────────
_api_key = os.environ.get("GEMINI_API_KEY", "")
if not _api_key:
    raise EnvironmentError(
        "GEMINI_API_KEY not set. "
        "Get a free key at https://makersuite.google.com/app/apikey "
        "and add it to your .env file."
    )

genai.configure(api_key=_api_key)

# gemini-1.5-flash → free tier: 15 RPM, 1 M TPM, 1 500 RPD
_model = genai.GenerativeModel("gemini-1.5-flash")

_GEN_CFG = genai.types.GenerationConfig(
    temperature=0.1,        # deterministic for structured output
    max_output_tokens=1500,
)

# ── Public API ────────────────────────────────────────────────────────────────

def analyze_transcript(segments: list) -> dict:
    """
    Send transcript segments to Gemini and return a structured analysis dict.

    Returns:
    {
      "meeting_title": str,
      "topics":        [{ "topic": str, "subtopics": [str] }],
      "key_decisions": [str],
      "action_items":  [{ "task": str, "owner": str, "deadline": str }],
      "summary":       str
    }
    """
    if not segments:
        return _empty("No segments provided.")

    transcript_text = "\n".join(
        f"{s.get('speaker','?')} ({s.get('time','0:00')}): {s.get('text','')}"
        for s in segments
        if s.get("text")
    ).strip()

    if not transcript_text:
        return _empty("Transcript is empty.")

    prompt = f"""You are an expert meeting analyst.
Analyse the transcript below and return ONLY a single valid JSON object.
No markdown fences. No explanation. Just the JSON.

JSON schema (fill every field):
{{
  "meeting_title": "<short descriptive title, max 8 words>",
  "topics": [
    {{
      "topic": "<main topic>",
      "subtopics": ["<subtopic 1>", "<subtopic 2>"]
    }}
  ],
  "key_decisions": [
    "<clear decision made during the meeting>"
  ],
  "action_items": [
    {{
      "task":     "<specific task>",
      "owner":    "<person responsible or 'Unassigned'>",
      "deadline": "<deadline mentioned or empty string>"
    }}
  ],
  "summary": "<2–3 sentence summary of the entire meeting>"
}}

Meeting transcript:
{transcript_text}"""

    try:
        logger.info("Calling Gemini 1.5 Flash…")
        response = _model.generate_content(prompt, generation_config=_GEN_CFG)
        raw = response.text.strip()
        logger.debug(f"Gemini raw ({len(raw)} chars): {raw[:200]}…")

        # Strip accidental markdown fences
        if raw.startswith("```"):
            parts = raw.split("```")
            raw = parts[1] if len(parts) >= 2 else raw
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        result = json.loads(raw)
        logger.info("Gemini analysis complete ✅")
        return result

    except json.JSONDecodeError as exc:
        logger.error(f"JSON parse error: {exc} — raw: {raw[:300]}")
        return _empty("Gemini returned invalid JSON. Please try again.")

    except Exception as exc:
        logger.error(f"Gemini error: {exc}", exc_info=True)
        return _empty(f"AI analysis failed: {exc}")


def _empty(reason: str = "") -> dict:
    return {
        "meeting_title": "Meeting Analysis",
        "topics":        [{"topic": "Could not extract topics", "subtopics": []}],
        "key_decisions": [],
        "action_items":  [],
        "summary":       reason or "No data available.",
        "error":         reason,
    }
