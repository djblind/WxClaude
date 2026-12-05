"""Loading a model of LM Studio with its command ``lms load``, which tells how far it is
(``docs/providers.md``, "Model loading").

The API of LM Studio (``/api/v1/models/load``) answers only once the model is loaded: nothing says
how far it is, neither its list of models nor ``lms ps`` (checked with LM Studio 0.4, runtime
2.86.0). Its command ``lms load`` writes a line that it redraws, ``Loading <model> 45%``, also
when its output is not a console: that is read here. The command loads on the LM Studio of this
computer only, so it is used for an address of this computer only. This module never imports
``wx``.
"""

import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from wxclaude.core.errors import ModelLoadError
from wxclaude.i18n import _

LOAD_TIMEOUT_SECONDS = 900.0  # a big model read from the disk takes minutes
_CHUNK = 4096
_KEPT = 4000  # characters of the output kept for the message of a failure
_MAX_DETAIL = 200
_FULL = 100
_PERCENT = re.compile(r"(\d{1,3})\s?%")
_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")  # the codes that redraw the line
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "[::1]"})

#: Told how far the loading is, in percent, each time it changes.
type Percent = Callable[[int], None]


def no_percent(value: int) -> None:
    """For a method that cannot tell how far it is."""


def lms_command() -> str | None:
    """The command ``lms`` of LM Studio: in the PATH, else where LM Studio puts it."""
    found = shutil.which("lms")
    if found:
        return found
    name = "lms.exe" if sys.platform == "win32" else "lms"
    candidate = Path.home() / ".lmstudio" / "bin" / name
    return str(candidate) if candidate.is_file() else None


def is_this_computer(origin: str) -> bool:
    """Is ``origin`` (``http://host:port``) an address of this computer?"""
    host = origin.split("://", 1)[-1].rsplit(":", 1)[0].lower()
    return host in _LOCAL_HOSTS


def last_percent(text: str) -> int | None:
    """The last percentage written in ``text`` (0 to 100), None when there is none."""
    values = [int(match) for match in _PERCENT.findall(text)]
    values = [value for value in values if value <= _FULL]
    return values[-1] if values else None


def failure_detail(output: str) -> str:
    """What ``lms load`` said of its failure: its last line that is not the progress, short."""
    lines = [line.strip() for line in _ESCAPE.sub("\n", output).replace("\r", "\n").splitlines()]
    said = [line for line in lines if line and not line.startswith("Loading ")]
    return said[-1][:_MAX_DETAIL] if said else ""


def lms_arguments(command: str, model: str, context_length: int | None) -> list[str]:
    """The arguments of ``lms load`` for ``model``, as the API is asked: one request at a time."""
    arguments = [command, "load", model, "--parallel", "1", "--yes"]
    if context_length:
        arguments += ["--context-length", str(context_length)]
    return arguments


def lms_load(model: str, context_length: int | None, percent: Percent) -> bool:
    """Load ``model`` with ``lms load``, telling ``percent`` how far it is. False when ``lms``
    cannot be started (the API is then used); raises ``ModelLoadError`` when it fails."""
    command = lms_command()
    if command is None:
        return False
    try:
        process = subprocess.Popen(
            lms_arguments(command, model, context_length),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        return False
    timer = threading.Timer(LOAD_TIMEOUT_SECONDS, process.kill)
    timer.daemon = True
    timer.start()
    try:
        output = _follow(process, percent)
        code = process.wait()
    finally:
        timer.cancel()
    if code != 0:
        raise ModelLoadError(
            _("LM Studio could not load {model}. {detail}").format(
                model=model, detail=failure_detail(output)
            )
        )
    return True


def _follow(process: subprocess.Popen[bytes], percent: Percent) -> str:
    """Read the output of ``process`` until it ends, telling each new percentage; the end of
    the output is returned."""
    stream = process.stdout
    if stream is None:
        return ""
    kept = ""
    told: int | None = None
    while chunk := os.read(stream.fileno(), _CHUNK):  # what has come, without waiting for more
        text = chunk.decode("utf-8", errors="replace")
        kept = (kept + text)[-_KEPT:]
        value = last_percent(text)
        if value is not None and value != told:
            told = value
            percent(value)
    return kept
