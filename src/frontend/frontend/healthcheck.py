import os
import sys

import requests

from frontend.config import Config


def main() -> int:
    port = int(os.getenv("GRANIAN_PORT", os.getenv("FLASK_RUN_PORT", "8080")))
    application_root = "" if Config.APPLICATION_ROOT == "/" else Config.APPLICATION_ROOT.rstrip("/")

    url = f"http://127.0.0.1:{port}{application_root}/health"

    try:
        requests.get(url, timeout=5).raise_for_status()
        return 0
    except Exception as exc:
        print(f"frontend healthcheck failed: {exc}", file=sys.stderr)
        return 1
