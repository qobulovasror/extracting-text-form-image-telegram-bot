<div align="center">

# 🖼️ → 📝 &nbsp; img-to-text

### A production-ready Telegram OCR bot that turns images into text — with smart bank-card detection.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![aiogram](https://img.shields.io/badge/aiogram-3.13-2CA5E0?style=for-the-badge&logo=telegram&logoColor=white)](https://docs.aiogram.dev/)
[![Tesseract](https://img.shields.io/badge/Tesseract-OCR-4B8BBE?style=for-the-badge)](https://github.com/tesseract-ocr/tesseract)
[![OpenCV](https://img.shields.io/badge/OpenCV-4.10-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)](https://opencv.org/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)](#-license)

</div>

---

## ✨ Overview

**img-to-text** is an asynchronous Telegram bot that extracts text from any photo a user sends. It runs Tesseract OCR through a multi-stage OpenCV preprocessing pipeline and falls back through several PSM (Page Segmentation Mode) configurations to maximise accuracy.

It also features a **dedicated bank-card detection mode**: when a 16-digit card number is recognized in the image, the bot validates it with the **Luhn algorithm** and returns *only* the card number — making it ideal for fintech assistants and quick "scan-my-card" workflows.

> 🚫 **No ads. No mandatory channel subscriptions. No paywalls.**
> Just send a photo and get the text back. The bot will never force you to join a channel, watch a sponsored message, or share your data — the only thing it does is OCR.

---

## 🎯 Why this bot?

Most public OCR bots on Telegram come bundled with **forced channel subscriptions**, **sponsored messages**, **rate-limit walls that push you to a "premium" tier**, or trackers that quietly hoard your images. This one does **none of that**.

- ❌ No "join our channel to continue" gates.
- ❌ No ads injected into your replies.
- ❌ No premium tier — every user gets the same fair rate limit.
- ❌ No analytics, telemetry, or third-party SDKs.
- ✅ Self-host it, read every line of code, change anything you want.

The entire bot is **one Python file** (~250 lines). What you see is what runs.

---

## 🚀 Features

| | |
| --- | --- |
| 📷 **Image → Text OCR** | High-accuracy text extraction from any photo. |
| 💳 **Smart card detection** | 16-digit numbers validated with the Luhn algorithm. |
| 🌍 **Multilingual** | English, Russian, or any combo (`eng+rus`, `eng+uzb`, …). |
| 🚫 **Zero ads** | No sponsored messages, no banners, no promo links — ever. |
| 🔓 **No forced subscriptions** | The bot never asks you to join a channel or group to use it. |
| 🔁 **Graceful restart handling** | After downtime, queued messages are dropped and each affected user gets a single "I'm back, please resend" notice — no message floods. |
| ⚡ **Async & non-blocking** | CPU-bound OCR runs in a thread pool — the event loop stays free. |
| 🛡️ **Per-user rate limiting** | Sliding-window middleware prevents abuse. |
| 🧹 **Auto cleanup** | Temporary image files are always removed (even on failure). |
| 🐳 **Dockerized** | One-command deployment with `docker compose`. |
| 📊 **Structured logging** | Per-stage OCR diagnostics for easy debugging. |
| 🔒 **Hardened container** | Runs as a non-root user (`uid 1000`). |

---

## 🧠 How it works

```mermaid
flowchart LR
    A[📱 User sends photo] --> B[aiogram Dispatcher]
    B --> C{Rate-limit<br/>middleware}
    C -- ⛔ over limit --> X[Reply: try later]
    C -- ✅ allowed --> D[Download to /tmp]
    D --> E[OpenCV preprocess<br/>gray + Otsu + upscale]
    E --> F[Tesseract OCR<br/>PSM 6, fallback PSM 11]
    F --> G{16-digit Luhn<br/>match?}
    G -- yes --> H[Reply: card number only]
    G -- no  --> I[Reply: extracted text]
    H --> Z[🧹 Delete temp file]
    I --> Z
```

### The OCR pipeline in detail

1. **Download** the highest-resolution photo variant from Telegram.
2. **Preprocess** with OpenCV:
   - Convert to grayscale.
   - Upscale to ≥ 1200 px on the longest side (cubic interpolation).
   - Gaussian blur + **Otsu binarization** for clean thresholding.
3. **OCR pass 1** — Tesseract with `--psm 6` on each preprocessed variant.
4. **Card check** — if any pass yields a Luhn-valid 16-digit number, return it immediately.
5. **OCR pass 2** — fallback to `--psm 11` (sparse text) if results were too short.
6. **Pick winner** — return the longest text candidate.
7. **Reply** — either the card number (in `<code>` block) or the full extracted text (truncated at 3500 chars).

---

## 🏁 Quickstart

### 1. Get a Telegram bot token

Talk to [@BotFather](https://t.me/BotFather) on Telegram → `/newbot` → copy the token.

### 2. Clone & configure

```bash
git clone https://github.com/qobulovasror/extracting-text-form-image-telegram-bot
cd img-to-text
cp .env.example .env
# Edit .env and paste your BOT_TOKEN
```

### 3. Run with Docker (recommended)

```bash
docker compose up -d --build
```

That's it — your bot is live. View logs:

```bash
docker compose logs -f bot
```

### 4. Or run locally

```bash
# System deps (Debian/Ubuntu)
sudo apt-get install tesseract-ocr tesseract-ocr-rus libtesseract-dev

# Python deps
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Run
export $(cat .env | xargs)
python main.py
```

---

## ⚙️ Configuration

All configuration lives in environment variables (see `.env.example`):

| Variable | Default | Description |
| --- | --- | --- |
| `BOT_TOKEN` | *(required)* | Your Telegram bot token from BotFather. |
| `RATE_LIMIT_REQUESTS` | `3` | Max photo messages allowed per window, **per user**. |
| `RATE_LIMIT_WINDOW` | `60` | Sliding window length in **seconds**. |
| `TESSERACT_LANG` | `eng` | Tesseract language code(s). Combine with `+`, e.g. `eng+rus`. |

> 💡 **Adding more languages?** Update the `Dockerfile` to install the matching `tesseract-ocr-<lang>` package, then set `TESSERACT_LANG` accordingly.

---

## 🗂️ Project structure

```
img-to-text/
├── main.py              # Bot entrypoint, handlers, OCR pipeline, middleware
├── requirements.txt     # Python dependencies (pinned)
├── Dockerfile           # Slim Python 3.12 + Tesseract + non-root user
├── docker-compose.yml   # One-command deployment with log rotation
├── .env.example         # Template for environment variables
└── README.md            # You are here
```

### Key components inside `main.py`

| Symbol | Role |
| --- | --- |
| `luhn_check()` | Validates a numeric string with the Luhn checksum. |
| `find_valid_card()` | Regex-scans text for a 16-digit Luhn-valid number. |
| `preprocess_variants()` | Builds gray + Otsu OpenCV variants for OCR. |
| `process_image_blocking()` | Multi-PSM, multi-variant OCR with smart fallback. |
| `RateLimitMiddleware` | Per-user sliding-window limiter for photo messages. |
| `on_photo()` | Main handler — orchestrates download → OCR → reply. |
| `notify_pending_users()` | On startup, drops downtime backlog and notifies each affected user once. |

---

## 🐳 Docker details

- **Base image:** `python:3.12-slim` (~50 MB before deps).
- **Image size:** ~500 MB after Tesseract + OpenCV + language packs.
- **User:** non-root `botuser` (uid 1000).
- **Restart policy:** `unless-stopped` — survives reboots.
- **Logging:** JSON driver, 10 MB × 3 file rotation (no disk-fill surprises).

Useful commands:

```bash
docker compose up -d --build      # Build & start
docker compose logs -f bot        # Follow logs
docker compose restart bot        # Restart after .env change
docker compose down               # Stop & remove
```

---

## 🧪 Testing the bot

Send a photo of:

| What to test | Expected reply |
| --- | --- |
| 📄 A printed page | The full extracted text in a `<pre>` block. |
| 💳 A credit card | Just the 16-digit number, formatted as inline code. |
| 🌫️ A blurry photo | OCR's best effort — usually still readable. |
| 🚫 An empty/blank image | "⚠️ No text could be extracted from this image." |
| 📸 4 photos in 60 s | The 4th one gets the rate-limit warning. |

---

## 🛠️ Troubleshooting

<details>
<summary><b>The bot starts but doesn't respond</b></summary>

- Check `docker compose logs -f bot` for errors.
- Ensure `BOT_TOKEN` is set correctly (no extra spaces or quotes).
- Make sure no other instance of the bot is polling with the same token.
</details>

<details>
<summary><b>OCR quality is poor</b></summary>

- Set the right `TESSERACT_LANG` — wrong language ⇒ garbage output.
- Try better-lit, higher-resolution photos (≥ 1200 px on the long side helps a lot).
- For non-Latin scripts, install the matching Tesseract language pack in the Dockerfile.
</details>

<details>
<summary><b><code>BOT_TOKEN environment variable is not set</code></b></summary>

- Confirm `.env` exists and contains `BOT_TOKEN=...`.
- If using `docker compose`, the `env_file` directive loads it automatically. For local runs, `export` the variable manually.
</details>

<details>
<summary><b>Rate-limit triggers too aggressively</b></summary>

- Tune `RATE_LIMIT_REQUESTS` and `RATE_LIMIT_WINDOW` in `.env`, then `docker compose restart bot`.
</details>

---

## 🗺️ Roadmap

- [ ] Inline-mode support (OCR images shared from any chat)
- [ ] Optional cloud OCR backend (e.g. Google Vision) as a fallback
- [ ] PDF input support (multi-page extraction)
- [ ] Webhook deployment mode (instead of long polling)
- [ ] Prometheus metrics endpoint
- [ ] Per-chat language auto-detection

Contributions welcome — open a PR or issue!

---

## 🤝 Contributing

1. Fork the repo and create your feature branch: `git checkout -b feat/amazing-thing`
2. Run the bot locally and verify your change end-to-end with a real photo.
3. Keep the style consistent with `main.py` — type hints, structured logging, no blocking calls in coroutines.
4. Submit a pull request with a clear description.

---

## 📄 License

Released under the **MIT License**. Use it, fork it, ship it. ✨

---

<div align="center">

**Built with ❤️ using [aiogram](https://docs.aiogram.dev/), [Tesseract](https://github.com/tesseract-ocr/tesseract), and [OpenCV](https://opencv.org/).**

</div>
