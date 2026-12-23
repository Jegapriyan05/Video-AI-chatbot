"""Gemini API service for fast multi-content uploads, tool orchestration, streaming, and exports."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Iterator

from google import genai
from google.genai import types

from storage import ensure_local_cache, read_item_bytes, read_item_text

MODEL_NAME = "gemini-4-hydrogen"
PROCESSING_TIMEOUT_SECONDS = 900  # 15 min for large meeting recordings
REMOTE_FILE_TTL_SECONDS = 45 * 3600  # Refresh safely before Gemini's 48h Files API TTL
INLINE_IMAGE_MAX_BYTES = 18 * 1024 * 1024  # 18 MB
INLINE_MEDIA_MAX_BYTES = 15 * 1024 * 1024  # 15 MB (PDF & short audio skip Files API latency)
MAX_TEXT_CHARS = 100_000
MAX_HISTORY_MESSAGES = 24

_POLL_SCHEDULE = (1.0, 1.5, 2.0, 3.0, 5.0)
_MAX_POLL_RETRIES = 4
_NORMAL_FINISH_REASONS = {"", "STOP", "FINISH_REASON_UNSPECIFIED"}


def guess_mime_type(filename: str, fallback: str = "application/octet-stream") -> str:
    ext = os.path.splitext(filename)[1].lower()
    overrides = {
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".avi": "video/x-msvideo",
        ".mkv": "video/x-matroska",
        ".webm": "video/webm",
        ".mpeg": "video/mpeg",
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".ogg": "audio/ogg",
        ".flac": "audio/flac",
        ".aac": "audio/aac",
        ".pdf": "application/pdf",
        ".srt": "text/plain",
        ".vtt": "text/vtt",
        ".md": "text/markdown",
        ".csv": "text/csv",
        ".json": "application/json",
    }
    if ext in overrides:
        return overrides[ext]
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or fallback


def delete_remote_file(client: genai.Client, gemini_name: str | None) -> None:
    """Best-effort cleanup of a remote Gemini Files API asset."""
    if not gemini_name:
        return
    try:
        client.files.delete(name=gemini_name)
    except Exception:
        pass


def upload_and_wait(
    client: genai.Client,
    local_path: str,
    display_name: str | None = None,
    mime_type: str | None = None,
    status_cb: Callable[[str, str], None] | None = None,
) -> Any:
    """Upload a file to Gemini Files API with explicit config and resilient polling."""
    label = display_name or os.path.basename(local_path)
    resolved_mime = mime_type or guess_mime_type(label)
    safe_display = label[:120]

    if status_cb:
        status_cb("UPLOAD", f"Uploading {label}")

    upload_config = types.UploadFileConfig(
        mime_type=resolved_mime,
        display_name=safe_display,
    )
    gemini_file = client.files.upload(file=local_path, config=upload_config)
    file_name = getattr(gemini_file, "name", None)
    start_time = time.monotonic()
    attempt = 0
    consecutive_poll_errors = 0

    def _state_name(fobj: Any) -> str:
        raw = getattr(fobj, "state", "")
        if raw is None:
            return ""
        name = getattr(raw, "name", None)
        return str(name or raw).upper().split(".")[-1]

    state_str = _state_name(gemini_file)
    while state_str == "PROCESSING":
        elapsed = time.monotonic() - start_time
        if elapsed > PROCESSING_TIMEOUT_SECONDS:
            delete_remote_file(client, file_name)
            raise TimeoutError(
                f"Processing timed out after {PROCESSING_TIMEOUT_SECONDS // 60} min. "
                "Try retrying sync later or splitting very long recordings."
            )
        if status_cb:
            mins, secs = divmod(int(elapsed), 60)
            elapsed_lbl = f"{mins}m {secs:02d}s" if mins else f"{elapsed:.1f}s"
            status_cb("INDEX", f"Indexing {label} ({elapsed_lbl})")
        delay = _POLL_SCHEDULE[min(attempt, len(_POLL_SCHEDULE) - 1)]
        attempt += 1
        time.sleep(delay)
        try:
            gemini_file = client.files.get(name=file_name)
            consecutive_poll_errors = 0
            state_str = _state_name(gemini_file)
        except Exception as poll_exc:
            consecutive_poll_errors += 1
            if consecutive_poll_errors > _MAX_POLL_RETRIES:
                raise RuntimeError(
                    f"Lost connection while checking processing status for '{label}': {poll_exc}"
                ) from poll_exc
            if status_cb:
                status_cb(
                    "INDEX",
                    f"Reconnecting to status check ({consecutive_poll_errors}/{_MAX_POLL_RETRIES})…",
                )
            time.sleep(min(4.0, 1.0 * consecutive_poll_errors))

    if state_str != "ACTIVE":
        err_detail = getattr(gemini_file, "error", None)
        delete_remote_file(client, file_name)
        suffix = f" ({err_detail})" if err_detail else ""
        raise RuntimeError(f"Gemini file processing failed (state: {state_str or 'UNKNOWN'}){suffix}.")

    if status_cb:
        status_cb("READY", f"Indexed {label} ({time.monotonic() - start_time:.1f}s)")
    return gemini_file


def needs_remote_upload(item: dict[str, Any]) -> bool:
    """Determine whether an item needs the Gemini Files API or can be sent inline (instant)."""
    category = item.get("category", "text")
    size = int(item.get("size") or 0)
    if category == "text":
        return False
    if category == "image" and size <= INLINE_IMAGE_MAX_BYTES:
        return False
    if category in ("document", "audio") and size <= INLINE_MEDIA_MAX_BYTES:
        return False
    return True


def ensure_gemini_file_ready(
    client: genai.Client,
    item: dict[str, Any],
    status_cb: Callable[[str, str], None] | None = None,
    force_refresh: bool = False,
) -> bool:
    """Ensure a content item requiring Gemini Files API has a fresh, active URI.

    Returns True if `item` metadata was mutated and should be persisted.
    """
    if not needs_remote_upload(item):
        return False

    now = time.time()
    gemini_name = item.get("gemini_name")
    gemini_uri = item.get("gemini_uri")
    uploaded_at = float(item.get("uploaded_at") or 0.0)
    is_stale = force_refresh or (now - uploaded_at) > REMOTE_FILE_TTL_SECONDS

    if gemini_name and gemini_uri and not is_stale and item.get("sync_status") == "ready":
        return False

    if gemini_name and not force_refresh:
        try:
            refreshed = client.files.get(name=gemini_name)
            raw_state = getattr(refreshed, "state", "")
            state_str = str(getattr(raw_state, "name", None) or raw_state).upper().split(".")[-1]
            if state_str == "ACTIVE":
                item["gemini_uri"] = refreshed.uri
                item["mime_type"] = refreshed.mime_type or item.get("mime_type") or guess_mime_type(item.get("name", ""))
                item["uploaded_at"] = now
                item["sync_status"] = "ready"
                item["sync_error"] = ""
                return True
        except Exception:
            pass

    local_path = item.get("local_path")
    if not local_path or not os.path.exists(local_path):
        if item.get("r2_key") and status_cb:
            status_cb("DOWNLOAD", f"Fetching {item.get('name', 'file')} from cloud storage…")
        try:
            local_path = ensure_local_cache(item)
        except Exception as exc:
            item["sync_status"] = "error"
            item["sync_error"] = f"Cloud download failed: {exc}"
            raise

    if not local_path or not os.path.exists(local_path):
        item["sync_status"] = "error"
        item["sync_error"] = "Stored file is missing from cloud and local cache."
        raise FileNotFoundError(
            f"Remote file expired and stored copy is missing for '{item.get('name')}'."
        )

    resolved_mime = item.get("mime_type") or guess_mime_type(item.get("name") or local_path)
    try:
        gemini_file = upload_and_wait(
            client,
            local_path=local_path,
            display_name=item.get("name"),
            mime_type=resolved_mime,
            status_cb=status_cb,
        )
    except Exception as exc:
        item["sync_status"] = "error"
        item["sync_error"] = str(exc)
        raise

    item["gemini_name"] = gemini_file.name
    item["gemini_uri"] = gemini_file.uri
    item["mime_type"] = gemini_file.mime_type or resolved_mime
    item["uploaded_at"] = time.time()
    item["sync_status"] = "ready"
    item["sync_error"] = ""
    return True


def parse_subtitle_cues(raw_text: str, ext: str) -> str:
    """Normalize SRT/VTT subtitles into compact `[timestamp] dialogue` lines."""
    lines = raw_text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    current_ts = ""
    buffer: list[str] = []

    ts_pattern = re.compile(
        r"(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3})\s*-->\s*(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3})"
    )

    def flush() -> None:
        if buffer:
            joined = " ".join(s.strip() for s in buffer if s.strip())
            if joined:
                prefix = f"[{current_ts}] " if current_ts else ""
                out.append(f"{prefix}{joined}")
            buffer.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if ext == ".vtt" and stripped.upper().startswith(("WEBVTT", "NOTE", "STYLE")):
            continue
        if stripped.isdigit() and not buffer:
            continue
        match = ts_pattern.search(stripped)
        if match:
            flush()
            start = match.group(1).replace(",", ".").split(".")[0]
            current_ts = start
            continue
        cleaned = re.sub(r"<[^>]+>", "", stripped)
        if cleaned:
            buffer.append(cleaned)

    flush()
    return "\n".join(out) if out else raw_text


def _item_to_parts(item: dict[str, Any], idx: int, transcript_sync: bool) -> list[types.Part]:
    name = item.get("name", f"item_{idx}")
    category = item.get("category", "text")
    mime_type = item.get("mime_type") or guess_mime_type(name)
    note = (item.get("note") or "").strip()
    label = f"[Content #{idx}: {name} | type={category}]"
    if note:
        label += f" Note: {note}"

    if category == "text":
        raw = read_item_text(item)
        if raw is not None:
            ext = os.path.splitext(name)[1].lower()
            body = parse_subtitle_cues(raw, ext) if (transcript_sync and ext in (".srt", ".vtt")) else raw
            if len(body) > MAX_TEXT_CHARS:
                body = body[:MAX_TEXT_CHARS] + "\n\n[truncated]"
            return [types.Part.from_text(text=f"{label}\n```\n{body}\n```")]
        return []

    if not needs_remote_upload(item):
        raw_bytes = read_item_bytes(item)
        if raw_bytes is not None:
            return [
                types.Part.from_text(text=label),
                types.Part.from_bytes(data=raw_bytes, mime_type=mime_type),
            ]

    gemini_uri = item.get("gemini_uri")
    if gemini_uri:
        return [
            types.Part.from_text(text=label),
            types.Part.from_uri(file_uri=gemini_uri, mime_type=mime_type),
        ]
    return []


def build_contents(
    active_items: list[dict[str, Any]],
    messages: list[dict[str, Any]],
    enabled_plugins: list[str],
    audio_prompt_bytes: bytes | None = None,
    audio_prompt_mime: str = "audio/wav",
) -> list[types.Content]:
    """Build valid, strictly alternating multi-turn Gemini Content list.

    - Excludes assistant error placeholder records so failures never poison context.
    - Merges consecutive same-role messages (prevents Gemini 400 / silent failures after retries).
    - Always attaches active workspace content to the first user turn.
    - Keeps recent history lean (`MAX_HISTORY_MESSAGES`) for faster responses.
    """
    transcript_sync = "transcript_sync" in enabled_plugins
    media_parts: list[types.Part] = []
    for idx, item in enumerate(active_items, start=1):
        media_parts.extend(_item_to_parts(item, idx, transcript_sync=transcript_sync))

    # Filter out UI-only error records
    clean_msgs = [
        m for m in messages
        if not (m.get("role") == "assistant" and m.get("status") == "error")
    ]
    if len(clean_msgs) > MAX_HISTORY_MESSAGES:
        clean_msgs = clean_msgs[-MAX_HISTORY_MESSAGES:]

    # Ensure conversation sent to Gemini starts with a user turn
    while clean_msgs and clean_msgs[0].get("role") != "user":
        clean_msgs.pop(0)

    merged_turns: list[tuple[str, list[types.Part]]] = []
    last_user_idx = max((i for i, m in enumerate(clean_msgs) if m.get("role") == "user"), default=-1)

    for idx, msg in enumerate(clean_msgs):
        role = "model" if msg.get("role") == "assistant" else "user"
        parts: list[types.Part] = []

        if role == "user" and not merged_turns and media_parts:
            parts.extend(media_parts)

        if role == "user" and idx == last_user_idx and audio_prompt_bytes:
            parts.append(types.Part.from_bytes(data=audio_prompt_bytes, mime_type=audio_prompt_mime))

        text_content = (msg.get("content") or "").strip()
        if text_content:
            parts.append(types.Part.from_text(text=text_content))

        if not parts:
            continue

        # Merge consecutive turns with the same role to guarantee strict alternation
        if merged_turns and merged_turns[-1][0] == role:
            merged_turns[-1][1].extend(parts)
        else:
            merged_turns.append((role, parts))

    if not merged_turns and (media_parts or audio_prompt_bytes):
        fallback_parts = list(media_parts)
        if audio_prompt_bytes:
            fallback_parts.append(types.Part.from_bytes(data=audio_prompt_bytes, mime_type=audio_prompt_mime))
        fallback_parts.append(types.Part.from_text(text="Analyze the attached content clearly."))
        merged_turns.append(("user", fallback_parts))

    return [types.Content(role=role, parts=parts) for role, parts in merged_turns]


def build_generate_config(
    system_instruction: str,
    enabled_plugins: list[str],
    temperature: float = 0.7,
    speed_mode: str = "Fast",
    include_tools: bool = True,
    include_thinking: bool = True,
) -> types.GenerateContentConfig:
    """Assemble GenerateContentConfig tuned for low latency (`Fast`) or depth (`Deep`)."""
    tools: list[types.Tool] = []
    if include_tools:
        if "google_search" in enabled_plugins:
            tools.append(types.Tool(google_search=types.GoogleSearch()))
        if "code_execution" in enabled_plugins:
            tools.append(types.Tool(code_execution=types.ToolCodeExecution()))
        if "url_context" in enabled_plugins:
            tools.append(types.Tool(url_context=types.UrlContext()))

    kwargs: dict[str, Any] = {
        "system_instruction": system_instruction,
        "temperature": float(temperature),
    }
    if tools:
        kwargs["tools"] = tools

    if include_thinking and hasattr(types, "ThinkingConfig"):
        deep_plugin = "deep_reasoning" in enabled_plugins
        if hasattr(types, "ThinkingLevel"):
            if deep_plugin or speed_mode == "Deep":
                kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_level=types.ThinkingLevel.HIGH,
                    include_thoughts=deep_plugin,
                )
            elif speed_mode == "Balanced":
                kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_level=types.ThinkingLevel.LOW,
                    include_thoughts=False,
                )
            else:
                kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_level=types.ThinkingLevel.MINIMAL,
                    include_thoughts=False,
                )
        elif deep_plugin:
            kwargs["thinking_config"] = types.ThinkingConfig(include_thoughts=True)

    return types.GenerateContentConfig(**kwargs)


def classify_gemini_error(exc: Exception) -> str:
    """Categorize common Gemini API errors for automatic recovery retries."""
    msg = str(exc).lower()
    if any(k in msg for k in ("not_found", "404", "permission_denied", "403", "file uri", "expired", "failed_precondition")):
        if any(k in msg for k in ("file", "uri", "resource", "state", "media")):
            return "file_expired"
    if any(k in msg for k in ("thinking", "thinking_level", "thinking_config", "include_thoughts", "minimal")):
        return "thinking_unsupported"
    if any(k in msg for k in ("tool", "url_context", "google_search", "code_execution", "unsupported")):
        return "tools_unsupported"
    return "other"


def extract_grounding_sources(response_chunk: Any) -> list[dict[str, str]]:
    """Extract unique web citation links from Gemini grounding metadata."""
    sources: list[dict[str, str]] = []
    candidates = getattr(response_chunk, "candidates", None) or []
    for cand in candidates:
        gm = getattr(cand, "grounding_metadata", None)
        if gm is not None:
            for gchunk in getattr(gm, "grounding_chunks", None) or []:
                web = getattr(gchunk, "web", None)
                if web and getattr(web, "uri", None):
                    sources.append(
                        {
                            "title": getattr(web, "title", None) or web.uri,
                            "uri": web.uri,
                        }
                    )
        ucm = getattr(cand, "url_context_metadata", None)
        if ucm is not None:
            for meta in getattr(ucm, "url_metadata", None) or []:
                url = getattr(meta, "retrieved_url", None)
                if url:
                    sources.append({"title": url, "uri": url})
    return sources


def _enum_name(val: Any) -> str:
    if val is None:
        return ""
    name = getattr(val, "name", None)
    if name:
        return str(name).upper()
    s = str(val).upper()
    return s.split(".")[-1]


def stream_gemini_events(response_stream: Iterator[Any]) -> Iterator[dict[str, Any]]:
    """Yield normalized events: text, thought, code, code_result, source, warning."""
    seen_uris: set[str] = set()
    emitted_text = False
    last_finish_reason = ""
    block_reason = ""

    for chunk in response_stream:
        pf = getattr(chunk, "prompt_feedback", None)
        if pf is not None:
            br = _enum_name(getattr(pf, "block_reason", None))
            if br and br != "BLOCK_REASON_UNSPECIFIED":
                block_reason = br

        for src in extract_grounding_sources(chunk):
            if src["uri"] not in seen_uris:
                seen_uris.add(src["uri"])
                yield {"type": "source", "source": src}

        candidates = getattr(chunk, "candidates", None) or []
        if not candidates:
            continue

        cand = candidates[0]
        fr = _enum_name(getattr(cand, "finish_reason", None))
        if fr:
            last_finish_reason = fr

        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) if content else None
        if not parts:
            continue

        for part in parts:
            part_text = getattr(part, "text", None)
            if getattr(part, "thought", False) and part_text:
                yield {"type": "thought", "value": part_text}
                continue

            exec_code = getattr(part, "executable_code", None)
            if exec_code is not None and getattr(exec_code, "code", None):
                lang = str(getattr(exec_code, "language", "python")).lower()
                if "python" in lang:
                    lang = "python"
                yield {"type": "code", "lang": lang, "code": exec_code.code}
                continue

            exec_res = getattr(part, "code_execution_result", None)
            if exec_res is not None:
                output = getattr(exec_res, "output", "") or ""
                yield {"type": "code_result", "output": str(output)}
                continue

            if part_text:
                emitted_text = True
                yield {"type": "text", "value": part_text}

    if not emitted_text:
        if block_reason:
            yield {
                "type": "warning",
                "value": f"Request was blocked by model safety policy ({block_reason}). Try rephrasing your prompt.",
            }
        elif last_finish_reason and last_finish_reason not in _NORMAL_FINISH_REASONS:
            yield {
                "type": "warning",
                "value": f"Generation ended without text (reason: {last_finish_reason}). Try again or simplify the prompt.",
            }


def export_chat_markdown(workspace: dict[str, Any], chat: dict[str, Any]) -> str:
    lines = [
        f"# {workspace.get('icon', '')} {workspace.get('name', 'Workspace')} — {chat.get('title', 'Chat')}",
        "",
        f"- **Model:** `{MODEL_NAME}`",
        f"- **Speed Mode:** {workspace.get('speed_mode', 'Fast')}",
        f"- **Response Style:** {workspace.get('response_style', 'Balanced')}",
        f"- **Active Plugins:** {', '.join(workspace.get('enabled_plugins', [])) or 'None'}",
        f"- **Content Files:** {', '.join(c['name'] for c in workspace.get('contents', []) if c.get('active', True)) or 'None'}",
        "",
        "---",
        "",
    ]
    for msg in chat.get("messages", []):
        if msg.get("status") == "error":
            continue
        role_label = "You" if msg["role"] == "user" else "Assistant"
        lines.append(f"### {role_label}")
        if msg.get("attachments"):
            lines.append(f"*Attached:* {', '.join(msg['attachments'])}")
            lines.append("")
        lines.append(msg.get("content", ""))
        if msg.get("sources"):
            lines.append("")
            lines.append("**Sources:**")
            for src in msg["sources"]:
                lines.append(f"- [{src.get('title', src['uri'])}]({src['uri']})")
        lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines)


def export_chat_json(workspace: dict[str, Any], chat: dict[str, Any]) -> str:
    payload = {
        "workspace": {
            "id": workspace.get("id"),
            "name": workspace.get("name"),
            "speed_mode": workspace.get("speed_mode", "Fast"),
            "response_style": workspace.get("response_style"),
            "enabled_plugins": workspace.get("enabled_plugins", []),
            "active_content": [
                {"name": c["name"], "category": c["category"], "size": c["size"]}
                for c in workspace.get("contents", [])
                if c.get("active", True)
            ],
        },
        "chat": {
            "id": chat.get("id"),
            "title": chat.get("title"),
            "messages": chat.get("messages", []),
        },
        "model": MODEL_NAME,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)
