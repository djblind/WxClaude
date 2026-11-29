"""The instructions of WxClaude in place of the system prompt of Claude Code."""

from pathlib import Path

import pytest

from wxclaude.core.claude.launch import ProviderLaunch, replaced_system_prompt
from wxclaude.core.claude.own_instructions import own_instructions
from wxclaude.core.claude.permission_channel import StdioChannel
from wxclaude.core.claude.runner import RunRequest, build_arguments
from wxclaude.core.config.agents import Agent
from wxclaude.core.config.providers import CLAUDE, KEY_NONE, Provider

pytestmark = pytest.mark.unit

AGENT = Agent(model="local", effort="low", permission_mode="manual", provider="local")


def local(*, own: bool) -> Provider:
    return Provider(
        id="local",
        name="Local",
        base_url="http://127.0.0.1:8080",
        key_source=KEY_NONE,
        tiers=["local"],
        own_instructions=own,
    )


def test_the_text_names_the_folder_and_says_nothing_of_refusing(tmp_path: Path) -> None:
    text = own_instructions(tmp_path)
    assert str(tmp_path) in text
    assert "without refusing" in text


def test_only_a_provider_that_asks_for_them_gets_them(tmp_path: Path) -> None:
    assert replaced_system_prompt(None, tmp_path) is None
    assert replaced_system_prompt(ProviderLaunch(CLAUDE), tmp_path) is None
    assert replaced_system_prompt(ProviderLaunch(local(own=False)), tmp_path) is None
    assert replaced_system_prompt(ProviderLaunch(local(own=True)), tmp_path) == own_instructions(
        tmp_path
    )


def test_the_cli_is_given_them_with_system_prompt(tmp_path: Path) -> None:
    def arguments(own: bool) -> list[str]:
        request = RunRequest(
            "Hello",
            AGENT,
            "11111111-1111-4111-8111-111111111111",
            False,
            tmp_path,
            provider=ProviderLaunch(local(own=own)),
        )
        return build_arguments(request, StdioChannel())

    given = arguments(True)
    assert given[given.index("--system-prompt") + 1] == own_instructions(tmp_path)
    assert "--system-prompt" not in arguments(False)


def test_the_setting_round_trips_and_an_old_file_has_it_off() -> None:
    assert Provider.from_dict(local(own=True).to_dict()).own_instructions  # type: ignore[union-attr]
    old = local(own=True).to_dict()
    del old["own_instructions"]
    assert not Provider.from_dict(old).own_instructions  # type: ignore[union-attr]
