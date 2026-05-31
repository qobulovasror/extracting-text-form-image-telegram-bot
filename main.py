import asyncio
import html
import logging
import os
import re
import tempfile
import time
from collections import defaultdict, deque
from typing import Any, Awaitable, Callable

import cv2
import numpy as np
import pytesseract
from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction, ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("ocr-bot")

BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is not set")

RATE_LIMIT_REQUESTS = int(os.environ.get("RATE_LIMIT_REQUESTS", "3"))
RATE_LIMIT_WINDOW = int(os.environ.get("RATE_LIMIT_WINDOW", "60"))
TESSERACT_LANG = os.environ.get("TESSERACT_LANG", "eng")
MAX_OCR_OUTPUT_CHARS = 3500


CARD_CANDIDATE_RE = re.compile(r"(?:\d[ \-]?){15}\d")


def luhn_check(card_number: str) -> bool:
    """Validate a numeric string with the Luhn algorithm."""
    if not card_number.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(card_number)):
        d = ord(ch) - 48
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def find_valid_card(text: str) -> str | None:
    """Return the first 16-digit Luhn-valid card number found in text, or None."""
    for match in CARD_CANDIDATE_RE.finditer(text):
        digits = re.sub(r"\D", "", match.group(0))
        if len(digits) == 16 and luhn_check(digits):
            return digits
    return None


def decode_qr_codes_blocking(path: str) -> list[str]:
    """CPU-bound: detect and decode any QR codes in the image.

    Returns the list of non-empty payloads found. Tries multi-QR detection
    first, then falls back to single-QR detection.
    """
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        return []

    detector = cv2.QRCodeDetector()
    payloads: list[str] = []

    try:
        ok, decoded_info, _points, _straight = detector.detectAndDecodeMulti(img)
        if ok and decoded_info:
            payloads = [s for s in decoded_info if s]
    except cv2.error:
        logger.exception("QR detectAndDecodeMulti failed")

    if not payloads:
        try:
            data, _points, _straight = detector.detectAndDecode(img)
            if data:
                payloads = [data]
        except cv2.error:
            logger.exception("QR detectAndDecode failed")

    logger.info("QR decode found %d payload(s)", len(payloads))
    return payloads


def format_qr_reply(payloads: list[str]) -> str:
    """Build an HTML reply for one or more decoded QR payloads."""
    def block(s: str) -> str:
        truncated = s[:MAX_OCR_OUTPUT_CHARS]
        suffix = "\n…(truncated)" if len(s) > MAX_OCR_OUTPUT_CHARS else ""
        return f"<pre>{html.escape(truncated)}{suffix}</pre>"

    if len(payloads) == 1:
        return f"<b>📷 QR code:</b>\n{block(payloads[0])}"

    parts = [f"<b>📷 QR codes ({len(payloads)}):</b>"]
    for i, payload in enumerate(payloads, 1):
        parts.append(f"<b>{i}.</b>\n{block(payload)}")
    return "\n".join(parts)


def preprocess_variants(path: str) -> list[tuple[str, np.ndarray]]:
    """Build several preprocessed views of the image so OCR can pick the best."""
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("OpenCV failed to read the image")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    h, w = gray.shape
    max_side = max(h, w)
    if max_side < 1200:
        scale = 1200 / max_side
        gray = cv2.resize(
            gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC
        )

    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    _, otsu = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    return [("gray", gray), ("otsu", otsu)]


def _run_tesseract(img: np.ndarray, psm: int) -> str:
    config = f"--oem 3 --psm {psm}"
    return pytesseract.image_to_string(img, lang=TESSERACT_LANG, config=config).strip()


def process_image_blocking(path: str) -> str:
    """CPU-bound: try multiple preprocessing/PSM combos and return the best text."""
    variants = preprocess_variants(path)

    candidates: list[str] = []
    for label, img in variants:
        try:
            text = _run_tesseract(img, psm=6)
        except Exception:
            logger.exception("OCR failed: variant=%s psm=6", label)
            continue
        logger.info(
            "OCR variant=%s psm=6 lang=%s chars=%d", label, TESSERACT_LANG, len(text)
        )
        if find_valid_card(text):
            return text
        if text:
            candidates.append(text)

    best_so_far = max((len(c) for c in candidates), default=0)
    if best_so_far < 10:
        try:
            sparse = _run_tesseract(variants[0][1], psm=11)
            logger.info("OCR fallback psm=11 chars=%d", len(sparse))
            if find_valid_card(sparse):
                return sparse
            if sparse:
                candidates.append(sparse)
        except Exception:
            logger.exception("OCR fallback failed")

    return max(candidates, key=len, default="")


class RateLimitMiddleware(BaseMiddleware):
    """Per-user sliding-window rate limit applied only to photo messages."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self._requests: dict[int, deque[float]] = defaultdict(deque)
        self._notified: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, Message) or not event.photo or not event.from_user:
            return await handler(event, data)

        user_id = event.from_user.id
        now = time.monotonic()
        bucket = self._requests[user_id]

        while bucket and now - bucket[0] > self.window:
            bucket.popleft()

        if len(bucket) >= self.limit:
            retry_in = max(1, int(self.window - (now - bucket[0])))
            last_notice = self._notified.get(user_id, 0.0)
            if now - last_notice > 5:
                self._notified[user_id] = now
                await event.reply(
                    f"⛔ Rate limit reached: {self.limit} images per "
                    f"{self.window}s. Try again in ~{retry_in}s."
                )
            return None

        bucket.append(now)
        return await handler(event, data)


dp = Dispatcher()
dp.message.middleware(RateLimitMiddleware(RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW))


@dp.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(
        "👋 Send me a photo and I'll extract its text.\n\n"
        "📷 If the image contains a <b>QR code</b>, I'll decode it and return "
        "its content (URLs, Wi-Fi, plain text, …).\n"
        "💳 If the image contains a 16-digit bank card number, I'll return "
        "<b>only</b> the card number (validated with the Luhn algorithm).\n\n"
        f"Limit: {RATE_LIMIT_REQUESTS} images per {RATE_LIMIT_WINDOW}s."
    )


@dp.message(F.photo)
async def on_photo(message: Message, bot: Bot) -> None:
    status_msg = await message.reply("Processing image... ⏳")
    await bot.send_chat_action(message.chat.id, ChatAction.TYPING)

    photo = message.photo[-1]
    tmp_path: str | None = None

    try:
        with tempfile.NamedTemporaryFile(
            suffix=".jpg", delete=False, dir="/tmp"
        ) as tmp:
            tmp_path = tmp.name

        await bot.download(photo, destination=tmp_path)
        size = os.path.getsize(tmp_path) if os.path.exists(tmp_path) else 0
        logger.info("Downloaded photo from user %s: %d bytes", message.from_user.id, size)
        if size == 0:
            raise ValueError("Downloaded image is empty")

        qr_payloads = await asyncio.to_thread(decode_qr_codes_blocking, tmp_path)
        if qr_payloads:
            await status_msg.edit_text(format_qr_reply(qr_payloads))
            return

        text = await asyncio.to_thread(process_image_blocking, tmp_path)
        logger.info("Final OCR text length=%d for user %s", len(text), message.from_user.id)

        card = find_valid_card(text) if text else None
        if card:
            reply = f"<code>{card}</code>"
        elif text:
            truncated = text[:MAX_OCR_OUTPUT_CHARS]
            suffix = "\n\n…(truncated)" if len(text) > MAX_OCR_OUTPUT_CHARS else ""
            reply = f"<b>Extracted text:</b>\n<pre>{truncated}</pre>{suffix}"
        else:
            reply = "⚠️ No text could be extracted from this image."

        await status_msg.edit_text(reply)

    except Exception:
        logger.exception("Failed to process image from user %s", message.from_user.id)
        try:
            await status_msg.edit_text(
                "❌ Sorry, something went wrong while processing the image."
            )
        except Exception:
            pass

    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                logger.warning("Could not remove temp file %s", tmp_path)


@dp.message(F.text)
async def on_text(message: Message) -> None:
    await message.answer("📷 Please send a photo to extract text from it.")


async def notify_pending_users(bot: Bot) -> None:
    """Drain updates queued during downtime, ping each unique sender once, drop the rest."""
    try:
        updates = await bot.get_updates(timeout=0, limit=100)
    except Exception:
        logger.exception("Failed to fetch pending updates on startup")
        return

    if not updates:
        logger.info("No pending updates from downtime")
        return

    user_ids: set[int] = set()
    for u in updates:
        msg = u.message or u.edited_message
        if msg and msg.from_user and not msg.from_user.is_bot:
            user_ids.add(msg.from_user.id)

    logger.info(
        "Pending updates: %d from %d unique users", len(updates), len(user_ids)
    )

    for uid in user_ids:
        try:
            await bot.send_message(
                uid,
                "🔄 The bot was offline for a moment and is back online now.\n"
                "Your previous message was not processed — please send it again.",
            )
        except Exception:
            logger.warning("Could not notify user %s about restart", uid)

    try:
        await bot.get_updates(offset=updates[-1].update_id + 1, timeout=0, limit=1)
    except Exception:
        logger.exception("Failed to advance update offset after notifying users")


async def main() -> None:
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    logger.info("Bot starting...")
    try:
        await notify_pending_users(bot)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
