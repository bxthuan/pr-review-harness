"""Live status while a review runs, written to stderr so the comment on stdout stays clean."""

import shutil
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

from .style import GREEN, RED, YELLOW, paint

STEPS = 5
REFRESH_SECONDS = 0.2
SPINNER = "|/-\\"


class Step:
    result = ""


class Progress:
    """Shows one line per step, redrawn until the step ends. Silent unless on a terminal."""

    def __init__(self, stream=None, color: bool = False) -> None:
        self.stream = stream or sys.stderr
        self.enabled = self.stream.isatty()
        self.color = color
        self._number = 0

    @contextmanager
    def step(self, label: str) -> Iterator[Step]:
        """Time the block. Set `result` on the yielded step to say how it went."""
        step = Step()
        if not self.enabled:
            yield step
            return
        self._number += 1
        started = time.monotonic()
        finished = threading.Event()

        def draw(mark: str, code: str, text: str, end: str = "") -> None:
            seconds = time.monotonic() - started
            line = f"[{self._number}/{STEPS}] {seconds:>3.0f}s  {text}"
            width = shutil.get_terminal_size().columns - 1
            line = line[: width - len(mark) - 1]  # a wrapped line could not be redrawn
            padding = " " * (width - len(mark) - 1 - len(line))
            shown = paint(code, mark) if self.color else mark
            self.stream.write(f"\r{shown} {line}{padding}{end}")
            self.stream.flush()

        def animate() -> None:
            tick = 0
            while not finished.is_set():
                draw(SPINNER[tick % len(SPINNER)], YELLOW, f"{label}...")
                tick += 1
                finished.wait(REFRESH_SECONDS)

        thread = threading.Thread(target=animate, daemon=True)
        thread.start()
        ok = False
        try:
            yield step
            ok = True
        finally:
            finished.set()
            thread.join()
            text = f"{label}: {step.result if ok else 'failed'}"
            draw("ok" if ok else "!!", GREEN if ok else RED, text, end="\n")
