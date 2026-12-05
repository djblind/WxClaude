"""Telling how far the loading of a model is, and keeping how long it took."""

import threading
from pathlib import Path

import pytest

from wxclaude.core.claude.events import ModelLoaded, ModelLoading, ModelLoadProgress, RunEvent
from wxclaude.core.claude.load_watch import LoadTimes, LoadWatch, load_key, prepare_model
from wxclaude.core.config.model_loading import (
    LOADING,
    UNLOADING,
    LoadingMethod,
    Report,
    percent_of,
)
from wxclaude.core.config.providers import KEY_NONE, Provider
from wxclaude.core.errors import ModelLoadError

pytestmark = pytest.mark.unit

LOCAL = Provider(id="lm", name="LM Studio", base_url="http://localhost:1234", key_source=KEY_NONE)


class Events:
    def __init__(self) -> None:
        self.seen: list[RunEvent] = []
        self.progress = threading.Event()

    def __call__(self, event: RunEvent) -> None:
        self.seen.append(event)
        if isinstance(event, ModelLoadProgress):
            self.progress.set()


def test_the_time_of_a_load_is_kept_in_the_file(tmp_path: Path) -> None:
    path = tmp_path / "load_times.json"
    LoadTimes(path).record("lm/big", 23.44)
    assert LoadTimes(path).last("lm/big") == 23.4
    assert LoadTimes(path).last("lm/small") is None


def test_a_file_that_cannot_be_written_keeps_the_time_for_the_session(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("", encoding="utf-8")
    times = LoadTimes(blocker / "load_times.json")  # its folder is a file: it cannot be written
    times.record("lm/big", 12.0)
    assert times.last("lm/big") == 12.0


def test_the_loading_is_followed_from_its_start_with_its_percentage() -> None:
    events = Events()
    watch = LoadWatch(events, lambda model: 30.0, tick=0.01)
    watch(UNLOADING, ["small"])
    watch(LOADING, ["big"])
    watch.percent(45)
    assert events.progress.wait(5)
    seconds = watch.finish()
    assert events.seen[:2] == [ModelLoading(UNLOADING, ("small",)), ModelLoading(LOADING, ("big",))]
    progress = next(event for event in events.seen if isinstance(event, ModelLoadProgress))
    assert (progress.model, progress.expected) == ("big", 30.0)
    assert seconds is not None
    assert seconds >= 0


def test_nothing_is_followed_when_nothing_is_loaded() -> None:
    events = Events()
    watch = LoadWatch(events, lambda model: None, tick=0.01)
    watch(UNLOADING, ["small"])
    assert watch.finish() is None
    assert events.seen == [ModelLoading(UNLOADING, ("small",))]


class FakeMethod(LoadingMethod):
    id = "fake"
    label = "Fake"

    def __init__(self, *, loads: bool = True, failure: str = "") -> None:
        self.loads = loads
        self.failure = failure

    def prepare(
        self,
        base_url: str,
        model: str,
        context_length: int | None,
        report: Report,
        command: str = "",
    ) -> None:
        if self.loads:
            report(LOADING, [model])
            percent_of(report)(100)
        if self.failure:
            raise ModelLoadError(self.failure)


def test_a_load_that_worked_is_said_and_kept(tmp_path: Path) -> None:
    events = Events()
    times = LoadTimes(tmp_path / "load_times.json")
    assert prepare_model(FakeMethod(), LOCAL, "big", events, times) == ""
    loaded = events.seen[-1]
    assert isinstance(loaded, ModelLoaded)
    assert loaded.model == "big"
    assert times.last(load_key(LOCAL, "big")) is not None


def test_a_failure_is_returned_and_not_kept(tmp_path: Path) -> None:
    events = Events()
    times = LoadTimes(tmp_path / "load_times.json")
    failure = prepare_model(FakeMethod(failure="No room."), LOCAL, "big", events, times)
    assert failure == "No room."
    assert not any(isinstance(event, ModelLoaded) for event in events.seen)
    assert times.last(load_key(LOCAL, "big")) is None


def test_a_model_already_there_says_nothing(tmp_path: Path) -> None:
    events = Events()
    times = LoadTimes(tmp_path / "load_times.json")
    assert prepare_model(FakeMethod(loads=False), LOCAL, "big", events, times) == ""
    assert events.seen == []
