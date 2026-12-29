import asyncio
import io
import re
import os
import time
import unicodedata
from typing import Iterable, List

import edge_tts
import aiohttp
import requests
import streamlit as st
from edge_tts.exceptions import NoAudioReceived
from gtts import gTTS
from requests.auth import HTTPBasicAuth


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
            data = chunk.get("data")
            if data is not None:
                output.write(data)
    return output.getvalue()


async def synthesize_quran_preview(
    text: str,
    voice: str,
    pitch: str,
    rate: str,
    volume: str,
) -> tuple[bytes, bool]:
    try:
        return await synthesize_preview(text, voice, pitch, rate, volume), False
    except NoAudioReceived:
        raise
    except (
        aiohttp.ClientError,
        ConnectionError,
        OSError,
        TimeoutError,
        asyncio.TimeoutError,
    ):
        rate_value = int(rate.rstrip("%").replace("+", ""))
        gtts_text = unicodedata.normalize("NFC", text)
        gtts_text = "".join(
            character
            for character in gtts_text
            if unicodedata.category(character) not in {"Mn", "Mc"}
        )
        gtts_text = gtts_text.replace("\u0671", "\u0627")

        def generate_gtts_audio():
            output = io.BytesIO()
            gTTS(
                text=gtts_text,
                lang="ar",
                slow=rate_value <= -15,
            ).write_to_fp(output)
            return output.getvalue()

        return await asyncio.to_thread(generate_gtts_audio), True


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
QURAN_ENVIRONMENTS = {
    "production": {
        "auth": "https://oauth2.quran.foundation",
        "api": "https://apis.quran.foundation/content/api/v4",
    },
    "prelive": {
        "auth": "https://prelive-oauth2.quran.foundation",
        "api": "https://apis-prelive.quran.foundation/content/api/v4",
    },
}


def get_quran_config():
    try:
        secret_client_id = st.secrets.get("QF_CLIENT_ID")
        secret_client_secret = st.secrets.get("QF_CLIENT_SECRET")
        secret_env = st.secrets.get("QF_ENV")
    except FileNotFoundError:
        secret_client_id = None
        secret_client_secret = None
        secret_env = None

    secret_client_id = (
        str(secret_client_id).strip() if secret_client_id is not None else None
    )
    secret_client_secret = (
        str(secret_client_secret).strip() if secret_client_secret is not None else None
    )
    secret_env = str(secret_env).strip() if secret_env is not None else None

    client_id = secret_client_id or os.getenv("QF_CLIENT_ID")
    client_secret = secret_client_secret or os.getenv("QF_CLIENT_SECRET")
    env = secret_env or os.getenv("QF_ENV", "production")

    if not client_id or not client_secret:
        raise RuntimeError(
            "Quran Foundation credentials are missing. Configure QF_CLIENT_ID and "
            "QF_CLIENT_SECRET in environment variables or Streamlit secrets."
        )

    if env not in QURAN_ENVIRONMENTS:
        raise ValueError("QF_ENV must be 'production' or 'prelive'.")

    return (
        client_id,
        client_secret,
        QURAN_ENVIRONMENTS[env],
    )


@st.cache_data(ttl=3300, show_spinner=False)
def get_quran_token(client_id, client_secret, auth_url):
    scopes = ("content.quran.read content.audio.read", "content")
    last_error = None
    for scope in scopes:
        try:
            response = requests.post(
                f"{auth_url}/oauth2/token",
                auth=HTTPBasicAuth(client_id, client_secret),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "grant_type": "client_credentials",
                    "scope": scope,
                },
                timeout=30,
            )
        except requests.RequestException as exc:
            raise RuntimeError(
                "Quran API authentication connection failed."
            ) from exc
        if response.status_code == 400:
            try:
                error_type = response.json().get("error")
            except ValueError:
                error_type = None
            if error_type == "invalid_scope" and scope != "content":
                continue
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            last_error = exc
            continue
        data = response.json()
        if not data.get("access_token"):
            raise RuntimeError("Quran API token response did not contain an access token.")
        return data["access_token"]
    if last_error is not None:
        raise RuntimeError(
            "Quran API authentication failed. Check the Production Client ID, "
            "Client Secret, and environment pair in Developer Console."
        ) from last_error
    raise RuntimeError("Quran API authentication failed.")


def quran_request(endpoint, params=None):
    client_id, client_secret, urls = get_quran_config()

    for attempt in range(2):
        token = get_quran_token(
            client_id,
            client_secret,
            urls["auth"],
        )

        try:
            response = requests.get(
                f"{urls['api']}/{endpoint}",
                headers={
                    "x-auth-token": token,
                    "x-client-id": client_id,
                },
                params=params,
                timeout=30,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"Quran API connection failed: {exc}") from exc

        if response.status_code == 401 and attempt == 0:
            clear_token_cache = getattr(get_quran_token, "clear", None)
            if clear_token_cache is not None:
                clear_token_cache()
            continue

        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "120")
            raise RuntimeError(
                f"Quran API rate limit reached. Wait {retry_after} seconds before retrying."
            )
        if response.status_code in (500, 502, 503, 504) and attempt == 0:
            time.sleep(1.5)
            continue
        if response.status_code >= 400:
            try:
                error = response.json()
                error_type = error.get("type", "api_error")
                message = error.get("message", "")
            except ValueError:
                error_type = "api_error"
                message = response.text[:300]
            raise RuntimeError(
                f"Quran API request failed ({response.status_code}, {error_type}): {message}"
            )
        return response.json()

    raise RuntimeError("Quran API authentication failed.")


@st.cache_data(ttl=86400, show_spinner=False)
def get_quran_surahs():
    return quran_request(
        "chapters",
        {"language": "en"},
    )["chapters"]


@st.cache_data(ttl=86400, show_spinner=False)
def get_quran_reciters():
    return quran_request(
        "resources/recitations",
        {"language": "en"},
    )["recitations"]


@st.cache_data(ttl=3600, show_spinner=False)
def get_quran_verses(surah, start, end):
    verses = []
    page = 1
    while True:
        data = quran_request(
            "verses/by_range",
            {
                "from": f"{surah}:{start}",
                "to": f"{surah}:{end}",
                "fields": "text_uthmani",
                "words": "false",
                "per_page": 50,
                "page": page,
            },
        )
        verses.extend(data["verses"])
        pagination = data.get("pagination", {})
        if pagination.get("next_page") is None:
            break
        page = pagination["next_page"]
    return verses


@st.cache_data(ttl=3600, show_spinner=False)
def get_quran_surah_audio(reciter_id, surah):
    audio_by_verse = {}
    page = 1
    while True:
        data = quran_request(
            f"recitations/{reciter_id}/by_chapter/{surah}",
            {"per_page": 50, "page": page},
        )
        for audio_file in data.get("audio_files", []):
            audio_by_verse[audio_file["verse_key"]] = resolve_quran_audio_url(
                audio_file["url"]
            )
        pagination = data.get("pagination", {})
        if pagination.get("next_page") is None:
            break
        page = pagination["next_page"]
    return audio_by_verse


@st.cache_data(ttl=3600, show_spinner=False)
def get_quran_ayah_audio(reciter_id, surah, ayah):
    data = quran_request(
        f"recitations/{reciter_id}/by_ayah/{surah}:{ayah}"
    )

    audio_files = data["audio_files"]

    if not audio_files:
        return None

    return resolve_quran_audio_url(audio_files[0]["url"])


def resolve_quran_audio_url(url):
    if url.startswith("//"):
        return "https:" + url

    if url.startswith("https://"):
        return url

    if url.startswith("http://"):
        return "https://" + url[7:]

    return "https://verses.quran.foundation/" + url.lstrip("/")


def fetch_quran_audio_bytes(url):
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.content
