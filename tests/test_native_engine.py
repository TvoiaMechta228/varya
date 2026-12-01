"""Проверка реального канала WinUI–движок без микрофона и сетевых действий."""

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time


def test_typed_command_preempts_native_microphone_capture(tmp_path):
    root = Path(__file__).resolve().parents[1]
    bootstrap = tmp_path / "capture_fixture.py"
    bootstrap.write_text(
        "import sys,time\n"
        f"sys.path.insert(0, {str(root)!r})\n"
        "import engine_host as host\n"
        "def capture():\n"
        ' host.emit("capture_started")\n'
        " deadline=time.monotonic()+8\n"
        " while not host.speech.is_cancelled() and time.monotonic()<deadline: time.sleep(.01)\n"
        ' return "запомни устаревшая голосовая команда"\n'
        "host.speech.listen=capture\n"
        "host.run()\n",
        encoding="utf-8",
    )
    process = subprocess.Popen(
        [sys.executable, "-u", str(bootstrap)],
        cwd=root,
        env={
            **os.environ,
            "PYTHONUTF8": "1",
            "LOCALAPPDATA": str(tmp_path),
            "VARYA_HOME": str(root),
        },
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        encoding="utf-8",
    )
    events = queue.Queue()

    def reader():
        for line in process.stdout:
            events.put(json.loads(line))

    threading.Thread(target=reader, daemon=True).start()

    def wait(kind, limit=30):
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            item = events.get(timeout=max(0.1, deadline - time.monotonic()))
            assert item["kind"] != "fatal", item
            if item["kind"] == kind:
                return item["value"]
        raise AssertionError(kind)

    def send(op, **values):
        process.stdin.write(json.dumps({"op": op, **values}, ensure_ascii=False) + "\n")
        process.stdin.flush()

    try:
        wait("ready")
        send("start")
        wait("capture_started")
        send("typed", text="который час")
        assert "Сейчас" in wait("assistant", 5)
        assert wait("idle")["listening"]
        send("stop")
        while wait("idle")["listening"]:
            pass
        notes = tmp_path / "Varya" / "notes.json"
        assert not notes.exists() or "устаревшая" not in notes.read_text(
            encoding="utf-8"
        )
        send("close")
        assert process.wait(timeout=10) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_engine_protocol_preserves_tasks_and_stop(tmp_path):
    root = Path(__file__).resolve().parents[1]
    process = subprocess.Popen(
        [sys.executable, "-u", "engine_host.py"],
        cwd=root,
        env={
            **os.environ,
            "PYTHONUTF8": "1",
            "LOCALAPPDATA": str(tmp_path),
            "VARYA_HOME": str(root),
        },
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        encoding="utf-8",
    )
    events = queue.Queue()

    def reader():
        for line in process.stdout:
            events.put(json.loads(line))

    threading.Thread(target=reader, daemon=True).start()

    def receive(kind):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            event = events.get(timeout=max(0.1, deadline - time.monotonic()))
            assert event["kind"] != "fatal", event
            if event["kind"] == kind:
                return event["value"]
        raise AssertionError(kind)

    def send(command):
        process.stdin.write(json.dumps(command, ensure_ascii=False) + "\n")
        process.stdin.flush()

    try:
        assert receive("ready")["offline"]
        send({"op": "typed", "text": "таймер работа на минуту"})
        assert "запущен" in receive("assistant").lower()
        receive("idle")
        send({"op": "typed", "text": "запомни Новая Варя"})
        assert receive("assistant") == "Записала."
        receive("idle")
        send({"op": "stop"})
        assert receive("idle")["listening"] is False
        timers = json.loads(
            (tmp_path / "Varya" / "timers.json").read_text(encoding="utf-8")
        )
        assert timers[0]["name"] == "работа"
        send({"op": "close"})
        assert process.wait(timeout=6) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
