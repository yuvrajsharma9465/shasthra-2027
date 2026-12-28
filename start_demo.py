"""Start a local sample or empty event without changing global Python packages."""

import argparse
import hashlib
import os
import socket
import subprocess
import sys
import threading
import time
import venv
import webbrowser
from getpass import getpass
from pathlib import Path

BASE = Path(__file__).resolve().parent
ENV = BASE / ".venv-demo"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def local_environment(empty=False):
    env = os.environ.copy()
    # Keep any externally configured database out of the sample-data flow.
    for key in (
        "PGDATABASE",
        "DJANGO_SETTINGS_MODULE",
        "PYTHONPATH",
        "PYTHONHOME",
        "DJANGO_SECRET_KEY",
        "SHASTHRA_EVENT",
        "SHASTHRA_DB_FILE",
        "SHASTHRA_UPLOADS",
    ):
        env.pop(key, None)
    env.update(
        SHASTHRA_DEBUG="1",
        SHASTHRA_DEMO="0" if empty else "1",
        DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1,[::1]",
        PYTHONNOUSERSITE="1",
    )
    if empty:
        env["SHASTHRA_DB_FILE"] = str(BASE / "event.sqlite3")
        env["SHASTHRA_UPLOADS"] = str(BASE / "private-files" / "event")
    return env


def run(*args, empty=False, mail=None):
    env = local_environment(empty)
    if mail:
        env.update(mail)
    subprocess.run([str(PYTHON), *args], cwd=BASE, env=env, check=True)


def mail_settings():
    """Pass credentials only to the event server. Never save them to disk."""
    print("Team login email setup. Enter the organiser's SMTP details.")
    host = os.getenv("SHASTHRA_SMTP_HOST") or input("SMTP server, e.g. smtp.gmail.com > ").strip()
    port = (
        os.getenv("SHASTHRA_SMTP_PORT")
        or input("Port [587 for STARTTLS, 465 for SSL] > ").strip()
        or "587"
    )
    user = os.getenv("SHASTHRA_SMTP_USER") or input("SMTP username or email > ").strip()
    sender = os.getenv("SHASTHRA_FROM_EMAIL") or (
        user if "@" in user else input("Sender email > ").strip()
    )
    if not host or port not in ("587", "465") or not user or "@" not in sender:
        raise SystemExit("Provide the SMTP server, port 587 or 465, account and sender email.")
    password = os.getenv("SHASTHRA_SMTP_PASSWORD") or getpass("SMTP app password (hidden) > ")
    if not password:
        raise SystemExit("A sender app password is required for email.")
    return dict(
        SHASTHRA_SMTP_HOST=host,
        SHASTHRA_SMTP_PORT=port,
        SHASTHRA_SMTP_USER=user,
        SHASTHRA_FROM_EMAIL=sender,
        SHASTHRA_SMTP_PASSWORD=password,
    )


def install():
    if not PYTHON.exists():
        print("Creating a local Python environment...", flush=True)
        venv.EnvBuilder(with_pip=True).create(ENV)
    marker = ENV / "installed-requirements"
    fingerprint = hashlib.sha256((BASE / "requirements.txt").read_bytes()).hexdigest()
    if not marker.exists() or marker.read_text() != fingerprint:
        print("Installing dependencies. The first launch needs internet access.", flush=True)
        run("-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt")
        marker.write_text(fingerprint)


def open_when_ready(port):
    for _ in range(100):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.4):
                webbrowser.open(f"http://localhost:{port}/")
                return
        except OSError:
            time.sleep(0.15)


def main():
    parser = argparse.ArgumentParser(description="Run Shasthra on this computer with sample data.")
    parser.add_argument(
        "--check", action="store_true", help="Prepare and check the demo, then exit."
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="Do not open a browser automatically."
    )
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--empty", action="store_true", help="Use a separate event without sample records."
    )
    parser.add_argument(
        "--email", action="store_true", help="Prompt for SMTP details for a real event."
    )
    opts = parser.parse_args()
    if opts.email and not opts.empty:
        parser.error("--email requires --empty. Demo email is disabled.")
    if sys.version_info < (3, 10):
        raise SystemExit("Install Python 3.10 or newer. Python 3.12 is recommended.")
    install()
    run("manage.py", "migrate", "--noinput", empty=opts.empty)
    if not opts.empty:
        run("manage.py", "seed_demo")
    if opts.check:
        run("manage.py", "check", empty=opts.empty)
        return
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", opts.port))
        except OSError:
            raise SystemExit("Port unavailable. Try: python start_demo.py --port 8001") from None
    run("manage.py", "setup_owner", empty=opts.empty)
    mail = mail_settings() if opts.email else None
    print(f"Open http://localhost:{opts.port}/ in your browser. Stop with Ctrl+C.", flush=True)
    if not opts.no_browser:
        threading.Thread(target=open_when_ready, args=(opts.port,), daemon=True).start()
    run(
        "manage.py",
        "runserver",
        f"127.0.0.1:{opts.port}",
        "--noreload",
        empty=opts.empty,
        mail=mail,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as error:
        raise SystemExit(
            f"Setup or server failed (exit {error.returncode}). See the message above."
        ) from None
