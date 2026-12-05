"""Loading a model with ``lms load`` and reading how far it is (a fake ``lms``: a Python script)."""

import sys
from pathlib import Path

import pytest

from wxclaude.core.config import lms_load
from wxclaude.core.config.lms_load import (
    failure_detail,
    is_this_computer,
    last_percent,
    lms_arguments,
)
from wxclaude.core.errors import ModelLoadError

pytestmark = pytest.mark.unit

# What ``lms load`` writes while it loads (seen with LM Studio 0.4, its output not a console).
REDRAWN = (
    "\x1b[?25lLoading qwen4 0% ⠋\x1b[K\x1b[?25lLoading qwen4 45% ⠙"
    "\x1b[K\x1b[?25lLoading qwen4 100% ⠧\x1b[K\x1b[?25h"
)


def test_the_last_percentage_is_read() -> None:
    assert last_percent(REDRAWN) == 100
    assert last_percent("Loading qwen4 12%") == 12
    assert last_percent("Loading qwen4") is None
    assert last_percent("Loading 150% done 30%") == 30


def test_the_failure_is_its_last_line_that_is_not_the_progress() -> None:
    output = "\x1b[?25lLoading qwen4 0% ⠋\x1b[K\x1b[?25hError: the model needs a newer runtime."
    assert failure_detail(output) == "Error: the model needs a newer runtime."
    assert failure_detail(REDRAWN) == ""


def test_only_this_computer_is_loaded_with_lms() -> None:
    assert is_this_computer("http://localhost:1234")
    assert is_this_computer("http://127.0.0.1:1234")
    assert not is_this_computer("http://192.168.1.20:1234")


def test_the_arguments_ask_what_the_api_asks() -> None:
    assert lms_arguments("lms", "big", 131072) == [
        "lms",
        "load",
        "big",
        "--parallel",
        "1",
        "--yes",
        "--context-length",
        "131072",
    ]
    assert lms_arguments("lms", "big", None)[-1] == "--yes"


def _fake_lms(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    script = tmp_path / "fake_lms.py"
    script.write_text("import sys, time\n" + body, encoding="utf-8")
    monkeypatch.setattr(lms_load, "lms_command", lambda: "lms")
    monkeypatch.setattr(
        lms_load, "lms_arguments", lambda command, model, context: [sys.executable, str(script)]
    )


def test_the_percentages_are_told_as_they_come(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_lms(
        tmp_path,
        monkeypatch,
        "for p in (0, 0, 40, 100):\n"
        "    sys.stdout.write(f'\\x1b[KLoading big {p}% '); sys.stdout.flush(); time.sleep(0.05)\n",
    )
    told: list[int] = []
    assert lms_load.lms_load("big", 4096, told.append)
    assert told == [0, 40, 100]


def test_a_failure_is_said_with_what_lms_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_lms(tmp_path, monkeypatch, "print('Error: no model big.'); sys.exit(1)\n")
    with pytest.raises(ModelLoadError, match=r"big\. Error: no model big\."):
        lms_load.lms_load("big", None, lambda value: None)


def test_without_lms_the_api_is_left_to_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lms_load, "lms_command", lambda: None)
    assert not lms_load.lms_load("big", None, lambda value: None)
