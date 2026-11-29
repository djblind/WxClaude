"""User settings, stored as JSON in the user configuration folder."""

from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_config_dir

from wxclaude.core.claude.long_conversation import CHOICES as LONG_CHOICES
from wxclaude.core.claude.long_conversation import (
    DEFAULT_CHOICE,
    DEFAULT_THRESHOLD_THOUSANDS,
    THRESHOLD_THOUSANDS,
)
from wxclaude.core.claude.permission_channel import CHANNEL_KINDS, STDIO
from wxclaude.core.config.agents import DEFAULT_AGENT, Agent
from wxclaude.core.config.jsonstore import read_json, write_json
from wxclaude.core.config.key_transmission import CHOICES, DEFAULT, from_legacy_scrub
from wxclaude.core.config.shortcuts import (
    CONFIGURABLE_COMMANDS,
    ConfigurableCommand,
    check_shortcut,
    normalize_shortcut,
)
from wxclaude.core.conversation.handoff import CHOICES as FRESH_START_CHOICES
from wxclaude.core.conversation.handoff import DEFAULT_CHOICE as FRESH_START_DEFAULT
from wxclaude.core.errors import JsonStoreError, SettingsError
from wxclaude.core.speech.announcements import CATEGORIES, Category, Destination
from wxclaude.core.speech.screen_reader import default_output, output_named

SETTINGS_FILE_NAME = "settings.json"
_FLAG_KEYS = (
    "reopen_last",
    "maximize_at_start",
    "hide_system_messages",
    "show_tools_summary",
    "remove_markdown_marks",
    "local_tools_only",
    "claude_auto_search",
    "refuse_plan_mode_exit",
    "wxclaude_subagents",
    "incognito_conversations",
)
_TEXT_KEYS = ("claude_path", "last_workspace")
SUPPORTED_LANGUAGES = ("fr", "en")
HOOK_TIMEOUT_MINUTES = range(1, 11)  # how long the CLI waits for an answer, with the hook channel
DEFAULT_HOOK_TIMEOUT_MINUTES = 10  # the 600 seconds of the CLI for its hooks
RELAY_IDLE_MINUTES = range(1, 121)  # a relay without a request for that long stops
DEFAULT_RELAY_IDLE_MINUTES = 10
RELAY_TIMEOUT_SECONDS = range(30, 3601)  # how long the relay waits for the provider
DEFAULT_RELAY_TIMEOUT_SECONDS = 600


def _destination_named(name: str) -> Destination | None:
    return next((d for d in Destination if d.value == name), None)


def _load_announcements(raw: object) -> dict[str, str]:
    """The destinations of the file that are known, accepted by their category, not the default."""
    if not isinstance(raw, dict):
        return {}
    known = {category.id: category for category in CATEGORIES}
    chosen: dict[str, str] = {}
    for category_id, name in raw.items():
        category = known.get(category_id)
        destination = _destination_named(name) if isinstance(name, str) else None
        if (
            category is not None
            and destination is not None
            and category.accepts(destination)
            and destination is not category.default
        ):
            chosen[category_id] = destination.value
    return chosen


def _whole_number(value: object, allowed: range) -> int | None:
    """``value`` if it is a whole number (not a boolean) inside ``allowed``, else None."""
    if isinstance(value, int) and not isinstance(value, bool) and value in allowed:
        return value
    return None


def workspace_key(folder: Path) -> str:
    """How a workspace is named in the settings (Windows paths ignore the case)."""
    return str(folder).lower()


def default_settings_path() -> Path:
    """Location of the settings file for the current user."""
    return Path(user_config_dir("WxClaude")) / SETTINGS_FILE_NAME


@dataclass(slots=True)
class Settings:
    """Application settings. Unknown keys in the file are ignored."""

    language: str = "fr"
    default_agent: Agent = DEFAULT_AGENT  # complete: model, effort and permission mode
    alternative_agent: Agent = field(default_factory=lambda: Agent(effort="low"))
    recent_workspaces: list[str] = field(default_factory=list)
    shortcuts: dict[str, str] = field(default_factory=dict)  # only the changed ones
    screen_reader_output: str = field(default_factory=lambda: default_output().id)
    reopen_last: bool = True  # open the last workspace and conversation at startup
    maximize_at_start: bool = True  # the main window starts maximized
    hide_system_messages: bool = True  # do not show the noise the CLI writes in a session
    show_tools_summary: bool = True  # a line under each answer that sums up its tools
    remove_markdown_marks: bool = True  # no ** or * of bold and italic in the conversation
    announcements: dict[str, str] = field(default_factory=dict)  # category id -> destination
    local_tools_only: bool = False  # never modify the versioned settings of a project
    claude_auto_search: bool = True  # look for claude in the PATH instead of using claude_path
    key_transmission: str = DEFAULT  # how the key of a provider reaches the CLI (CHOICES)
    claude_path: str = ""  # the claude executable chosen by hand (used without the auto search)
    refuse_plan_mode_exit: bool = True  # in the mode Plan, refuse Claude's plan and questions
    permission_channel: str = STDIO  # how Claude's permission questions reach us (CHANNEL_KINDS)
    hook_timeout_minutes: int = DEFAULT_HOOK_TIMEOUT_MINUTES  # the CLI's wait, hook channel
    relay_idle_minutes: int = DEFAULT_RELAY_IDLE_MINUTES  # no interface: set in the file
    relay_timeout_seconds: int = DEFAULT_RELAY_TIMEOUT_SECONDS  # no interface: set in the file
    long_conversation: str = DEFAULT_CHOICE  # off, warn or compact
    long_conversation_thousands: int = DEFAULT_THRESHOLD_THOUSANDS
    fresh_start: str = FRESH_START_DEFAULT  # after a pause: ask, always or never
    wxclaude_subagents: bool = True  # give Claude the subagents lecteur and executant
    incognito_conversations: bool = False  # each new conversation is incognito
    last_workspace: str = ""
    conversation_counter: int = 1  # the number of the next "Conversation x" proposed
    store: Path | None = None
    load_warning: str = ""  # what went wrong while reading the file, for the user

    @property
    def workspaces_dir(self) -> Path | None:
        """The folder of the per-workspace files (None: settings kept in memory only)."""
        return None if self.store is None else self.store.parent / "workspaces"

    @property
    def log_dir(self) -> Path | None:
        """The folder of the log files (``wxclaude.log``, ``wxclaude-crash.log``), which is the
        one of the settings (None: settings kept in memory only)."""
        return None if self.store is None else self.store.parent

    @property
    def providers_path(self) -> Path | None:
        """The file of the AI providers and their keys, beside the settings (None: in memory)."""
        return None if self.store is None else self.store.parent / "providers.json"

    @property
    def credits_path(self) -> Path | None:
        """The ledger of what the Agent SDK providers spent, beside the settings (None: none)."""
        return None if self.store is None else self.store.parent / "credits.json"

    def shortcut_for(self, command: ConfigurableCommand) -> str:
        """The shortcut of ``command`` (empty: none)."""
        return self.shortcuts.get(command.id, command.default)

    def set_shortcut(self, command: ConfigurableCommand, shortcut: str) -> None:
        """Give ``shortcut`` to ``command``; only a difference from the default is stored."""
        if shortcut == command.default:
            self.shortcuts.pop(command.id, None)
        else:
            self.shortcuts[command.id] = shortcut

    def destination_for(self, category: Category) -> Destination:
        """Where the announcements of ``category`` go."""
        chosen = _destination_named(self.announcements.get(category.id, ""))
        return chosen if chosen is not None and category.accepts(chosen) else category.default

    def set_destination(self, category: Category, destination: Destination) -> None:
        """Send the announcements of ``category`` to ``destination``; the default is not stored."""
        if destination is category.default:
            self.announcements.pop(category.id, None)
        else:
            self.announcements[category.id] = destination.value

    def all_shortcuts(self) -> dict[str, str]:
        """The shortcut of every configurable command, by command id."""
        return {command.id: self.shortcut_for(command) for command in CONFIGURABLE_COMMANDS}

    @classmethod
    def load(cls, store: Path | None) -> Settings:
        """Read settings from ``store``; defaults if absent. ``store=None`` stays in memory."""
        settings = cls(store=store)
        if store is None:
            return settings
        result = read_json(store)
        settings.load_warning = result.warning
        if result.data is not None:
            settings._apply_values(result.data)
            settings._apply_permission_channel(result.data)
            settings._apply_agents(result.data)
            settings._apply_shortcuts(result.data)
            settings.announcements = _load_announcements(result.data.get("announcements"))
        return settings

    def _apply_values(self, data: dict[str, object]) -> None:
        """The plain values of the file; a value of the wrong kind is ignored."""
        language = data.get("language")
        if language in SUPPORTED_LANGUAGES:
            self.language = str(language)
        recent = data.get("recent_workspaces")
        if isinstance(recent, list):
            self.recent_workspaces = [item for item in recent if isinstance(item, str)]
        for key in _FLAG_KEYS:
            flag = data.get(key)
            if isinstance(flag, bool):
                setattr(self, key, flag)
        for key in _TEXT_KEYS:
            text = data.get(key)
            if isinstance(text, str):
                setattr(self, key, text)
        counter = data.get("conversation_counter")
        if isinstance(counter, int) and not isinstance(counter, bool) and counter >= 1:
            self.conversation_counter = counter
        output = data.get("screen_reader_output")
        if isinstance(output, str) and output_named(output) is not None:
            self.screen_reader_output = output
        self._apply_key_transmission(data)
        self._apply_long_conversation(data)

    def _apply_long_conversation(self, data: dict[str, object]) -> None:
        """What is done with a long conversation, and from how many thousands of tokens."""
        choice = data.get("long_conversation")
        if isinstance(choice, str) and choice in LONG_CHOICES:
            self.long_conversation = choice
        thousands = _whole_number(data.get("long_conversation_thousands"), THRESHOLD_THOUSANDS)
        if thousands is not None:
            self.long_conversation_thousands = thousands
        fresh = data.get("fresh_start")
        if isinstance(fresh, str) and fresh in FRESH_START_CHOICES:
            self.fresh_start = fresh

    def _apply_key_transmission(self, data: dict[str, object]) -> None:
        """The way the key reaches the CLI; a file from before the choice has the old yes or no
        ``scrub_credentials`` (yes: Masked, no: Shared)."""
        transmission = data.get("key_transmission")
        legacy = data.get("scrub_credentials")
        if isinstance(transmission, str) and transmission in CHOICES:
            self.key_transmission = transmission
        elif isinstance(legacy, bool):
            self.key_transmission = from_legacy_scrub(legacy)

    def _apply_permission_channel(self, data: dict[str, object]) -> None:
        """The way the permission questions travel and the CLI's waiting time (hook channel)."""
        channel = data.get("permission_channel")
        if isinstance(channel, str) and channel in CHANNEL_KINDS:
            self.permission_channel = channel
        minutes = data.get("hook_timeout_minutes")
        if (
            isinstance(minutes, int)
            and not isinstance(minutes, bool)
            and minutes in HOOK_TIMEOUT_MINUTES
        ):
            self.hook_timeout_minutes = minutes
        self._apply_relay(data)

    def _apply_relay(self, data: dict[str, object]) -> None:
        """The two settings of the relay of the key, which have no interface; a value that is not
        a whole number in its range is ignored."""
        idle = _whole_number(data.get("relay_idle_minutes"), RELAY_IDLE_MINUTES)
        timeout = _whole_number(data.get("relay_timeout_seconds"), RELAY_TIMEOUT_SECONDS)
        if idle is not None:
            self.relay_idle_minutes = idle
        if timeout is not None:
            self.relay_timeout_seconds = timeout

    def _apply_agents(self, data: dict[str, object]) -> None:
        if "default_agent" in data:
            self.default_agent = Agent.from_dict(data["default_agent"]).over(DEFAULT_AGENT)
        if "alternative_agent" in data:
            self.alternative_agent = Agent.from_dict(data["alternative_agent"])

    def _apply_shortcuts(self, data: dict[str, object]) -> None:
        """The shortcuts that differ from the default; invalid or conflicting ones are ignored."""
        saved = data.get("shortcuts")
        if not isinstance(saved, dict):
            return
        for command in CONFIGURABLE_COMMANDS:
            value = saved.get(command.id)
            normalized = normalize_shortcut(value) if isinstance(value, str) else None
            if normalized is None:
                continue
            if check_shortcut(command, normalized, self.all_shortcuts()).problem is None:
                self.set_shortcut(command, normalized)

    def save(self) -> None:
        """Write the settings to their store, if any."""
        if self.store is None:
            return
        data: dict[str, object] = {
            "language": self.language,
            "default_agent": self.default_agent.to_dict(),
            "alternative_agent": self.alternative_agent.to_dict(),
            "recent_workspaces": self.recent_workspaces,
            "shortcuts": self.shortcuts,
            "screen_reader_output": self.screen_reader_output,
            "reopen_last": self.reopen_last,
            "maximize_at_start": self.maximize_at_start,
            "hide_system_messages": self.hide_system_messages,
            "show_tools_summary": self.show_tools_summary,
            "remove_markdown_marks": self.remove_markdown_marks,
            "announcements": self.announcements,
            "local_tools_only": self.local_tools_only,
            "claude_auto_search": self.claude_auto_search,
            "key_transmission": self.key_transmission,
            "claude_path": self.claude_path,
            "refuse_plan_mode_exit": self.refuse_plan_mode_exit,
            "permission_channel": self.permission_channel,
            "hook_timeout_minutes": self.hook_timeout_minutes,
            "relay_idle_minutes": self.relay_idle_minutes,
            "relay_timeout_seconds": self.relay_timeout_seconds,
            "long_conversation": self.long_conversation,
            "long_conversation_thousands": self.long_conversation_thousands,
            "fresh_start": self.fresh_start,
            "wxclaude_subagents": self.wxclaude_subagents,
            "incognito_conversations": self.incognito_conversations,
            "last_workspace": self.last_workspace,
            "conversation_counter": self.conversation_counter,
        }
        try:
            write_json(self.store, data)
        except JsonStoreError as error:
            raise SettingsError(str(error)) from error
