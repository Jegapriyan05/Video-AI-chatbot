"""Optix — ChatGPT-style multimodal workspace with plugins & multi-content library."""

from __future__ import annotations

import html
import os
import time
from pathlib import Path
from typing import Any

import streamlit as st
from dotenv import load_dotenv
from google import genai

from gemini_service import (
    MODEL_NAME,
    build_contents,
    build_generate_config,
    classify_gemini_error,
    delete_remote_file,
    ensure_gemini_file_ready,
    export_chat_json,
    export_chat_markdown,
    guess_mime_type,
    needs_remote_upload,
    parse_subtitle_cues,
    stream_gemini_events,
    upload_and_wait,
)
from plugins import (
    PLUGINS,
    PLUGIN_CATEGORIES,
    build_combined_system_instruction,
    get_enabled_plugin_specs,
    get_starter_prompts,
)
from storage import (
    CATEGORY_META,
    SPEED_MODES,
    SUPPORTED_EXTENSIONS,
    WORKSPACE_ACCENTS,
    StorageError,
    add_message,
    auto_title_chat,
    create_chat,
    create_workspace,
    delete_chat,
    delete_workspace,
    detect_category,
    find_existing_content,
    format_bytes,
    get_active_chat,
    get_active_contents,
    get_active_workspace,
    get_presigned_url,
    get_storage_label,
    is_r2_configured,
    item_has_stored_file,
    list_chats_sorted,
    load_state,
    read_item_text,
    reconcile_disk_uploads,
    remove_content_item,
    save_state,
    save_uploaded_content,
    switch_workspace,
)
from ui_styles import get_custom_css

# ---------------------------------------------------------------------------
# Bootstrap & API Client
# ---------------------------------------------------------------------------
load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    try:
        api_key = st.secrets.get("GEMINI_API_KEY")
    except Exception:
        api_key = None

st.set_page_config(
    page_title="Optix",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded",
)

if "studio" not in st.session_state:
    try:
        st.session_state.studio = load_state()
    except StorageError as exc:
        st.error(f"Cloud storage error: {exc}")
        st.stop()
    recovered_files = reconcile_disk_uploads(st.session_state.studio)
    if recovered_files:
        names = ", ".join(r["name"] for r in recovered_files[:3])
        extra = f" (+{len(recovered_files) - 3} more)" if len(recovered_files) > 3 else ""
        st.session_state.last_upload_notice = (
            f"Recovered {len(recovered_files)} cached file(s) from disk: {names}{extra}. "
            "Open Content → click Sync to Gemini to finish indexing."
        )
if "active_view" not in st.session_state:
    st.session_state.active_view = "Chat"
if "pending_prompt" not in st.session_state:
    st.session_state.pending_prompt = None
if "pending_regenerate" not in st.session_state:
    st.session_state.pending_regenerate = False
if "content_uploader_key" not in st.session_state:
    st.session_state.content_uploader_key = 0
if "chat_uploader_key" not in st.session_state:
    st.session_state.chat_uploader_key = 0
if "last_upload_errors" not in st.session_state:
    st.session_state.last_upload_errors = []
if "last_upload_notice" not in st.session_state:
    st.session_state.last_upload_notice = ""

state = st.session_state.studio
active_ws = get_active_workspace(state)
active_chat = get_active_chat(state)

st.markdown(get_custom_css(active_ws.get("color", "#10a37f")), unsafe_allow_html=True)

if not api_key:
    st.error(
        "GEMINI_API_KEY is not set. Add it to your `.env` file locally, "
        "or to Streamlit Community Cloud Secrets (`GEMINI_API_KEY = \"...\"`), "
        "and restart the app."
    )
    st.stop()


@st.cache_resource
def get_client(key: str) -> genai.Client:
    return genai.Client(api_key=key)


client = get_client(api_key)


# ---------------------------------------------------------------------------
# Helper Functions & Industrial Loading Components
# ---------------------------------------------------------------------------
USER_AVATAR = ":material/person:"
ASSISTANT_AVATAR = ":material/neurology:"


def _upload_stages() -> tuple[str, ...]:
    return ("CLOUD", "UPLOAD", "INDEX", "READY") if is_r2_configured() else ("CACHE", "UPLOAD", "INDEX", "READY")


def _safe_url(url: str) -> str:
    trimmed = (url or "").strip()
    if trimmed.startswith(("https://", "http://")):
        return html.escape(trimmed, quote=True)
    return "#"


def render_industrial_loader_html(
    stage: str,
    detail: str = "",
    *,
    percent: int | None = None,
    steps: tuple[str, ...] | None = None,
) -> str:
    safe_stage = html.escape(stage.upper())
    safe_detail = html.escape(detail)
    if percent is not None:
        clamped = max(0, min(100, int(percent)))
        bar_html = f'<div class="vm-loader-bar-fixed" style="width:{clamped}%;"></div>'
    else:
        bar_html = '<div class="vm-loader-bar"></div>'

    steps_html = ""
    if steps:
        cur_idx = steps.index(stage.upper()) if stage.upper() in steps else 0
        items = []
        for idx, name in enumerate(steps, start=1):
            cls = "vm-step vm-step-done" if idx - 1 < cur_idx else ("vm-step vm-step-active" if idx - 1 == cur_idx else "vm-step")
            marker = "■" if idx - 1 <= cur_idx else "□"
            items.append(f'<span class="{cls}">{marker} {idx:02d} {html.escape(name)}</span>')
        steps_html = f'<div class="vm-step-row">{"".join(items)}</div>'

    return (
        f'<div class="vm-loader-card">'
        f'<div class="vm-loader-top">'
        f'<span class="vm-loader-stage"><span class="vm-loader-indicator"></span>{safe_stage}</span>'
        f'<span class="vm-loader-detail">{safe_detail}</span>'
        f'</div>'
        f'<div class="vm-loader-track">{bar_html}</div>'
        f'{steps_html}'
        f'</div>'
    )


def _safe_media_preview(item: dict[str, Any], key_prefix: str = "prev") -> None:
    """Render media previews safely from local cache or Cloudflare R2 signed URLs."""
    local_path = item.get("local_path")
    has_local = bool(local_path and os.path.exists(local_path))
    has_r2 = bool(item.get("r2_key") and is_r2_configured())
    if not has_local and not has_r2:
        st.caption("Stored file not found.")
        return

    cat = item.get("category")
    size = int(item.get("size") or 0)
    try:
        if cat == "text":
            raw = read_item_text(item)
            if raw is None:
                st.caption("Text file unavailable.")
                return
            ext = os.path.splitext(item["name"])[1].lower()
            preview = parse_subtitle_cues(raw, ext) if ext in (".srt", ".vtt") else raw
            st.code(preview[:5000] + ("\n…[truncated preview]" if len(preview) > 5000 else ""), language="text")
            return

        if cat == "document":
            st.info("PDF ready for Gemini multimodal analysis (visual layout + text).")
            if has_r2:
                url = get_presigned_url(item)
                if url:
                    st.link_button("Open PDF", url, icon=":material/open_in_new:")
            return

        media_source: str | None = local_path if has_local else get_presigned_url(item)
        if not media_source:
            st.caption("Preview URL unavailable.")
            return

        if cat == "video":
            if size > 30 * 1024 * 1024:
                load_prev = st.checkbox(
                    f"Load video preview ({format_bytes(size)})",
                    value=False,
                    key=f"{key_prefix}_load_{item['id']}",
                )
                if load_prev:
                    st.video(media_source)
            else:
                st.video(media_source)
        elif cat == "audio":
            st.audio(media_source)
        elif cat == "image":
            st.image(media_source, use_container_width=True)
    except Exception as exc:
        st.caption(f"Preview unavailable: {exc}")


def sync_content_item(item: dict[str, Any]) -> bool:
    """Sync a single cached content item to Gemini Files API with persistent state updates."""
    panel = st.empty()
    filename = item.get("name", "file")
    stages = _upload_stages()

    def show(stage: str, detail: str) -> None:
        panel.markdown(
            render_industrial_loader_html(stage=stage, detail=detail, steps=stages),
            unsafe_allow_html=True,
        )

    item["sync_status"] = "uploading"
    item["sync_error"] = ""
    save_state(state)

    try:
        ensure_gemini_file_ready(
            client,
            item,
            status_cb=show,
            force_refresh=not bool(item.get("gemini_uri")),
        )
        item["sync_status"] = "ready"
        item["sync_error"] = ""
        save_state(state)
        st.session_state.last_upload_errors = []
        st.session_state.last_upload_notice = f"Synced {filename} to Gemini — ready to chat."
        panel.empty()
        return True
    except Exception as exc:
        item["sync_status"] = "error"
        item["sync_error"] = str(exc)
        save_state(state)
        st.session_state.last_upload_errors = [f"{filename}: {exc}"]
        panel.empty()
        return False


def ingest_uploaded_files(
    uploaded_files: list[Any],
    ws: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Stream uploaded files to disk, persist state BEFORE Gemini upload, and keep failures recoverable."""
    attached_names: list[str] = []
    errors: list[str] = []

    if not uploaded_files:
        return attached_names, errors

    panel = st.empty()
    total = len(uploaded_files)
    t0 = time.monotonic()
    using_r2 = is_r2_configured()
    stages = _upload_stages()
    store_stage = "CLOUD" if using_r2 else "CACHE"

    def show_progress(file_idx: int, stage: str, detail: str, pct: int | None = None) -> None:
        prefix = f"[{file_idx}/{total}] " if total > 1 else ""
        panel.markdown(
            render_industrial_loader_html(
                stage=stage,
                detail=f"{prefix}{detail}",
                percent=pct,
                steps=stages,
            ),
            unsafe_allow_html=True,
        )

    for idx, uf in enumerate(uploaded_files, start=1):
        filename = uf.name
        reported_size = int(getattr(uf, "size", 0) or 0)
        mime_type = getattr(uf, "type", None) or guess_mime_type(filename)
        category = detect_category(filename)
        base_pct = int(((idx - 1) / max(1, total)) * 100)

        existing = find_existing_content(ws, filename, reported_size) if reported_size > 0 else None
        if existing is not None:
            existing["active"] = True
            needs_sync = needs_remote_upload(existing) and (
                existing.get("sync_status") != "ready" or not existing.get("gemini_uri")
            )
            if needs_sync:
                existing["sync_status"] = "uploading"
                existing["sync_error"] = ""
                save_state(state)
                try:
                    ensure_gemini_file_ready(
                        client,
                        existing,
                        status_cb=lambda stg, msg, _i=idx: show_progress(_i, stg, msg, None),
                        force_refresh=not bool(existing.get("gemini_uri")),
                    )
                    attached_names.append(existing.get("name", filename))
                except Exception as exc:
                    existing["sync_status"] = "error"
                    existing["sync_error"] = str(exc)
                    save_state(state)
                    errors.append(f"{filename}: {exc}")
            else:
                save_state(state)
                attached_names.append(existing.get("name", filename))
                show_progress(idx, "READY", f"Re-linked {filename} ({format_bytes(reported_size)})", base_pct + int(100 / total))
            continue

        save_msg = f"Uploading {filename} to Cloudflare R2…" if using_r2 else f"Saving {filename}…"
        show_progress(idx, store_stage, save_msg, base_pct + 10)
        try:
            content_id, staged_path, r2_key, size = save_uploaded_content(
                ws["id"],
                filename,
                uf,
                mime_type=mime_type,
            )
        except Exception as exc:
            dest_lbl = "cloud storage" if using_r2 else "locally"
            errors.append(f"{filename}: failed to save {dest_lbl} ({exc})")
            continue

        item: dict[str, Any] = {
            "id": content_id,
            "name": filename,
            "category": category,
            "mime_type": mime_type,
            "size": size,
            "storage": "r2" if r2_key else "local",
            "r2_key": r2_key,
            "local_path": None if r2_key else staged_path,
            "gemini_name": None,
            "gemini_uri": None,
            "uploaded_at": 0.0,
            "active": True,
            "note": "",
            "sync_status": "uploading" if needs_remote_upload({"category": category, "size": size}) else "ready",
            "sync_error": "",
        }

        # Persist BEFORE remote Gemini upload so refreshes/timeouts never orphan files
        ws.setdefault("contents", []).append(item)
        save_state(state)

        try:
            if needs_remote_upload(item):
                gemini_file = upload_and_wait(
                    client,
                    local_path=staged_path,
                    display_name=filename,
                    mime_type=mime_type,
                    status_cb=lambda stg, msg, _i=idx: show_progress(_i, stg, msg, None),
                )
                item["gemini_name"] = gemini_file.name
                item["gemini_uri"] = gemini_file.uri
                item["mime_type"] = gemini_file.mime_type or mime_type
                item["uploaded_at"] = time.time()
                item["sync_status"] = "ready"
                item["sync_error"] = ""
                save_state(state)
            else:
                item["uploaded_at"] = time.time()
                item["sync_status"] = "ready"
                save_state(state)
                show_progress(
                    idx,
                    "READY",
                    f"Inline ready · {filename} ({format_bytes(size)})",
                    int((idx / total) * 100),
                )

            attached_names.append(filename)
        except Exception as exc:
            # Keep stored file so user can retry Sync without re-uploading from browser
            item["sync_status"] = "error"
            item["sync_error"] = str(exc)
            save_state(state)
            saved_lbl = "saved to cloud" if r2_key else "saved locally"
            errors.append(f"{filename}: {exc} ({saved_lbl} — click Retry Sync in Content)")

    elapsed = time.monotonic() - t0
    if errors:
        st.session_state.last_upload_errors = errors
    else:
        st.session_state.last_upload_errors = []
    if attached_names:
        st.session_state.last_upload_notice = f"{len(attached_names)} file(s) synced in {elapsed:.1f}s."
    elif not errors:
        st.session_state.last_upload_notice = ""

    panel.empty()
    return attached_names, errors


def render_sources_html(sources: list[dict[str, str]]) -> str:
    if not sources:
        return ""
    chips = []
    for src in sources[:8]:
        href = _safe_url(src.get("uri", ""))
        title = html.escape((src.get("title") or src.get("uri") or "Source")[:48])
        chips.append(
            f'<a class="vm-source-chip" href="{href}" target="_blank" rel="noopener noreferrer">'
            f"↗ {title}</a>"
        )
    return f'<div class="vm-sources">{"".join(chips)}</div>'


def render_message_extras(msg: dict[str, Any]) -> None:
    if msg.get("notice"):
        st.markdown(
            f'<div class="vm-notice-bar"><span>INFO</span><span>{html.escape(msg["notice"])}</span></div>',
            unsafe_allow_html=True,
        )

    if msg.get("thoughts"):
        with st.expander("Reasoning trace", icon=":material/psychology:", expanded=False):
            st.markdown(msg["thoughts"])

    if msg.get("code_blocks"):
        with st.expander(f"Code execution ({len(msg['code_blocks'])} step(s))", icon=":material/terminal:", expanded=False):
            for block in msg["code_blocks"]:
                if block.get("code"):
                    st.code(block["code"], language=block.get("lang", "python"))
                if block.get("output"):
                    st.caption("Output")
                    st.code(block["output"], language="text")

    if msg.get("sources"):
        st.markdown(render_sources_html(msg["sources"]), unsafe_allow_html=True)


def run_assistant_turn(
    ws: dict[str, Any],
    chat: dict[str, Any],
    audio_prompt_bytes: bytes | None = None,
    audio_prompt_mime: str = "audio/wav",
) -> None:
    """Stream Gemini response with industrial loader, latency tuning, and automatic recovery."""
    active_items = get_active_contents(ws)
    enabled_plugins = list(ws.get("enabled_plugins", []))
    speed_mode = ws.get("speed_mode", "Fast")

    with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
        loader_box = st.empty()
        notice_box = st.empty()
        thoughts_box = st.empty()
        code_box = st.empty()
        text_box = st.empty()
        sources_box = st.empty()

        t_start = time.monotonic()
        loader_box.markdown(
            render_industrial_loader_html(
                stage="SYNCING CONTEXT" if active_items else "INITIALIZING",
                detail=f"{MODEL_NAME} · {speed_mode.upper()} MODE",
            ),
            unsafe_allow_html=True,
        )

        # Ensure any remote Gemini files are fresh before generating
        mutated = False
        remote_items = [it for it in active_items if needs_remote_upload(it)]
        if remote_items:
            try:
                for it in remote_items:
                    if ensure_gemini_file_ready(
                        client,
                        it,
                        status_cb=lambda stg, msg: loader_box.markdown(
                            render_industrial_loader_html(stage=stg, detail=msg),
                            unsafe_allow_html=True,
                        ),
                    ):
                        mutated = True
                if mutated:
                    save_state(state)
            except Exception as exc:
                save_state(state)
                loader_box.empty()
                err_msg = f"Media sync failed: {exc}"
                add_message(chat, role="assistant", content=err_msg, status="error")
                save_state(state)
                st.markdown(f'<div class="vm-error-card">{html.escape(err_msg)}</div>', unsafe_allow_html=True)
                return

        system_instruction = build_combined_system_instruction(
            base_instruction=ws.get("system_instruction", ""),
            response_style=ws.get("response_style", "Balanced"),
            enabled_ids=enabled_plugins,
            active_content_count=len(active_items),
        )
        contents = build_contents(
            active_items=active_items,
            messages=chat["messages"],
            enabled_plugins=enabled_plugins,
            audio_prompt_bytes=audio_prompt_bytes,
            audio_prompt_mime=audio_prompt_mime,
        )

        if not contents:
            loader_box.empty()
            err_msg = "Message payload was empty. Please enter a prompt or attach a valid file."
            add_message(chat, role="assistant", content=err_msg, status="error")
            save_state(state)
            st.markdown(f'<div class="vm-error-card">{html.escape(err_msg)}</div>', unsafe_allow_html=True)
            return

        include_tools = True
        include_thinking = True
        refreshed_files = False
        notices: list[str] = []

        text_acc: list[str] = []
        thought_acc: list[str] = []
        code_blocks: list[dict[str, str]] = []
        sources: list[dict[str, str]] = []
        stream_warning = ""
        last_error: Exception | None = None

        for attempt in range(3):
            text_acc.clear()
            thought_acc.clear()
            code_blocks.clear()
            sources.clear()
            stream_warning = ""
            last_error = None

            loader_box.markdown(
                render_industrial_loader_html(
                    stage="GENERATING" if attempt == 0 else f"RETRY {attempt}",
                    detail=f"{MODEL_NAME} · {speed_mode.upper()} MODE · {len(active_items)} file(s)",
                ),
                unsafe_allow_html=True,
            )

            config = build_generate_config(
                system_instruction=system_instruction,
                enabled_plugins=enabled_plugins,
                temperature=ws.get("temperature", 0.7),
                speed_mode=speed_mode,
                include_tools=include_tools,
                include_thinking=include_thinking,
            )

            try:
                response_stream = client.models.generate_content_stream(
                    model=MODEL_NAME,
                    contents=contents,
                    config=config,
                )

                first_token_seen = False
                last_render = 0.0

                for event in stream_gemini_events(response_stream):
                    etype = event["type"]
                    if etype == "text":
                        if not first_token_seen:
                            first_token_seen = True
                            loader_box.empty()
                        text_acc.append(event["value"])
                        now = time.monotonic()
                        if now - last_render >= 0.04:
                            text_box.markdown("".join(text_acc) + " ▎")
                            last_render = now
                    elif etype == "thought":
                        if not first_token_seen:
                            loader_box.markdown(
                                render_industrial_loader_html(
                                    stage="REASONING",
                                    detail=f"Elapsed {time.monotonic() - t_start:.1f}s",
                                ),
                                unsafe_allow_html=True,
                            )
                        thought_acc.append(event["value"])
                        with thoughts_box.expander("Reasoning trace…", icon=":material/psychology:", expanded=False):
                            st.markdown("".join(thought_acc))
                    elif etype == "code":
                        code_blocks.append({"lang": event["lang"], "code": event["code"], "output": ""})
                        with code_box.expander(f"Code execution ({len(code_blocks)} step(s))", icon=":material/terminal:", expanded=False):
                            for b in code_blocks:
                                if b.get("code"):
                                    st.code(b["code"], language=b.get("lang", "python"))
                                if b.get("output"):
                                    st.caption("Output")
                                    st.code(b["output"], language="text")
                    elif etype == "code_result":
                        if code_blocks:
                            code_blocks[-1]["output"] = event["output"]
                        else:
                            code_blocks.append({"lang": "text", "code": "", "output": event["output"]})
                        with code_box.expander(f"Code execution ({len(code_blocks)} step(s))", icon=":material/terminal:", expanded=False):
                            for b in code_blocks:
                                if b.get("code"):
                                    st.code(b["code"], language=b.get("lang", "python"))
                                if b.get("output"):
                                    st.caption("Output")
                                    st.code(b["output"], language="text")
                    elif etype == "source":
                        sources.append(event["source"])
                        sources_box.markdown(render_sources_html(sources), unsafe_allow_html=True)
                    elif etype == "warning":
                        stream_warning = event["value"]

                # Successful stream completion
                break

            except Exception as exc:
                last_error = exc
                if text_acc:
                    # Partial response already received — preserve it instead of discarding
                    notices.append(f"Stream interrupted after partial output: {exc}")
                    break

                kind = classify_gemini_error(exc)
                if kind == "file_expired" and remote_items and not refreshed_files:
                    refreshed_files = True
                    notices.append("Re-synced expired workspace media automatically.")
                    try:
                        for it in remote_items:
                            ensure_gemini_file_ready(
                                client,
                                it,
                                status_cb=lambda stg, msg: loader_box.markdown(
                                    render_industrial_loader_html(stage=stg, detail=msg),
                                    unsafe_allow_html=True,
                                ),
                                force_refresh=True,
                            )
                        save_state(state)
                        contents = build_contents(
                            active_items=active_items,
                            messages=chat["messages"],
                            enabled_plugins=enabled_plugins,
                            audio_prompt_bytes=audio_prompt_bytes,
                            audio_prompt_mime=audio_prompt_mime,
                        )
                        continue
                    except Exception as sync_exc:
                        last_error = sync_exc
                        break
                elif kind == "thinking_unsupported" and include_thinking:
                    include_thinking = False
                    notices.append("Fallback used: default model thinking mode.")
                    continue
                elif kind == "tools_unsupported" and include_tools:
                    include_tools = False
                    notices.append("Fallback used: disabled incompatible tool plugin for this turn.")
                    continue
                else:
                    break

        loader_box.empty()
        notice_str = " · ".join(notices)
        if notice_str:
            notice_box.markdown(
                f'<div class="vm-notice-bar"><span>INFO</span><span>{html.escape(notice_str)}</span></div>',
                unsafe_allow_html=True,
            )

        if last_error is not None and not text_acc:
            err_text = f"Reply failed: {last_error}"
            add_message(chat, role="assistant", content=err_text, status="error", notice=notice_str)
            save_state(state)
            text_box.markdown(f'<div class="vm-error-card">{html.escape(err_text)}</div>', unsafe_allow_html=True)
            return

        final_text = "".join(text_acc).strip()
        if not final_text:
            err_text = stream_warning or "No text response was returned. Try retrying or switching Speed Mode to Balanced."
            add_message(chat, role="assistant", content=err_text, status="error", notice=notice_str)
            save_state(state)
            text_box.markdown(f'<div class="vm-error-card">{html.escape(err_text)}</div>', unsafe_allow_html=True)
            return

        text_box.markdown(final_text)
        add_message(
            chat,
            role="assistant",
            content=final_text,
            sources=sources,
            thoughts="".join(thought_acc).strip(),
            code_blocks=code_blocks,
            plugins_used=enabled_plugins,
            status="ok",
            notice=notice_str,
        )
        save_state(state)


def queue_prompt(prompt_text: str) -> None:
    st.session_state.pending_prompt = prompt_text
    st.session_state.active_view = "Chat"
    st.rerun()


# ---------------------------------------------------------------------------
# Dialogs (Create Workspace / Confirm Delete)
# ---------------------------------------------------------------------------
@st.dialog("Create New Workspace", width="small")
def open_create_workspace_dialog() -> None:
    st.caption("Each workspace keeps its own content library, chats, instructions, and plugins.")
    ws_name = st.text_input("Workspace name", placeholder="e.g., Film School, Podcast Edits, Client Reviews")
    col1, col2 = st.columns([1, 2])
    with col1:
        ws_icon = st.text_input("Icon (emoji)", value="🚀", max_chars=4)
    with col2:
        accent_labels = {hex_code: label for hex_code, label in WORKSPACE_ACCENTS}
        ws_color = st.selectbox(
            "Accent color",
            options=list(accent_labels.keys()),
            format_func=lambda c: accent_labels[c],
        )
    ws_desc = st.text_input("Short description", placeholder="What kind of content lives here?")
    ws_sys = st.text_area(
        "Custom system instructions",
        placeholder="How should the AI analyze content in this workspace?",
        height=90,
    )
    plugin_opts = {p.id: f"{p.icon} {p.name}" for p in PLUGINS}
    ws_plugins = st.multiselect(
        "Enable plugins",
        options=list(plugin_opts.keys()),
        default=["deep_insight", "timestamp_scenes", "multi_compare"],
        format_func=lambda pid: plugin_opts[pid],
    )
    if st.button("Create Workspace", type="primary", use_container_width=True):
        if not ws_name.strip():
            st.warning("Please enter a workspace name.")
            return
        create_workspace(
            state,
            name=ws_name,
            icon=ws_icon or "🚀",
            color=ws_color,
            description=ws_desc,
            system_instruction=ws_sys,
            enabled_plugins=ws_plugins,
        )
        st.session_state.active_view = "Chat"
        st.rerun()


@st.dialog("Delete Workspace?", width="small")
def open_delete_workspace_dialog(ws: dict[str, Any]) -> None:
    st.warning(
        f"Delete **{ws['icon']} {ws['name']}** along with all "
        f"{len(ws.get('chats', {}))} chat(s) and {len(ws.get('contents', []))} stored file(s)?"
    )
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Cancel", use_container_width=True):
            st.rerun()
    with c2:
        if st.button("Delete permanently", type="primary", use_container_width=True):
            removed_contents = delete_workspace(state, ws["id"])
            for item in removed_contents:
                delete_remote_file(client, item.get("gemini_name"))
            st.rerun()


# ---------------------------------------------------------------------------
# Sidebar (ChatGPT-style Workspaces + Conversations)
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        """
        <div class="ox-brand">
            <div class="ox-brand-mark">O</div>
            <div>
                <div class="ox-brand-name">Optix</div>
                <div class="ox-brand-tag">Video &amp; Multimodal AI</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("＋ New chat", type="primary", use_container_width=True, key="sb_new_chat"):
        create_chat(state, active_ws["id"], "New chat")
        st.session_state.active_view = "Chat"
        st.rerun()

    # Clean workspace dropdown + tiny add button (replaces stacked buttons)
    st.markdown('<div class="ox-label">Workspace</div>', unsafe_allow_html=True)
    ws_ids = list(state["workspaces"].keys())
    ws_col, add_ws_col = st.columns([4.2, 1])
    with ws_col:
        chosen_ws = st.selectbox(
            "Workspace",
            options=ws_ids,
            index=ws_ids.index(active_ws["id"]) if active_ws["id"] in ws_ids else 0,
            format_func=lambda wid: f"{state['workspaces'][wid]['icon']} {state['workspaces'][wid]['name']}",
            label_visibility="collapsed",
            key="sb_ws_select",
        )
        if chosen_ws != active_ws["id"]:
            switch_workspace(state, chosen_ws)
            st.session_state.active_view = "Chat"
            st.rerun()
    with add_ws_col:
        if st.button("＋", key="sb_new_ws", help="Create new workspace", use_container_width=True):
            open_create_workspace_dialog()

    # Conversations inside active workspace
    st.markdown('<div class="ox-label">Recent chats</div>', unsafe_allow_html=True)
    chats_sorted = list_chats_sorted(active_ws)
    search_q = ""
    if len(chats_sorted) > 5:
        search_q = st.text_input(
            "Filter chats",
            placeholder="Search…",
            label_visibility="collapsed",
            key="sb_chat_search",
        ).strip().lower()

    for ch in chats_sorted:
        if search_q and search_q not in ch["title"].lower():
            continue
        is_active_chat = ch["id"] == active_chat["id"] and st.session_state.active_view == "Chat"
        prefix = "📌 " if ch.get("pinned") else ""
        short_title = ch["title"][:28] + ("…" if len(ch["title"]) > 28 else "")

        col_btn, col_menu = st.columns([5, 1])
        with col_btn:
            if st.button(
                f"{prefix}{short_title}",
                key=f"ch_open_{ch['id']}",
                type="primary" if is_active_chat else "secondary",
                use_container_width=True,
            ):
                state["active_chat_id"] = ch["id"]
                save_state(state)
                st.session_state.active_view = "Chat"
                st.rerun()
        with col_menu:
            with st.popover("⋯", use_container_width=True):
                new_title = st.text_input("Rename", value=ch["title"], key=f"ch_ren_in_{ch['id']}")
                if st.button("Save", key=f"ch_ren_btn_{ch['id']}", use_container_width=True):
                    ch["title"] = new_title.strip() or "Untitled chat"
                    ch["updated_at"] = time.time()
                    save_state(state)
                    st.rerun()
                pin_lbl = "Unpin" if ch.get("pinned") else "Pin"
                if st.button(pin_lbl, key=f"ch_pin_{ch['id']}", use_container_width=True):
                    ch["pinned"] = not ch.get("pinned", False)
                    save_state(state)
                    st.rerun()
                if st.button("Delete", key=f"ch_del_{ch['id']}", use_container_width=True):
                    delete_chat(state, active_ws["id"], ch["id"])
                    st.rerun()

    st.divider()
    lib_count = len(active_ws.get("contents", []))
    plg_count = len(get_enabled_plugin_specs(active_ws.get("enabled_plugins", [])))
    st.markdown('<div class="ox-label">Navigate</div>', unsafe_allow_html=True)
    if st.button(
        f"📁  Files & Library ({lib_count})",
        use_container_width=True,
        type="primary" if st.session_state.active_view == "Content" else "secondary",
        key="sb_go_content",
    ):
        st.session_state.active_view = "Content"
        st.rerun()
    if st.button(
        f"🧩  Plugins & Tools ({plg_count})",
        use_container_width=True,
        type="primary" if st.session_state.active_view == "Plugins" else "secondary",
        key="sb_go_plugins",
    ):
        st.session_state.active_view = "Plugins"
        st.rerun()
    if st.button(
        "⚙️  Workspace Settings",
        use_container_width=True,
        type="primary" if st.session_state.active_view == "Workspace" else "secondary",
        key="sb_go_settings",
    ):
        st.session_state.active_view = "Workspace"
        st.rerun()


# ---------------------------------------------------------------------------
# Minimal Single-Line Top Bar
# ---------------------------------------------------------------------------
active_contents = get_active_contents(active_ws)
enabled_plugin_specs = get_enabled_plugin_specs(active_ws.get("enabled_plugins", []))

ready_cnt = sum(
    1 for c in active_contents
    if not needs_remote_upload(c) or (c.get("gemini_uri") and c.get("sync_status", "ready") == "ready")
)
err_cnt = sum(1 for c in active_contents if c.get("sync_status") == "error")

if not active_contents:
    status_pill_html = '<span class="ox-pill">No files attached</span>'
elif err_cnt > 0:
    status_pill_html = f'<span class="ox-pill ox-pill-err"><span class="ox-dot ox-dot-err"></span>{err_cnt} sync issue</span>'
elif ready_cnt < len(active_contents):
    status_pill_html = f'<span class="ox-pill ox-pill-warn"><span class="ox-dot ox-dot-warn"></span>{ready_cnt}/{len(active_contents)} ready</span>'
else:
    label_word = "file" if len(active_contents) == 1 else "files"
    status_pill_html = f'<span class="ox-pill ox-pill-accent"><span class="ox-dot"></span>{len(active_contents)} {label_word} ready</span>'

tb_left, tb_right = st.columns([5.8, 1.4])
with tb_left:
    st.markdown(
        f"""
        <div class="ox-topbar">
            <div class="ox-topbar-left">
                <span style="font-size:1.15rem;">{html.escape(active_ws['icon'])}</span>
                <div style="min-width:0;">
                    <div class="ox-topbar-title">{html.escape(active_chat['title'])}</div>
                    <div class="ox-topbar-ws">{html.escape(active_ws['name'])}</div>
                </div>
            </div>
            <div class="ox-pill-row">{status_pill_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with tb_right:
    with st.popover("Options", icon=":material/tune:", use_container_width=True):
        cur_speed = active_ws.get("speed_mode", "Fast")
        picked_speed = st.radio(
            "Response speed",
            options=SPEED_MODES,
            index=SPEED_MODES.index(cur_speed) if cur_speed in SPEED_MODES else 0,
            horizontal=False,
            key=f"ws_speed_{active_ws['id']}",
            help="Fast = quickest reply · Balanced = light thinking · Deep = deeper reasoning",
        )
        if picked_speed and picked_speed != cur_speed:
            active_ws["speed_mode"] = picked_speed
            save_state(state)
            st.rerun()

        st.divider()
        st.caption(f"Storage: **{get_storage_label()}**")
        if is_r2_configured():
            if st.button("Refresh from cloud", icon=":material/cloud_sync:", use_container_width=True):
                try:
                    st.session_state.studio = load_state()
                    st.rerun()
                except StorageError as exc:
                    st.error(f"Could not refresh from cloud: {exc}")
        st.download_button(
            "Export Markdown",
            data=export_chat_markdown(active_ws, active_chat),
            file_name=f"{active_ws['id']}_{active_chat['id']}.md",
            mime="text/markdown",
            use_container_width=True,
        )
        st.download_button(
            "Export JSON",
            data=export_chat_json(active_ws, active_chat),
            file_name=f"{active_ws['id']}_{active_chat['id']}.json",
            mime="application/json",
            use_container_width=True,
        )
        if st.button("Clear this chat", icon=":material/delete_sweep:", use_container_width=True):
            active_chat["messages"] = []
            active_chat["updated_at"] = time.time()
            save_state(state)
            st.rerun()

# Persistent upload / recovery banners (survive st.rerun)
if st.session_state.last_upload_errors:
    err_joined = "; ".join(st.session_state.last_upload_errors)
    ec1, ec2 = st.columns([9, 1])
    with ec1:
        st.markdown(
            f'<div class="vm-error-card"><strong>Upload / Sync issue</strong> — {html.escape(err_joined)}</div>',
            unsafe_allow_html=True,
        )
    with ec2:
        if st.button("✕", key="dismiss_upload_err", help="Dismiss error", use_container_width=True):
            st.session_state.last_upload_errors = []
            st.rerun()

if st.session_state.last_upload_notice:
    nc1, nc2 = st.columns([9, 1])
    with nc1:
        st.markdown(
            f'<div class="vm-notice-bar"><span>SYNC</span><span>{html.escape(st.session_state.last_upload_notice)}</span></div>',
            unsafe_allow_html=True,
        )
    with nc2:
        if st.button("✕", key="dismiss_upload_notice", help="Dismiss notice", use_container_width=True):
            st.session_state.last_upload_notice = ""
            st.rerun()


# ---------------------------------------------------------------------------
# View 1: Chat (ChatGPT-style main experience)
# ---------------------------------------------------------------------------
if st.session_state.active_view == "Chat":
    # Front page (empty chat): clean, welcoming, effortless 2-step layout
    if not active_chat["messages"]:
        st.markdown(
            f"""
            <div class="ox-hero">
                <div class="ox-hero-badge">{html.escape(active_ws['icon'])} {html.escape(active_ws['name'])}</div>
                <div class="ox-hero-title">Ask anything about your videos &amp; files.</div>
                <div class="ox-hero-sub">
                    Upload a video, audio recording, PDF, or image — get summaries, timestamps, transcripts, and clear answers instantly.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Active file chips right on the front page (no bloated expander!)
        if active_contents:
            chips_html = ""
            for item in active_contents:
                meta = CATEGORY_META.get(item["category"], CATEGORY_META["text"])
                is_err = item.get("sync_status") == "error"
                is_ok = not needs_remote_upload(item) or (item.get("gemini_uri") and item.get("sync_status", "ready") == "ready")
                dot_cls = "ox-dot ox-dot-err" if is_err else ("ox-dot" if is_ok else "ox-dot ox-dot-warn")
                short_name = item["name"] if len(item["name"]) <= 34 else item["name"][:31] + "…"
                chips_html += (
                    f'<span class="ox-file-chip" title="{html.escape(item["name"])}">'
                    f'<span class="{dot_cls}"></span>'
                    f'<span>{meta["icon"]}</span>'
                    f'<span class="ox-file-chip-name">{html.escape(short_name)}</span>'
                    f'<span class="ox-file-chip-size">{format_bytes(item.get("size", 0))}</span>'
                    f'</span>'
                )
            st.markdown(f'<div class="ox-context-strip">{chips_html}</div>', unsafe_allow_html=True)

            mc1, mc2, mc3 = st.columns([2, 1.4, 2])
            with mc2:
                if st.button("Manage files", icon=":material/folder_open:", key="front_manage_files", use_container_width=True):
                    st.session_state.active_view = "Content"
                    st.rerun()
        else:
            st.markdown('<div class="ox-section-hint" style="text-align:center;">Step 1 · Drop a file to get started</div>', unsafe_allow_html=True)
            quick_files = st.file_uploader(
                "Upload videos, audio, PDFs, images, or subtitles",
                type=[ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS.keys()],
                accept_multiple_files=True,
                label_visibility="collapsed",
                key=f"chat_quick_up_{st.session_state.chat_uploader_key}",
            )
            if quick_files:
                ingest_uploaded_files(quick_files, active_ws)
                st.session_state.chat_uploader_key += 1
                st.rerun()

        # Simple 2x2 quick actions
        hint_txt = "Try one of these" if active_contents else "Or start without a file"
        st.markdown(f'<div class="ox-section-hint" style="text-align:center;">{hint_txt}</div>', unsafe_allow_html=True)
        starters = get_starter_prompts(active_ws.get("enabled_plugins", []), has_content=bool(active_contents))
        sc1, sc2 = st.columns(2)
        for idx, sp in enumerate(starters):
            target = sc1 if idx % 2 == 0 else sc2
            with target:
                if st.button(
                    f"{sp['icon']}  {sp['label']}",
                    key=f"starter_{idx}_{sp['label']}",
                    use_container_width=True,
                    help=sp["prompt"],
                ):
                    queue_prompt(sp["prompt"])
        st.markdown(
            '<div class="ox-starter-grid-note">Or type your question below — you can also click 📎 to attach more files or 🎙️ to speak.</div>',
            unsafe_allow_html=True,
        )
    elif active_contents:
        # Compact 1-line active files bar during an active conversation
        chips_html = ""
        for item in active_contents[:5]:
            meta = CATEGORY_META.get(item["category"], CATEGORY_META["text"])
            short_name = item["name"] if len(item["name"]) <= 24 else item["name"][:21] + "…"
            chips_html += f'<span class="ox-pill">{meta["icon"]} {html.escape(short_name)}</span>'
        if len(active_contents) > 5:
            chips_html += f'<span class="ox-pill">+{len(active_contents) - 5} more</span>'
        fc_left, fc_right = st.columns([6, 1.3])
        with fc_left:
            st.markdown(f'<div class="ox-pill-row" style="margin-bottom:8px;">{chips_html}</div>', unsafe_allow_html=True)
        with fc_right:
            if st.button("Files", icon=":material/folder:", key="ctx_manage_btn", use_container_width=True):
                st.session_state.active_view = "Content"
                st.rerun()

    # Display conversation history
    messages = active_chat["messages"]
    for idx, msg in enumerate(messages):
        avatar = USER_AVATAR if msg["role"] == "user" else ASSISTANT_AVATAR
        with st.chat_message(msg["role"], avatar=avatar):
            if msg.get("attachments"):
                att_html = "".join(
                    f'<span class="vm-pill">{html.escape(name)}</span>'
                    for name in msg["attachments"]
                )
                st.markdown(f'<div class="vm-pill-row" style="margin-bottom:6px;">{att_html}</div>', unsafe_allow_html=True)

            if msg["role"] == "assistant" and msg.get("status") == "error":
                st.markdown(
                    f'<div class="vm-error-card">{html.escape(msg.get("content", "Failed to generate reply."))}</div>',
                    unsafe_allow_html=True,
                )
                if idx == len(messages) - 1:
                    if st.button("Retry reply", icon=":material/refresh:", key=f"retry_err_{msg['id']}"):
                        st.session_state.pending_regenerate = True
                        st.rerun()
                continue

            if msg["role"] == "assistant":
                render_message_extras(msg)

            st.markdown(msg["content"])

            # Subtle action bar on latest assistant message
            if msg["role"] == "assistant" and idx == len(messages) - 1:
                ac1, ac2, ac3, _ = st.columns([1.3, 0.7, 0.7, 5])
                with ac1:
                    if st.button("Regenerate", icon=":material/refresh:", key=f"regen_{msg['id']}", use_container_width=True):
                        st.session_state.pending_regenerate = True
                        st.rerun()
                with ac2:
                    up_type = "primary" if msg.get("feedback") == "up" else "secondary"
                    if st.button("", icon=":material/thumb_up:", key=f"fb_up_{msg['id']}", type=up_type, use_container_width=True, help="Good response"):
                        msg["feedback"] = None if msg.get("feedback") == "up" else "up"
                        save_state(state)
                        st.rerun()
                with ac3:
                    dn_type = "primary" if msg.get("feedback") == "down" else "secondary"
                    if st.button("", icon=":material/thumb_down:", key=f"fb_dn_{msg['id']}", type=dn_type, use_container_width=True, help="Needs improvement"):
                        msg["feedback"] = None if msg.get("feedback") == "down" else "down"
                        save_state(state)
                        st.rerun()

    # If the last message is an unanswered user message (e.g., interrupted reload), offer instant recovery
    if messages and messages[-1]["role"] == "user" and not st.session_state.pending_prompt and not st.session_state.pending_regenerate:
        with st.container():
            rc1, _ = st.columns([1.8, 5])
            with rc1:
                if st.button("Generate reply", icon=":material/play_arrow:", key="reply_unanswered", type="primary", use_container_width=True):
                    st.session_state.pending_regenerate = True
                    st.rerun()

    # Handle Regenerate / Retry request cleanly
    if st.session_state.pending_regenerate:
        st.session_state.pending_regenerate = False
        if active_chat["messages"] and active_chat["messages"][-1]["role"] == "assistant":
            active_chat["messages"].pop()
            save_state(state)
        if active_chat["messages"]:
            run_assistant_turn(active_ws, active_chat)
            st.rerun()

    # Handle queued prompt from Starter Cards or Plugins tab
    queued = st.session_state.pending_prompt
    if queued:
        st.session_state.pending_prompt = None
        auto_title_chat(active_chat, queued)
        add_message(active_chat, role="user", content=queued)
        save_state(state)
        with st.chat_message("user", avatar=USER_AVATAR):
            st.markdown(queued)
        run_assistant_turn(active_ws, active_chat)
        st.rerun()

    # ChatGPT-style bottom composer with multi-file attachment & optional voice input
    prompt_val = st.chat_input(
        placeholder=f"Ask anything about your files in {active_ws['name']}…",
        accept_file="multiple",
        file_type=[ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS.keys()],
        accept_audio=True,
        key="main_chat_composer",
    )

    if prompt_val is not None:
        user_text = ""
        attached_files: list[Any] = []
        audio_bytes: bytes | None = None
        audio_mime = "audio/wav"

        if isinstance(prompt_val, str):
            user_text = prompt_val.strip()
        else:
            user_text = (getattr(prompt_val, "text", "") or "").strip()
            attached_files = list(getattr(prompt_val, "files", None) or []) if hasattr(prompt_val, "files") else []
            audio_obj = getattr(prompt_val, "audio", None) if hasattr(prompt_val, "audio") else None
            if audio_obj is not None:
                audio_bytes = audio_obj.getvalue()
                audio_mime = getattr(audio_obj, "type", None) or "audio/wav"

        attached_names: list[str] = []
        upload_errors: list[str] = []
        if attached_files:
            attached_names, upload_errors = ingest_uploaded_files(attached_files, active_ws)

        if not user_text and audio_bytes:
            user_text = "Please listen to my attached voice prompt and respond helpfully."
        elif not user_text and attached_names:
            user_text = f"Please analyze the newly attached content: {', '.join(attached_names)}."
        elif not user_text and upload_errors:
            # Show the persistent error banner instead of running an empty/broken turn
            st.rerun()

        if user_text:
            auto_title_chat(active_chat, user_text)
            add_message(active_chat, role="user", content=user_text, attachments=attached_names)
            save_state(state)

            with st.chat_message("user", avatar=USER_AVATAR):
                if attached_names:
                    att_html = "".join(
                        f'<span class="vm-pill">{html.escape(name)}</span>'
                        for name in attached_names
                    )
                    st.markdown(f'<div class="vm-pill-row" style="margin-bottom:6px;">{att_html}</div>', unsafe_allow_html=True)
                st.markdown(user_text)

            run_assistant_turn(
                active_ws,
                active_chat,
                audio_prompt_bytes=audio_bytes,
                audio_prompt_mime=audio_mime,
            )
            st.rerun()


# ---------------------------------------------------------------------------
# View 2: Content Library (Multiple Content per Workspace)
# ---------------------------------------------------------------------------
elif st.session_state.active_view == "Content":
    h_left, h_right = st.columns([5, 1.4])
    with h_left:
        st.subheader(f"📁 Files & Library")
        st.caption(f"Upload videos, audio, images, PDFs, or transcripts into **{active_ws['name']}**.")
    with h_right:
        if st.button("← Back to chat", key="lib_back_chat", use_container_width=True):
            st.session_state.active_view = "Chat"
            st.rerun()

    contents = active_ws.get("contents", [])
    total_size = sum(c.get("size", 0) for c in contents)
    active_cnt = sum(1 for c in contents if c.get("active", True))
    media_cnt = sum(1 for c in contents if c.get("category") in ("video", "audio"))

    storage_stat_lbl = "Cloud Storage Used" if is_r2_configured() else "Storage Used"
    st.markdown(
        f"""
        <div class="vm-stat-grid">
            <div class="vm-stat"><div class="vm-stat-val">{len(contents)}</div><div class="vm-stat-lbl">Total Files</div></div>
            <div class="vm-stat"><div class="vm-stat-val">{active_cnt}</div><div class="vm-stat-lbl">Active in Chat</div></div>
            <div class="vm-stat"><div class="vm-stat-val">{media_cnt}</div><div class="vm-stat-lbl">Videos &amp; Audio</div></div>
            <div class="vm-stat"><div class="vm-stat-val">{format_bytes(total_size)}</div><div class="vm-stat-lbl">{storage_stat_lbl}</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if not is_r2_configured():
        st.caption("Using local desktop storage. Add Cloudflare R2 credentials to switch to cloud storage.")
    uploaded_batch = st.file_uploader(
        "Drop files here",
        type=[ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS.keys()],
        accept_multiple_files=True,
        key=f"lib_uploader_{st.session_state.content_uploader_key}",
    )
    if uploaded_batch:
        ingest_uploaded_files(uploaded_batch, active_ws)
        st.session_state.content_uploader_key += 1
        st.rerun()

    if contents:
        f_col, b1, b2 = st.columns([4, 1.2, 1.2])
        with f_col:
            cat_filter = st.pills(
                "Filter by type",
                options=["all", "video", "audio", "image", "document", "text"],
                default="all",
                format_func=lambda c: "All" if c == "all" else f"{CATEGORY_META[c]['icon']} {CATEGORY_META[c]['label']}",
                label_visibility="collapsed",
            )
        with b1:
            if st.button("Enable all", use_container_width=True):
                for item in contents:
                    item["active"] = True
                save_state(state)
                st.rerun()
        with b2:
            if st.button("Disable all", use_container_width=True):
                for item in contents:
                    item["active"] = False
                save_state(state)
                st.rerun()

        st.write("")
        for item in list(contents):
            if cat_filter and cat_filter != "all" and item.get("category") != cat_filter:
                continue
            meta = CATEGORY_META.get(item.get("category", "text"), CATEGORY_META["text"])
            is_on = bool(item.get("active", True))
            item_needs_sync = needs_remote_upload(item) and (
                item.get("sync_status") in ("pending", "error", "uploading") or not item.get("gemini_uri")
            )
            if not needs_remote_upload(item):
                sync_label = "INLINE FAST"
            elif item.get("sync_status") == "error":
                sync_label = "SYNC FAILED"
            elif item_needs_sync:
                sync_label = "PENDING SYNC"
            else:
                sync_label = "GEMINI SYNCED"

            with st.container(border=True):
                hc1, hc2, hc3 = st.columns([5, 1.4, 0.9])
                storage_tag = "R2" if item.get("r2_key") else "LOCAL"
                with hc1:
                    st.markdown(f"**{meta['icon']} {item['name']}**")
                    st.caption(f"{meta['label']} · {format_bytes(item.get('size', 0))} · {sync_label} · {storage_tag}")
                with hc2:
                    toggled = st.toggle(
                        "In chat",
                        value=is_on,
                        key=f"cnt_tog_{item['id']}",
                        help="Include this item in AI context",
                    )
                    if toggled != is_on:
                        item["active"] = toggled
                        save_state(state)
                        st.rerun()
                with hc3:
                    if st.button("", icon=":material/delete:", key=f"cnt_del_{item['id']}", help="Remove from workspace", use_container_width=True):
                        removed = remove_content_item(state, active_ws["id"], item["id"])
                        if removed:
                            delete_remote_file(client, removed.get("gemini_name"))
                        st.rerun()

                if item.get("sync_error"):
                    st.markdown(
                        f'<div class="vm-error-card" style="margin-top:4px;">{html.escape(item["sync_error"])}</div>',
                        unsafe_allow_html=True,
                    )

                if item_needs_sync:
                    btn_lbl = "Retry sync to Gemini" if item.get("sync_status") == "error" else "Sync to Gemini now"
                    if st.button(btn_lbl, icon=":material/cloud_upload:", key=f"cnt_sync_{item['id']}", type="primary"):
                        sync_content_item(item)
                        st.rerun()

                note_val = st.text_input(
                    "Context note (optional)",
                    value=item.get("note", ""),
                    placeholder="e.g., Cut v2, lecture slides for chapter 3, or reference transcript…",
                    key=f"cnt_note_{item['id']}",
                    label_visibility="collapsed",
                )
                if note_val != item.get("note", ""):
                    item["note"] = note_val
                    save_state(state)

                if item_has_stored_file(item):
                    with st.expander("Preview content", expanded=False):
                        _safe_media_preview(item, key_prefix="lib")
    else:
        st.info(
            "This workspace library is empty. Upload one or more videos, images, PDFs, audio files, "
            "or subtitles above to unlock multi-content AI chat."
        )


# ---------------------------------------------------------------------------
# View 3: Plugins Control Center
# ---------------------------------------------------------------------------
elif st.session_state.active_view == "Plugins":
    h_left, h_right = st.columns([5, 1.4])
    with h_left:
        st.subheader("🧩 Plugins & Tools")
        st.caption(f"Choose which capabilities are active in **{active_ws['name']}**.")
    with h_right:
        if st.button("← Back to chat", key="plg_back_chat", use_container_width=True):
            st.session_state.active_view = "Chat"
            st.rerun()

    # One-click curated bundles
    st.markdown("**Quick Presets:**")
    pr1, pr2, pr3, pr4 = st.columns(4)
    presets = [
        (pr1, "🎬 Video Story", ["deep_insight", "timestamp_scenes", "transcript_sync", "multi_compare"]),
        (pr2, "🌐 Fact-Check", ["google_search", "url_context", "timestamp_scenes", "deep_reasoning"]),
        (pr3, "🎯 Creator Viral", ["creator_pack", "timestamp_scenes", "transcript_sync", "google_search"]),
        (pr4, "🎓 Study Pack", ["study_quiz", "transcript_sync", "multi_compare", "code_execution"]),
    ]
    for col, label, bundle in presets:
        with col:
            if st.button(label, use_container_width=True, key=f"preset_{label}"):
                active_ws["enabled_plugins"] = bundle
                save_state(state)
                st.rerun()

    st.write("")
    fc1, fc2 = st.columns([3.5, 2])
    with fc1:
        selected_cat = st.pills(
            "Category",
            options=PLUGIN_CATEGORIES,
            default="All",
            label_visibility="collapsed",
        )
    with fc2:
        p_search = st.text_input(
            "Search plugins",
            placeholder="Search plugins…",
            label_visibility="collapsed",
            key="plugin_search",
        ).strip().lower()

    enabled_set = set(active_ws.get("enabled_plugins", []))
    filtered_plugins = [
        p for p in PLUGINS
        if (not selected_cat or selected_cat == "All" or p.category == selected_cat)
        and (not p_search or p_search in p.name.lower() or p_search in p.description.lower() or p_search in p.category.lower())
    ]

    col_left, col_right = st.columns(2)
    for idx, plugin in enumerate(filtered_plugins):
        is_on = plugin.id in enabled_set
        target_col = col_left if idx % 2 == 0 else col_right
        with target_col:
            card_cls = "vm-card vm-card-active" if is_on else "vm-card"
            status_dot = '<span class="vm-status-dot"></span>' if is_on else ""
            tags_html = "".join(f'<span class="vm-tag">{html.escape(t)}</span>' for t in plugin.capabilities)
            st.markdown(
                f"""
                <div class="{card_cls}">
                    <div class="vm-card-header">
                        <div class="vm-card-title">{status_dot}{plugin.icon} {html.escape(plugin.name)}</div>
                        <span class="vm-pill">{html.escape(plugin.kind)}</span>
                    </div>
                    <div class="vm-card-desc">{html.escape(plugin.description)}</div>
                    <div class="vm-tag-row">{tags_html}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            tc1, tc2 = st.columns([1.4, 1.6])
            with tc1:
                new_val = st.toggle(
                    "Enabled" if is_on else "Disabled",
                    value=is_on,
                    key=f"plg_tog_{active_ws['id']}_{plugin.id}",
                )
                if new_val != is_on:
                    cur = list(active_ws.get("enabled_plugins", []))
                    if new_val and plugin.id not in cur:
                        cur.append(plugin.id)
                    elif not new_val and plugin.id in cur:
                        cur.remove(plugin.id)
                    active_ws["enabled_plugins"] = cur
                    save_state(state)
                    st.rerun()
            with tc2:
                if plugin.quick_prompts:
                    qp = plugin.quick_prompts[0]
                    if st.button(f"▶ {qp['label']}", key=f"plg_run_{plugin.id}", use_container_width=True):
                        if plugin.id not in active_ws["enabled_plugins"]:
                            active_ws["enabled_plugins"].append(plugin.id)
                            save_state(state)
                        queue_prompt(qp["prompt"])


# ---------------------------------------------------------------------------
# View 4: Workspace Settings & Management
# ---------------------------------------------------------------------------
elif st.session_state.active_view == "Workspace":
    h_left, h_right = st.columns([5, 1.4])
    with h_left:
        st.subheader(f"⚙️ Workspace Settings")
        st.caption(f"Customize **{active_ws['icon']} {active_ws['name']}** or switch spaces.")
    with h_right:
        if st.button("← Back to chat", key="ws_back_chat", use_container_width=True):
            st.session_state.active_view = "Chat"
            st.rerun()

    with st.container(border=True):
        wc1, wc2, wc3 = st.columns([3, 1, 1.5])
        with wc1:
            edit_name = st.text_input("Workspace name", value=active_ws["name"])
        with wc2:
            edit_icon = st.text_input("Icon", value=active_ws["icon"], max_chars=4)
        with wc3:
            accent_labels = {hex_code: label for hex_code, label in WORKSPACE_ACCENTS}
            cur_color = active_ws.get("color", "#10a37f")
            if cur_color not in accent_labels:
                accent_labels[cur_color] = "Custom"
            edit_color = st.selectbox(
                "Accent color",
                options=list(accent_labels.keys()),
                index=list(accent_labels.keys()).index(cur_color),
                format_func=lambda c: accent_labels[c],
            )

        edit_desc = st.text_input("Description", value=active_ws.get("description", ""))
        edit_sys = st.text_area(
            "System instructions (applies to every chat in this workspace)",
            value=active_ws.get("system_instruction", ""),
            height=130,
        )

        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            styles = ["Balanced", "Concise", "Structured", "Creative", "Technical"]
            cur_style = active_ws.get("response_style", "Balanced")
            edit_style = st.selectbox(
                "Response style",
                options=styles,
                index=styles.index(cur_style) if cur_style in styles else 0,
            )
        with sc2:
            cur_speed = active_ws.get("speed_mode", "Fast")
            edit_speed = st.selectbox(
                "Speed mode",
                options=SPEED_MODES,
                index=SPEED_MODES.index(cur_speed) if cur_speed in SPEED_MODES else 0,
            )
        with sc3:
            edit_temp = st.slider(
                "Creativity (Temperature)",
                min_value=0.0,
                max_value=1.5,
                value=float(active_ws.get("temperature", 0.7)),
                step=0.05,
            )

        bc1, bc2 = st.columns([3, 1.4])
        with bc1:
            if st.button("Save workspace settings", icon=":material/save:", type="primary", use_container_width=True):
                active_ws["name"] = edit_name.strip() or active_ws["name"]
                active_ws["icon"] = edit_icon.strip() or active_ws["icon"]
                active_ws["color"] = edit_color
                active_ws["description"] = edit_desc.strip()
                active_ws["system_instruction"] = edit_sys.strip()
                active_ws["response_style"] = edit_style
                active_ws["speed_mode"] = edit_speed
                active_ws["temperature"] = edit_temp
                save_state(state)
                st.success("Workspace settings saved!")
                st.rerun()
        with bc2:
            can_delete = len(state["workspaces"]) > 1
            if st.button(
                "🗑️ Delete workspace",
                disabled=not can_delete,
                use_container_width=True,
                help="Keep at least one workspace" if not can_delete else "Delete this workspace permanently",
            ):
                open_delete_workspace_dialog(active_ws)

    st.write("")
    st.markdown("### All Workspaces")
    if st.button("＋ Create New Workspace", type="secondary"):
        open_create_workspace_dialog()

    w_cols = st.columns(2)
    for idx, (ws_id, ws_item) in enumerate(state["workspaces"].items()):
        with w_cols[idx % 2]:
            is_cur = ws_id == active_ws["id"]
            cls = "vm-card vm-card-active" if is_cur else "vm-card"
            st.markdown(
                f"""
                <div class="{cls}">
                    <div class="vm-card-header">
                        <div class="vm-card-title">{html.escape(ws_item['icon'])} {html.escape(ws_item['name'])}</div>
                        <span class="vm-pill">{'Active' if is_cur else 'Switch'}</span>
                    </div>
                    <div class="vm-card-desc">{html.escape(ws_item.get('description') or 'Custom workspace')}</div>
                    <div class="vm-tag-row">
                        <span class="vm-tag">{len(ws_item.get('contents', []))} files</span>
                        <span class="vm-tag">{len(ws_item.get('chats', {}))} chats</span>
                        <span class="vm-tag">{len(ws_item.get('enabled_plugins', []))} plugins</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if not is_cur and st.button(f"Open {ws_item['name']}", key=f"ws_card_open_{ws_id}", use_container_width=True):
                switch_workspace(state, ws_id)
                st.session_state.active_view = "Chat"
                st.rerun()
