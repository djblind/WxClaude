"""A message the CLI is answering: its process, what it was told and what it printed.

The prompt is the first user line written to the process; messages the user adds while Claude
answers are more user lines. The CLI sends each one back when it takes it (``PromptTaken``,
``--replay-user-messages``), so the input is closed after a result line only once every added
message was taken: one that is still waiting is answered next, with a result line of its own (see
``docs/claude-cli.md``, "Running it"). This module never imports ``wx``.
"""

import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from wxclaude.core.claude.events import RunEvent
from wxclaude.core.claude.permission_channel import PermissionChannel
from wxclaude.core.claude.process_input import ProcessInput


def user_line(text: str) -> dict[str, object]:
    """The ``stream-json`` input line of a message of the user."""
    return {"type": "user", "message": {"role": "user", "content": text}}


@dataclass(slots=True)
class RunningMessage:
    """What one message needs while it runs: its process, what it says and what it prints."""

    process: subprocess.Popen[str]
    stdin: ProcessInput
    channel: PermissionChannel
    prompt: str
    on_event: Callable[[RunEvent], None]
    diagnostics: list[str] = field(default_factory=list)  # lines that are not stream lines
    stderr_lines: list[str] = field(default_factory=list)
    readers: list[threading.Thread] = field(default_factory=list)
    added: list[str] = field(default_factory=list)  # messages added and not taken yet
    prompt_taken: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, text: str) -> None:
        """Write a message added while Claude answers; raises ``RunnerError`` if the CLI can no
        longer take one (its input is closed)."""
        with self.lock:
            self.stdin.write(user_line(text))
            self.added.append(text)

    def taken(self, text: str) -> None:
        """The CLI took a message: the prompt first, then the added ones."""
        with self.lock:
            if not self.prompt_taken and text == self.prompt:
                self.prompt_taken = True
            elif text in self.added:
                self.added.remove(text)

    def result_read(self) -> None:
        """A result line was read: nothing more to say if every added message was taken (the CLI
        then ends); otherwise one is waiting, and the CLI answers it next."""
        with self.lock:
            if not self.added:
                self.stdin.close()
