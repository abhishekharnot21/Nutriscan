"""Single-command launcher for NutriScan (backend + frontend + local PostgreSQL DB)."""
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser

ROOT = os.path.abspath(os.path.dirname(__file__))
BACKEND_DIR = os.path.join(ROOT, "backend")
REQUIREMENTS = os.path.join(BACKEND_DIR, "requirements.txt")
ENV_FILE = os.path.join(BACKEND_DIR, ".env")
ENV_EXAMPLE = os.path.join(BACKEND_DIR, ".env.example")

HOST = "127.0.0.1"
PORT = int(os.getenv("PORT", "5000"))
URL = f"http://{HOST}:{PORT}"


def ensure_env():
    if not os.path.exists(ENV_FILE) and os.path.exists(ENV_EXAMPLE):
        shutil.copyfile(ENV_EXAMPLE, ENV_FILE)
        print("Created backend/.env from backend/.env.example.")


def ensure_dependencies():
    required = ("flask", "requests", "itsdangerous", "werkzeug", "dotenv", "psycopg")
    missing = [pkg for pkg in required if importlib.util.find_spec(pkg) is None]
    if missing:
        print(f"Installing missing Python packages ({', '.join(missing)})...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", REQUIREMENTS])


def open_browser_when_ready():
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, PORT), timeout=0.5):
                webbrowser.open(URL)
                return
        except OSError:
            time.sleep(0.2)


def main():
    ensure_env()
    ensure_dependencies()

    if BACKEND_DIR not in sys.path:
        sys.path.insert(0, BACKEND_DIR)

    import app as backend_app
    backend_app.init_db()

    no_browser = "--no-browser" in sys.argv or os.getenv("NUTRISCAN_NO_BROWSER") == "1"
    if not no_browser:
        threading.Thread(target=open_browser_when_ready, daemon=True).start()

    print(f"\nNutriScan is running! Open {URL} in your browser.")
    print("Press CTRL+C to stop the server.\n")
    backend_app.app.run(host=HOST, port=PORT, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
