r"""Run Optix locally and automatically stop the server when the browser tab closes.

This launcher is for optional local runs only; Streamlit Community Cloud
continues to run `app.py` directly.

Usage:
    .\venv\Scripts\python.exe run_local.py
    .\venv\Scripts\python.exe run_local.py --grace-seconds 10 --port 8501
"""

from __future__ import annotations

import argparse
import concurrent.futures
import threading
import time
from pathlib import Path

from streamlit.runtime import Runtime
from streamlit.web import bootstrap

APP_PATH = Path(__file__).parent / "app.py"


def _get_runtime_status(runtime: Runtime, timeout: float = 2.0) -> tuple[bool, int] | None:
    """Return `(is_stopped, active_session_count)` safely from Streamlit's event loop."""
    try:
        async_objs = runtime._get_async_objs()
    except RuntimeError:
        return None

    if async_objs.stopped.done():
        return (True, 0)

    loop = async_objs.eventloop
    if loop.is_closed():
        return (True, 0)

    fut: concurrent.futures.Future[int] = concurrent.futures.Future()

    def _query() -> None:
        if fut.done():
            return
        try:
            fut.set_result(int(runtime._session_mgr.num_active_sessions()))
        except Exception as exc:
            fut.set_exception(exc)

    try:
        loop.call_soon_threadsafe(_query)
        return (False, fut.result(timeout=timeout))
    except Exception:
        return None


def _request_shutdown(runtime: Runtime, server_ref: list[object]) -> None:
    """Trigger graceful Starlette/Uvicorn + Runtime shutdown on the event loop."""
    server = server_ref[0] if server_ref else None
    stop_fn = getattr(server, "stop", None) if server is not None else None
    try:
        async_objs = runtime._get_async_objs()
        loop = async_objs.eventloop
        if not loop.is_closed() and stop_fn is not None:
            loop.call_soon_threadsafe(stop_fn)
            return
    except RuntimeError:
        pass

    if stop_fn is not None:
        stop_fn()
    else:
        runtime.stop()


def _watch_browser_sessions(
    grace_seconds: float,
    startup_timeout: float,
    server_ref: list[object],
    poll_interval: float = 1.0,
) -> None:
    """Stop Streamlit cleanly once all browser tabs stay disconnected."""
    started_at = time.monotonic()
    saw_client = False
    empty_since: float | None = None

    while True:
        time.sleep(poll_interval)

        if not Runtime.exists():
            if time.monotonic() - started_at > startup_timeout:
                return
            continue

        runtime = Runtime.instance()
        status = _get_runtime_status(runtime)
        if status is None:
            if time.monotonic() - started_at > startup_timeout:
                return
            continue

        is_stopped, active_count = status
        if is_stopped:
            return

        now = time.monotonic()
        if active_count > 0:
            saw_client = True
            empty_since = None
            continue

        if not saw_client:
            if now - started_at >= startup_timeout:
                print(
                    f"\nNo browser tab connected within {int(startup_timeout)}s — stopping local Optix server.",
                    flush=True,
                )
                _request_shutdown(runtime, server_ref)
                return
            continue

        if empty_since is None:
            empty_since = now
            continue

        if now - empty_since >= grace_seconds:
            print(
                "\nBrowser tab closed — stopping local Optix server.",
                flush=True,
            )
            _request_shutdown(runtime, server_ref)
            return


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Optix locally and exit automatically when the browser tab closes."
    )
    parser.add_argument(
        "--grace-seconds",
        type=float,
        default=8.0,
        help="Seconds to wait after the last tab disconnects before stopping (avoids stopping on F5 refresh).",
    )
    parser.add_argument(
        "--startup-timeout",
        type=float,
        default=60.0,
        help="Seconds to wait for the first browser tab to open before stopping.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Optional port override (defaults to Streamlit's 8501).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the browser tab on launch.",
    )
    args = parser.parse_args()

    flag_options: dict[str, object] = {
        "server_headless": bool(args.no_browser),
    }
    if args.port is not None:
        flag_options["server_port"] = int(args.port)

    bootstrap.load_config_options(flag_options=flag_options)

    server_ref: list[object] = []
    original_server_cls = bootstrap.Server

    class _TrackedServer(original_server_cls):  # type: ignore[misc,valid-type]
        def __init__(self, *s_args: object, **s_kwargs: object) -> None:
            super().__init__(*s_args, **s_kwargs)
            server_ref.append(self)

    bootstrap.Server = _TrackedServer  # type: ignore[assignment]

    watcher = threading.Thread(
        target=_watch_browser_sessions,
        kwargs={
            "grace_seconds": max(1.0, args.grace_seconds),
            "startup_timeout": max(5.0, args.startup_timeout),
            "server_ref": server_ref,
        },
        name="optix-tab-watchdog",
        daemon=True,
    )
    watcher.start()

    print(
        f"Starting Optix locally (auto-exits {args.grace_seconds:.0f}s after the browser tab closes)…",
        flush=True,
    )
    try:
        bootstrap.run(str(APP_PATH), False, [], flag_options)
    except KeyboardInterrupt:
        print("\nStopped by user.", flush=True)
    finally:
        bootstrap.Server = original_server_cls


if __name__ == "__main__":
    main()
