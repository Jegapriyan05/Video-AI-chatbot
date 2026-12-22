# Optix

A ChatGPT-inspired multimodal AI workspace built with **Streamlit** and **Google Gemini** (`gemini-4-hydrogen`). Organize separate workspaces with multiple content files, persistent conversations, and project-specific plugins.

## What's New

- **Top-End ChatGPT-Style UI**
  - Sleek dark theme (`.streamlit/config.toml` + `ui_styles.py`), centered welcome hero screen, clickable starter prompt cards, clean message bubbles, and docked bottom composer with **multi-file attachments** and **voice input**.
  - Collapsible reasoning trace, executed code viewer, clickable web citation chips, regenerate/feedback controls, and one-click **Markdown / JSON export**.
- **Separate Workspaces & Multiple Content**
  - Pre-configured workspaces (**Video Studio**, **Study & Lectures**, **Content Creator**, **Meetings & Docs**), plus unlimited custom workspaces with their own icon, accent color, system instructions, response style, temperature, and chat history.
  - Persistent local state (`data/studio_state.json`, ignored by git) with atomic writes and cached uploads (`data/uploads/`).
  - Multi-content library supporting **videos** (`.mp4`, `.mov`, `.avi`, `.mkv`, `.webm`), **audio** (`.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`), **images** (`.png`, `.jpg`, `.jpeg`, `.webp`), **PDFs**, and **text/subtitles** (`.txt`, `.md`, `.srt`, `.vtt`, `.csv`, `.json`, code).
  - Per-file **Active in Chat** toggles, optional context notes, inline previews, and automatic Gemini Files API re-sync before expiry.
- **Modular Project Plugins (`plugins.py`)**
  - **Video Core**: *Story Moral & Deep Insight*, *Timestamp Chapters & Scenes*, *Transcript & Subtitle Sync* (with SRT/VTT cue parser).
  - **Multi-Content**: *Multi-Content Compare* (cross-reference multiple videos/docs/images side by side).
  - **Gemini Native Tools**: *Google Search Grounding*, *Web URL Context*, *Code & Data Analyzer* (Python execution), and *Deep Reasoning (Thoughts)*.
  - **Creator & Study**: *Creator Studio Pack* (hooks, titles, Shorts clips, thumbnails) and *Study Notes & Quiz Maker* (study guide, flashcards, MCQs).

## Project Structure

- `app.py` — Main Streamlit UI (sidebar, Chat, Content Library, Plugins Center, Workspace Settings)
- `storage.py` — Persistent workspace, chat, and multi-content store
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
3. Configure your API key in `.env`:
   ```env
   GEMINI_API_KEY=your_api_key_here
   ```

## Run

```powershell
.\venv\Scripts\streamlit.exe run app.py
```
