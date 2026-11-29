"""Erasing the incognito conversations the user has left (``docs/interface.md``, "Incognito
conversations").

An incognito conversation is remembered as such in the file of its workspace. Once it is no longer
needed (another conversation became the current one, the workspace was closed, the window is
closing) what Claude Code keeps of it is deleted for good, without the Recycle Bin, and it is
forgotten. A conversation the CLI is still writing (the message being answered) is kept until the
message ends. What could not be erased stays remembered: it is tried again at the next occasion,
and when the workspace is opened again.
"""

from collections.abc import Callable

from wxclaude.core.claude.claude_files import ClaudeFiles
from wxclaude.core.errors import JsonStoreError
from wxclaude.i18n import _
from wxclaude.presenters.workspace_presenter import WorkspacePresenter


class IncognitoEraser:
    """Erases the incognito conversations of the current workspace that are not kept."""

    def __init__(
        self,
        files: ClaudeFiles,
        workspaces: WorkspacePresenter,
        show_error: Callable[[str], None],
    ) -> None:
        self._files = files
        self._workspaces = workspaces
        self._show_error = show_error

    def erase(self, keep: set[str], hold: str = "") -> None:
        """Erase every incognito conversation of the workspace but those of ``keep``.

        ``hold`` is erased but stays remembered: the CLI may still be writing it (the window is
        closing while it answers), so it is erased again when the workspace is opened next time.
        """
        state = self._workspaces.state
        if state is None:
            return
        failed = False
        forgotten = False
        for conversation_id in state.incognito_ids():
            if conversation_id in keep:
                continue
            if self._files.erase_session(conversation_id):
                failed = True
                continue
            if conversation_id != hold:
                state.forget(conversation_id)
                forgotten = True
        if forgotten:
            try:
                state.save()
            except JsonStoreError as error:
                self._show_error(_("Cannot save the workspace data.\n{error}").format(error=error))
        if failed:
            self._show_error(
                _(
                    "An incognito conversation could not be erased completely. WxClaude will try "
                    "again later."
                )
            )
