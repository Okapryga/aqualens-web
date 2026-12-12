"""
Peluncur mode Aplikasi Desktop mandiri untuk AquaLens AI.
Menjalankan server FastAPI dan membuka jendela aplikasi (Edge/Chrome --app mode) tanpa toolbar browser.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import urllib.request
import webbrowser

URL = "http://127.0.0.1:8000"


def _open_app_window(url: str) -> None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    browser_exe = next((p for p in candidates if os.path.isfile(p)), None)
    if not browser_exe:
        browser_exe = shutil.which("msedge") or shutil.which("chrome")

    if browser_exe:
        subprocess.Popen([browser_exe, f"--app={url}"])
    else:
        webbrowser.open(url)


def main() -> None:
    import uvicorn

    config = uvicorn.Config("app.main:app", host="127.0.0.1", port=8000, log_level="info")
    server = uvicorn.Server(config)

    import threading

    t = threading.Thread(target=server.run, daemon=True)
    t.start()

    # Tunggu server siap sebelum membuka jendela aplikasi
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"{URL}/api/health", timeout=1) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.5)

    _open_app_window(URL)
    t.join()


if __name__ == "__main__":
    main()
