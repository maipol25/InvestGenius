#!/usr/bin/env python3
"""
InvestGenius — Zero-Docker One-Command Local Launcher.

Usage:
    python run.py           # Auto-starts backend + frontend (single-process if frontend/dist exists, else Vite dev)
    python run.py --dev     # Force Vite dev server (5173) + FastAPI reload (8000)
    python run.py --port 8080
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist" / "index.html"


def ensure_env_file() -> None:
    env_path = ROOT / ".env"
    example_path = ROOT / ".env.example"
    if not env_path.exists() and example_path.exists():
        shutil.copyfile(example_path, env_path)
        print("[InvestGenius] Created .env from .env.example (edit OPENROUTER_API_KEY to enable live AI analysis).")


def main() -> int:
    parser = argparse.ArgumentParser(description="InvestGenius Zero-Docker Local Launcher")
    parser.add_argument("--host", default="127.0.0.1", help="Backend bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Backend port (default: 8000)")
    parser.add_argument("--dev", action="store_true", help="Run Vite dev server alongside FastAPI")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    args = parser.parse_args()

    ensure_env_file()

    env = os.environ.copy()
    env.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./investgenius.db")
    pythonpath_parts = [str(ROOT), str(BACKEND_DIR)]
    if env.get("PYTHONPATH"):
        pythonpath_parts.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)

    use_single_process = FRONTEND_DIST.is_file() and not args.dev
    procs: list[subprocess.Popen[bytes]] = []

    try:
        uvicorn_cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            args.host,
            "--port",
            str(args.port),
        ]
        if args.dev:
            uvicorn_cmd.append("--reload")

        print(f"[InvestGenius] Starting backend on http://{args.host}:{args.port} (SQLite, no Docker)...")
        backend_proc = subprocess.Popen(uvicorn_cmd, cwd=str(ROOT), env=env)
        procs.append(backend_proc)

        open_url = f"http://localhost:{args.port}"

        if not use_single_process:
            npm_bin = shutil.which("npm")
            if npm_bin and (FRONTEND_DIR / "package.json").is_file():
                if not (FRONTEND_DIR / "node_modules").is_dir():
                    print("[InvestGenius] Installing frontend packages (first run only)...")
                    subprocess.run([npm_bin, "install"], cwd=str(FRONTEND_DIR), check=True)
                print("[InvestGenius] Starting Vite frontend on http://localhost:5173 ...")
                fe_proc = subprocess.Popen([npm_bin, "run", "dev"], cwd=str(FRONTEND_DIR), env=env)
                procs.append(fe_proc)
                open_url = "http://localhost:5173"
            else:
                print(
                    "[InvestGenius] Note: frontend/dist not built and npm not found. "
                    "API is available at http://localhost:8000/docs"
                )

        if not args.no_browser:
            time.sleep(2.0)
            webbrowser.open(open_url)

        print(f"[InvestGenius] Ready at {open_url}  (Press Ctrl+C to stop)")
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        return 0
    except KeyboardInterrupt:
        print("\n[InvestGenius] Shutting down...")
        return 0
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
