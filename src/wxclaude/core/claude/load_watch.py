"""How far the loading of the model of a message is (``docs/providers.md``, "Model loading").

A big model takes from seconds to minutes to load, and nothing was said meanwhile. While the
loading method loads, a line is told every ``TICK_SECONDS``: the time it has taken, how far it is
when the method knows it (``lms load``), else how long the last load of the same model took. The
time of each load that worked is kept, by provider and model, in ``load_times.json``. Everything
here runs away from the window thread and never imports ``wx``.
"""

import threading
import time
from collections.abc import Callable
from pathlib import Path

from platformdirs import user_config_dir

from wxclaude.core.claude.events import ModelLoaded, ModelLoading, ModelLoadProgress, RunEvent
from wxclaude.core.config.jsonstore import read_json, write_json
from wxclaude.core.config.model_loading import LOADING, LoadingMethod, ProgressReport
from wxclaude.core.config.providers import Provider
from wxclaude.core.errors import JsonStoreError, ModelLoadError

LOAD_TIMES_FILE_NAME = "load_times.json"
TICK_SECONDS = 10.0
_LOADS = "loads"


def load_times_path() -> Path:
    """Where the times of the loads are kept, next to the settings."""
    return Path(user_config_dir("WxClaude")) / LOAD_TIMES_FILE_NAME


class LoadTimes:
    """How long the last load of each model took, by provider (``load_times.json``).

    The file is only a help to say how long to wait: when it cannot be written, the time is kept
    for as long as WxClaude runs, and the next load tries again.
    """

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._kept: dict[str, float] = {}  # the times of this session
        self._lock = threading.Lock()

    def last(self, key: str) -> float | None:
        """The seconds the last load of ``key`` took; None when it was never loaded."""
        with self._lock:
            if key in self._kept:
                return self._kept[key]
            value = self._read().get(key)
        return float(value) if isinstance(value, int | float) and value > 0 else None

    def record(self, key: str, seconds: float) -> None:
        """Keep the time of a load of ``key`` that worked."""
        with self._lock:
            self._kept[key] = seconds
            loads = self._read()
            loads[key] = round(seconds, 1)
            try:
                write_json(self._file(), {_LOADS: loads}, backup=False)
            except JsonStoreError:
                return  # kept in ``_kept`` for this session: see the docstring of the class

    def _file(self) -> Path:
        return self._path if self._path is not None else load_times_path()

    def _read(self) -> dict[str, object]:
        data = read_json(self._file()).data or {}
        loads = data.get(_LOADS)
        return dict(loads) if isinstance(loads, dict) else {}


def load_key(provider: Provider, model: str) -> str:
    """The key of ``model`` of ``provider`` in ``LoadTimes``."""
    return f"{provider.id}/{model}"


class LoadWatch(ProgressReport):
    """Tells the steps of the preparation of a model, and how far its loading is, as events.

    It is given to the loading method as its report; from the step ``LOADING`` on, a thread tells
    ``ModelLoadProgress`` every ``tick`` seconds until ``finish``.
    """

    def __init__(
        self,
        emit: Callable[[RunEvent], None],
        expected: Callable[[str], float | None],
        tick: float = TICK_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._emit = emit
        self._expected = expected
        self._tick = tick
        self._clock = clock
        self._stop = threading.Event()
        self._model = ""
        self._started = 0.0
        self._percent: int | None = None
        self._thread: threading.Thread | None = None

    def __call__(self, action: str, models: list[str]) -> None:
        """A step of the method: told, and the loading of its model is followed."""
        self._emit(ModelLoading(action, tuple(models)))
        if action != LOADING or not models or self._thread is not None:
            return
        self._model = models[0]
        self._started = self._clock()
        expected = self._expected(self._model)
        self._thread = threading.Thread(target=self._follow, args=(expected,), daemon=True)
        self._thread.start()

    def percent(self, value: int) -> None:
        """How far the loading is, told by the method (it shows in the next line)."""
        self._percent = value

    def finish(self) -> float | None:
        """The loading ended: stop telling. The seconds it took, None when nothing was loaded."""
        self._stop.set()
        if self._thread is None:
            return None
        self._thread.join()
        return self._clock() - self._started

    def _follow(self, expected: float | None) -> None:
        while not self._stop.wait(self._tick):
            elapsed = self._clock() - self._started
            self._emit(ModelLoadProgress(self._model, elapsed, expected, self._percent))


def prepare_model(
    method: LoadingMethod,
    provider: Provider,
    model: str,
    emit: Callable[[RunEvent], None],
    times: LoadTimes,
) -> str:
    """Load ``model`` of ``provider`` with ``method``, telling how far it is through ``emit``.
    '' when it is ready, else the message of the failure."""
    watch = LoadWatch(emit, lambda name: times.last(load_key(provider, name)))
    try:
        method.prepare(
            provider.base_url,
            model,
            provider.context_length,
            watch,
            command=provider.server_command,
        )
    except ModelLoadError as error:
        watch.finish()
        return str(error)
    seconds = watch.finish()
    if seconds is not None:
        times.record(load_key(provider, model), seconds)
        emit(ModelLoaded(model, seconds))
    return ""
