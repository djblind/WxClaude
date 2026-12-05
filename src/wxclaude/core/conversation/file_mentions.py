"""Files given to Claude with a message: their paths written in the prompt as ``@"<path>"``.

The CLI reads a file named that way in a prompt and gives it to the model with the message, an
image as an image (verified with CLI 2.1.321, see ``docs/claude-cli.md``, "Files in a prompt"). The
quotes let a path hold spaces. The paths stay in the text of the prompt, where the user hears them
and can remove one. This module never imports ``wx``.
"""

from collections.abc import Sequence
from pathlib import Path


def mention(path: Path) -> str:
    """How ``path`` is named in a prompt so that the CLI gives the file to the model."""
    return f'@"{path}"'


def mentions_to_insert(paths: Sequence[Path], before: str = "", after: str = "") -> str:
    """The text to insert at the caret for ``paths``: their mentions separated by spaces, with a
    space before when the character before the caret (``before``) is not one, and a space after
    unless a space already follows (``after``), so that the user goes on typing."""
    if not paths:
        return ""
    text = " ".join(mention(path) for path in paths)
    if before and not before.isspace():
        text = " " + text
    if not after or not after.isspace():
        text += " "
    return text
