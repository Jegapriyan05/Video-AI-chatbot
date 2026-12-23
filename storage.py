"""Persistent workspace, conversation, and multi-content storage for Optix.

Supports two storage backends:
1. Cloudflare R2 (S3-compatible cloud storage) when R2 credentials are configured
   via environment variables or Streamlit secrets.
2. Local filesystem (`data/`) as an automatic fallback for local development
   before cloud credentials are configured.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).parent / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
STATE_FILE = DATA_DIR / "studio_state.json"
CACHE_DIR = Path(tempfile.gettempdir()) / "optix_r2_cache"
STATE_VERSION = 1
DEFAULT_R2_PREFIX = "optix"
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


class StorageError(RuntimeError):
    """Raised when configured cloud storage cannot be read or written safely."""


_R2_CLIENT_LOCK = threading.Lock()
_R2_CLIENT_CACHE: tuple[tuple[str, str, str, str], Any] | None = None


# ---------------------------------------------------------------------------
# Cloudflare R2 configuration & client helpers
# ---------------------------------------------------------------------------
def _get_setting(key: str, default: str = "") -> str:
    val = os.getenv(key)
    if val is not None and str(val).strip():
        return str(val).strip()
    try:
        import streamlit as st

        secret_val = st.secrets.get(key)
        if secret_val is not None and str(secret_val).strip():
            return str(secret_val).strip()
    except Exception:
        pass
    return default


def get_r2_config() -> dict[str, str]:
    account_id = _get_setting("R2_ACCOUNT_ID")
    endpoint_url = _get_setting("R2_ENDPOINT_URL")
    if not endpoint_url and account_id:
        endpoint_url = f"https://{account_id}.r2.cloudflarestorage.com"
    prefix = _get_setting("R2_PREFIX", DEFAULT_R2_PREFIX).strip("/") or DEFAULT_R2_PREFIX
    return {
        "account_id": account_id,
        "endpoint_url": endpoint_url.rstrip("/"),
        "access_key_id": _get_setting("R2_ACCESS_KEY_ID"),
        "secret_access_key": _get_setting("R2_SECRET_ACCESS_KEY"),
        "bucket": _get_setting("R2_BUCKET_NAME"),
        "prefix": prefix,
    }


def is_r2_configured() -> bool:
    cfg = get_r2_config()
    return bool(
        cfg["endpoint_url"]
        and cfg["access_key_id"]
        and cfg["secret_access_key"]
        and cfg["bucket"]
    )


def get_storage_backend() -> str:
    return "r2" if is_r2_configured() else "local"


def get_storage_label() -> str:
    if is_r2_configured():
        return "Cloudflare R2"
    return "Local disk"


def get_r2_state_key() -> str:
    cfg = get_r2_config()
    return f"{cfg['prefix']}/state/studio_state.json"


def build_r2_upload_key(ws_id: str, content_id: str, safe_name: str) -> str:
    cfg = get_r2_config()
    return f"{cfg['prefix']}/uploads/{ws_id}/{content_id}_{safe_name}"


def get_r2_uploads_prefix(ws_id: str) -> str:
    cfg = get_r2_config()
    return f"{cfg['prefix']}/uploads/{ws_id}/"


def get_r2_client() -> Any:
    """Return a cached boto3 S3 client configured for Cloudflare R2."""
    global _R2_CLIENT_CACHE
    cfg = get_r2_config()
    if not (cfg["endpoint_url"] and cfg["access_key_id"] and cfg["secret_access_key"] and cfg["bucket"]):
        raise StorageError(
            "Cloudflare R2 is not configured. Set R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, "
            "R2_SECRET_ACCESS_KEY, and R2_BUCKET_NAME."
        )

    cache_key = (
        cfg["endpoint_url"],
        cfg["access_key_id"],
        cfg["secret_access_key"],
        cfg["bucket"],
    )
    with _R2_CLIENT_LOCK:
        if _R2_CLIENT_CACHE is not None and _R2_CLIENT_CACHE[0] == cache_key:
            return _R2_CLIENT_CACHE[1]
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:
            raise StorageError(
                "boto3 is required for Cloudflare R2 storage. Run `pip install -r requirements.txt`."
            ) from exc

        client = boto3.client(
            "s3",
            endpoint_url=cfg["endpoint_url"],
            aws_access_key_id=cfg["access_key_id"],
            aws_secret_access_key=cfg["secret_access_key"],
            region_name="auto",
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )
        _R2_CLIENT_CACHE = (cache_key, client)
        return client


def _is_not_found_error(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        code = str(response.get("Error", {}).get("Code", ""))
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code in ("NoSuchKey", "404", "NotFound") or status == 404:
            return True
    return False


def r2_head_object(key: str) -> dict[str, Any] | None:
    cfg = get_r2_config()
    s3 = get_r2_client()
    try:
        return s3.head_object(Bucket=cfg["bucket"], Key=key)
    except Exception as exc:
        if _is_not_found_error(exc):
            return None
        raise StorageError(f"Failed to check R2 object '{key}': {exc}") from exc


def r2_put_file(local_path: str, key: str, content_type: str | None = None) -> None:
    cfg = get_r2_config()
    s3 = get_r2_client()
    resolved_ct = content_type or mimetypes.guess_type(local_path)[0] or "application/octet-stream"
    try:
        s3.upload_file(
            Filename=local_path,
            Bucket=cfg["bucket"],
            Key=key,
            ExtraArgs={"ContentType": resolved_ct},
        )
    except Exception as exc:
        raise StorageError(f"Failed to upload '{key}' to Cloudflare R2: {exc}") from exc


def r2_download_file(key: str, dest_path: str) -> str:
    cfg = get_r2_config()
    s3 = get_r2_client()
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix="r2_dl_", suffix=".tmp", dir=str(dest.parent))
    os.close(fd)
    try:
        s3.download_file(Bucket=cfg["bucket"], Key=key, Filename=tmp_path)
        os.replace(tmp_path, dest)
        return str(dest)
    except Exception as exc:
        if _is_not_found_error(exc):
            raise FileNotFoundError(f"Cloud file not found in R2: '{key}'.") from exc
        raise StorageError(f"Failed to download '{key}' from Cloudflare R2: {exc}") from exc
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def r2_get_bytes(key: str) -> bytes:
    cfg = get_r2_config()
    s3 = get_r2_client()
    try:
        resp = s3.get_object(Bucket=cfg["bucket"], Key=key)
        return resp["Body"].read()
    except Exception as exc:
        if _is_not_found_error(exc):
            raise FileNotFoundError(f"Cloud file not found in R2: '{key}'.") from exc
        raise StorageError(f"Failed to read '{key}' from Cloudflare R2: {exc}") from exc


def r2_delete_object(key: str) -> None:
    if not key:
        return
    cfg = get_r2_config()
    s3 = get_r2_client()
    try:
        s3.delete_object(Bucket=cfg["bucket"], Key=key)
    except Exception:
        # Best-effort cleanup so UI deletes never stall on transient errors
        pass


def r2_delete_prefix(prefix: str) -> int:
    if not prefix:
        return 0
    cfg = get_r2_config()
    s3 = get_r2_client()
    deleted = 0
    try:
        paginator = s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=cfg["bucket"], Prefix=prefix):
            objs = [{"Key": obj["Key"]} for obj in page.get("Contents", []) if obj.get("Key")]
            if not objs:
                continue
            s3.delete_objects(Bucket=cfg["bucket"], Delete={"Objects": objs, "Quiet": True})
            deleted += len(objs)
    except Exception:
        pass
    return deleted


def _cache_path_for_r2_key(r2_key: str) -> Path:
    parts = [p for p in r2_key.split("/") if p and p not in (".", "..")]
    if len(parts) >= 2:
        ws_part = sanitize_filename(parts[-2])
        file_part = sanitize_filename(parts[-1])
        return CACHE_DIR / ws_part / file_part
    return CACHE_DIR / sanitize_filename(r2_key)


def get_presigned_url(item: dict[str, Any], expires_in: int = 3600) -> str | None:
    """Generate a temporary signed HTTPS URL for direct browser preview from R2."""
    r2_key = item.get("r2_key")
    if not r2_key or not is_r2_configured():
        return None
    try:
        cfg = get_r2_config()
        s3 = get_r2_client()
        return s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": cfg["bucket"], "Key": r2_key},
            ExpiresIn=int(expires_in),
        )
    except Exception:
        return None


def item_has_stored_file(item: dict[str, Any]) -> bool:
    """Return True if an item has a usable file in R2 or on local disk."""
    local_path = item.get("local_path")
    if local_path and os.path.exists(local_path):
        return True
    if item.get("r2_key") and is_r2_configured():
        return True
    return False


def ensure_local_cache(item: dict[str, Any]) -> str | None:
    """Ensure a file exists on local disk (using cache for R2 objects) and return its path."""
    local_path = item.get("local_path")
    if local_path and os.path.exists(local_path):
        return local_path

    r2_key = item.get("r2_key")
    if not r2_key:
        return None

    cache_path = _cache_path_for_r2_key(r2_key)
    expected_size = int(item.get("size") or 0)
    if cache_path.exists():
        if expected_size <= 0 or cache_path.stat().st_size == expected_size:
            return str(cache_path)

    if not is_r2_configured():
        return None

    return r2_download_file(r2_key, str(cache_path))


def read_item_bytes(item: dict[str, Any]) -> bytes | None:
    """Read raw bytes for a content item from local disk/cache or directly from R2."""
    local_path = item.get("local_path")
    if local_path and os.path.exists(local_path):
        return Path(local_path).read_bytes()

    r2_key = item.get("r2_key")
    if not r2_key:
        return None

    cache_path = _cache_path_for_r2_key(r2_key)
    if cache_path.exists():
        return cache_path.read_bytes()

    if not is_r2_configured():
        return None

    return r2_get_bytes(r2_key)


def read_item_text(item: dict[str, Any]) -> str | None:
    """Read UTF-8 text content for a text/subtitle item from local disk/cache or R2."""
    raw = read_item_bytes(item)
    if raw is None:
        return None
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# General helpers
# ---------------------------------------------------------------------------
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
    if is_r2_configured():
        cfg = get_r2_config()
        s3 = get_r2_client()
        state_key = get_r2_state_key()
        try:
            resp = s3.get_object(Bucket=cfg["bucket"], Key=state_key)
            raw = resp["Body"].read().decode("utf-8")
        except Exception as exc:
            if _is_not_found_error(exc):
                state = _default_state()
                save_state(state)
                return state
            raise StorageError(
                f"Could not load workspace state from Cloudflare R2 "
                f"(bucket='{cfg['bucket']}', key='{state_key}'): {exc}"
            ) from exc

        try:
            data = json.loads(raw)
            return _normalize_state(data)
        except json.JSONDecodeError:
            # Backup corrupted JSON in R2 before recovering cleanly
            backup_key = f"{cfg['prefix']}/state/studio_state.corrupt.{int(time.time())}.json"
            try:
                s3.put_object(
                    Bucket=cfg["bucket"],
                    Key=backup_key,
                    Body=raw.encode("utf-8"),
                    ContentType="application/json",
                )
            except Exception:
                pass
            state = _default_state()
            save_state(state)
            return state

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
    payload = json.dumps(state, indent=2, ensure_ascii=False).encode("utf-8")

    if is_r2_configured():
        cfg = get_r2_config()
        s3 = get_r2_client()
        state_key = get_r2_state_key()
        try:
            s3.put_object(
                Bucket=cfg["bucket"],
                Key=state_key,
                Body=payload,
                ContentType="application/json",
            )
            return
        except Exception as exc:
            raise StorageError(
                f"Could not save workspace state to Cloudflare R2 "
                f"(bucket='{cfg['bucket']}', key='{state_key}'): {exc}"
            ) from exc

    _ensure_dirs()
    fd, tmp_path = tempfile.mkstemp(prefix="studio_state_", suffix=".tmp", dir=str(DATA_DIR))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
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
    """Delete a workspace and clean up its cloud/local uploads.

    Returns its content items so remote Gemini files can be cleaned up.
    """
    if len(state["workspaces"]) <= 1 or ws_id not in state["workspaces"]:
        return []
    removed = state["workspaces"].pop(ws_id)
    removed_contents = list(removed.get("contents", []))

    if is_r2_configured():
        for item in removed_contents:
            if item.get("r2_key"):
                r2_delete_object(item["r2_key"])
        r2_delete_prefix(get_r2_uploads_prefix(ws_id))

    # Remove local upload / cache folders
    for base in (UPLOADS_DIR, CACHE_DIR):
        ws_dir = base / sanitize_filename(ws_id)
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
    *,
    target_dir: Path | None = None,
    content_id: str | None = None,
) -> tuple[str, str, int]:
    """Stream an uploaded file object to disk in chunks to avoid loading large videos into RAM."""
    cid = content_id or _uid("cnt")
    if target_dir is None:
        _ensure_dirs()
        ws_dir = UPLOADS_DIR / ws_id
    else:
        ws_dir = target_dir / sanitize_filename(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(filename)
    local_path = ws_dir / f"{cid}_{safe_name}"
    fd, tmp_path = tempfile.mkstemp(prefix=f"{cid}_", suffix=".tmp", dir=str(ws_dir))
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
    return cid, str(local_path), total_size


def save_uploaded_content(
    ws_id: str,
    filename: str,
    stream_obj: Any,
    mime_type: str | None = None,
    chunk_size: int = 4 * 1024 * 1024,
) -> tuple[str, str, str | None, int]:
    """Stage an upload to disk and upload it to Cloudflare R2 when configured.

    Returns `(content_id, staged_path, r2_key, total_size)`.
    When R2 is configured, `staged_path` is a deterministic local temp cache file
    so Gemini upload / preview can reuse it immediately without re-downloading.
    """
    content_id = _uid("cnt")
    safe_name = sanitize_filename(filename)

    if is_r2_configured():
        _, staged_path, total_size = save_uploaded_stream(
            ws_id,
            filename,
            stream_obj,
            chunk_size=chunk_size,
            target_dir=CACHE_DIR,
            content_id=content_id,
        )
        r2_key = build_r2_upload_key(ws_id, content_id, safe_name)
        try:
            r2_put_file(staged_path, r2_key, content_type=mime_type)
        except Exception:
            try:
                os.remove(staged_path)
            except OSError:
                pass
            raise
        return content_id, staged_path, r2_key, total_size

    _, local_path, total_size = save_uploaded_stream(
        ws_id,
        filename,
        stream_obj,
        chunk_size=chunk_size,
        content_id=content_id,
    )
    return content_id, local_path, None, total_size


def _guess_display_name_from_disk(filename: str) -> tuple[str, str]:
    """Extract (content_id, readable_name) from `<cnt_xxxxxxxxxx>_<safe_name>`."""
    match = re.match(r"^(cnt_[a-f0-9]{10})_(.+)$", filename)
    if match:
        return match.group(1), match.group(2).replace("_", " ")
    return _uid("cnt"), filename


def reconcile_disk_uploads(state: dict[str, Any]) -> list[dict[str, str]]:
    """Recover local files under data/uploads/<ws_id>/ when running in local storage mode."""
    if is_r2_configured():
        # In cloud mode, local disk is only a disposable cache; never inject desktop files into R2 state.
        return []

    _ensure_dirs()
    recovered: list[dict[str, str]] = []
    changed = False

    for ws_id, ws in state.get("workspaces", {}).items():
        ws_dir = UPLOADS_DIR / ws_id
        if not ws_dir.exists() or not ws_dir.is_dir():
            continue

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
                "storage": "local",
                "r2_key": None,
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
            if item_has_stored_file(item):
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
        r2_key = target.get("r2_key")
        if r2_key and is_r2_configured():
            r2_delete_object(r2_key)
            cache_path = _cache_path_for_r2_key(r2_key)
            if cache_path.exists():
                try:
                    cache_path.unlink()
                except OSError:
                    pass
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
