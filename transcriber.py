"""
transcriber.py — Audio Transcription with Whisper
Converts the recorded WAV file into timestamped text segments.
"""

import logging
import os

logger = logging.getLogger(__name__)


def transcribe_audio(audio_file: str) -> list:
    """
    Transcribe an audio file using OpenAI Whisper (runs fully locally, free).

    Returns a list of dicts:
        [{ "speaker": str, "time": "M:SS", "text": str }, ...]
    """
    # ── Guard checks ──────────────────────────────────────────────────────────
    if not audio_file or not os.path.exists(audio_file):
        logger.warning(f"Audio file missing: {audio_file}")
        return [_sys("0:00", "Audio file not found. Check server audio setup.")]

    size = os.path.getsize(audio_file)
    if size < 2_000:
        logger.warning(f"Audio file too small ({size} bytes) — probably silence.")
        return [_sys("0:00", "No audio was captured. The meeting may have been silent.")]

    # ── Transcribe ────────────────────────────────────────────────────────────
    try:
        import whisper   # openai-whisper package

        logger.info("Loading Whisper base model…")
        # 'base' is fast and accurate enough; upgrade to 'medium' on the Oracle
        # ARM VM (24 GB RAM) for better quality at no extra cost.
        model = whisper.load_model("base")

        logger.info(f"Transcribing {audio_file} ({size // 1024} KB)…")
        result = model.transcribe(
            audio_file,
            language="en",
            fp16=False,       # safe on CPU / ARM
            verbose=False,
        )

        segments = []
        for seg in result.get("segments", []):
            text = seg.get("text", "").strip()
            if not text:
                continue
            start   = seg["start"]
            minutes = int(start // 60)
            seconds = int(start % 60)
            segments.append({
                "speaker": "Participant",
                "time":    f"{minutes}:{seconds:02d}",
                "text":    text,
            })

        if not segments:
            return [_sys("0:00", "Whisper produced no text — audio may be silent or too short.")]

        logger.info(f"Transcription complete: {len(segments)} segments")
        return segments

    except Exception as exc:
        logger.error(f"Transcription error: {exc}", exc_info=True)
        return [_sys("0:00", f"Transcription failed: {exc}")]


def _sys(time: str, message: str) -> dict:
    return {"speaker": "System", "time": time, "text": message}
