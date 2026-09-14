#!/usr/bin/env python3
"""Local web UI for the consolidated momentum backtest stack.

    cd results/app/webapp && python3 serve.py     # http://127.0.0.1:8787

Binds 127.0.0.1 only. The browser never supplies paths or shell text: every
request body passes through ``runconfig.parse_config`` (bounded numbers, enum
members, catalog ids) and the server only ever spawns the four whitelisted CLIs
via ``pipeline.JobRunner``. Static serving is restricted to
``results/app/webapp/runs`` and ``results/app/webapp/compare``.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import signal
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

WEBAPP = Path(__file__).resolve().parent
sys.path.insert(0, str(WEBAPP))

import capabilities  # noqa: E402
from pipeline import JobRunner  # noqa: E402
from runconfig import (  # noqa: E402
    COMPARE_DIR,
    ConfigError,
    RUNS_DIR,
    available_benchmarks,
    overlay_catalog,
    parse_config,
    strategy_catalog,
    WEBAPP_UNIVERSES,
)

UI_PATH = WEBAPP / "ui.html"
STATIC_ROOTS = {"/runs": RUNS_DIR, "/compare": COMPARE_DIR}
MAX_BODY_BYTES = 64 * 1024


def build_meta(caps: capabilities.Capabilities, runner: JobRunner) -> dict[str, Any]:
    benchmarks = list(available_benchmarks())
    return {
        "strategies": [source.as_json() for source in runner.sources],
        "overlays": overlay_catalog(),
        "benchmarks": benchmarks,
        "engine": {
            "modes": list(caps.engine_modes),
            "rebalance": list(caps.engine_rebalance),
            "sizing": list(caps.engine_sizing),
            "cost_models": list(caps.cost_models),
            "has_slippage": caps.has_slippage,
            "has_capital": caps.has_capital,
            "has_pit": caps.has_pit,
            "universes": list(WEBAPP_UNIVERSES),
            "universe_valid_from": {
                "top500": "1995-05-31",
                "top750": "2004-07-30",
                "top1000": "2007-01-31",
                "nifty500": "2014-01-01",
            },
        },
        "blend": {
            "rebalance": list(caps.blend_rebalance),
            "has_allow_late_start": caps.blend_has_allow_late_start,
        },
        "missing_clis": list(caps.missing),
        "history": runner.history(),
    }


class Handler(BaseHTTPRequestHandler):
    caps: capabilities.Capabilities
    runner: JobRunner

    # ------------------------------------------------------------ plumbing --
    def log_message(self, fmt: str, *args: Any) -> None:  # quieter default log
        sys.stderr.write("  %s - %s\n" % (self.address_string(), fmt % args))

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, status: int = 200) -> None:
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        body = path.read_bytes()
        self.send_response(status)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8" if ctype.startswith("text/")
                         or ctype.endswith("html") else ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY_BYTES:
            raise ConfigError(f"request body must be 1..{MAX_BODY_BYTES} bytes")
        raw = self.rfile.read(length)
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ConfigError("request body must be a JSON object")
        return parsed

    def _static(self, url_path: str) -> None:
        for prefix, root in STATIC_ROOTS.items():
            if url_path.startswith(prefix + "/"):
                relative = url_path[len(prefix) + 1:]
                candidate = (root / relative).resolve()
                if not str(candidate).startswith(str(root.resolve()) + "/") or not candidate.is_file():
                    self._send_json({"error": "not found"}, 404)
                    return
                self._send_file(candidate)
                return
        self._send_json({"error": "not found"}, 404)

    # -------------------------------------------------------------- routes --
    def do_GET(self) -> None:  # noqa: N802 - http.server API
        path = self.path.split("?", 1)[0]
        try:
            if path in ("/", "/index.html"):
                self._send_file(UI_PATH)
            elif path == "/api/meta":
                self._send_json(build_meta(self.caps, self.runner))
            elif path == "/api/history":
                self._send_json({"history": self.runner.history()})
            elif path.startswith("/api/job/"):
                job = self.runner.get(path.rsplit("/", 1)[-1])
                if job is None:
                    self._send_json({"error": "unknown job"}, 404)
                else:
                    self._send_json(job.as_json())
            else:
                self._static(path)
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001 - a handler crash must answer
            self._send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        path = self.path.split("?", 1)[0]
        try:
            body = self._read_body()
            if path == "/api/run":
                config = parse_config(body, self.caps, self.runner.sources)
                job = self.runner.submit(config)
                self._send_json(job.as_json())
            elif path == "/api/compare":
                ids = body.get("job_ids")
                if not isinstance(ids, list) or not (2 <= len(ids) <= 8):
                    raise ConfigError("job_ids must be a list of 2..8 finished run ids")
                self._send_json(self.runner.compare([str(x) for x in ids]))
            else:
                self._send_json({"error": "not found"}, 404)
        except ConfigError as exc:
            self._send_json({"error": str(exc)}, 400)
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the momentum backtest UI locally.")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    print("Detecting CLI capabilities…", flush=True)
    caps = capabilities.detect()
    if caps.missing:
        print(f"  WARNING: missing CLIs: {', '.join(caps.missing)}")
    sources = strategy_catalog(caps)
    runner = JobRunner(caps, sources)
    Handler.caps = caps
    Handler.runner = runner

    address = ("127.0.0.1", args.port)
    server = ThreadingHTTPServer(address, Handler)
    url = f"http://{address[0]}:{address[1]}"
    print(f"Momentum backtest UI: {url}  (Ctrl-C to stop)")
    print(f"  strategies: {len(sources)}  |  engine rebalance: {', '.join(caps.engine_rebalance)}"
          f"  |  cost models: {', '.join(caps.cost_models) or 'flat bps only'}")
    if not args.no_browser:
        webbrowser.open(url)
    previous_term = signal.getsignal(signal.SIGTERM)

    def _stop_on_term(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop_on_term)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        server.server_close()
        runner.close(wait=True)
        signal.signal(signal.SIGTERM, previous_term)


if __name__ == "__main__":
    main()
