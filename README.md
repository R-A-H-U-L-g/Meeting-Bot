---
title: Meeting Bot
emoji: 🤖
colorFrom: indigo
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
---

# 🤖 Meeting Bot

A bot that joins Google Meet, Zoom, Teams and Webex meetings as a named participant,
records audio, transcribes with Whisper AI and extracts topics with Gemini AI (free).

## Features
- Joins meetings via link with a custom bot name
- Records audio only (no screen recording)
- Transcribes with OpenAI Whisper (runs locally, free)
- Extracts topics, decisions and action items with Gemini 1.5 Flash (free tier)

## Setup
Add `GEMINI_API_KEY` in Space Settings → Variables and Secrets.
Get a free key at https://makersuite.google.com/app/apikey
