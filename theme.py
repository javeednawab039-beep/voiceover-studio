import copy
import json
from pathlib import Path

import streamlit as st


DEFAULT_THEME = {
    "title": "Voiceover Studio",
    "logo": "",
    "font": "Inter",
    "font_size": 16,
    "background_image": "assets/background.jpg",
    "background_darkness": 20,
    "background_blur": 0,
    "colors": {
        "background": "#0b1020",
        "panel": "#151c2e",
        "text": "#f4f7ff",
        "accent": "#7c3aed",
        "button": "#7c3aed",
        "button_hover": "#9f67ff",
    },
"icons": {"generate": "", "download": "assets/download.png", "preview": ""},
"icon_sizes": {"generate": 10, "download": 10, "preview": 10},
"icon_radii": {"generate": 8, "download": 8, "preview": 8},
"custom_css": "",
}

def load_theme(base_dir: Path) -> dict:
    theme_path = base_dir / "theme.json"
    if theme_path.exists():
        try:
            return merge_theme(json.loads(theme_path.read_text(encoding="utf-8")))
        except Exception:
            return copy.deepcopy(DEFAULT_THEME)
    return copy.deepcopy(DEFAULT_THEME)


def save_theme(base_dir: Path, theme: dict) -> None:
    theme_path = base_dir / "theme.json"
    theme_path.write_text(
        json.dumps(theme, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def merge_theme(partial: dict) -> dict:
    theme = copy.deepcopy(DEFAULT_THEME)
    for key, value in partial.items():
        if key in {"colors", "icons", "icon_sizes", "icon_radii"} and isinstance(value, dict):
            theme[key].update(value)
        elif key in theme:
            theme[key] = value
    return theme


def reset_theme() -> dict:
    return copy.deepcopy(DEFAULT_THEME)


def export_theme(theme: dict) -> dict:
    return copy.deepcopy(theme)


def import_theme(theme: dict) -> dict:
    if not isinstance(theme, dict):
        raise ValueError("The uploaded file must contain a JSON design object.")
    return merge_theme(theme)


def apply_theme(theme: dict) -> None:
    theme = merge_theme(theme)

    base = Path(__file__).resolve().parent
    bg_css = ""
    background_path = Path(theme["background_image"])
    if not background_path.is_absolute():
        background_path = base / background_path

    if background_path.exists():
        import base64

        encoded = base64.b64encode(background_path.read_bytes()).decode("ascii")
        opacity = theme["background_darkness"] / 100
        bg_css = (
            f"""
            .stApp {{
                background:
                    linear-gradient(rgba(0,0,0,{opacity}), rgba(0,0,0,{opacity})),
                    url("data:image/png;base64,{encoded}") center/cover fixed;
            }}
            [data-testid="stAppViewContainer"] {{
                backdrop-filter: blur({theme['background_blur']}px);
            }}
            """
        )

    colors = theme["colors"]
    css = f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
    :root {{
        --studio-bg: {colors['background']};
        --studio-panel: {colors['panel']};
        --studio-text: {colors['text']};
        --studio-accent: {colors['accent']};
        --studio-button: {colors['button']};
        --studio-hover: {colors['button_hover']};
    }}
    .stApp, .stApp * {{
        font-family: "{theme['font']}", "Segoe UI", sans-serif;
        color: {colors['text']};
    }}
    html, body, [data-testid="stAppViewContainer"] {{
        background: {colors['background']} !important;
        font-size: {theme['font_size']}px;
    }}
    [data-testid="stSidebar"] {{
        background: {colors['panel']} !important;
    }}
    [data-testid="stVerticalBlockBorderWrapper"],
    [data-testid="stExpander"],
    .stTextArea textarea,
    .stSelectbox div[data-baseweb="select"] > div,
    .stTextInput input {{
        background: {colors['panel']} !important;
        color: {colors['text']} !important;
        border-radius: 14px;
    }}
    .stButton button, .stDownloadButton button {{
        background: {colors['button']} !important;
        border: 1px solid {colors['accent']} !important;
        color: #ffffff !important;
        border-radius: 12px;
        min-height: 48px;
        font-weight: 700;
        box-shadow: 0 8px 24px rgba(0,0,0,.18);
    }}
    .stButton button:hover, .stDownloadButton button:hover {{
        background: {colors['button_hover']} !important;
        border-color: {colors['button_hover']} !important;
    }}
    .voiceover-title {{
        display:flex;
        align-items:center;
        gap:12px;
    }}
    .voiceover-title img {{
        max-height:64px;
        max-width:64px;
        border-radius:14px;
    }}
    .button-icon {{
        width: {theme['icon_sizes']['generate']}px;
        height: {theme['icon_sizes']['generate']}px;
        object-fit: cover;
        border-radius: {theme['icon_radii']['generate']}px;
        vertical-align: middle;
        margin-right: 8px;
    }}
    .stTabs [data-baseweb="tab"] {{
        border-radius: 10px 10px 0 0;
        padding: 10px 18px;
    }}
    {bg_css}
    {theme.get('custom_css', '')}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)
