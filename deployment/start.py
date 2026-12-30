import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory


def shutdown(signum, frame):
    raise SystemExit(128 + signum)


def main():

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    os.environ.pop("OPENAI_API_KEY", None)
    os.environ["RECONFLOW_API_BASE_URL"] = "http://127.0.0.1:8000"

    from scripts.initialize_demo import initialize_demo

    db_path = Path("data/demo_day16.db").resolve()

    if not db_path.exists():
        with TemporaryDirectory(dir=db_path.parent) as directory:
            temporary_db = Path(directory) / "demo.db"
            initialize_demo(temporary_db)
            os.link(temporary_db, db_path)

    processes = []

    try:
        backend = subprocess.Popen([
            sys.executable, "-m", "uvicorn",
            "app.demo:app",
            "--host", "127.0.0.1",
            "--port", "8000",
        ])

        processes.append(backend)

        for _ in range(60):

            if backend.poll() is not None:
                raise RuntimeError("Backend startup failed")

            try:
                with socket.create_connection(
                    ("127.0.0.1", 8000), timeout=1
                ):
                    break
            except OSError:
                time.sleep(1)

        else:
            raise RuntimeError("Backend startup timed out")

        dashboard = subprocess.Popen([
            sys.executable, "-m", "streamlit", "run",
            "dashboard/main.py",
            "--server.address", "0.0.0.0",
            "--server.port", "8501",
            "--server.headless", "true",
            "--browser.gatherUsageStats", "false",
        ])

        processes.append(dashboard)

        while True:
            if any(p.poll() is not None for p in processes):
                raise RuntimeError("Application process stopped")

            time.sleep(1)

    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()

        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()