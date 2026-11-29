"""Incognito conversations: erased once the user leaves them (``presenters/incognito.py``), driven
through ``ConversationPresenter`` with a fake window."""

from dataclasses import dataclass
from pathlib import Path

import pytest
from fake_claude_files import FakeClaudeFiles
from test_conversation_presenter import FakeScreen, FakeWorkspaceView

from wxclaude.core.claude.usage import UsageTracker
from wxclaude.core.config.settings import Settings
from wxclaude.core.config.workspace_state import WorkspaceState
from wxclaude.core.speech.announcements import Announce
from wxclaude.presenters.conversation_presenter import ConversationLinks, ConversationPresenter
from wxclaude.presenters.shared import Shared
from wxclaude.presenters.workspace_presenter import WorkspaceLinks, WorkspacePresenter

pytestmark = pytest.mark.unit


@dataclass(slots=True)
class Setup:
    """The presenters of one window, its fakes, and the conversation Claude is answering."""

    conversations: ConversationPresenter
    screen: FakeScreen
    workspaces: WorkspacePresenter
    settings: Settings
    files: FakeClaudeFiles
    workspace: Path
    answering: str = ""

    def new(self, name: str = "Secret") -> str:
        """A new conversation that received a message (Claude Code holds its session)."""
        self.screen.name = name
        self.conversations.new()
        identifier = self.conversations.conversation_id
        self.files.add_session(self.workspace, identifier, "Hi", title=name)
        return identifier

    @property
    def state(self) -> WorkspaceState:
        state = self.workspaces.state
        assert state is not None
        return state


def _setup(
    tmp_path: Path, *, incognito: bool = True, files: FakeClaudeFiles | None = None
) -> Setup:
    """A window whose settings and workspace files are under ``tmp_path``, the workspace
    ``tmp_path/work`` opened. ``files``: what Claude Code already holds."""
    settings = Settings.load(tmp_path / "config" / "settings.json")
    settings.incognito_conversations = incognito
    files = files or FakeClaudeFiles()
    holder: list[Setup] = []
    workspaces = WorkspacePresenter(
        FakeWorkspaceView(),
        settings,
        WorkspaceLinks(
            close_conversation=lambda: holder[0].conversations.close(),
            select_conversation=lambda folder: holder[0].conversations.select_in_workspace(folder),
            changed=lambda: None,
            save_settings=lambda: None,
        ),
        files,
    )
    screen = FakeScreen()
    conversations = ConversationPresenter(
        screen,
        Shared(settings, UsageTracker(), files),
        workspaces,
        ConversationLinks(
            state_changed=lambda: None,
            is_busy=lambda: bool(holder[0].answering),
            start=lambda text, agent: True,
            answering=lambda: holder[0].answering,
        ),
    )
    workspace = tmp_path / "work"
    workspace.mkdir(parents=True, exist_ok=True)
    holder.append(Setup(conversations, screen, workspaces, settings, files, workspace))
    workspaces.open(workspace)
    return holder[0]


def test_a_new_conversation_is_incognito_when_the_preferences_say_so(tmp_path: Path) -> None:
    setup = _setup(tmp_path)
    identifier = setup.new()
    assert setup.conversations.incognito
    assert setup.screen.title.startswith("Secret (incognito) - ")
    assert setup.state.is_incognito(identifier)
    plain = _setup(tmp_path / "plain", incognito=False)
    plain.new("Open")
    assert not plain.conversations.incognito
    assert plain.screen.title.startswith("Open - ")


def test_leaving_an_incognito_conversation_erases_it(tmp_path: Path) -> None:
    setup = _setup(tmp_path)
    secret = setup.new()
    setup.settings.incognito_conversations = False
    setup.new("Open")
    assert setup.files.erased == [secret]
    assert secret not in setup.state.conversations
    assert secret not in [info.id for info in setup.files.list_sessions(setup.workspace)]


def test_a_conversation_that_is_not_incognito_is_never_erased(tmp_path: Path) -> None:
    setup = _setup(tmp_path, incognito=False)
    setup.new("Open")
    setup.new("Other")
    setup.workspaces.open(tmp_path)  # another workspace: the conversation is closed
    assert setup.files.erased == []


def test_the_conversation_claude_answers_is_erased_once_the_answer_ends(tmp_path: Path) -> None:
    setup = _setup(tmp_path)
    secret = setup.new()
    setup.answering = secret  # the CLI still writes its files
    setup.new("Next")
    assert secret not in setup.files.erased
    setup.answering = ""
    setup.conversations.erase_left()  # the end of a message
    assert secret in setup.files.erased


def test_a_branch_keeps_its_parent_and_is_incognito_too(tmp_path: Path) -> None:
    setup = _setup(tmp_path)
    parent = setup.new()
    setup.settings.incognito_conversations = False  # the branch follows its parent anyway
    setup.screen.name = "Branch"
    setup.conversations.new_branch()
    assert setup.conversations.incognito
    assert setup.conversations.fork_from == parent
    assert setup.files.erased == []  # its first message copies the history of the parent
    setup.new("Open")
    assert parent in setup.files.erased


def test_closing_the_workspace_erases_its_incognito_conversation(tmp_path: Path) -> None:
    setup = _setup(tmp_path)
    secret = setup.new()
    other = tmp_path / "other"
    other.mkdir()
    setup.workspaces.open(other)
    assert setup.files.erased == [secret]


def test_an_incognito_conversation_left_behind_is_erased_when_the_workspace_opens(
    tmp_path: Path,
) -> None:
    setup = _setup(tmp_path)
    secret = setup.new()
    setup.answering = secret
    setup.conversations.erase_at_exit()  # the window closes while Claude answers
    assert setup.files.erased == [secret]
    assert setup.state.is_incognito(secret)  # remembered: the CLI may have written again
    files = FakeClaudeFiles()
    files.add_session(setup.workspace, secret, "written after the stop")
    again = _setup(tmp_path, files=files)  # WxClaude starts again: its files are the same
    assert again.files.erased == [secret]
    assert again.conversations.conversation_id == ""
    assert Announce.NO_CONVERSATION in again.screen.said


def test_a_conversation_that_cannot_be_erased_is_tried_again(tmp_path: Path) -> None:
    setup = _setup(tmp_path)
    secret = setup.new()
    setup.files.erase_refused.add(secret)
    setup.new("Next")
    assert "could not be erased" in setup.screen.errors[-1]
    assert setup.state.is_incognito(secret)
    setup.files.erase_refused.clear()
    setup.new("Third")
    assert secret in setup.files.erased
    assert secret not in setup.state.conversations


def test_deleting_an_incognito_conversation_erases_it_without_the_recycle_bin(
    tmp_path: Path,
) -> None:
    setup = _setup(tmp_path)
    secret = setup.new()
    setup.conversations.delete()
    assert any("Erase the incognito conversation" in call for call in setup.screen.calls)
    assert setup.screen.recycled == []
    assert setup.files.erased == [secret]
    assert Announce.CONVERSATION_ERASED in setup.screen.said


def test_resuming_a_conversation_keeps_its_incognito_mark(tmp_path: Path) -> None:
    setup = _setup(tmp_path)
    setup.settings.incognito_conversations = False
    open_one = setup.new("Open")
    setup.settings.incognito_conversations = True
    secret = setup.new()
    setup.screen.index = 0  # the most recent: the incognito one itself
    setup.conversations.resume()
    assert setup.conversations.conversation_id == secret
    assert setup.conversations.incognito
    assert open_one not in setup.files.erased
