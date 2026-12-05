"""The current conversation: which one it is, its name and its agent, and the ways to change it
(new, resume, refresh, rename, branch, delete, the agent). A conversation always belongs to a
workspace (``WorkspacePresenter``); see ``docs/interface.md``."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from wxclaude.core.config.agents import Agent
from wxclaude.core.config.workspace_state import WorkspaceState
from wxclaude.core.config.workspaces import describe
from wxclaude.core.conversation.conversations import branch_name, default_name, new_conversation_id
from wxclaude.core.conversation.messages import Message
from wxclaude.core.errors import JsonStoreError
from wxclaude.core.speech.announcements import Announce
from wxclaude.i18n import _
from wxclaude.presenters.conversation_loader import ConversationLoader, LoaderLinks
from wxclaude.presenters.fresh_start import FreshStart, FreshStartLinks
from wxclaude.presenters.incognito import IncognitoEraser
from wxclaude.presenters.shared import ConversationState, Shared
from wxclaude.presenters.workspace_presenter import WorkspacePresenter


class ConversationView(Protocol):
    """What the presenter asks of the main window for the conversation."""

    def ask_name(self, title: str, proposal: str) -> str | None:
        """Ask for a conversation name (the proposal selected); None if cancelled."""
        ...

    def ask_agent(self, agent: Agent) -> Agent | None:
        """Let the user modify ``agent``; None if cancelled."""
        ...

    def choose(self, title: str, prompt: str, labels: list[str]) -> int | None:
        """Ask the user to pick one of ``labels``; its index, None if cancelled."""
        ...

    def show_messages(self, messages: list[Message]) -> None:
        """Show ``messages`` in the conversation view (everything is replaced)."""
        ...

    def clear_messages(self) -> None:
        """Empty the conversation view."""
        ...

    def shown_count(self) -> int:
        """How many messages the conversation view shows."""
        ...

    def focus_last_prompt(self) -> None:
        """Give the focus to the conversation view, at the last prompt of the user."""
        ...

    def clear_prompt(self) -> None:
        """Empty the prompt field."""
        ...

    def focus_prompt(self) -> None:
        """Give the focus to the prompt field."""
        ...

    def show_title(self, title: str) -> None:
        """The title of the window."""
        ...

    def say(self, announce: Announce, **values: object) -> None:
        """Announce, where the category of ``announce`` says."""
        ...

    def set_status(self, text: str) -> None:
        """The message field of the status bar."""
        ...

    def show_error(self, message: str) -> None:
        """Tell the user that something failed."""
        ...

    def confirm(self, title: str, message: str) -> bool:
        """Ask a Yes / No question (No by default); True for Yes."""
        ...

    def propose(self, title: str, message: str) -> bool:
        """Ask a Yes / No question, Yes by default; True for Yes."""
        ...

    def move_to_recycle_bin(self, paths: list[Path]) -> bool:
        """Move ``paths`` to the Recycle Bin; False if one of them could not be moved."""
        ...

    def run_in_background(
        self, work: Callable[[], None], done: Callable[[], None], failed: Callable[[str], None]
    ) -> None:
        """Run ``work`` away from the window thread, then, in it, ``done()`` or ``failed(the
        message of the WxClaudeError it raised)``; nothing is called once the window is gone."""
        ...


@dataclass(frozen=True, slots=True)
class ConversationLinks:
    """What the presenter asks of the window: ``state_changed`` is called when what is greyed may
    have changed (a conversation appears or goes away), ``is_busy`` tells whether Claude is
    answering, and ``start`` starts Claude on a message with an agent (False if it could not)."""

    state_changed: Callable[[], None]
    is_busy: Callable[[], bool]
    start: Callable[[str, Agent], bool]
    entered: Callable[[str], None] = lambda name: None  # a conversation became the current one
    remote: Callable[[], bool] = lambda: False  # is the remote control on? the title says it
    answering: Callable[[], str] = lambda: ""  # the conversation whose message is answered
    can_add: Callable[[], bool] = lambda: False  # can a message be added to the one answered?
    add: Callable[[str], bool] = lambda text: False  # add it (False if it could not)


class ConversationPresenter:
    """The current conversation of the window.

    Its name is the one of its session, kept by the CLI (``--name`` with the first message,
    ``/rename`` afterwards): until the first message there is no session and the name only lives
    here. A branch is the same: until its first message it is only ``fork_from``, the conversation
    whose history that message copies.
    """

    def __init__(
        self,
        view: ConversationView,
        shared: Shared,
        workspaces: WorkspacePresenter,
        links: ConversationLinks,
    ) -> None:
        self._view = view
        self._settings = shared.settings
        self._usage = shared.usage
        self._files = shared.files
        self._security = shared.security
        self._workspaces = workspaces
        self._links = links
        self._current = ConversationState(agent=shared.settings.default_agent)
        self._renaming = False  # the CLI is renaming the session (``rename``), in the background
        self._loader = ConversationLoader(
            view,
            shared,
            workspaces,
            self._current,
            LoaderLinks(self._set_conversation, self._set_name),
        )
        self._fresh = FreshStart(
            view,
            shared,
            FreshStartLinks(lambda: self.conversation_id, lambda: self.name, self.start_new),
        )
        self._incognito = IncognitoEraser(shared.files, workspaces, view.show_error)

    @property
    def conversation_id(self) -> str:
        return self._current.conversation_id

    @property
    def name(self) -> str:
        return self._current.name

    @property
    def fork_from(self) -> str:
        """The conversation a branch comes from, until its first message."""
        return self._current.fork_from

    @property
    def incognito(self) -> bool:
        """Is the conversation incognito? Claude has no memory in it, and it is erased once left."""
        return self._current.incognito

    @property
    def agent(self) -> Agent:
        """The main agent of the conversation."""
        return self._current.agent

    @agent.setter
    def agent(self, agent: Agent) -> None:
        self._current.agent = agent

    def agent_for(self, *, alternative: bool) -> Agent:
        """The agent used to send: the conversation's, or the alternative one of the workspace
        (the one of the Preferences without a workspace); a field it leaves out comes from the
        conversation's agent."""
        if alternative:
            return self.workspace_alternative_agent.over(self.agent)
        return self.agent

    @property
    def workspace_alternative_agent(self) -> Agent:
        """The alternative agent of the workspace (the Preferences' one without a workspace)."""
        state = self._workspaces.state
        return self._settings.alternative_agent if state is None else state.alternative_agent

    # Sending ---------------------------------------------------------------------------------

    @property
    def has_conversation(self) -> bool:
        """Is there a current conversation? (Not before one is started or opened.)"""
        return bool(self.conversation_id)

    @property
    def renaming(self) -> bool:
        """Is the CLI renaming the session? It then holds the session file: nothing is sent."""
        return self._renaming

    @property
    def can_send(self) -> bool:
        """Can a message be sent now? It needs a conversation, and Claude must neither be
        answering nor renaming the conversation."""
        return self.has_conversation and not self._links.is_busy() and not self._renaming

    @property
    def can_add(self) -> bool:
        """Can a message be added to the one Claude is answering? Only in its own conversation,
        with the agent that answers it (not with the alternative one)."""
        return (
            self.has_conversation
            and self._links.answering() == self.conversation_id
            and self._links.can_add()
        )

    def send(self, text: str, *, alternative: bool) -> None:
        """Send what was typed with the agent of the conversation, or with the alternative one.
        While Claude answers, it is added to the answer instead (``can_add``), with the agent of
        the conversation only. Nothing is sent when the text is blank or a message cannot be sent
        now. Once Claude has it the prompt is emptied and the focus goes to the message that was
        just sent; otherwise the prompt keeps its text."""
        text = text.strip()
        if not text:
            return
        if self.can_send:
            text = self._fresh.text_to_send(text)  # a long conversation after a pause: a new one
            sent = self._links.start(text, self.agent_for(alternative=alternative))
        elif not alternative and self.can_add:
            sent = self._links.add(text)
        else:
            return
        if sent:
            self._view.clear_prompt()
            self._view.focus_last_prompt()

    # Which conversation ----------------------------------------------------------------------

    def start_new(
        self,
        name: str,
        session_total: float | None = 0.0,
        *,
        inherit: bool = True,
        fork_from: str = "",
    ) -> None:
        """A new conversation identifier under ``name`` becomes the current one.

        ``session_total`` is what the CLI has already counted for its session (see
        ``UsageTracker.start_conversation``): nothing for a conversation that is really new.
        It is incognito when the Preferences say so, or, with ``inherit`` (a branch, a fresh
        start), when the conversation it comes from is. ``fork_from``: it is a branch of that
        conversation, whose history its first message copies.
        """
        incognito = self._settings.incognito_conversations or (inherit and self.incognito)
        self._set_conversation(
            new_conversation_id(), name, session_total, incognito=incognito, fork_from=fork_from
        )

    def close(self) -> None:
        """No conversation is current any more (a conversation belongs to its workspace); an
        incognito one is erased."""
        self._view.clear_messages()
        self._start_over()
        current = self._current
        current.conversation_id = ""
        current.name = ""
        current.fork_from = ""
        current.incognito = False
        self._usage.start_conversation()
        self.update_title()
        self._links.state_changed()
        self.erase_left()

    def select_in_workspace(self, workspace: Path) -> None:
        """Select the remembered conversation of ``workspace``, else its most recent one (see
        ``ConversationLoader``). A workspace without any conversation stays without. The
        incognito conversations left there (WxClaude stopped before erasing them) go first."""
        self.erase_left()
        self._loader.select_in_workspace(workspace)

    def erase_left(self) -> None:
        """Erase the incognito conversations that were left: all but the current one, the one
        its branch comes from and the one Claude is answering. Nothing while the CLI renames the
        current one (it is done once the renaming ends)."""
        if self._renaming:
            return
        keep = {self.conversation_id, self.fork_from, self._links.answering()}
        self._incognito.erase(keep - {""})

    def erase_at_exit(self) -> None:
        """The window is closing (Claude was stopped): erase every incognito conversation. The
        one Claude was answering stays remembered, to be erased again at the next opening."""
        self._incognito.erase(set(), hold=self._links.answering())

    def update_title(self) -> None:
        """Window title: the conversation, the workspace, then the application. With the remote
        control on, it starts with that, so that the screen reader says it first."""
        parts = [_("Remote enabled")] if self._links.remote() else []
        if self.name and self.incognito:
            parts.append(_("{name} (incognito)").format(name=self.name))
        elif self.name:
            parts.append(self.name)
        if self._workspaces.workspace is not None:
            parts.append(describe(str(self._workspaces.workspace))[0])
        parts.append(_("WxClaude"))
        self._view.show_title(" - ".join(parts))

    # Commands of the Conversation menu -------------------------------------------------------

    def new(self) -> None:
        """Ask for a name and start a new conversation with the default agent."""
        number = self._settings.conversation_counter
        name = self._view.ask_name(_("New conversation"), default_name(number))
        if name is None:
            return
        self._settings.conversation_counter = number + 1
        self._view.clear_messages()
        self._start_over()
        self._current.agent = self._settings.default_agent
        self.start_new(name, inherit=False)
        self._view.set_status(self._usage.ready_line())  # replaces a message such as a deletion
        self._view.focus_prompt()  # enabled by now: there is a conversation

    def resume(self) -> None:
        """Choose one of the conversations Claude Code holds for the workspace and show it."""
        self._loader.resume()

    def refresh(self) -> None:
        """Read the session file again: messages added since (by the CLI) appear."""
        self._loader.refresh()

    def rename(self) -> None:
        """Ask for a name; a conversation that has a session is renamed by the CLI itself.

        The CLI is started for that (a few seconds), so it runs in the background: the window
        stays usable, and nothing is sent until it is done (``can_send``).
        """
        workspace = self._workspace_with_conversation()
        if workspace is None or self._busy_reported(
            _("Wait for Claude to finish before renaming the conversation.")
        ):
            return
        name = self._view.ask_name(_("Rename the conversation"), self.name)
        if name is None or name == self.name:
            return
        conversation_id = self.conversation_id
        if self._files.find_session(conversation_id) is None:
            self._set_name(name)  # no session yet: the first message gives the name to the CLI
            return
        restricted = self._security is not None and self._security.restricted
        self._renaming = True
        self._links.state_changed()
        self._view.run_in_background(
            lambda: self._files.rename_session(
                conversation_id, name, workspace, restricted=restricted
            ),
            lambda: self._renamed(conversation_id, name),
            self._rename_failed,
        )

    def _renamed(self, conversation_id: str, name: str) -> None:
        """The CLI renamed the session: the name is shown if it is still the current one."""
        self._renaming = False
        if conversation_id == self.conversation_id:
            self._set_name(name)
        self._links.state_changed()
        self.erase_left()  # the user may have left an incognito one meanwhile

    def _rename_failed(self, error: str) -> None:
        self._renaming = False
        self._links.state_changed()
        self.erase_left()
        self._view.show_error(
            _("The conversation could not be renamed.\n{error}").format(error=error)
        )

    def new_branch(self) -> None:
        """Ask for a name and make a branch of the conversation the current one.

        The text on screen stays: the first message of the branch copies the history of the
        conversation into a session of its own (``--fork-session``), the original is left as it is.
        """
        parent = self.conversation_id
        if not parent:
            return
        if self._files.find_session(parent) is None:
            self._view.show_error(
                _("This conversation has no message yet: there is nothing to branch.")
            )
            return
        proposal = branch_name(self.name, self._current.branch_count + 1)
        name = self._view.ask_name(_("New conversation branch"), proposal)
        if name is None:
            return
        self._current.branch_count = 0  # the new branch starts its own numbering
        # A branch is a session of its own, whose total starts from the one of its parent.
        self.start_new(name, self._usage.session_total, fork_from=parent)
        self._view.focus_last_prompt()

    def delete(self) -> None:
        """After a confirmation, move the conversation to the Recycle Bin (what Claude Code keeps
        of it), then select the most recent conversation left in the workspace. An incognito
        conversation is erased for good instead (``close`` does it)."""
        workspace = self._workspace_with_conversation()
        if workspace is None or self._busy_reported(
            _("Wait for Claude to finish before deleting the conversation.")
        ):
            return
        name = self.name
        if self.incognito:
            question = _('Erase the incognito conversation "{name}" for good?').format(name=name)
            announce = Announce.CONVERSATION_ERASED
        else:
            question = _('Move the conversation "{name}" to the Recycle Bin?').format(name=name)
            announce = Announce.CONVERSATION_DELETED
        if not self._view.confirm(_("Delete the conversation"), question):
            return
        paths = [] if self.incognito else self._files.session_paths(self.conversation_id)
        if paths and not self._view.move_to_recycle_bin(paths):
            self._view.show_error(_("The conversation could not be moved to the Recycle Bin."))
            return
        self.close()
        self._view.say(announce, name=name)
        self.select_in_workspace(workspace)  # the deleted one is forgotten there

    def choose_agent(self) -> None:
        agent = self._view.ask_agent(self.agent)
        if agent is not None:
            self.agent = agent
            self._remember()

    def set_workspace_alternative_agent(self, agent: Agent) -> None:
        """Remember the fields of the alternative agent that this workspace sets."""
        state = self._workspaces.state
        if state is None or state.alternative_agent == agent:
            return
        state.alternative_agent = agent
        self._save_state(state)

    # What is kept ----------------------------------------------------------------------------

    def _set_conversation(
        self,
        conversation_id: str,
        name: str,
        session_total: float | None = None,
        *,
        incognito: bool | None = None,
        fork_from: str = "",
    ) -> None:
        """Make the conversation ``conversation_id`` the current one and remember it; the
        incognito conversation left is erased (not ``fork_from``, the one a branch comes from).
        ``incognito`` None: as the workspace remembers it (a conversation shown again)."""
        changed = conversation_id != self.conversation_id
        if changed:
            self._usage.start_conversation(session_total)
        elif session_total is not None:
            self._usage.session_total = session_total
        if incognito is None:
            state = self._workspaces.state
            incognito = state is not None and state.is_incognito(conversation_id)
        self._current.conversation_id = conversation_id
        self._current.name = name
        self._current.fork_from = fork_from
        self._current.incognito = incognito
        self._remember()
        self.update_title()
        self._links.state_changed()
        if changed:
            self._links.entered(name)
            self.erase_left()

    def _set_name(self, name: str) -> None:
        self._current.name = name
        self.update_title()

    def _remember(self) -> None:
        """Keep what is remembered of the workspace: its current conversation and the main agent
        of that conversation."""
        state = self._workspaces.state
        if not self.conversation_id or state is None:
            return
        state.remember(self.conversation_id, self.agent, incognito=self.incognito)
        self._save_state(state)

    def _save_state(self, state: WorkspaceState) -> None:
        try:
            state.save()
        except JsonStoreError as error:
            self._view.show_error(_("Cannot save the workspace data.\n{error}").format(error=error))

    def _start_over(self) -> None:
        """Another conversation is going to be shown: its prompt is empty, and its branches are
        counted again."""
        self._view.clear_prompt()
        self._current.branch_count = 0

    def _workspace_with_conversation(self) -> Path | None:
        """The workspace, when there is a conversation in it to work on; else None."""
        workspace = self._workspaces.workspace
        return workspace if workspace is not None and self.has_conversation else None

    def _busy_reported(self, message: str) -> bool:
        """Is Claude answering, or renaming the conversation? Then ``message`` is shown and the
        command must do nothing."""
        busy = self._links.is_busy() or self._renaming
        if busy:
            self._view.show_error(message)
        return busy
