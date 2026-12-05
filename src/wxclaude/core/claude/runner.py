"""Running ``claude -p`` for one message and reporting what it does.

One process per message. Its input is ``stream-json``: the prompt is one JSON line, and stdin stays
open while Claude works so the answers to its permission questions can be written (the CLI is
started with ``--permission-prompt-tool stdio``), and so can messages the user adds while Claude
answers (``add_message``). The CLI tells when it takes a message (``--replay-user-messages``): one
added during an action reaches Claude with the result of that action, one added after the last
action is answered once the answer ends, with a result line of its own. stdin is closed when a
result line has been read and every added message was taken, which ends the process. Three threads
read and supervise it, so the interface never waits:
one reads stdout (the ``stream-json`` lines), one reads stderr, and one writes the prompt, waits for
the end of the process and sends the last event (``TurnEnded``). The callback ``on_event`` is called
from those threads; the interface must hand the event over to its own thread (``wx.CallAfter``).
This module never imports ``wx``.
"""

import json
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import IO

from wxclaude.core.claude.claude_locations import installed_claude
from wxclaude.core.claude.cmd_shim import resolve_shim
from wxclaude.core.claude.events import (
    GaugesRead,
    PermissionRequest,
    PromptTaken,
    RateWindow,
    RunEvent,
    TurnEnded,
    TurnResult,
)
from wxclaude.core.claude.inline_settings import settings_arguments
from wxclaude.core.claude.launch import (
    ProviderLaunch,
    incognito_settings,
    provider_environment,
    provider_settings,
    replaced_system_prompt,
    sends_effort,
)
from wxclaude.core.claude.load_watch import LoadTimes, prepare_model
from wxclaude.core.claude.permission_channel import (
    DEFAULT_HOOK_TIMEOUT_SECONDS,
    STDIO,
    PermissionChannel,
    make_channel,
)
from wxclaude.core.claude.process_input import ProcessInput
from wxclaude.core.claude.questions import answered_input
from wxclaude.core.claude.running_message import RunningMessage, user_line
from wxclaude.core.claude.sdk_run import SdkRun, sdk_available
from wxclaude.core.claude.stream import parse_stream_line
from wxclaude.core.claude.subagents import subagents_argument
from wxclaude.core.claude.usage_text import parse_usage
from wxclaude.core.config.agents import Agent
from wxclaude.core.config.model_loading import LoadingMethod, loading_method
from wxclaude.core.config.providers import Provider
from wxclaude.core.errors import (
    ClaudeNotFoundError,
    RunnerError,
    StreamParseError,
)
from wxclaude.core.security.restricted import (
    RESTRICTED_ARGUMENTS,
    restricted_permission_mode,
    restricted_settings,
)
from wxclaude.i18n import _

_KILL_WAIT_SECONDS = 5
_RENAME_WAIT_SECONDS = 30
_USAGE_WAIT_SECONDS = 15  # ``/usage`` answers in under a second: longer means the CLI is stuck


@dataclass(frozen=True, slots=True)
class RunRequest:
    """One message to send: the prompt, the agent, and the conversation it belongs to.

    ``resume`` is False for the first message of a conversation (the session is created with
    ``--session-id``) and True afterwards (``--resume``). ``name`` is the name of the session, given
    with ``--name`` to the first message (a later rename goes through ``rename_session``).
    ``fork_from`` is the conversation a branch comes from: its first message copies that history
    into the new session (``--resume <fork_from> --fork-session --session-id <session_id>``).
    ``restricted`` is a launch in a folder that is not trusted (``core/security/restricted.py``).
    ``provider`` is the provider to launch with and its key (``core/claude/launch.py``); without
    one, or with Claude, the CLI is launched as it always was.
    ``max_turns`` limits the turns of the message (``--max-turns``); 0 is no limit.
    ``subagents`` are the subagents WxClaude gives Claude (``core/claude/subagents.py``).
    ``incognito``: the conversation is incognito, Claude neither reads nor writes its auto memory
    (``launch.incognito_settings``).
    """

    prompt: str
    agent: Agent
    session_id: str
    resume: bool
    cwd: Path
    name: str = ""
    fork_from: str = ""
    restricted: bool = False
    provider: ProviderLaunch | None = None
    max_turns: int = 0
    subagents: dict[str, dict[str, object]] = field(default_factory=dict)
    incognito: bool = False


def build_arguments(request: RunRequest, channel: PermissionChannel) -> list[str]:
    """The arguments of ``claude`` for ``request`` (the prompt goes through stdin).

    ``--settings`` is given once, merged from the channel, the provider and, in a restricted
    launch, the rules of the project (the CLI keeps only the last ``--settings`` it is given).
    The key of a provider is never an argument: it goes to the environment (``_spawn``).
    """
    agent = request.agent
    if not (agent.model and agent.effort and agent.permission_mode):
        raise RunnerError("The agent must have a model, an effort and a permission mode.")
    parts = [
        channel.settings(),
        provider_settings(request.provider, agent.model or ""),
        incognito_settings(incognito=request.incognito),
    ]
    if request.restricted:
        parts.append(restricted_settings(request.cwd))
    mode = (
        restricted_permission_mode(agent.permission_mode)
        if request.restricted
        else agent.permission_mode
    )
    system_prompt = replaced_system_prompt(request.provider, request.cwd)
    return [
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--replay-user-messages",  # PromptTaken: when an added message reaches Claude
        *channel.arguments(),
        *(RESTRICTED_ARGUMENTS if request.restricted else ()),
        *settings_arguments(*parts),
        "--model",
        agent.model,
        *(["--effort", agent.effort] if sends_effort(request.provider) else []),
        *(["--system-prompt", system_prompt] if system_prompt else []),
        "--permission-mode",
        mode,
        *(["--max-turns", str(request.max_turns)] if request.max_turns > 0 else []),
        *subagents_argument(request.subagents),
        *_session_arguments(request),
        *(["--name", request.name] if request.name and not request.resume else []),
    ]


def _session_arguments(request: RunRequest) -> list[str]:
    """Which session the message goes to: a resumed one, a new branch of another one, or a new
    one (the application chooses the identifier of a new session or branch)."""
    if request.resume:
        return ["--resume", request.session_id]
    if request.fork_from:
        return ["--resume", request.fork_from, "--fork-session", "--session-id", request.session_id]
    return ["--session-id", request.session_id]


def find_claude(path: str = "") -> list[str]:
    """The command that starts the CLI; raises ``ClaudeNotFoundError``.

    Without ``path`` the ``claude`` command is looked for in the PATH, then in the folders of the
    Claude application (``claude_locations``); with it, that file is used. The ``claude.cmd`` of npm
    is replaced by the program it starts (``cmd_shim``).
    """
    if path and not Path(path).is_file():
        raise ClaudeNotFoundError(f"The file {path} does not exist.")
    found = path or shutil.which("claude") or installed_claude()
    if not found:
        raise ClaudeNotFoundError(
            "The claude command was not found in the PATH nor in the folders of the Claude "
            "application."
        )
    return resolve_shim(found) or [found]


class ClaudeRunner:
    """Runs one message at a time. ``command`` replaces the ``claude`` executable (tests)."""

    def __init__(self, command: Sequence[str] | None = None) -> None:
        self._command = list(command) if command is not None else None
        self.claude_path = ""  # the claude executable chosen by hand; '' looks in the PATH
        self.permission_channel = STDIO  # how the permission questions travel, per message
        self.hook_timeout_seconds = DEFAULT_HOOK_TIMEOUT_SECONDS  # the CLI's wait, hook channel
        self._process: subprocess.Popen[str] | None = None
        self._run: RunningMessage | None = None  # the message being answered by the CLI
        self._channel: PermissionChannel | None = None
        self._sdk: SdkRun | None = None  # a message sent through the Agent SDK (``sdk_run``)
        self._preparing = False  # the model of a message is being loaded (``model_loading``)
        self.times = LoadTimes()  # how long the models took to load (``load_watch``)
        self._interrupted = False
        self._lock = threading.Lock()

    def _busy(self) -> bool:
        """Is something running? (Called under ``_lock``.)"""
        return self._process is not None or self._sdk is not None or self._preparing

    def is_available(self) -> bool:
        """Can the CLI be started? (Always, with a ``command`` given: the tests.)"""
        if self._command is not None:
            return True
        try:
            find_claude(self.claude_path)
        except ClaudeNotFoundError:
            return False
        return True

    def base_command(self) -> list[str]:
        """The command that starts the CLI, for what is asked of it besides a message (the
        sign-in state); raises ``ClaudeNotFoundError``."""
        return list(self._command) if self._command is not None else find_claude(self.claude_path)

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._busy()

    def start(self, request: RunRequest, on_event: Callable[[RunEvent], None]) -> None:
        """Start ``claude`` for ``request``; events then come through ``on_event``.

        A provider whose engine is the Agent SDK is sent through it (``sdk_run``). A provider
        whose models WxClaude loads has the model loaded first, in a thread (``_prepare``). Raises
        ``ClaudeNotFoundError`` or ``RunnerError`` if it cannot be started, or if a message is
        already running.
        """
        command = self._command if self._command is not None else find_claude(self.claude_path)
        provider = request.provider.provider if request.provider is not None else None
        if provider is not None and provider.loads_models:
            with self._lock:
                if self._busy():
                    raise RunnerError("Claude is already answering.")
                self._preparing = True
                self._interrupted = False
            method = loading_method(provider.loading_method)
            arguments = (method, provider, command, request, on_event)
            threading.Thread(target=self._prepare, args=arguments, daemon=True).start()
            return
        self._launch(command, request, on_event)

    def _prepare(
        self,
        method: LoadingMethod,
        provider: Provider,
        command: Sequence[str],
        request: RunRequest,
        on_event: Callable[[RunEvent], None],
    ) -> None:
        """Load the model of ``request`` on the server of ``provider``, then start the message. A
        failure, or an interruption meanwhile, ends the message without starting the CLI."""
        failure = prepare_model(method, provider, request.agent.model or "", on_event, self.times)
        with self._lock:
            self._preparing = False
            interrupted = self._interrupted
        if failure or interrupted:
            on_event(TurnEnded(None, interrupted, failure))
            return
        try:
            self._launch(command, request, on_event)
        except RunnerError as error:
            on_event(TurnEnded(None, False, str(error)))

    def _launch(
        self, command: Sequence[str], request: RunRequest, on_event: Callable[[RunEvent], None]
    ) -> None:
        """Start the CLI (or the Agent SDK) for ``request``."""
        if request.provider is not None and request.provider.provider.uses_sdk:
            self._start_sdk(command, request, on_event)
            return
        channel = make_channel(self.permission_channel, on_event, self.hook_timeout_seconds)
        try:
            process, stdin = self._spawn(command, request, channel)
        except RunnerError:
            channel.close()  # a hook server was started for nothing
            raise
        run = RunningMessage(process, stdin, channel, request.prompt, on_event)
        with self._lock:
            self._run = run
        run.readers = [
            threading.Thread(target=self._read_stdout, args=(process.stdout, run), daemon=True),
            threading.Thread(
                target=self._read_stderr, args=(process.stderr, run.stderr_lines), daemon=True
            ),
        ]
        for reader in run.readers:
            reader.start()
        threading.Thread(target=self._supervise, args=(run,), daemon=True).start()

    def _start_sdk(
        self, command: Sequence[str], request: RunRequest, on_event: Callable[[RunEvent], None]
    ) -> None:
        """Send ``request`` through the Agent SDK, with the claude program of ``command`` (the
        SDK's own one when the command is not a single program)."""
        if not sdk_available():
            raise RunnerError(
                _("The Claude Agent SDK is not installed: this provider cannot be used.")
            )

        def finished() -> None:
            with self._lock:
                self._sdk = None

        cli_path = command[0] if len(command) == 1 else None
        run = SdkRun(request, on_event, cli_path=cli_path, finished=finished)
        with self._lock:
            if self._busy():
                raise RunnerError("Claude is already answering.")
            self._sdk = run
            self._interrupted = False
        try:
            run.start()
        except RunnerError:
            finished()
            raise

    def _spawn(
        self, command: Sequence[str], request: RunRequest, channel: PermissionChannel
    ) -> tuple[subprocess.Popen[str], ProcessInput]:
        """Start the process and give its input to the channel."""
        argv = [*command, *build_arguments(request, channel)]
        with self._lock:
            if self._busy():
                raise RunnerError("Claude is already answering.")
            try:
                process = subprocess.Popen(
                    argv,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=request.cwd,
                    env=provider_environment(request.provider),  # None: the process's own
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as error:
                raise RunnerError(f"Cannot start {argv[0]}: {error}") from error
            self._process = process
            self._channel = channel
            stdin = ProcessInput(process.stdin)
            channel.bind(stdin)
            self._interrupted = False
        return process, stdin

    def rename_session(
        self, session_id: str, name: str, cwd: Path, *, restricted: bool = False
    ) -> None:
        """Give the session ``session_id`` of the folder ``cwd`` the name ``name``
        (``_rename_session``). Raises ``ClaudeNotFoundError`` or ``RunnerError``."""
        _rename_session(self.base_command(), session_id, name, cwd, restricted=restricted)

    def read_usage(
        self, cwd: Path, on_event: Callable[[RunEvent], None], *, restricted: bool = False
    ) -> None:
        """Read the gauges with the ``/usage`` command of the CLI, without waiting.

        ``claude -p /usage`` sends nothing to the model and answers at once; without a session
        file (``--no-session-persistence``) it adds no conversation to the user's list. The
        process is the running one (``interrupt`` stops it, no message can start meanwhile) and
        is killed after ``_USAGE_WAIT_SECONDS``. ``on_event`` receives one ``GaugesRead`` from a
        thread, with no windows when the reading failed for any reason. ``restricted``: the folder
        is not trusted. Raises ``ClaudeNotFoundError`` or ``RunnerError`` if the CLI cannot be
        started.
        """
        command = self._command if self._command is not None else find_claude(self.claude_path)
        argv = [
            *command,
            "-p",
            "/usage",
            "--no-session-persistence",
            "--output-format",
            "json",
            *(RESTRICTED_ARGUMENTS if restricted else ()),
        ]
        with self._lock:
            if self._busy():
                raise RunnerError("Claude is already answering.")
            try:
                process = subprocess.Popen(
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=cwd,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as error:
                raise RunnerError(f"Cannot start {argv[0]}: {error}") from error
            self._process = process
            self._interrupted = False
        threading.Thread(target=self._finish_usage, args=(process, on_event), daemon=True).start()

    def _finish_usage(
        self, process: subprocess.Popen[str], on_event: Callable[[RunEvent], None]
    ) -> None:
        """Wait for ``/usage`` (at most ``_USAGE_WAIT_SECONDS``) and report the gauges it gave."""
        windows: tuple[RateWindow, ...] = ()
        try:
            stdout, _stderr = process.communicate(timeout=_USAGE_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            kill_tree(process)
            process.communicate()
        else:
            reply = _last_json_object(stdout)
            if process.returncode == 0 and not reply.get("is_error"):
                windows = parse_usage(str(reply.get("result") or ""), datetime.now())
        with self._lock:
            self._process = None
        on_event(GaugesRead(windows))

    def allow(self, request: PermissionRequest) -> None:
        """Let the tool of ``request`` run. Raises ``RunnerError`` if Claude is no longer there."""
        self._answer(request, {"behavior": "allow", "updatedInput": request.input})

    def answer_questions(self, request: PermissionRequest, answers: dict[str, list[str]]) -> None:
        """Answer the structured questions of ``request`` (``questions.py``): the labels chosen
        for each question. Raises ``RunnerError`` if Claude is no longer there."""
        body: dict[str, object] = {
            "behavior": "allow",
            "updatedInput": answered_input(request, answers),
        }
        self._answer(request, body)

    def deny(self, request: PermissionRequest, message: str) -> None:
        """Refuse the tool of ``request``; ``message`` is what Claude is told (the explanation)."""
        self._answer(request, {"behavior": "deny", "message": message})

    @property
    def can_add_message(self) -> bool:
        """Can a message be added to the one being answered? Only once the CLI runs (not while
        the model is loaded, nor through the Agent SDK), and until its input is closed."""
        with self._lock:
            run = self._run
        return run is not None and not run.stdin.closed

    def add_message(self, text: str) -> None:
        """Give Claude ``text`` while it answers: it reads it after its current action, or answers
        it once its answer ends. Raises ``RunnerError`` if no answer can take it any more."""
        with self._lock:
            run = self._run
        if run is None:
            raise RunnerError("Claude is not answering.")
        run.add(text)

    def _answer(self, request: PermissionRequest, body: dict[str, object]) -> None:
        with self._lock:
            channel: PermissionChannel | SdkRun | None = self._channel or self._sdk
        if channel is None:
            raise RunnerError("Claude is not waiting for an answer.")
        channel.answer(request.request_id, body)

    def interrupt(self) -> None:
        """Stop the running message (nothing happens if none runs)."""
        with self._lock:
            process, sdk = self._process, self._sdk
            if process is None and sdk is None:
                self._interrupted = self._preparing  # the CLI will not be started
                return
            self._interrupted = True
        if sdk is not None:
            sdk.interrupt()
        if process is not None:
            kill_tree(process)

    @staticmethod
    def _read_stdout(stream: IO[str] | None, run: RunningMessage) -> None:
        for line in stream or ():
            if not line.strip():
                continue
            try:
                events = parse_stream_line(line)
            except StreamParseError as error:
                run.diagnostics.append(str(error))
                continue
            for event in events:
                if isinstance(event, PromptTaken):
                    run.taken(event.text)
                run.on_event(event)
                if isinstance(event, TurnResult):
                    run.result_read()  # the CLI ends, unless an added message waits

    @staticmethod
    def _read_stderr(stream: IO[str] | None, lines: list[str]) -> None:
        lines.extend(stream or ())

    def _supervise(self, run: RunningMessage) -> None:
        try:
            run.stdin.write(user_line(run.prompt))
        except RunnerError as error:  # the process ended before reading the prompt
            run.diagnostics.append(str(error))
        for reader in run.readers:
            reader.join()
        run.stdin.close()
        exit_code = run.process.wait()
        with self._lock:
            interrupted = self._interrupted
            self._process = None
            self._run = None
            self._channel = None
        run.channel.close()
        stderr = "".join(run.stderr_lines).strip()
        run.on_event(TurnEnded(exit_code, interrupted, stderr, run.diagnostics))


def _rename_session(
    command: Sequence[str], session_id: str, name: str, cwd: Path, *, restricted: bool = False
) -> None:
    """Give the session ``session_id`` of the folder ``cwd`` the name ``name``.

    It is the ``/rename`` command of the CLI, run as the prompt of ``claude -p --resume``: the
    CLI writes the name in the session file itself, sends nothing to the model and answers at
    once. ``restricted``: the folder is not trusted. Raises ``ClaudeNotFoundError`` or
    ``RunnerError``.
    """
    argv = [
        *command,
        "-p",
        f"/rename {name}",
        "--resume",
        session_id,
        "--output-format",
        "json",
        *(RESTRICTED_ARGUMENTS if restricted else ()),
    ]
    try:
        done = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            cwd=cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_RENAME_WAIT_SECONDS,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as error:
        raise RunnerError(f"Cannot start {argv[0]}: {error}") from error
    except subprocess.TimeoutExpired as error:
        raise RunnerError("Claude did not answer in time.") from error
    reply = _last_json_object(done.stdout)
    if done.returncode != 0 or reply.get("is_error"):
        detail = str(reply.get("result") or done.stderr.strip() or f"exit code {done.returncode}")
        raise RunnerError(detail)


def _last_json_object(text: str) -> dict[str, object]:
    """The last line of ``text`` that is a JSON object ({} if there is none)."""
    for line in reversed(text.splitlines()):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return {}


def kill_tree(process: subprocess.Popen[str]) -> None:
    """End the process and the processes it started."""
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=_KILL_WAIT_SECONDS,
            )
        except OSError, subprocess.TimeoutExpired:
            process.kill()
    else:
        process.terminate()
