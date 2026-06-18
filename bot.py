"""
bot.py — Meeting Bot (Playwright)
Launches a headless Chromium browser on a virtual display,
joins the meeting with a custom name, and records audio via FFmpeg.
"""

import asyncio
import logging
import os
import subprocess
import time

from playwright.async_api import async_playwright

logger = logging.getLogger(__name__)


class MeetingBot:
    """Joins a video meeting and records its audio."""

    DISPLAY = ":99"
    MAX_DURATION = 7200   # 2 hours hard ceiling

    def __init__(self, meeting_url: str, bot_name: str, duration_minutes: int = 60):
        self.meeting_url  = meeting_url
        self.bot_name     = bot_name
        self.duration     = min(duration_minutes * 60, self.MAX_DURATION)
        self.audio_file   = f"/tmp/meeting_{int(time.time())}.wav"

    # ── Public API ────────────────────────────────────────────────────────────

    def join_and_record(self, on_status=None, stop_check=None) -> str:
        """
        Blocking call that joins the meeting, records audio, and returns
        the path to the recorded WAV file when the meeting ends.
        """
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            return loop.run_until_complete(self._run(on_status, stop_check))
        finally:
            loop.close()

    # ── Internal ──────────────────────────────────────────────────────────────

    async def _run(self, on_status, stop_check) -> str:
        self._log(on_status, "Starting virtual display (Xvfb)…")
        xvfb_proc = self._start_xvfb()
        await asyncio.sleep(1.5)

        self._log(on_status, "Starting virtual audio (PulseAudio)…")
        self._setup_pulseaudio()
        await asyncio.sleep(1.5)

        self._log(on_status, "Starting audio recorder (FFmpeg)…")
        ffmpeg_proc = self._start_ffmpeg()
        await asyncio.sleep(1)

        try:
            await self._browser_session(on_status, stop_check)
        finally:
            self._stop(ffmpeg_proc, xvfb_proc)

        return self.audio_file

    async def _browser_session(self, on_status, stop_check):
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=False,
                args=self._browser_args(),
            )
            ctx  = await browser.new_context(
                permissions=["microphone", "camera"],
                ignore_https_errors=True,
            )
            page = await ctx.new_page()
            page.set_default_timeout(15_000)

            self._log(on_status, f"Opening {self.meeting_url} …")
            await page.goto(self.meeting_url, wait_until="domcontentloaded")
            await asyncio.sleep(2)

            # ── Platform dispatch ─────────────────────────────────────────
            url = self.meeting_url.lower()
            if "meet.google.com" in url:
                await self._join_google_meet(page, on_status)
            elif "zoom.us" in url:
                await self._join_zoom(page, on_status)
            elif "teams.microsoft.com" in url:
                await self._join_teams(page, on_status)
            elif "webex.com" in url:
                await self._join_webex(page, on_status)
            else:
                await self._join_generic(page, on_status)

            self._log(on_status, f'✅ "{self.bot_name}" is in the meeting — recording audio…')

            # ── Stay in meeting ───────────────────────────────────────────
            elapsed = 0
            interval = 5
            while elapsed < self.duration:
                await asyncio.sleep(interval)
                elapsed += interval

                if stop_check and stop_check():
                    self._log(on_status, "Stop requested — leaving meeting…")
                    break

                # Check the tab is still alive
                try:
                    await page.evaluate("1")
                except Exception:
                    self._log(on_status, "Meeting tab closed — stopping.")
                    break

            await browser.close()

    # ── Platform Join Flows ───────────────────────────────────────────────────

    async def _join_google_meet(self, page, on_status):
        self._log(on_status, "Google Meet — handling join flow…")
        try:
            # Dismiss cookie banner
            for label in ["Accept all", "Accept All", "I agree"]:
                try:
                    await page.click(f'button:has-text("{label}")', timeout=3000)
                    await asyncio.sleep(0.8)
                    break
                except Exception:
                    pass

            # Enter bot name
            name_selectors = [
                'input[placeholder="Your name"]',
                'input[aria-label="Your name"]',
                'input[type="text"]',
            ]
            for sel in name_selectors:
                try:
                    el = await page.wait_for_selector(sel, timeout=8000)
                    await el.triple_click()
                    await el.fill(self.bot_name)
                    self._log(on_status, f'Set name → "{self.bot_name}"')
                    break
                except Exception:
                    continue

            await asyncio.sleep(1)

            # Click join
            for label in ["Join now", "Ask to join", "Join"]:
                try:
                    await page.click(f'button:has-text("{label}")', timeout=5000)
                    self._log(on_status, f'Clicked "{label}"')
                    await asyncio.sleep(2)
                    return
                except Exception:
                    continue

        except Exception as exc:
            self._log(on_status, f"Google Meet error: {exc}")

    async def _join_zoom(self, page, on_status):
        self._log(on_status, "Zoom — handling join flow…")
        try:
            # Force web client URL
            if "/j/" in self.meeting_url and "/wc/" not in self.meeting_url:
                mid = self.meeting_url.split("/j/")[1].split("?")[0]
                web_url = f"https://zoom.us/wc/{mid}/join"
                await page.goto(web_url, wait_until="domcontentloaded")
                await asyncio.sleep(2)

            el = await page.wait_for_selector("input#inputname", timeout=10000)
            await el.fill(self.bot_name)
            await page.click("button#joinBtn")
            self._log(on_status, "Joined Zoom ✅")
        except Exception as exc:
            self._log(on_status, f"Zoom error: {exc}")

    async def _join_teams(self, page, on_status):
        self._log(on_status, "Teams — handling join flow…")
        try:
            el = await page.wait_for_selector(
                '[data-tid="prejoin-display-name-input"]', timeout=12000
            )
            await el.fill(self.bot_name)
            await page.click('[data-tid="prejoin-join-button"]')
            self._log(on_status, "Joined Teams ✅")
        except Exception as exc:
            self._log(on_status, f"Teams error: {exc}")

    async def _join_webex(self, page, on_status):
        self._log(on_status, "Webex — handling join flow…")
        try:
            el = await page.wait_for_selector('input[name="name"]', timeout=10000)
            await el.fill(self.bot_name)
            await page.click('button:has-text("Next")', timeout=5000)
            await asyncio.sleep(1)
            await page.click('button:has-text("Join meeting")', timeout=8000)
            self._log(on_status, "Joined Webex ✅")
        except Exception as exc:
            self._log(on_status, f"Webex error: {exc}")

    async def _join_generic(self, page, on_status):
        self._log(on_status, "Unknown platform — trying generic join…")
        try:
            for sel in ['input[placeholder*="name" i]', 'input[type="text"]']:
                try:
                    el = await page.wait_for_selector(sel, timeout=5000)
                    await el.fill(self.bot_name)
                    break
                except Exception:
                    pass
            for label in ["Join", "Enter", "Start"]:
                try:
                    await page.click(f'button:has-text("{label}")', timeout=5000)
                    break
                except Exception:
                    pass
        except Exception as exc:
            self._log(on_status, f"Generic join error: {exc}")

    # ── System Helpers ────────────────────────────────────────────────────────

    def _browser_args(self):
        return [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            "--allow-running-insecure-content",
            "--disable-web-security",
            "--autoplay-policy=no-user-gesture-required",
            f"--display={self.DISPLAY}",
        ]

    def _start_xvfb(self):
        try:
            proc = subprocess.Popen(
                ["Xvfb", self.DISPLAY, "-screen", "0", "1280x720x24", "-ac"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            os.environ["DISPLAY"] = self.DISPLAY
            return proc
        except Exception as exc:
            logger.warning(f"Xvfb failed: {exc}")
            return None

    def _setup_pulseaudio(self):
        cmds = [
            ["pulseaudio", "--start", "--log-target=null"],
            ["pactl", "load-module", "module-null-sink",
             "sink_name=virtual_speaker",
             "sink_properties=device.description=MeetingBotSink"],
            ["pactl", "set-default-sink", "virtual_speaker"],
        ]
        for cmd in cmds:
            try:
                subprocess.run(cmd, capture_output=True, timeout=6)
            except Exception as exc:
                logger.warning(f"PulseAudio cmd {cmd[0]} failed: {exc}")

    def _start_ffmpeg(self):
        try:
            proc = subprocess.Popen(
                [
                    "ffmpeg", "-y",
                    "-f", "pulse",
                    "-i", "virtual_speaker.monitor",
                    "-acodec", "pcm_s16le",
                    "-ar", "16000",
                    "-ac", "1",
                    self.audio_file,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return proc
        except Exception as exc:
            logger.warning(f"FFmpeg failed: {exc}")
            return None

    def _stop(self, ffmpeg_proc, xvfb_proc):
        for proc in (ffmpeg_proc, xvfb_proc):
            if proc:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass

    def _log(self, callback, message):
        logger.info(f"[Bot] {message}")
        if callback:
            try:
                callback(message)
            except Exception:
                pass
