"""One-time migration helper to upload Optix desktop data (`data/`) to Cloudflare R2.

Usage:
    python migrate_to_r2.py --dry-run   # preview what will be uploaded
    python migrate_to_r2.py             # upload files and state (refuses to overwrite existing R2 state)
    python migrate_to_r2.py --force     # backup existing R2 state and replace it with local state

Your local `data/` folder is left untouched as a backup.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from gemini_service import guess_mime_type
from storage import (
    DATA_DIR,
    STATE_FILE,
    UPLOADS_DIR,
    _is_not_found_error,
    _normalize_state,
    build_r2_upload_key,
    format_bytes,
    get_r2_client,
    get_r2_config,
    get_r2_state_key,
    is_r2_configured,
    r2_head_object,
    r2_put_file,
    sanitize_filename,
)


def _resolve_local_file(ws_id: str, item: dict[str, Any]) -> Path | None:
    lp = item.get("local_path")
    if lp:
        candidate = Path(lp)
        if candidate.exists() and candidate.is_file():
            return candidate
        fallback = UPLOADS_DIR / ws_id / candidate.name
        if fallback.exists() and fallback.is_file():
            return fallback

    # Try matching `<content_id>_*` under data/uploads/<ws_id>/
    ws_dir = UPLOADS_DIR / ws_id
    cid = item.get("id")
    if cid and ws_dir.exists():
        matches = list(ws_dir.glob(f"{cid}_*"))
        if matches and matches[0].is_file():
            return matches[0]
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrate local Optix storage (`data/`) to Cloudflare R2.")
    parser.add_argument("--dry-run", action="store_true", help="Show planned uploads without modifying R2.")
    parser.add_argument("--force", action="store_true", help="Backup and overwrite existing R2 studio_state.json.")
    args = parser.parse_args()

    load_dotenv()

    if not STATE_FILE.exists():
        print(f"No local state file found at {STATE_FILE}. Nothing to migrate.")
        return 1

    raw_state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    state = _normalize_state(copy.deepcopy(raw_state))

    cfg = get_r2_config()
    if not args.dry_run and not is_r2_configured():
        missing = [
            name
            for name, val in (
                ("R2_ACCOUNT_ID (or R2_ENDPOINT_URL)", cfg["endpoint_url"]),
                ("R2_ACCESS_KEY_ID", cfg["access_key_id"]),
                ("R2_SECRET_ACCESS_KEY", cfg["secret_access_key"]),
                ("R2_BUCKET_NAME", cfg["bucket"]),
            )
            if not val
        ]
        print("Error: Cloudflare R2 is not fully configured.")
        print("Missing:", ", ".join(missing))
        print("Add them to your `.env` file (see `.env.example`) and re-run this script.")
        return 1

    state_key = get_r2_state_key()
    print(f"Local state : {STATE_FILE}")
    print(f"Target bucket: {cfg['bucket'] or '(not set)'}")
    print(f"Target state : {state_key}")
    print(f"Mode         : {'DRY RUN' if args.dry_run else 'LIVE UPLOAD'}")
    print()

    # Collect items to migrate
    planned: list[tuple[str, dict[str, Any], Path | None, str, int]] = []
    missing_files: list[str] = []
    for ws_id, ws in state.get("workspaces", {}).items():
        for item in ws.get("contents", []):
            local_file = _resolve_local_file(ws_id, item)
            if local_file is None:
                if item.get("r2_key"):
                    continue
                missing_files.append(f"{ws.get('name', ws_id)} / {item.get('name', item.get('id'))}")
                planned.append((ws_id, item, None, "", 0))
                continue
            size = local_file.stat().st_size
            safe_name = sanitize_filename(item.get("name") or local_file.name)
            r2_key = item.get("r2_key") or build_r2_upload_key(ws_id, item["id"], safe_name)
            planned.append((ws_id, item, local_file, r2_key, size))

    total_bytes = sum(size for _, _, _, _, size in planned)
    uploadable = [p for p in planned if p[2] is not None]
    print(f"Found {len(state.get('workspaces', {}))} workspace(s), {len(uploadable)} file(s) ({format_bytes(total_bytes)} total).")

    if missing_files:
        print("\nWarning: The following items in local state are missing on disk:")
        for label in missing_files:
            print(f"  - {label}")

    if args.dry_run:
        print("\nPlanned uploads:")
        for ws_id, item, local_file, r2_key, size in uploadable:
            print(f"  [{ws_id}] {local_file} -> s3://{cfg['bucket'] or '<bucket>'}/{r2_key} ({format_bytes(size)})")
        print(f"\nThen upload updated state -> s3://{cfg['bucket'] or '<bucket>'}/{state_key}")
        return 0

    s3 = get_r2_client()

    # Check if remote state already exists before uploading
    remote_state_raw: bytes | None = None
    try:
        resp = s3.get_object(Bucket=cfg["bucket"], Key=state_key)
        remote_state_raw = resp["Body"].read()
    except Exception as exc:
        if not _is_not_found_error(exc):
            print(f"Error checking existing R2 state: {exc}")
            return 1

    if remote_state_raw is not None and not args.force:
        print(
            f"\nAborting: R2 already contains `{state_key}` ({format_bytes(len(remote_state_raw))}).\n"
            "Re-run with `--force` to back up the existing cloud state and replace it with local state."
        )
        return 1

    # Upload files (skipping objects already in R2 with identical byte size)
    uploaded_count = 0
    skipped_count = 0
    for idx, (ws_id, item, local_file, r2_key, size) in enumerate(uploadable, start=1):
        assert local_file is not None
        existing = r2_head_object(r2_key)
        if existing is not None and int(existing.get("ContentLength") or -1) == size:
            print(f"[{idx}/{len(uploadable)}] Skipping (already in R2): {item.get('name')} ({format_bytes(size)})")
            skipped_count += 1
        else:
            mime_type = item.get("mime_type") or guess_mime_type(item.get("name") or local_file.name)
            t0 = time.monotonic()
            print(f"[{idx}/{len(uploadable)}] Uploading {item.get('name')} ({format_bytes(size)}) -> {r2_key} …", flush=True)
            r2_put_file(str(local_file), r2_key, content_type=mime_type)
            print(f"    Done in {time.monotonic() - t0:.1f}s")
            uploaded_count += 1

        # Rewrite item metadata to point to R2 without desktop-specific paths
        item["storage"] = "r2"
        item["r2_key"] = r2_key
        item["local_path"] = None
        item["size"] = size

    # Back up existing remote state if overwriting with --force
    if remote_state_raw is not None:
        backup_key = f"{cfg['prefix']}/state/studio_state.backup.{int(time.time())}.json"
        s3.put_object(
            Bucket=cfg["bucket"],
            Key=backup_key,
            Body=remote_state_raw,
            ContentType="application/json",
        )
        print(f"\nBacked up previous R2 state -> {backup_key}")

    # Upload updated cloud state
    payload = json.dumps(state, indent=2, ensure_ascii=False).encode("utf-8")
    s3.put_object(
        Bucket=cfg["bucket"],
        Key=state_key,
        Body=payload,
        ContentType="application/json",
    )

    print("\nMigration complete!")
    print(f"  Uploaded : {uploaded_count} file(s)")
    print(f"  Skipped  : {skipped_count} file(s) already in R2")
    print(f"  State    : {state_key} ({format_bytes(len(payload))})")
    print(f"  Backup   : Local folder `{DATA_DIR}` was left untouched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
