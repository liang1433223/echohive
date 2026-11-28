from __future__ import annotations

import argparse
import multiprocessing
import os
import sys

import uvicorn


def main() -> None:
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description="EchoHive Core Backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18765)
    args = parser.parse_args()

    # Import app directly so PyInstaller bundles all routes cleanly
    from app.main import app

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
