"""The files given with a message, written in the prompt as ``@"<path>"``."""

from pathlib import Path

import pytest

from wxclaude.core.conversation.file_mentions import mention, mentions_to_insert

pytestmark = pytest.mark.unit

A = Path(r"C:\my folder\a.png")
B = Path(r"C:\b.txt")


def test_a_file_is_named_in_quotes_so_a_path_can_hold_spaces() -> None:
    assert mention(A) == r'@"C:\my folder\a.png"'


def test_several_files_are_separated_by_spaces_and_followed_by_one() -> None:
    assert mentions_to_insert([A, B]) == r'@"C:\my folder\a.png" @"C:\b.txt" '


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ("", "", '@"C:\\b.txt" '),  # an empty prompt: ready to type on
        ("t", "", ' @"C:\\b.txt" '),  # glued to a word: a space before
        (" ", "x", '@"C:\\b.txt" '),  # between a space and a word: a space after only
        ("t", " ", ' @"C:\\b.txt"'),  # a space already follows
        ("\n", "\n", '@"C:\\b.txt"'),  # a line break counts as a space, before and after
    ],
)
def test_the_spaces_around_follow_the_text_around_the_caret(
    before: str, after: str, expected: str
) -> None:
    assert mentions_to_insert([B], before, after) == expected


def test_no_file_writes_nothing() -> None:
    assert mentions_to_insert([], "t", "x") == ""
