import asyncio
import io
import re
from typing import Iterable, List

import edge_tts


PREFERRED_VOICES = {
    "English": {
        "Brian — Deep, warm storytelling": "en-US-BrianNeural",
        "Christopher — Serious history narrator": "en-US-ChristopherNeural",
        "Ryan — British mystery": "en-GB-RyanNeural",
        "Andrew — Modern Shorts narrator": "en-US-AndrewNeural",
        "Ava — Emotional female": "en-US-AvaNeural",
    },
    "Urdu": {
        "Asad — Deep male": "ur-PK-AsadNeural",
        "Uzma — Emotional female": "ur-PK-UzmaNeural",
    },
    "Arabic": {
        "Hamed — Documentary male": "ar-SA-HamedNeural",
        "Shakir — Dramatic male": "ar-EG-ShakirNeural",
    },
}


def sanitize_speech_text(text: str) -> str:
    """Strip symbols and control characters while preserving natural punctuation."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\u0000-\u0008\u000B\u000C\u000E-\u001F]", " ", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF]", " ", text)
    text = re.sub(r"[<>#@{}\[\]\\|~^_=*`]", " ", text)
    text = re.sub(r"[…]", "...", text)
    text = re.sub(r"[\"“”]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_text_at_boundaries(text: str, max_chars: int = 900) -> List[str]:
    """Split without breaking sentences, with a safe fallback for very long sentences."""
    text = sanitize_speech_text(text)
    if not text:
        return []

    parts = re.split(r"(?<=[.!?۔؟،])(?:\s+|\n+)", text)
    chunks = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(part) <= max_chars:
            chunks.append(part)
            continue
        for sub in re.findall(r".{1,%d}(?:\s+|$)" % max_chars, part, flags=re.DOTALL):
            sub = sub.strip()
            if sub:
                chunks.append(sub)
    return chunks


def estimate_duration(text: str) -> float:
    text = sanitize_speech_text(text)
    if not text:
        return 0.0
    words = len(re.findall(r"\S+", text))
    return words / 2.5


def preview_text(text: str) -> str:
    text = sanitize_speech_text(text)
    if not text:
        return ""
    words = re.findall(r"\S+", text)
    return " ".join(words[:20])


def join_mp3_bytes(parts: Iterable[bytes]) -> bytes:
    """Concatenate MP3 streams directly; edge-tts output is already MPEG MP3."""
    return b"".join(part for part in parts if part)


async def check_available_voices() -> dict:
    voices = await edge_tts.list_voices()
    return {voice["ShortName"]: voice for voice in voices}


async def synthesize_preview(text: str, voice: str, pitch: str, rate: str, volume: str) -> bytes:
    communicate = edge_tts.Communicate(
        text,
        voice,
        rate=rate,
        pitch=pitch,
        volume=volume,
    )
    output = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            output.write(chunk["data"])
    return output.getvalue()


async def synthesize_chunks(
    chunks: List[str],
    voice: str,
    pitch: str,
    rate: str,
    volume: str,
    progress=None,
) -> List[bytes]:
    output_parts = []
    total = len(chunks)
    for index, chunk in enumerate(chunks):
        last_error = None
        for attempt in range(3):
            try:
                output_parts.append(await synthesize_preview(chunk, voice, pitch, rate, volume))
                break
            except Exception as exc:
                last_error = exc
                if attempt < 2:
                    await asyncio.sleep(1.5 * (attempt + 1))
        else:
            raise RuntimeError(
                f"The service failed after 3 retries on section {index + 1} of {total}: {last_error}"
            )
        if progress:
            progress.progress(
                (index + 1) / total,
                text=f"Synthesizing section {index + 1} of {total}...",
            )
    return output_parts
