import asyncio
import html
import io
import json
import os
import re
import unicodedata
from pathlib import Path

import streamlit as st

from presets import PRESETS
from theme import (
    DEFAULT_THEME,
    apply_theme,
    export_theme,
    import_theme,
    load_theme,
    merge_theme,
    reset_theme,
    save_theme,
)
from tts_engine import (
    PREFERRED_VOICES,
    check_available_voices,
    estimate_duration,
    join_mp3_bytes,
    preview_text,
    sanitize_speech_text,
    split_text_at_boundaries,
    synthesize_chunks,
    synthesize_preview,
    synthesize_quran_preview,
    get_quran_surahs,
    get_quran_reciters,
    get_quran_verses,
    get_quran_surah_audio,
    fetch_quran_audio_bytes,
)
import streamlit.components.v1 as components

st.set_page_config(
    page_title="Soni Free Voice Studio - AI Voiceover & Quran Recitation",
    page_icon="🎙️",
    layout="wide",
)

# --- SAFE SEO, SEARCH CONSOLE & GOOGLE ANALYTICS CODE ---
try:
    components.html(
        """
        <script>
            try {
                const head = window.parent.document.head;
                
                // 1. Meta Description
                let desc = window.parent.document.querySelector('meta[name="description"]');
                if (!desc) {
                    desc = window.parent.document.createElement('meta');
                    desc.name = "description";
                    head.appendChild(desc);
                }
                desc.content = "Create free, natural AI voiceovers up to 10 hours in Urdu, English, and Arabic. Download MP3s, SRT subtitles, and explore Quran recitation online.";

                // 2. Google Search Console Verification Tag
                let gsc = window.parent.document.querySelector('meta[name="google-site-verification"]');
                if (!gsc) {
                    gsc = window.parent.document.createElement('meta');
                    gsc.name = "google-site-verification";
                    gsc.content = "BFh3zvYRSC2wLtX-wVoGmDzWZfSh5gRXDUvck_hFDXs";
                    head.appendChild(gsc);
                }

                // 3. Google Analytics (GA4)
                if (!window.parent.document.querySelector('script[src*="googletagmanager.com"]')) {
                    const gaScript = window.parent.document.createElement('script');
                    gaScript.async = true;
                    gaScript.src = "https://www.googletagmanager.com" + "/gtag/js?id=G-S208VXLZWX";
                    head.appendChild(gaScript);

                    const gaConfig = window.parent.document.createElement('script');
                    gaConfig.innerHTML = `
                        window.dataLayer = window.dataLayer || [];
                        function gtag(){dataLayer.push(arguments);}
                        gtag('js', new Date());
                        gtag('config', 'G-S208VXLZWX');
                    `;
                    head.appendChild(gaConfig);
                }
            } catch (e) {}
        </script>
        """,
        height=0,
        width=0,
    )
except Exception:
    pass

# SEO Friendly Visible Heading & Text
st.markdown(
    """
    # Free AI Voiceover Studio – Urdu, English & Arabic
    Create natural AI voiceovers for up to 10 hours without any issues. Convert text into realistic audio, 
    generate Urdu, English, and Arabic voiceovers, download MP3 & SRT files, and explore authentic Quran recitation.
    """
)
# --- END SEO CODE ---

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)


def run_async(coro):
    """Run an async coroutine safely from Streamlit's synchronous event loop."""
    try:
        return asyncio.run(coro)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


def save_uploaded_file(uploaded, destination: Path):
    if uploaded is None:
        return None
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(uploaded.getbuffer())
    return str(destination.relative_to(BASE_DIR).as_posix())


def remove_asset(path_value):
    if not path_value:
        return
    path = BASE_DIR / path_value
    if path.exists() and path.is_file():
        path.unlink()


def make_srt(chunks, duration_seconds):
    if not chunks:
        return ""

    total_chars = sum(len(chunk) for chunk in chunks)
    if total_chars <= 0:
        return ""

    current = 0.0
    lines = []
    for index, chunk in enumerate(chunks, start=1):
        part_seconds = duration_seconds * len(chunk) / total_chars
        start = current
        end = min(duration_seconds, current + max(part_seconds, 1.0))
        if end <= start:
            end = start + 1.0

        def stamp(seconds):
            millis = int(round(seconds * 1000))
            h, r = divmod(millis, 3600000)
            m, r = divmod(r, 60000)
            s, ms = divmod(r, 1000)
            return f"{h:02}:{m:02}:{s:02},{ms:03}"

        lines.extend([str(index), f"{stamp(start)} --> {stamp(end)}", chunk.strip(), ""])
        current = end
    return "\n".join(lines).strip() + "\n"


def format_signed(value, suffix):
    number = int(value)
    return f"{number:+d}{suffix}"


def prepare_quran_text_for_tts(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")

    text = text.replace("ﷲ", "اللَّه")
    text = text.replace("﷽", "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ")
    text = text.replace("ﷺ", "صلى الله عليه وسلم")
    text = text.replace("ﷻ", "جل جلاله")

    text = re.sub(r"[\d٠-٩۰-۹]", "", text)
    text = re.sub(r"[()\[\]{}]", "", text)
    text = text.replace("ّّ", "ّ")
    text = text.replace("لَـٰكِنَّا", "لَكِنَّ")
    text = re.sub(r"[-–—]", ", ", text)
    text = text.replace("\u06DC", "").replace("\u06E8", "")
    text = text.replace("\u06E9", "").replace("\u06DE", "")
    text = text.replace("\uFD3E", "").replace("\uFD3F", "")
    text = re.sub(r"[\u06D6-\u06ED]", ", ", text)
    text = re.sub(r"[\uFB50-\uFDFF]", "", text)
    text = re.sub(r"[\uFE70-\uFEFF]", "", text)
    text = text.replace("ـ", "")

    muqattaat_patterns = {
        r"(?<!\S)ا[َُِّْٓ]*ل[َُِّْٓ]*م[َُِّْٓ]*(?!\S)": "أَلِفْ" "لَامْ" "مِيمْ",
        r"(?<!\S)ا[َُِّْٓ]*ل[َُِّْٓ]*م[َُِّْٓ]*ص[َُِّْٓ]*(?!\S)": "أَلِفْ" "لَامْ" "مِيمْ" "صَادْ",
        r"(?<!\S)ا[َُِّْٓ]*ل[َُِّْٓ]*ر[َُِّْٓ]*(?!\S)": "أَلِفْ" "لَامْ" "رَا",
        r"(?<!\S)ا[َُِّْٓ]*ل[َُِّْٓ]*م[َُِّْٓ]*ر[َُِّْٓ]*(?!\S)": "أَلِفْ" "لَامْ" "مِيمْ" "رَا",
        r"(?<!\S)ك[َُِّْٓ]*ه[َُِّْٓ]*ي[َُِّْٓ]*ع[َُِّْٓ]*ص[َُِّْٓ]*(?!\S)": "كَافْ" "هَا" "يَا" "عَيْنْ" "صَادْ",
        r"(?<!\S)ط[َُِّْٓ]*ه[َُِّْٓ]*(?!\S)": "طَا" "هَا",
        r"(?<!\S)ط[َُِّْٓ]*س[َُِّْٓ]*م[َُِّْٓ]*(?!\S)": "طَا" "سِين" "مِيمْ",
        r"(?<!\S)ط[َُِّْٓ]*س[َُِّْٓ]*(?!\S)": "طَا" "سِينْ",
        r"(?<!\S)ي[َُِّْٓ]*س[َُِّْٓ]*(?!\S)": "يَا" "سِينْ",
        r"(?<!\S)ح[َُِّْٓ]*م[َُِّْٓ]*(?!\S)": "حَا" "مِيمْ",
        r"(?<!\S)ع[َُِّْٓ]*س[َُِّْٓ]*ق[َُِّْٓ]*(?!\S)": "عَيْنْ" "سِينْ" "قَافْ",
    }
    for pattern, replacement in muqattaat_patterns.items():
        text = re.sub(pattern, replacement, text)
    text = re.sub(r"^\s*ص[َُِّْٓ]*(?=[\s,،؛]|$)", "صَادْ", text)
    text = re.sub(r"^\s*ق(?=[\s,،؛]|$)", "قَافْ", text)
    text = re.sub(r"^\s*ن(?=[\s,،؛]|$)", "نُونْ", text)

    start_match = re.match(r"^\s*([^\s,،؛]+)", text)
    if start_match:
        start_token = start_match.group(1)
        compact_token = unicodedata.normalize("NFC", start_token)
        compact_token = "".join(
            character
            for character in compact_token
            if unicodedata.category(character) not in {"Mn", "Mc"}
        )
        compact_token = compact_token.replace("ٓ", "").replace("ٕ", "")
        compact_token = compact_token.replace("ٰ", "ا")
        compact_token = compact_token.replace("ی", "ي").replace("ک", "ك")
        compact_token = compact_token.replace("ۃ", "ة").replace("ہ", "ه")
        compact_token = re.sub(r"[\u06D6-\u06ED\uFB50-\uFDFF\uFE70-\uFEFF\u0640]", "", compact_token)

        muqattaat = {
            "الم": "أَلِفْ" "لَامْ" "مِيمْ",
            "المص": "أَلِفْ" "لَامْ" "مِيمْ" "صَادْ",
            "الر": "أَلِفْ" "لَامْ" "رَا",
            "كهيعص": "كَافْ" "هَا" "يَا" "عَيْنْ" "صَادْ",
            "طه": "طَا" "هَا",
            "يس": "يَا" "سِينْ",
            "حم": "حَا" "مِيمْ",
            "ق": "قَافْ",
            "ن": "نُونْ",
        }
        if compact_token in muqattaat:
            text = text[: start_match.start(1)] + muqattaat[compact_token] + text[start_match.end(1):]

    exact_dagger_mappings = {
        "أَنَا۠": "أَنَ",
        "أَنَا": "أَنَ",
        "مِائَة": "مِئَة",
        "مِائَتَيْنِ": "مِئَتَيْنِ",
        "لَٰكِنَّا": "لَكِنَّ",
        "لَاكِنَّا": "لَكِنَّ",
        "لَاكِنّّا": "لَكِنَّ",
        "لَـٰكِنّّا": "لَكِنَّ",
        "الظُّنُونَا": "الظُّنُونَ",
        "الرَّسُولَا": "الرَّسُولَ",
        "السَّبِيلَا": "السَّبِيلَ",
        "ثَمُودَا": "ثَمُودَ",
        "قَوَارِيرَا": "قَوَارِيرَ",
        "سَلَاسِلَا": "سَلَاسِلَ",
        "أَفَإِيْن": "أَفَإِنْ",
        "أَفَإِنْ": "أَفَإِنْ",
        "مَلَإِهِ": "مَلَئِهِ",
        "مَلَإِيهِمْ": "مَلَئِهِمْ",
        "\u0645\u064e\u0644\u064e\u0625\u0650\u064a\u0652\u0647\u0650\u0645\u0652":
            "\u0645\u064e\u0644\u064e\u0626\u0650\u0647\u0650\u0645\u0652",
        "لِشَايْءٍ": "لِشَيْءٍ",
        "\u0644\u0650\u0634\u064e\u0627\u064a\u0652\u0621\u0652\u064d":
            "\u0644\u0650\u0634\u064e\u064a\u0652\u0621\u0652\u064d",
        "لِشَيْءٍ": "لِشَيْءٍ",
        "الْكِتٰبُ": "الْكِتَابُ",
        "\u0627\u0644\u0631\u0651\u064e\u062d\u0645\u0670\u0646\u0650":
            "\u0627\u0644\u0631\u0651\u064e\u062d\u0645\u064e\u0627\u0646\u0650",
        "ذٰلِكَ": "ذَالِكَ",
        "عَلٰى": "عَلَى",
        "الصَّلٰوةَ": "الصَّلَاةَ",
        "الزَّكٰوةَ": "الزَّكَاةَ",
        "اُولٰٓىٕكَ": "أُولَائِكَ",
        "أُولٰٓىٕكَ": "أُولَائِكَ",
        "اُولٰىٕكَ": "أُولَائِكَ",
        "اُولَىٕكَ": "أُولَائِكَ",
    }
    for source, replacement in exact_dagger_mappings.items():
        source = unicodedata.normalize("NFC", source)
        replacement = unicodedata.normalize("NFC", replacement)
        text = text.replace(source, replacement)

    text = text.replace("ی", "ي").replace("ک", "ك")
    text = text.replace("ۃ", "ة").replace("ہ", "ه")
    text = text.replace("\u06E5", "و").replace("\u06E6", "ي")
    text = text.replace("ٰ", "ا")
    text = text.replace("ٓ", "").replace("ٕ", "")
    text = text.replace("لَاكِنّّا", "لَكِنَّ")
    text = text.replace("لَاكِنَّا", "لَكِنَّ")
    text = text.replace("لَاكِنّا", "لَكِنَّ")
    text = text.replace("لِشَيْءٍْ", "لِشَيْءٍ")
    text = re.sub(r"ء([َُِّْ]*)ا([َُِّْ]*)", r"أ\1أ\2", text)
    text = text.replace(unicodedata.normalize("NFC", "وَّ"), "وَ")
    text = re.sub(
        r"([ًٌٍ])(\s*)([ويرل])([َُِّْ]*?)\u0651(?=[َُِّْ]*)",
        r"\1\2\3\4",
        text,
    )
    text = re.sub(
        r"نْ(\s*)([ويرل])([َُِّْ]*?)\u0651(?=[َُِّْ]*)",
        r"نْ\1\2\3",
        text,
    )
    text = re.sub(
        r"([ًٌٍ])(\s*)([ويرل])([َُِْ])\u0651",
        r"\1\2\3\4",
        text,
    )
    text = re.sub(
        r"نْ(\s*)([ويرل])([َُِْ])\u0651",
        r"نْ\1\2\3",
        text,
    )
    text = re.sub(r"(?:,\s*){2,}", ", ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s+,\s*", ", ", text)
    text = re.sub(r",\s*,", ", ", text)
    return text.strip()


def render_button_icon(icon_key):
    icon_path_value = theme.get("icons", {}).get(icon_key)
    if not icon_path_value:
        return
    icon_path = BASE_DIR / icon_path_value
    if icon_path.exists():
        st.image(
            str(icon_path),
            width=theme["icon_sizes"].get(icon_key, 22),
            output_format="PNG",
        )

if "theme" not in st.session_state:
    st.session_state.theme = load_theme(BASE_DIR)

st.session_state.theme = merge_theme(st.session_state.theme)

theme = st.session_state.theme
apply_theme(theme)

tab_create, tab_design, tab_ai_quran = st.tabs(
    ["🎙️ Studio", "🎨 Design", "AI Quran Recitation (Custom Studio)"]
)

with tab_create:
    try:
        available_voices = run_async(check_available_voices())
        missing_preferred = sorted(
            {
                voice_name
                for language_voices in PREFERRED_VOICES.values()
                for voice_name in language_voices.values()
                if voice_name not in available_voices
            }
        )
        if missing_preferred:
            st.warning(
                "Some preferred voices are not currently returned by edge-tts: "
                + ", ".join(missing_preferred)
            )
    except Exception:
        st.info("Voice availability could not be checked because the internet service is unreachable.")

    logo = theme.get("logo")
    if logo:
        logo_path = BASE_DIR / logo
        if logo_path.exists():
            st.markdown(
                f"<div class='voiceover-title'><img src='data:image/png;base64,{__import__('base64').b64encode(logo_path.read_bytes()).decode()}'>"
                f"<h1>{html.escape(theme['title'])}</h1></div>",
                unsafe_allow_html=True,
            )
        else:
            st.title(theme["title"])
    else:
        st.title(theme["title"])

    st.markdown("Create natural, studio-quality voiceovers in English, Urdu and Arabic.")

    language = st.selectbox(
        "Language",
        ["English", "Urdu", "Arabic", "Quran Recitation"],
        key="language",
    )
    left, right = st.columns([1.25, 0.75], gap="large")

    with left:
        if language != "Quran Recitation":
            text = st.text_area(
                "Script",
                height=330,
                placeholder="Paste or write your script here...",
                key="script_text",
            )
        else:
            text = ""
            st.markdown("### Selected Arabic Quran text")
            verses = st.session_state.get("quran_selected_verses", [])
            if verses:
                for verse in verses:
                    exact_text = verse.get("text_uthmani", "")
                    st.markdown(
                        f"<div translate='no' style='direction:rtl;text-align:right;"
                        f"font-size:1.35rem;line-height:2.1;margin-bottom:1rem;'>"
                        f"{html.escape(exact_text)}</div>",
                        unsafe_allow_html=True,
                    )
            else:
                st.info("Select a Surah and Ayah range to retrieve the authentic Arabic text.")
        clean_text = sanitize_speech_text(text)
        char_count = len(text)
        word_count = len(re.findall(r"\b[\w\u0600-\u06FF]+\b", text, flags=re.UNICODE))
        estimated = estimate_duration(clean_text)
        c1, c2, c3 = st.columns(3)
        c1.metric("Characters", f"{char_count:,}")
        c2.metric("Words", f"{word_count:,}")
        c3.metric("Est. duration", f"{estimated:.1f}s")

    voice_name = ""
    pitch = 0
    speed = 0
    volume = 0
    with right:
        if language != "Quran Recitation":
            voice_options = PREFERRED_VOICES[language]
            voice_label = st.selectbox(
                "Voice",
                list(voice_options.keys()),
                format_func=lambda label: f"{label}",
            )
            voice_name = voice_options[voice_label]

            preset_name = st.selectbox("Select Viral Style", list(PRESETS.keys()), key="preset_name")
            preset = PRESETS[preset_name]
            if "active_preset" not in st.session_state:
                st.session_state.active_preset = preset_name
            if st.session_state.active_preset != preset_name:
                st.session_state.pitch = preset["pitch"]
                st.session_state.speed = preset["rate"]
                st.session_state.volume = preset["volume"]
                st.session_state.active_preset = preset_name

            pitch = st.slider("Pitch (Hz)", -20, 10, st.session_state.get("pitch", preset["pitch"]), key="pitch")
            speed = st.slider("Speed (%)", -25, 25, st.session_state.get("speed", preset["rate"]), key="speed")
            volume = st.slider("Volume (%)", -50, 50, st.session_state.get("volume", preset["volume"]), key="volume")

            st.markdown("**Voice preview**")
            preview_icon_col, preview_button_col = st.columns([0.15, 0.85])
            with preview_icon_col:
                render_button_icon("preview")
            with preview_button_col:
                preview_button = st.button("🔊 Preview voice", use_container_width=True)
            if preview_button:
                if not clean_text:
                    st.warning("Write a little text first to preview the voice.")
                else:
                    preview = preview_text(clean_text)
                    try:
                        with st.spinner("Loading voice preview..."):
                            preview_bytes = run_async(
                                synthesize_preview(
                                    preview,
                                    voice_name,
                                    format_signed(pitch, "Hz"),
                                    format_signed(speed, "%"),
                                    format_signed(volume, "%"),
                                )
                            )
                        st.session_state.preview_audio = preview_bytes
                    except Exception as exc:
                        st.error(f"Preview failed: {exc}")
                if st.session_state.get("preview_audio"):
                    st.audio(st.session_state.preview_audio, format="audio/mp3")
        else:
            try:
                surahs = get_quran_surahs()
                reciters = get_quran_reciters()
                if len(surahs) != 114:
                    st.warning(
                        f"Quran Foundation returned {len(surahs)} Surahs. Production credentials "
                        "are required for the complete 114-Surah dataset."
                    )
                reciter_options = {
                    f"{r.get('translated_name', {}).get('name') or r.get('reciter_name') or 'Unknown'} — "
                    f"{r.get('style') or 'Style unavailable'}": r["id"]
                    for r in reciters
                }
                selected_reciter_label = st.selectbox(
                    "Qari / Recitation",
                    list(reciter_options.keys()),
                    key="quran_reciter",
                )
                reciter_id = reciter_options[selected_reciter_label]
                surah_options = {
                    f"{s['id']}. {s['name_arabic']} — {s['name_simple']} "
                    f"({s['translated_name']['name']}, {s['verses_count']} Ayahs)": s
                    for s in surahs
                }
                selected_surah_label = st.selectbox(
                    "Surah",
                    list(surah_options.keys()),
                    key="quran_surah",
                )
                surah = surah_options[selected_surah_label]
                ayah_count = surah["verses_count"]
                start_ayah = int(
                    st.number_input(
                        "Starting Ayah",
                        min_value=1,
                        max_value=ayah_count,
                        value=1,
                        step=1,
                    )
                )
                end_ayah = int(
                    st.number_input(
                        "Ending Ayah",
                        min_value=1,
                        max_value=ayah_count,
                        value=1,
                        step=1,
                    )
                )
                if start_ayah > end_ayah:
                    st.error("Starting Ayah must be less than or equal to Ending Ayah.")
                else:
                    verses = get_quran_verses(surah["id"], start_ayah, end_ayah)
                    audio_by_verse = get_quran_surah_audio(reciter_id, surah["id"])
                    selected_key = f"{surah['id']}:{start_ayah}"
                    selected_url = audio_by_verse.get(selected_key)
                    st.session_state.quran_selected_url = selected_url
                    st.session_state.quran_selected_key = selected_key
                    st.session_state.quran_selected_range = (
                        surah["id"], start_ayah, end_ayah
                    )
                    st.session_state.quran_selected_audio = audio_by_verse
                    st.session_state.quran_selected_verses = verses
                    if selected_url:
                        st.audio(selected_url, format="audio/mp3")
                    else:
                        st.warning(
                            f"No original recording was returned for Ayah {selected_key} "
                            "from this Qari."
                        )
                    if st.button("Play All Selected Ayahs", use_container_width=True):
                        urls = [
                            audio_by_verse.get(f"{surah['id']}:{ayah}")
                            for ayah in range(start_ayah, end_ayah + 1)
                        ]
                        missing = [i for i, url in enumerate(urls, start=start_ayah) if not url]
                        if missing:
                            st.error(
                                "Unavailable recording(s) for Ayah "
                                + ", ".join(str(i) for i in missing)
                            )
                        else:
                            with st.spinner("Loading original recitation recordings..."):
                                parts = [fetch_quran_audio_bytes(url) for url in urls]
                                st.session_state.quran_range_audio = join_mp3_bytes(parts)
                            st.audio(st.session_state.quran_range_audio, format="audio/mp3")
                    if st.button("Prepare Selected Range MP3", use_container_width=True):
                        urls = [
                            audio_by_verse.get(f"{surah['id']}:{ayah}")
                            for ayah in range(start_ayah, end_ayah + 1)
                        ]
                        missing = [i for i, url in enumerate(urls, start=start_ayah) if not url]
                        if missing:
                            st.error(
                                "Unavailable recording(s) for Ayah "
                                + ", ".join(str(i) for i in missing)
                            )
                        else:
                            with st.spinner("Preparing MP3 download..."):
                                parts = [fetch_quran_audio_bytes(url) for url in urls]
                                st.session_state.quran_range_audio = join_mp3_bytes(parts)
                    if st.session_state.get("quran_range_audio"):
                        st.download_button(
                            "⬇️ Download Selected Range MP3",
                            data=st.session_state.quran_range_audio,
                            file_name=f"surah-{surah['id']}-ayah-{start_ayah}-{end_ayah}.mp3",
                            mime="audio/mpeg",
                            use_container_width=True,
                        )
            except Exception as exc:
                st.error(f"Quran Foundation API error: {exc}")

    if language != "Quran Recitation":
        st.markdown("---")
        generate_col, download_col = st.columns([1, 1])
        generate_icon = theme["icons"].get("generate")
        download_icon = theme["icons"].get("download")
    
        with generate_col:
            generate_icon_col, generate_button_col = st.columns([0.12, 0.88])
            with generate_icon_col:
                render_button_icon("generate")
            with generate_button_col:
                generate_clicked = st.button("Generate Voiceover", key="generate", use_container_width=True)
            if generate_clicked:
                if not clean_text:
                    st.warning("Please enter a script before generating.")
                else:
                    chunks = split_text_at_boundaries(clean_text)
                    progress = st.progress(0, text="Preparing voiceover...")
                    try:
                        mp3_bytes = run_async(
                            synthesize_chunks(
                                chunks,
                                voice_name,
                                format_signed(pitch, "Hz"),
                                format_signed(speed, "%"),
                                format_signed(volume, "%"),
                                progress,
                            )
                        )
                        mp3_bytes = join_mp3_bytes(mp3_bytes)
                        if not mp3_bytes:
                            raise RuntimeError("The voice service returned no audio.")
                        st.session_state.mp3_audio = mp3_bytes
                        st.session_state.subtitle_chunks = chunks
                        st.session_state.subtitle_duration = estimate_duration(clean_text)
                        st.success("Voiceover generated successfully.")
                        progress.empty()
                    except Exception as exc:
                        progress.empty()
                        st.error(
                            "Could not generate the voiceover. Check your internet connection and try again. "
                            f"Voice service details: {exc}"
                        )
    
        with download_col:
            download_icon_col, download_label_col = st.columns([0.12, 0.88])
            with download_icon_col:
                render_button_icon("download")
            with download_label_col:
                st.markdown("### Downloads")
    
        if st.session_state.get("mp3_audio"):
            st.markdown("### Your audio")
            st.audio(st.session_state.mp3_audio, format="audio/mp3")
            safe_title = re.sub(r"[^\w\-]+", "-", theme["title"]).strip("-").lower() or "voiceover"
            safe_voice = re.sub(r"[^A-Za-z0-9]+", "-", voice_name).strip("-").lower()
            mp3_name = f"{safe_title}-{safe_voice}.mp3"
            st.download_button(
                "⬇️ Download High-Quality MP3",
                data=st.session_state.mp3_audio,
                file_name=mp3_name,
                mime="audio/mpeg",
                use_container_width=True,
            )
            srt = make_srt(
                st.session_state.get("subtitle_chunks", []),
                st.session_state.get("subtitle_duration", 1.0),
            )
            if srt:
                st.download_button(
                    "⬇️ Download SRT subtitles",
                    data=srt.encode("utf-8"),
                    file_name=mp3_name.replace(".mp3", ".srt"),
                    mime="application/x-subrip",
                    use_container_width=True,
                )
    
with tab_design:
    st.header("Design Studio")

    col_main, col_actions = st.columns([1.5, 0.5])
    with col_actions:
        if st.button("💾 Save design", use_container_width=True):
            save_theme(BASE_DIR, st.session_state.theme)
            st.success("Design saved to theme.json.")
        if st.button("♻️ Reset to dark studio", use_container_width=True):
            st.session_state.theme = reset_theme()
            save_theme(BASE_DIR, st.session_state.theme)
            st.rerun()

        export_data = export_theme(st.session_state.theme)
        st.download_button(
            "📤 Export design",
            data=json.dumps(export_data, ensure_ascii=False, indent=2),
            file_name="voiceover-theme.json",
            mime="application/json",
            use_container_width=True,
        )
        import_file = st.file_uploader("Import design", type=["json"])
        if import_file:
            try:
                imported = import_theme(json.loads(import_file.getvalue().decode("utf-8")))
                st.session_state.theme = imported
                save_theme(BASE_DIR, imported)
                st.success("Design imported.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not import this design: {exc}")

    with col_main:
        d1, d2 = st.columns(2)
        with d1:
            title = st.text_input("App title", st.session_state.theme["title"])
            font = st.text_input("Font (CSS font name)", st.session_state.theme["font"])
            font_size = st.slider("Font size", 12, 30, st.session_state.theme["font_size"])
            logo_file = st.file_uploader("Upload logo", type=["png", "jpg", "jpeg", "webp"])
            if logo_file:
                st.session_state.theme["logo"] = save_uploaded_file(logo_file, ASSETS_DIR / "logo.png")
            if st.session_state.theme["logo"] and st.button("Remove logo"):
                remove_asset(st.session_state.theme["logo"])
                st.session_state.theme["logo"] = ""

            bg_file = st.file_uploader("Page background image", type=["png", "jpg", "jpeg", "webp"])
            if bg_file:
                st.session_state.theme["background_image"] = save_uploaded_file(
                    bg_file, ASSETS_DIR / "background.png"
                )
            darkness = st.slider("Background darkness", 0, 95, st.session_state.theme["background_darkness"])
            blur = st.slider("Background blur (px)", 0, 30, st.session_state.theme["background_blur"])

        with d2:
            background = st.color_picker("Page/background", st.session_state.theme["colors"]["background"])
            panel = st.color_picker("Panel", st.session_state.theme["colors"]["panel"])
            text_color = st.color_picker("Text", st.session_state.theme["colors"]["text"])
            accent = st.color_picker("Accent", st.session_state.theme["colors"]["accent"])
            button = st.color_picker("Button", st.session_state.theme["colors"]["button"])
            button_hover = st.color_picker("Button hover", st.session_state.theme["colors"]["button_hover"])

        st.markdown("### Main button images")
        icon_defaults = {"generate": "Generate", "download": "Download", "preview": "Preview"}
        icon_sizes = {}
        icon_radii = {}
        for key, label in icon_defaults.items():
            c1, c2, c3 = st.columns([1.2, 0.8, 0.8])
            with c1:
                uploaded = st.file_uploader(
                    f"{label} button icon", type=["png", "jpg", "jpeg", "webp"], key=f"icon_{key}"
                )
                if uploaded:
                    st.session_state.theme["icons"][key] = save_uploaded_file(
                        uploaded, ASSETS_DIR / f"{key}_icon.png"
                    )
            with c2:
                icon_sizes[key] = st.slider(
                    f"{label} icon size", 12, 96, st.session_state.theme["icon_sizes"][key], key=f"size_{key}"
                )
            with c3:
                icon_radii[key] = st.slider(
                    f"{label} corner radius", 0, 32, st.session_state.theme["icon_radii"][key], key=f"radius_{key}"
                )

        custom_css = st.text_area(
            "Custom CSS",
            value=st.session_state.theme["custom_css"],
            height=180,
            key="custom_css",
        )

        st.session_state.theme.update(
            {
                "title": title,
                "font": font,
                "font_size": font_size,
                "background_darkness": darkness,
                "background_blur": blur,
                "custom_css": custom_css,
                "icon_sizes": icon_sizes,
                "icon_radii": icon_radii,
                "colors": {
                    "background": background,
                    "panel": panel,
                    "text": text_color,
                    "accent": accent,
                    "button": button,
                    "button_hover": button_hover,
                },
            }
        )
        apply_theme(st.session_state.theme)

with tab_ai_quran:
    st.header("AI Quran Recitation (Custom Studio)")
    st.markdown(
        "Paste Quranic Arabic text with Harakat, choose a recitation mode, "
        "and generate copyright-free AI Arabic neural voice audio."
    )

    quran_text = st.text_area(
        "Quranic Arabic Text",
        height=260,
        placeholder="Paste Quranic Arabic verses with Harakat here...",
        key="ai_quran_text",
    )

    recitation_mode = st.radio(
        "Recitation Mode",
        ["Simple Reading", "AI Qari Style"],
        horizontal=True,
        key="ai_quran_mode",
    )

    ai_qari_voices = {
        "AI Qari 1 (Deep - Saudi)": "ar-SA-HamedNeural",
        "AI Qari 2 (Warm - Egypt)": "ar-EG-ShakirNeural",
        "AI Qari 3 (Resonant - UAE)": "ar-AE-HamdanNeural",
        "AI Qari 4 (Calm - Kuwait)": "ar-KW-FahedNeural",
        "AI Qari 5 (Clear - Qatar)": "ar-QA-MoazNeural",
    }
    selected_qari_label = st.selectbox(
        "AI Qari Voice Selection",
        list(ai_qari_voices.keys()),
        key="ai_quran_voice",
    )
    selected_qari_voice = ai_qari_voices[selected_qari_label]

    if "ai_quran_previous_mode" not in st.session_state:
        st.session_state.ai_quran_previous_mode = recitation_mode
    if st.session_state.ai_quran_previous_mode != recitation_mode:
        if recitation_mode == "AI Qari Style":
            st.session_state.ai_quran_pitch = -4
            st.session_state.ai_quran_speed = -15
        else:
            st.session_state.ai_quran_pitch = 0
            st.session_state.ai_quran_speed = 0
        st.session_state.ai_quran_volume = 0
        st.session_state.ai_quran_previous_mode = recitation_mode

    if "ai_quran_pitch" not in st.session_state:
        st.session_state.ai_quran_pitch = -4 if recitation_mode == "AI Qari Style" else 0
    if "ai_quran_speed" not in st.session_state:
        st.session_state.ai_quran_speed = -15 if recitation_mode == "AI Qari Style" else 0
    if "ai_quran_volume" not in st.session_state:
        st.session_state.ai_quran_volume = 0

    pitch = st.slider(
        "Pitch Control (Hz)",
        -20,
        20,
        st.session_state.ai_quran_pitch,
        key="ai_quran_pitch",
    )
    speed = st.slider(
        "Speed / Rate Control (%)",
        -50,
        50,
        st.session_state.ai_quran_speed,
        key="ai_quran_speed",
    )
    volume = st.slider(
        "Volume Control (%)",
        -50,
        50,
        st.session_state.ai_quran_volume,
        key="ai_quran_volume",
    )

    if st.button("Generate Quran Audio", use_container_width=True, key="ai_quran_generate"):
        normalized_text = prepare_quran_text_for_tts(quran_text)
        if not normalized_text.strip():
            st.warning("Paste Quranic Arabic text with Harakat before generating.")
        else:
            try:
                with st.spinner("Generating Quran audio..."):
                    audio_bytes, fallback_used = run_async(
                        synthesize_quran_preview(
                            normalized_text,
                            selected_qari_voice,
                            format_signed(pitch, "Hz"),
                            format_signed(speed, "%"),
                            format_signed(volume, "%"),
                        )
                    )
                if not audio_bytes:
                    raise RuntimeError("The voice service returned no audio.")
                st.session_state.ai_quran_audio = audio_bytes
                if fallback_used:
                    st.warning(
                        "Edge TTS returned no Arabic audio, so gTTS fallback was used. "
                        "The selected AI Qari voice, pitch and volume controls cannot "
                        "be applied to the gTTS fallback."
                    )
                st.success("Quran audio generated successfully.")
            except Exception as exc:
                st.error(f"Quran audio generation failed: {exc}")

    if st.session_state.get("ai_quran_audio"):
        st.audio(st.session_state.ai_quran_audio, format="audio/mp3")
        st.download_button(
            "⬇️ Download Quran Audio MP3",
            data=st.session_state.ai_quran_audio,
            file_name="ai-quran-recitation.mp3",
            mime="audio/mpeg",
            use_container_width=True,
            key="ai_quran_download",
        )
