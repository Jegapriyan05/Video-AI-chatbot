"""Persistent workspace, conversation, and multi-content storage for Optix."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).parent / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
STATE_FILE = DATA_DIR / "studio_state.json"
STATE_VERSION = 1
SPEED_MODES = ["Fast", "Balanced", "Deep"]
DEFAULT_CHAT_TITLES = {
    "New chat",
    "New analysis",
    "Lecture breakdown",
    "Content hooks & scripts",
    "Meeting summary",
}

SUPPORTED_EXTENSIONS: dict[str, str] = {
    # Video
    ".mp4": "video",
    ".mov": "video",
    ".avi": "video",
    ".mkv": "video",
    ".webm": "video",
    ".mpeg": "video",
    # Audio
    ".mp3": "audio",
    ".wav": "audio",
    ".m4a": "audio",
    ".ogg": "audio",
    ".flac": "audio",
    ".aac": "audio",
    # Image
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".gif": "image",
    # Documents & structured text
    ".pdf": "document",
    ".txt": "text",
    ".md": "text",
    ".srt": "text",
    ".vtt": "text",
    ".csv": "text",
    ".json": "text",
    ".py": "text",
    ".js": "text",
    ".ts": "text",
    ".html": "text",
}

CATEGORY_META: dict[str, dict[str, str]] = {
    "video": {"label": "Video", "icon": "🎬", "badge": "#10a37f"},
    "audio": {"label": "Audio", "icon": "🎙️", "badge": "#8b5cf6"},
    "image": {"label": "Image", "icon": "🖼️", "badge": "#3b82f6"},
    "document": {"label": "PDF", "icon": "📄", "badge": "#f59e0b"},
    "text": {"label": "Text / Notes", "icon": "📝", "badge": "#06b6d4"},
}

WORKSPACE_ACCENTS = [
    ("#10a37f", "Emerald"),
    ("#3b82f6", "Ocean Blue"),
    ("#8b5cf6", "Violet"),
    ("#f59e0b", "Amber"),
    ("#ec4899", "Rose"),
    ("#06b6d4", "Cyan"),
    ("#ef4444", "Coral"),
]


def _uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def sanitize_filename(name: str) -> str:
    base = os.path.basename(name or "file")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned or "file"


def detect_category(filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    return SUPPORTED_EXTENSIONS.get(ext, "text")


def format_bytes(num_bytes: int) -> str:
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{int(num_bytes)} B"


def _make_chat(title: str = "New chat") -> dict[str, Any]:
    now = time.time()
    return {
        "id": _uid("chat"),
        "title": title,
        "created_at": now,
        "updated_at": now,
        "pinned": False,
        "messages": [],
    }


def _default_state() -> dict[str, Any]:
    video_chat = _make_chat("New analysis")
    study_chat = _make_chat("Lecture breakdown")
    creator_chat = _make_chat("Content hooks & scripts")
    meeting_chat = _make_chat("Meeting summary")

    return {
        "version": STATE_VERSION,
        "active_workspace_id": "ws_video_studio",
        "active_chat_id": video_chat["id"],
        "workspaces": {
            "ws_video_studio": {
                "id": "ws_video_studio",
                "name": "Video Studio",
                "icon": "🎬",
                "color": "#10a37f",
                "description": "Deep video analysis, story arcs, visual cues, and core meaning.",
                "system_instruction": (
                    "You are a thoughtful video and multimodal analysis assistant. "
                    "Watch every attached video carefully, track the sequence of events, "
                    "and explain both what happens visually/audibly and the deeper meaning, "
                    "conclusion, or moral clearly with structured formatting."
                ),
                "temperature": 0.7,
                "response_style": "Balanced",
                "speed_mode": "Fast",
                "enabled_plugins": ["deep_insight", "timestamp_scenes", "multi_compare"],
                "contents": [],
                "chats": {video_chat["id"]: video_chat},
            },
            "ws_study_lectures": {
                "id": "ws_study_lectures",
                "name": "Study & Lectures",
                "icon": "🎓",
                "color": "#3b82f6",
                "description": "Turn recorded classes, slides, PDFs, and notes into study guides & quizzes.",
                "system_instruction": (
                    "You are an expert AI tutor. Synthesize videos, audio lectures, slides, "
                    "and notes into crystal-clear explanations, structured takeaways, examples, "
                    "and active-recall questions."
                ),
                "temperature": 0.4,
                "response_style": "Structured",
                "speed_mode": "Fast",
                "enabled_plugins": ["study_quiz", "transcript_sync", "timestamp_scenes", "multi_compare"],
                "contents": [],
                "chats": {study_chat["id"]: study_chat},
            },
            "ws_content_creator": {
                "id": "ws_content_creator",
                "name": "Content Creator",
                "icon": "✨",
                "color": "#ec4899",
                "description": "Viral hooks, YouTube chapters, Shorts clips, captions & SEO ideas.",
                "system_instruction": (
                    "You are a senior video strategist and creative director. Analyze clips and "
                    "draft punchy, audience-ready titles, hooks, social captions, and clip "
                    "recommendations with strong retention framing."
                ),
                "temperature": 0.9,
                "response_style": "Creative",
                "speed_mode": "Fast",
                "enabled_plugins": ["creator_pack", "timestamp_scenes", "transcript_sync"],
                "contents": [],
                "chats": {creator_chat["id"]: creator_chat},
            },
            "ws_meetings_docs": {
                "id": "ws_meetings_docs",
                "name": "Meetings & Docs",
                "icon": "💼",
                "color": "#f59e0b",
                "description": "Executive summaries, action items, decisions, and multi-doc synthesis.",
                "system_instruction": (
                    "You are an executive assistant and analyst. Extract decisions, owners, "
                    "deadlines, risks, and concise summaries across meeting recordings, audio, "
                    "transcripts, and supporting documents."
                ),
                "temperature": 0.3,
                "response_style": "Concise",
                "speed_mode": "Fast",
                "enabled_plugins": ["transcript_sync", "multi_compare", "code_execution"],
                "contents": [],
                "chats": {meeting_chat["id"]: meeting_chat},
            },
        },
    }


def _ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


def _normalize_state(state: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(state, dict) or not state.get("workspaces"):
        return _default_state()

    workspaces: dict[str, dict[str, Any]] = state["workspaces"]
    for ws_id, ws in workspaces.items():
        ws.setdefault("id", ws_id)
        ws.setdefault("name", "Untitled Workspace")
        ws.setdefault("icon", "📁")
        ws.setdefault("color", "#10a37f")
        ws.setdefault("description", "")
        ws.setdefault("system_instruction", "You are a helpful AI assistant.")
        ws.setdefault("temperature", 0.7)
        ws.setdefault("response_style", "Balanced")
        ws.setdefault("speed_mode", "Fast")
        if ws["speed_mode"] not in SPEED_MODES:
            ws["speed_mode"] = "Fast"
        ws.setdefault("enabled_plugins", [])
        ws.setdefault("contents", [])
        ws.setdefault("chats", {})
        if not ws["chats"]:
            chat = _make_chat()
            ws["chats"][chat["id"]] = chat

    active_ws_id = state.get("active_workspace_id")
    if active_ws_id not in workspaces:
        active_ws_id = next(iter(workspaces.keys()))
        state["active_workspace_id"] = active_ws_id

    active_ws = workspaces[active_ws_id]
    active_chat_id = state.get("active_chat_id")
    if active_chat_id not in active_ws["chats"]:
        sorted_chats = list_chats_sorted(active_ws)
        state["active_chat_id"] = sorted_chats[0]["id"]

    return state


def load_state() -> dict[str, Any]:
    _ensure_dirs()
    if not STATE_FILE.exists():
        state = _default_state()
        save_state(state)
        return state
    try:
        raw = STATE_FILE.read_text(encoding="utf-8")
        data = json.loads(raw)
        return _normalize_state(data)
    except Exception:
        # Preserve corrupted file for inspection and recover cleanly
        backup_path = DATA_DIR / f"studio_state.corrupt.{int(time.time())}.json"
        try:
            shutil.copy2(STATE_FILE, backup_path)
        except Exception:
            pass
        state = _default_state()
        save_state(state)
        return state


def save_state(state: dict[str, Any]) -> None:
    _ensure_dirs()
    fd, tmp_path = tempfile.mkstemp(prefix="studio_state_", suffix=".tmp", dir=str(DATA_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        # Retry briefly on transient Windows / OneDrive file locks
        last_exc: Exception | None = None
        for attempt in range(6):
            try:
                os.replace(tmp_path, STATE_FILE)
                last_exc = None
                break
            except PermissionError as exc:
                last_exc = exc
                time.sleep(0.05 * (attempt + 1))
        if last_exc is not None:
            raise last_exc
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def get_active_workspace(state: dict[str, Any]) -> dict[str, Any]:
    ws_id = state["active_workspace_id"]
    if ws_id not in state["workspaces"]:
        state = _normalize_state(state)
        ws_id = state["active_workspace_id"]
    return state["workspaces"][ws_id]


def get_active_chat(state: dict[str, Any]) -> dict[str, Any]:
    ws = get_active_workspace(state)
    chat_id = state.get("active_chat_id")
    if chat_id not in ws["chats"]:
        sorted_chats = list_chats_sorted(ws)
        if not sorted_chats:
            chat = _make_chat()
            ws["chats"][chat["id"]] = chat
            chat_id = chat["id"]
        else:
            chat_id = sorted_chats[0]["id"]
        state["active_chat_id"] = chat_id
    return ws["chats"][chat_id]


def list_chats_sorted(workspace: dict[str, Any]) -> list[dict[str, Any]]:
    chats = list(workspace.get("chats", {}).values())
    chats.sort(key=lambda c: (bool(c.get("pinned")), c.get("updated_at", 0.0)), reverse=True)
    return chats


def create_workspace(
    state: dict[str, Any],
    name: str,
    icon: str = "📁",
    color: str = "#10a37f",
    description: str = "",
    system_instruction: str = "",
    enabled_plugins: list[str] | None = None,
) -> dict[str, Any]:
    ws_id = _uid("ws")
    first_chat = _make_chat("New chat")
    ws = {
        "id": ws_id,
        "name": name.strip() or "New Workspace",
        "icon": (icon or "📁").strip(),
        "color": color or "#10a37f",
        "description": description.strip(),
        "system_instruction": system_instruction.strip()
        or "You are a thoughtful multimodal AI assistant. Analyze attached content carefully and respond clearly.",
        "temperature": 0.7,
        "response_style": "Balanced",
        "speed_mode": "Fast",
        "enabled_plugins": list(enabled_plugins) if enabled_plugins is not None else ["deep_insight", "multi_compare"],
        "contents": [],
        "chats": {first_chat["id"]: first_chat},
    }
    state["workspaces"][ws_id] = ws
    state["active_workspace_id"] = ws_id
    state["active_chat_id"] = first_chat["id"]
    save_state(state)
    return ws


def delete_workspace(state: dict[str, Any], ws_id: str) -> list[dict[str, Any]]:
    """Delete a workspace and return its content items so remote Gemini files can be cleaned up."""
    if len(state["workspaces"]) <= 1 or ws_id not in state["workspaces"]:
        return []
    removed = state["workspaces"].pop(ws_id)
    removed_contents = list(removed.get("contents", []))
    # Remove local upload folder
    ws_dir = UPLOADS_DIR / ws_id
    if ws_dir.exists():
        shutil.rmtree(ws_dir, ignore_errors=True)
    if state["active_workspace_id"] == ws_id:
        next_ws_id = next(iter(state["workspaces"].keys()))
        state["active_workspace_id"] = next_ws_id
        state["active_chat_id"] = list_chats_sorted(state["workspaces"][next_ws_id])[0]["id"]
    save_state(state)
    return removed_contents


def switch_workspace(state: dict[str, Any], ws_id: str) -> None:
    if ws_id not in state["workspaces"]:
        return
    state["active_workspace_id"] = ws_id
    ws = state["workspaces"][ws_id]
    chats = list_chats_sorted(ws)
    if not chats:
        chat = _make_chat()
        ws["chats"][chat["id"]] = chat
        state["active_chat_id"] = chat["id"]
    else:
        state["active_chat_id"] = chats[0]["id"]
    save_state(state)


def create_chat(state: dict[str, Any], ws_id: str, title: str = "New chat") -> dict[str, Any]:
    ws = state["workspaces"][ws_id]
    chat = _make_chat(title)
    ws["chats"][chat["id"]] = chat
    state["active_workspace_id"] = ws_id
    state["active_chat_id"] = chat["id"]
    save_state(state)
    return chat


def delete_chat(state: dict[str, Any], ws_id: str, chat_id: str) -> None:
    ws = state["workspaces"][ws_id]
    if chat_id in ws["chats"]:
        del ws["chats"][chat_id]
    if not ws["chats"]:
        chat = _make_chat()
        ws["chats"][chat["id"]] = chat
    if state.get("active_chat_id") == chat_id:
        state["active_chat_id"] = list_chats_sorted(ws)[0]["id"]
    save_state(state)


def auto_title_chat(chat: dict[str, Any], first_prompt: str) -> None:
    has_user_msg = any(m.get("role") == "user" for m in chat.get("messages", []))
    if chat.get("title") in DEFAULT_CHAT_TITLES and not has_user_msg:
        clean = " ".join(first_prompt.strip().split())
        if clean:
            chat["title"] = clean[:46] + ("…" if len(clean) > 46 else "")


def add_message(
    chat: dict[str, Any],
    role: str,
    content: str,
    *,
    attachments: list[str] | None = None,
    sources: list[dict[str, str]] | None = None,
    thoughts: str = "",
    code_blocks: list[dict[str, str]] | None = None,
    plugins_used: list[str] | None = None,
    status: str = "ok",
    notice: str = "",
) -> dict[str, Any]:
    msg = {
        "id": _uid("msg"),
        "role": role,
        "content": content,
        "timestamp": time.time(),
        "attachments": attachments or [],
        "sources": sources or [],
        "thoughts": thoughts,
        "code_blocks": code_blocks or [],
        "plugins_used": plugins_used or [],
        "status": status,
        "notice": notice,
        "feedback": None,
    }
    chat["messages"].append(msg)
    chat["updated_at"] = time.time()
    return msg


def save_uploaded_bytes(ws_id: str, filename: str, raw_bytes: bytes) -> tuple[str, str]:
    """Persist uploaded bytes inside data/uploads/<ws_id>/ atomically and return (content_id, local_path)."""
    _ensure_dirs()
    content_id = _uid("cnt")
    ws_dir = UPLOADS_DIR / ws_id
    ws_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(filename)
    local_path = ws_dir / f"{content_id}_{safe_name}"
    fd, tmp_path = tempfile.mkstemp(prefix=f"{content_id}_", suffix=".tmp", dir=str(ws_dir))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw_bytes)
            f.flush()
        os.replace(tmp_path, local_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return content_id, str(local_path)


def save_uploaded_stream(
    ws_id: str,
    filename: str,
    stream_obj: Any,
    chunk_size: int = 4 * 1024 * 1024,
) -> tuple[str, str, int]:
    """Stream an uploaded file object to disk in chunks to avoid loading large videos into RAM."""
    _ensure_dirs()
    content_id = _uid("cnt")
    ws_dir = UPLOADS_DIR / ws_id
    ws_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(filename)
    local_path = ws_dir / f"{content_id}_{safe_name}"
    fd, tmp_path = tempfile.mkstemp(prefix=f"{content_id}_", suffix=".tmp", dir=str(ws_dir))
    total_size = 0
    try:
        if hasattr(stream_obj, "seek"):
            stream_obj.seek(0)
        with os.fdopen(fd, "wb") as f:
            while True:
                chunk = stream_obj.read(chunk_size)
                if not chunk:
                    break
                f.write(chunk)
                total_size += len(chunk)
            f.flush()
        os.replace(tmp_path, local_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return content_id, str(local_path), total_size


def _guess_display_name_from_disk(filename: str) -> tuple[str, str]:
    """Extract (content_id, readable_name) from `<cnt_xxxxxxxxxx>_<safe_name>`."""
    match = re.match(r"^(cnt_[a-f0-9]{10})_(.+)$", filename)
    if match:
        return match.group(1), match.group(2).replace("_", " ")
    return _uid("cnt"), filename


def reconcile_disk_uploads(state: dict[str, Any]) -> list[dict[str, str]]:
    """Recover any uploaded files present under data/uploads/<ws_id>/ that are missing from state."""
    _ensure_dirs()
    recovered: list[dict[str, str]] = []
    changed = False

    for ws_id, ws in state.get("workspaces", {}).items():
        ws_dir = UPLOADS_DIR / ws_id
        if not ws_dir.exists() or not ws_dir.is_dir():
            continue

        # Normalize sync_status on existing items
        for item in ws.get("contents", []):
            if "sync_status" not in item:
                item["sync_status"] = "ready" if item.get("gemini_uri") else "pending"
                item.setdefault("sync_error", "")
                changed = True

        known_paths = {
            os.path.normcase(os.path.abspath(it["local_path"]))
            for it in ws.get("contents", [])
            if it.get("local_path")
        }

        for entry in sorted(ws_dir.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0):
            if not entry.is_file() or entry.suffix.lower() == ".tmp":
                continue
            norm_path = os.path.normcase(os.path.abspath(str(entry)))
            if norm_path in known_paths:
                continue

            content_id, display_name = _guess_display_name_from_disk(entry.name)
            try:
                size = entry.stat().st_size
            except OSError:
                continue
            if size <= 0:
                continue

            category = detect_category(entry.name)
            item: dict[str, Any] = {
                "id": content_id,
                "name": display_name,
                "category": category,
                "mime_type": None,
                "size": size,
                "local_path": str(entry),
                "gemini_name": None,
                "gemini_uri": None,
                "uploaded_at": 0.0,
                "active": True,
                "note": "Recovered from local cache",
                "sync_status": "pending",
                "sync_error": "",
            }
            ws.setdefault("contents", []).append(item)
            known_paths.add(norm_path)
            recovered.append({"workspace": ws.get("name", ws_id), "name": display_name})
            changed = True

    if changed:
        save_state(state)
    return recovered


def find_existing_content(ws: dict[str, Any], filename: str, size: int) -> dict[str, Any] | None:
    safe_target = sanitize_filename(filename)
    for item in ws.get("contents", []):
        existing_name = item.get("name", "")
        same_name = existing_name == filename or sanitize_filename(existing_name) == safe_target
        if same_name and int(item.get("size") or 0) == int(size):
            lp = item.get("local_path")
            if lp and os.path.exists(lp):
                return item
    return None


def remove_content_item(state: dict[str, Any], ws_id: str, content_id: str) -> dict[str, Any] | None:
    ws = state["workspaces"][ws_id]
    contents = ws.get("contents", [])
    target = None
    for idx, item in enumerate(contents):
        if item.get("id") == content_id:
            target = contents.pop(idx)
            break
    if target:
        local_path = target.get("local_path")
        if local_path and os.path.exists(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass
        save_state(state)
    return target


def get_active_contents(ws: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in ws.get("contents", []) if c.get("active", True)]
