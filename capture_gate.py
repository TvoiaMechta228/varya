"""Приоритет ввода с клавиатуры над ожидающей записью микрофона."""

from collections.abc import Callable
from queue import Queue
import threading

import speech


class CaptureGate:
    """Прерывать только запись, сохраняя текущую задачу и режим прослушивания."""

    def __init__(self, commands: Queue) -> None:
        self.commands = commands
        self.interrupted = threading.Event()

    def interrupt(self) -> None:
        """Вызывать после помещения текстовой команды в очередь."""
        self.interrupted.set()

    def listen(self, capture: Callable[[], str | None]) -> str | None:
        """Не начинать запись при готовой команде и отбросить прерванную реплику."""
        self.interrupted.clear()
        if not self.commands.empty():
            return None
        token = speech.audio_cancel.set(self.interrupted)
        try:
            result = capture()
            return None if self.interrupted.is_set() else result
        finally:
            speech.audio_cancel.reset(token)
