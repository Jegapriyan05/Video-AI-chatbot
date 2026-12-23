# Optix

A ChatGPT-inspired multimodal AI workspace built with **Streamlit** and **Google Gemini** (`gemini-4-hydrogen`). Organize separate workspaces with multiple content files, persistent conversations, and project-specific plugins.

## What's New

- **Top-End ChatGPT-Style UI**
  - Sleek dark theme (`.streamlit/config.toml` + `ui_styles.py`), centered welcome hero screen, clickable starter prompt cards, clean message bubbles, and docked bottom composer with **multi-file attachments** and **voice input**.
  - Collapsible reasoning trace, executed code viewer, clickable web citation chips, regenerate/feedback controls, and one-click **Markdown / JSON export**.
- **Separate Workspaces & Multiple Content**
  - Pre-configured workspaces (**Video Studio**, **Study & Lectures**, **Content Creator**, **Meetings & Docs**), plus unlimited custom workspaces with their own icon, accent color, system instructions, response style, temperature, and chat history.
  - Persistent storage backed by **Cloudflare R2** (workspaces, chats, settings, and uploaded media/files) with automatic local disk fallback (`data/`, ignored by git) when R2 credentials aren't set.
  - Multi-content library supporting **videos** (`.mp4`, `.mov`, `.avi`, `.mkv`, `.webm`), **audio** (`.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`), **images** (`.png`, `.jpg`, `.jpeg`, `.webp`), **PDFs**, and **text/subtitles** (`.txt`, `.md`, `.srt`, `.vtt`, `.csv`, `.json`, code).
  - Per-file **Active in Chat** toggles, optional context notes, inline previews, and automatic Gemini Files API re-sync before expiry.
- **Modular Project Plugins (`plugins.py`)**
  - **Video Core**: *Story Moral & Deep Insight*, *Timestamp Chapters & Scenes*, *Transcript & Subtitle Sync* (with SRT/VTT cue parser).
  - **Multi-Content**: *Multi-Content Compare* (cross-reference multiple videos/docs/images side by side).
  - **Gemini Native Tools**: *Google Search Grounding*, *Web URL Context*, *Code & Data Analyzer* (Python execution), and *Deep Reasoning (Thoughts)*.
  - **Creator & Study**: *Creator Studio Pack* (hooks, titles, Shorts clips, thumbnails) and *Study Notes & Quiz Maker* (study guide, flashcards, MCQs).

## Project Structure

- `app.py` — Main Streamlit UI (sidebar, Chat, Content Library, Plugins Center, Workspace Settings)
- `storage.py` — Cloud (Cloudflare R2) & local fallback store for workspaces, chats, and uploads
- `migrate_to_r2.py` — One-time helper to upload existing desktop `data/` to Cloudflare R2
- `run_local.py` — Optional local launcher that stops the server automatically when the browser tab closes
- `plugins.py` — Modular plugin registry, quick presets, and prompt builder
- `gemini_service.py` — Gemini Files API sync, multimodal context builder, tool config, streaming event parser, and exporters
- `ui_styles.py` — Custom dark ChatGPT-inspired CSS
- `.streamlit/config.toml` — Theme and 500 MB upload limit

## Setup

1. Activate or use the virtual environment:
   ```powershell
   .\venv\Scripts\Activate.ps1
   ```
2. Install dependencies (if setting up fresh):
   ```powershell
   pip install -r requirements.txt
   ```
3. Configure your API key (and optional Cloudflare R2 credentials) in `.env` — see [`.env.example`](.env.example):
   ```env
   GEMINI_API_KEY=your_api_key_here

   # Optional locally; required for persistent cloud storage on Streamlit Community Cloud
   R2_ACCOUNT_ID=your_cloudflare_account_id
   R2_ACCESS_KEY_ID=your_r2_access_key_id
   R2_SECRET_ACCESS_KEY=your_r2_secret_access_key
   R2_BUCKET_NAME=your_r2_bucket_name
   ```

## Cloud Storage (Cloudflare R2)

1. In the **Cloudflare Dashboard**, open **R2 Object Storage** and create a bucket (e.g., `optix-storage`).
2. Under **Manage R2 API Tokens**, create a token with **Object Read & Write** permission scoped to that bucket. Copy the **Account ID**, **Access Key ID**, and **Secret Access Key**.
3. Add those values to:
   - Your local `.env` file (for desktop + migration), **and**
   - **Streamlit Community Cloud → App Settings → Secrets**:
     ```toml
     GEMINI_API_KEY = "your_gemini_api_key"
     R2_ACCOUNT_ID = "your_cloudflare_account_id"
     R2_ACCESS_KEY_ID = "your_r2_access_key_id"
     R2_SECRET_ACCESS_KEY = "your_r2_secret_access_key"
     R2_BUCKET_NAME = "your_r2_bucket_name"
     ```
4. **Migrate your existing desktop data** (optional, one-time):
   ```powershell
   .\venv\Scripts\python.exe migrate_to_r2.py --dry-run
   .\venv\Scripts\python.exe migrate_to_r2.py
   ```
   Your local `data/` folder stays untouched as a backup.

## Run

**Recommended (no local process):** Deploy this repository on **Streamlit Community Cloud** with `app.py` as the main file and the secrets above configured.

**Optional local run (auto-stops when browser tab closes):**
```powershell
.\venv\Scripts\python.exe run_local.py
```

Or run standard Streamlit in the foreground (stops with `Ctrl+C`):
```powershell
.\venv\Scripts\streamlit.exe run app.py
```
