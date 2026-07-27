"""COS launcher: start the dashboard server and open it in the browser.

    python run_cos.py

This is the entry point end users double-click / run.
"""

from __future__ import annotations

import logging
import os
import threading
import webbrowser

import uvicorn

from cos.core.config import load_config
from cos.dashboard.server import create_app


def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    config = load_config()

    # Hosted platforms (Render, etc.) inject PORT and require binding to
    # 0.0.0.0. When PORT is set we run in "server mode": external bind, no
    # browser auto-open.
    env_port = os.environ.get("PORT")
    hosted = bool(env_port)
    host = "0.0.0.0" if hosted else (os.environ.get("COS_HOST") or config.dashboard.host)
    port = int(env_port or os.environ.get("COS_PORT") or config.dashboard.port)

    if config.dashboard.auto_open_browser and not hosted:
        url = f"http://{host}:{port}"
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    print(f"\n  COS is running on {host}:{port}\n  Press Ctrl+C to stop.\n")
    uvicorn.run(create_app(), host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
