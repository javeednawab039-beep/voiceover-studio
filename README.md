# Voiceover Studio

Voiceover Studio is a Streamlit app for generating natural English, Urdu and Arabic voiceovers with Microsoft Edge voices through `edge-tts`. It also includes Quran Recitation through the official Quran Foundation Content API.

## Folder structure

```text
app.py
tts_engine.py
presets.py
theme.py
custom.css
requirements.txt
theme.json              (created automatically after saving a design)
assets/                 (created automatically; stores uploaded logos/images)
run.bat
README.md
```

## Windows installation

1. Install Python 3.11 or newer from https://www.python.org/downloads/windows/ . Check **Add Python to PATH**.
2. Open Command Prompt.
3. Change into this folder, for example:
   ```bat
   cd C:\path\to\Voiceover-Studio
   ```
4. Install dependencies:
   ```bat
   py -m pip install -r requirements.txt
   ```
5. Start the app:
   ```bat
   py -m streamlit run app.py
   ```
   Or double-click `run.bat`.

## Using the app

Choose a language and voice, enter text, select a viral style or fine-tune pitch/speed/volume, then press **Generate Voiceover**. The app retries temporary network errors and creates MP3 and SRT downloads.

Use the **Design** tab to upload images, choose colors, configure button icons, change the title/logo/font, and add CSS. Press **Save design** to persist `theme.json` and uploaded files locally. Export and import JSON to move designs between computers.

## Quran Recitation setup

Select **Quran Recitation** in the Language dropdown. The app uses the official Quran Foundation Content API for the reciter catalog, all 114 Surahs, authentic Arabic text and original per-Ayah recordings.

Create a Backend/server app in the Quran Foundation Developer Console and store its credentials on the server:

```toml
# .streamlit/secrets.toml
QF_CLIENT_ID = "YOUR_CLIENT_ID"
QF_CLIENT_SECRET = "YOUR_CLIENT_SECRET"
QF_ENV = "production"
```

The `.streamlit/` folder is ignored by Git. You can also use environment variables named `QF_CLIENT_ID`, `QF_CLIENT_SECRET` and `QF_ENV`. Use `production` for the complete 114-Surah dataset; `prelive` only contains Surahs 1-2 for testing.

The app requests granular Client Credentials scopes for Quran text and audio. Existing credentials that hold the legacy `content` scope are supported through an automatic fallback. Never commit a Client Secret.

## Streamlit Community Cloud

1. Put this folder in a GitHub repository.
2. Sign in to https://share.streamlit.io/ and choose **New app**.
3. Select the repository and set the main file to `app.py`.
4. Deploy.

Community Cloud ephemeral storage may reset when the app restarts or redeploys. Saved design settings, uploads and generated audio may not persist. To keep a design online permanently, commit `theme.json` and the `assets/` folder to GitHub before deploying. You should not commit private or copyrighted uploaded assets unless you have permission.

## Important service notice

`edge-tts` is an unofficial client for Microsoft's online read-aloud service. It requires internet access, may stop working when Microsoft changes the service, and has no documented commercial-use permission. Confirm your rights and Microsoft's current terms before commercial use.
