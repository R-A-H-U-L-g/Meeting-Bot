"""
app.py — Meeting Bot Flask Server
Hugging Face Spaces version — runs on port 7860
"""

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from datetime import datetime
from dotenv import load_dotenv
import threading
import asyncio
import logging
import base64
import uuid
import os

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

app  = Flask(__name__, template_folder=".")
CORS(app, origins="*")
jobs = {}


# ── Pages ──────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


# ── Test Join ──────────────────────────────────────────────────────────────────

@app.route("/api/test-join", methods=["POST"])
def api_test_join():
    data        = request.get_json() or {}
    meeting_url = data.get("meeting_url", "").strip()
    bot_name    = data.get("bot_name", "Test Bot").strip()

    if not meeting_url:
        return jsonify({"error": "meeting_url is required"}), 400

    job_id = str(uuid.uuid4())[:8].upper()
    jobs[job_id] = _new_job(job_id, meeting_url, bot_name)

    threading.Thread(
        target=_run_test_join,
        args=(job_id, meeting_url, bot_name),
        daemon=True,
    ).start()

    return jsonify({"job_id": job_id})


# ── Full Join ──────────────────────────────────────────────────────────────────

@app.route("/api/join", methods=["POST"])
def api_join():
    data        = request.get_json() or {}
    meeting_url = data.get("meeting_url", "").strip()
    bot_name    = data.get("bot_name", "Note Taker").strip()
    duration    = int(data.get("duration", 60))

    if not meeting_url:
        return jsonify({"error": "meeting_url is required"}), 400

    job_id = str(uuid.uuid4())[:8].upper()
    jobs[job_id] = _new_job(job_id, meeting_url, bot_name)

    threading.Thread(
        target=_run_full_job,
        args=(job_id, meeting_url, bot_name, duration),
        daemon=True,
    ).start()

    return jsonify({"job_id": job_id})


# ── Status ─────────────────────────────────────────────────────────────────────

@app.route("/api/status/<job_id>")
def api_status(job_id):
    job = jobs.get(job_id.upper())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


@app.route("/api/stop/<job_id>", methods=["POST"])
def api_stop(job_id):
    job = jobs.get(job_id.upper())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    job["stop_requested"] = True
    return jsonify({"status": "stop_requested"})


@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "port": os.environ.get("PORT", 7860)})


# ── Test Join Logic ────────────────────────────────────────────────────────────

def _run_test_join(job_id, meeting_url, bot_name):
    try:
        _update(job_id, "testing", "Launching Chromium browser…", 10)
        _log(job_id, "Starting virtual display (Xvfb)…")
        _start_xvfb()

        _update(job_id, "testing", "Navigating to meeting URL…", 30)
        _log(job_id, f"Opening {meeting_url} …")

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(_test_browser(job_id, meeting_url, bot_name))
        loop.close()

    except Exception as exc:
        logger.error(f"Test join [{job_id}]: {exc}", exc_info=True)
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"]  = str(exc)


async def _test_browser(job_id, meeting_url, bot_name):
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
            ],
        )
        page = await browser.new_page(viewport={"width": 1280, "height": 720})

        try:
            # 1. Load page
            await page.goto(meeting_url, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(3000)

            title = await page.title()
            _log(job_id, f'Page loaded: "{title}"')
            _update(job_id, "testing", "Page loaded — taking screenshot…", 50)

            shot1 = await page.screenshot(type="jpeg", quality=80)
            jobs[job_id]["screenshots"] = [base64.b64encode(shot1).decode()]
            _log(job_id, "✅ Screenshot 1 captured")

            # 2. Dismiss cookie banners
            for label in ["Accept all", "Accept All", "I agree", "Agree"]:
                try:
                    await page.click(f'button:has-text("{label}")', timeout=2000)
                    await page.wait_for_timeout(800)
                    break
                except Exception:
                    pass

            # 3. Find and fill name field
            _update(job_id, "testing", f'Filling bot name "{bot_name}"…', 65)
            name_filled = False

            for sel in [
                'input[placeholder="Your name"]',
                'input[aria-label="Your name"]',
                'input[placeholder*="name" i]',
                '[data-tid="prejoin-display-name-input"]',
                'input#inputname',
                'input[type="text"]',
            ]:
                try:
                    el = await page.wait_for_selector(sel, timeout=5000)
                    await el.triple_click()
                    await el.fill(bot_name)
                    name_filled = True
                    _log(job_id, f'✅ Name field found → filled with "{bot_name}"')
                    await page.wait_for_timeout(1500)
                    break
                except Exception:
                    continue

            # 4. Screenshot after name fill
            _update(job_id, "testing", "Capturing proof screenshot…", 85)
            shot2 = await page.screenshot(type="jpeg", quality=80)
            jobs[job_id]["screenshots"].append(base64.b64encode(shot2).decode())
            _log(job_id, "✅ Screenshot 2 captured")

            # 5. Result
            if name_filled:
                _update(job_id, "test_success",
                        f'✅ SUCCESS — Bot can join as "{bot_name}"', 100)
                _log(job_id, "✅ TEST PASSED — Bot is ready to join real meetings!")
            else:
                _update(job_id, "test_partial",
                        "⚠️ Page loaded but name field not found", 100)
                _log(job_id, "⚠️ Page loaded but name input not detected — try a direct join link")

        except Exception as exc:
            _log(job_id, f"Browser error: {exc}")
            try:
                err_shot = await page.screenshot(type="jpeg", quality=60)
                jobs[job_id].setdefault("screenshots", []).append(
                    base64.b64encode(err_shot).decode()
                )
            except Exception:
                pass
            _update(job_id, "test_failed", f"❌ Failed: {exc}", 100)

        finally:
            await browser.close()


# ── Full Job Logic ─────────────────────────────────────────────────────────────

def _run_full_job(job_id, meeting_url, bot_name, duration):
    try:
        from bot         import MeetingBot
        from transcriber import transcribe_audio
        from analyzer    import analyze_transcript

        _update(job_id, "joining", f'Bot "{bot_name}" joining…', 10)
        _log(job_id, f"Connecting to {meeting_url}")

        bot = MeetingBot(meeting_url, bot_name, duration)
        audio_file = bot.join_and_record(
            on_status  = lambda msg: _log(job_id, msg),
            stop_check = lambda: jobs.get(job_id, {}).get("stop_requested", False),
        )
        _log(job_id, f"Meeting ended → audio: {audio_file}")

        _update(job_id, "transcribing", "Transcribing with Whisper…", 50)
        segments = transcribe_audio(audio_file)
        jobs[job_id]["transcript"] = segments
        _log(job_id, f"Transcription done — {len(segments)} segments")

        _update(job_id, "analyzing", "Analysing with Gemini AI…", 80)
        analysis = analyze_transcript(segments)
        jobs[job_id]["analysis"] = analysis
        _log(job_id, "Gemini analysis complete ✅")

        _update(job_id, "done", "Complete ✅", 100)

    except Exception as exc:
        logger.error(f"Full job [{job_id}]: {exc}", exc_info=True)
        jobs[job_id]["status"] = "error"
        jobs[job_id]["error"]  = str(exc)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _new_job(job_id, meeting_url, bot_name):
    return {
        "id":             job_id,
        "status":         "starting",
        "step":           "Initialising…",
        "progress":       0,
        "bot_name":       bot_name,
        "meeting_url":    meeting_url,
        "transcript":     [],
        "analysis":       None,
        "screenshots":    [],
        "error":          None,
        "stop_requested": False,
        "created_at":     datetime.now().isoformat(),
        "logs":           [],
    }


def _log(job_id, message):
    if job_id in jobs:
        jobs[job_id]["logs"].append({
            "time":    datetime.now().strftime("%H:%M:%S"),
            "message": message,
        })
    logger.info(f"[{job_id}] {message}")


def _update(job_id, status, step, progress):
    if job_id in jobs:
        jobs[job_id].update({"status": status, "step": step, "progress": progress})


def _start_xvfb():
    import subprocess, time
    try:
        subprocess.Popen(
            ["Xvfb", ":99", "-screen", "0", "1280x720x24", "-ac"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        os.environ["DISPLAY"] = ":99"
        time.sleep(1)
    except Exception as exc:
        logger.warning(f"Xvfb: {exc}")


# ── Start ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 7860))
    print(f"\n🤖  Meeting Bot → http://0.0.0.0:{port}\n")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
