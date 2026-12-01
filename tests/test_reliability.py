"""Отзывчивость ввода, освобождение модели и ограниченное чтение документов."""

import asyncio
from pathlib import Path
from queue import Queue
import threading
from unittest.mock import Mock

import pytest

from capture_gate import CaptureGate
import document_tools as docs
import local_brain
import settings
import speech


def test_typed_input_interrupts_capture_without_cancelling_commands():
    commands = Queue()
    gate = CaptureGate(commands)
    entered = threading.Event()
    results = []

    def capture():
        entered.set()
        assert gate.interrupted.wait(2)
        assert speech.is_cancelled()
        return "старая голосовая команда"

    thread = threading.Thread(target=lambda: results.append(gate.listen(capture)))
    thread.start()
    assert entered.wait(2)
    commands.put({"op": "typed", "text": "который час"})
    gate.interrupt()
    thread.join(2)
    assert not thread.is_alive() and results == [None]
    assert commands.get_nowait()["text"] == "который час"
    assert not speech.is_cancelled()
    assert gate.listen(lambda: "следующая реплика") == "следующая реплика"


def test_queued_input_is_not_delayed_by_new_capture():
    commands = Queue()
    commands.put({"op": "typed"})
    capture = Mock()
    assert CaptureGate(commands).listen(capture) is None
    capture.assert_not_called()


def test_capture_context_is_restored_on_error():
    gate = CaptureGate(Queue())
    previous = threading.Event()
    token = speech.audio_cancel.set(previous)
    try:
        with pytest.raises(OSError):
            gate.listen(Mock(side_effect=OSError("нет микрофона")))
        assert speech.audio_cancel.get() is previous
    finally:
        speech.audio_cancel.reset(token)


def test_cancel_stops_startup_thread_and_unloads_model(monkeypatch):
    cancel, entered, ended = threading.Event(), threading.Event(), threading.Event()
    process = Mock()
    monkeypatch.setattr(speech, "cancel_event", cancel)
    monkeypatch.setattr(local_brain, "_process", process)
    monkeypatch.setattr(local_brain, "_active", 0)

    def startup(signal):
        entered.set()
        assert signal.wait(2)
        ended.set()
        raise InterruptedError

    monkeypatch.setattr(local_brain, "ensure_server", startup)

    async def scenario():
        task = asyncio.create_task(local_brain.complete([]))
        assert await asyncio.to_thread(entered.wait, 2)
        cancel.set()
        with pytest.raises(InterruptedError):
            await asyncio.wait_for(task, 3)

    asyncio.run(scenario())
    cancel.clear()
    assert ended.is_set() and local_brain._active == 0
    assert local_brain._process is None
    process.terminate.assert_called_once()


def test_settings_snapshot_cannot_mutate_live_work_apps(monkeypatch):
    monkeypatch.setattr(
        settings, "_current", {**settings.DEFAULTS, "work_apps": ["блокнот"]}
    )
    view = settings.snapshot()
    view["work_apps"].append("несуществующее приложение")
    assert settings.snapshot()["work_apps"] == ["блокнот"]


def test_document_limit_does_not_read_remaining_pages():
    def pages():
        yield "A" * 16000
        raise AssertionError("Остальные страницы читать не нужно")

    assert docs.collect_text(pages()) == "A" * 16000


def test_relative_document_uses_redirected_known_folder(tmp_path, monkeypatch):
    import desktop

    monkeypatch.setattr(desktop, "documents", lambda: tmp_path)
    path = tmp_path / "заметка.txt"
    path.write_text("текст", encoding="utf-8")
    assert docs.file_path("заметка.txt") == path


@pytest.mark.parametrize("encoding", ["utf-8", "cp1251"])
def test_large_text_is_read_without_read_text(tmp_path, monkeypatch, encoding):
    path = tmp_path / "large.txt"
    path.write_text("Привет" * 10000, encoding=encoding)
    monkeypatch.setattr(
        Path, "read_text", Mock(side_effect=AssertionError("Полное чтение запрещено"))
    )
    assert docs.read(str(path)) == ("Привет" * 10000)[:16000]


def test_document_read_can_be_cancelled(monkeypatch):
    cancelled = threading.Event()
    cancelled.set()
    monkeypatch.setattr(speech, "cancel_event", cancelled)
    with pytest.raises(InterruptedError):
        docs.collect_text(["данные"])


def test_search_reads_redirected_documents(tmp_path, monkeypatch):
    import capabilities
    from dialogue import Dialogue
    from win32com.shell import shell

    folder = tmp_path / "OneDrive" / "Документы"
    folder.mkdir(parents=True)
    target = folder / "отчёт.txt"
    target.write_text("готово", encoding="utf-8")
    monkeypatch.setattr(shell, "SHGetFolderPath", lambda *args: str(folder))
    monkeypatch.setattr(shell, "SHGetKnownFolderPath", lambda *args: str(folder))
    session = Dialogue()
    result = capabilities.search_files(session, "отчёт")
    assert str(target) in result.text and session.file_choices == (str(target),)


def test_model_start_failure_unloads_process(monkeypatch):
    monkeypatch.setattr(
        local_brain, "ensure_server", Mock(side_effect=OSError("ошибка загрузки"))
    )
    monkeypatch.setattr(local_brain, "close", close := Mock())
    with pytest.raises(OSError):
        asyncio.run(local_brain.complete([]))
    close.assert_called_once()
    assert local_brain._active == 0


def test_cancelled_answer_is_marked_and_not_remembered(monkeypatch):
    import conversation
    import memory_store

    cancel = threading.Event()
    monkeypatch.setattr(speech, "cancel_event", cancel)
    monkeypatch.setattr(speech, "publish", publish := Mock())
    monkeypatch.setattr(memory_store, "exchange", remember := Mock())

    async def request(*args):
        cancel.set()
        return ""

    monkeypatch.setattr(conversation, "_request", request)
    conversation.reply("Почему небо голубое?")
    assert any(call.args[0] == "discard_draft" for call in publish.call_args_list)
    remember.assert_not_called()


def test_cancel_without_pending_action_does_not_load_model(monkeypatch):
    import main
    import requests_pc
    from dialogue import Dialogue

    monkeypatch.setattr(requests_pc, "understand", inference := Mock())
    main.route_command("отмена", dialogue=Dialogue(), typed=True)
    inference.assert_not_called()
    assert "нет ожидающего подтверждения" in speech.speak.call_args.args[0]


def test_help_exposes_document_and_mail_examples(monkeypatch):
    import features

    monkeypatch.setattr(speech, "publish", publish := Mock())
    assert features.handle("что ты умеешь", "что ты умеешь")
    text = next(
        call.args[1]
        for call in publish.call_args_list
        if call.args[0] == "private_text"
    )
    assert "документ" in text.lower() and "почта" in text.lower() and "B2" in text


@pytest.mark.parametrize("app", ["блокнот", "калькулятор", "проводник", "paint"])
def test_native_user_app_is_launched_outside_assistant_job(monkeypatch, app):
    import actions
    import config

    monkeypatch.setenv("VARYA_NATIVE", "1")
    monkeypatch.setattr(actions.subprocess, "Popen", launch := Mock())
    assert actions.open_app(app)
    launch.assert_called_once_with(
        config.APP_WHITELIST[app],
        shell=False,
        creationflags=actions.subprocess.CREATE_BREAKAWAY_FROM_JOB,
    )
