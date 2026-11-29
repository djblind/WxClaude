"""The pages of the Preferences dialog, one class per topic.

Each page builds its controls from the settings and writes the chosen values back with ``apply``.
A page that can refuse OK says why with ``validate``.
"""

from dataclasses import dataclass
from pathlib import Path

import wx

from wxclaude.core.claude import long_conversation
from wxclaude.core.claude.permission_channel import CHANNEL_KINDS, HOOK, STDIO
from wxclaude.core.claude.status import describe_status, read_status
from wxclaude.core.config.providers import ProviderStore
from wxclaude.core.config.settings import HOOK_TIMEOUT_MINUTES, SUPPORTED_LANGUAGES, Settings
from wxclaude.core.conversation import handoff
from wxclaude.core.labels import accessible_name
from wxclaude.core.speech.screen_reader import available_outputs, default_output, output_named
from wxclaude.i18n import N_, _
from wxclaude.presenters.announcements_presenter import AnnouncementsPresenter, sorted_categories
from wxclaude.ui.agent_panel import AgentPanel, permission_levels_lines
from wxclaude.ui.fields import read_only_field

# Names of the languages, each in its own language (never translated).
_LANGUAGE_NAMES = {"fr": "Français", "en": "English"}
# Names of the ways Claude's permission questions reach WxClaude (message ids).
_CHANNEL_NAMES = {STDIO: N_("Stdio protocol"), HOOK: N_("HTTP hook")}
# What is done with a long conversation (message ids).
_LONG_NAMES = {
    long_conversation.OFF: N_("Do nothing"),
    long_conversation.WARN: N_("Warn me"),
    long_conversation.COMPACT: N_("Compact it automatically"),
}
# What is done with a long conversation taken up after a pause (message ids).
_FRESH_NAMES = {
    handoff.ASK: N_("Propose a new conversation"),
    handoff.ALWAYS: N_("Go on in a new conversation without asking"),
    handoff.NEVER: N_("Keep the conversation"),
}


@dataclass(frozen=True, slots=True)
class PageProblem:
    """Why a page refuses OK: the message to show and the control to give the focus to."""

    message: str
    control: wx.Window


class PreferencesPage(wx.Panel):
    """What the dialog needs of a page: it applies its values and may refuse OK."""

    def apply(self, settings: Settings) -> None:
        """Store the values chosen in the page into ``settings``."""
        raise NotImplementedError

    def validate(self) -> PageProblem | None:
        """The problem that stops OK, None when the page is fine."""
        return None


class GeneralPage(PreferencesPage):
    """The language and what happens at startup."""

    def __init__(self, parent: wx.Window, settings: Settings) -> None:
        super().__init__(parent)
        # The label is created right before its control so that screen readers pair them.
        text = _("&Language")
        label = wx.StaticText(self, label=text)
        self.language = wx.Choice(
            self,
            choices=[_LANGUAGE_NAMES[code] for code in SUPPORTED_LANGUAGES],
            name=accessible_name(text),
        )
        self.language.SetSelection(SUPPORTED_LANGUAGES.index(settings.language))
        note = wx.StaticText(self, label=_("The language change applies at the next start."))
        self.reopen_last = wx.CheckBox(self, label=_("At startup, &open the last workspace"))
        self.reopen_last.SetValue(settings.reopen_last)
        self.maximize = wx.CheckBox(self, label=_("&Maximize the window at startup"))
        self.maximize.SetValue(settings.maximize_at_start)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
        row.Add(self.language, 0)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(row, 0, wx.ALL, 6)
        sizer.Add(note, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        sizer.Add(self.reopen_last, 0, wx.ALL, 6)
        sizer.Add(self.maximize, 0, wx.ALL, 6)
        self.SetSizer(sizer)

    def apply(self, settings: Settings) -> None:
        settings.language = SUPPORTED_LANGUAGES[self.language.GetSelection()]
        settings.reopen_last = self.reopen_last.GetValue()
        settings.maximize_at_start = self.maximize.GetValue()


class ClaudePage(PreferencesPage):
    """Where the claude program is (found in the PATH, or chosen by hand) and how it asks."""

    def __init__(self, parent: wx.Window, settings: Settings) -> None:
        super().__init__(parent)
        self.auto_search = wx.CheckBox(self, label=_("&Automatic search for claude-p"))
        self.auto_search.SetValue(settings.claude_auto_search)
        path_text = _("&Path of claude-p")
        path_label = wx.StaticText(self, label=path_text)
        self.path = wx.TextCtrl(self, value=settings.claude_path, name=accessible_name(path_text))
        self.browse = wx.Button(self, label=_("&Select…"))
        self.auto_search.Bind(wx.EVT_CHECKBOX, lambda _event: self._update_path())
        self.browse.Bind(wx.EVT_BUTTON, lambda _event: self._on_browse())
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(self.path, 1, wx.EXPAND | wx.RIGHT, 6)
        row.Add(self.browse, 0)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.auto_search, 0, wx.ALL, 8)
        sizer.Add(path_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        sizer.Add(row, 0, wx.EXPAND | wx.ALL, 8)
        self._add_status_controls(sizer)
        self._add_channel_controls(sizer, settings)
        self.SetSizer(sizer)
        self._update_path()
        self._update_minutes()

    def _add_status_controls(self, sizer: wx.BoxSizer) -> None:
        """A button that asks Claude Code its state, and the read-only field that shows it."""
        self.check = wx.Button(self, label=_("Claude stat&e"))
        self.check.Bind(wx.EVT_BUTTON, lambda _event: self._on_check())
        status_text = _("State of Claude Code")
        status_label = wx.StaticText(self, label=status_text)
        self.status = read_only_field(self, 4, name=accessible_name(status_text))
        sizer.Add(self.check, 0, wx.LEFT | wx.RIGHT, 8)
        sizer.Add(status_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        sizer.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)

    def _on_check(self) -> None:
        """Ask the program chosen on this page (not yet saved) and show the answer; the focus goes
        to the answer so that a screen reader reads it."""
        path = "" if self.auto_search.GetValue() else self.path.GetValue().strip()
        with wx.BusyCursor():
            text = describe_status(read_status(path))
        self.status.SetValue(text)
        self.status.SetFocus()

    def _add_channel_controls(self, sizer: wx.BoxSizer, settings: Settings) -> None:
        """The type of interface with Claude Code (how its permission questions reach WxClaude)."""
        channel_text = _("Interface &type")
        channel_label = wx.StaticText(self, label=channel_text)
        self.channel = wx.Choice(
            self,
            choices=[_(_CHANNEL_NAMES[kind]) for kind in CHANNEL_KINDS],
            name=accessible_name(channel_text),
        )
        self.channel.SetSelection(CHANNEL_KINDS.index(settings.permission_channel))
        self.channel.Bind(wx.EVT_CHOICE, lambda _event: self._update_minutes())
        minutes_text = _("&Wait for your answer, in minutes (HTTP hook)")
        minutes_label = wx.StaticText(self, label=minutes_text)
        self.minutes = wx.SpinCtrl(
            self,
            min=HOOK_TIMEOUT_MINUTES.start,
            max=HOOK_TIMEOUT_MINUTES.stop - 1,
            initial=settings.hook_timeout_minutes,
            name=accessible_name(minutes_text),
        )
        sizer.Add(channel_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        sizer.Add(self.channel, 0, wx.ALL, 8)
        sizer.Add(minutes_label, 0, wx.LEFT | wx.RIGHT, 8)
        sizer.Add(self.minutes, 0, wx.ALL, 8)

    def _update_path(self) -> None:
        """The path is only used (and editable) without the automatic search."""
        manual = not self.auto_search.GetValue()
        self.path.Enable(manual)
        self.browse.Enable(manual)

    def _update_minutes(self) -> None:
        """The waiting time only exists with the HTTP hook."""
        self.minutes.Enable(CHANNEL_KINDS[self.channel.GetSelection()] == HOOK)

    def _on_browse(self) -> None:
        current = Path(self.path.GetValue())
        with wx.FileDialog(
            self,
            _("Select the claude executable"),
            defaultDir=str(current.parent) if current.parent.is_dir() else "",
            wildcard=_("Programs (*.exe;*.cmd;*.bat)|*.exe;*.cmd;*.bat|All files (*.*)|*.*"),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dialog:
            if dialog.ShowModal() == wx.ID_OK:
                self.path.SetValue(dialog.GetPath())

    def validate(self) -> PageProblem | None:
        """A manual path must be a file."""
        if self.auto_search.GetValue():
            return None
        path = self.path.GetValue().strip()
        if not path:
            return PageProblem(
                _("Give the path of claude-p, or turn the automatic search on."), self.path
            )
        if not Path(path).is_file():
            return PageProblem(_("The file {path} does not exist.").format(path=path), self.path)
        return None

    def apply(self, settings: Settings) -> None:
        settings.claude_auto_search = self.auto_search.GetValue()
        settings.claude_path = self.path.GetValue().strip()
        settings.permission_channel = CHANNEL_KINDS[self.channel.GetSelection()]
        settings.hook_timeout_minutes = self.minutes.GetValue()


class WorkspacePage(PreferencesPage):
    """What concerns the conversations and the files of a workspace."""

    def __init__(self, parent: wx.Window, settings: Settings) -> None:
        super().__init__(parent)
        self.hide_system_messages = wx.CheckBox(self, label=_("&Hide the system messages"))
        self.hide_system_messages.SetValue(settings.hide_system_messages)
        self.local_tools_only = wx.CheckBox(
            self, label=_("Change the tools only in the &local file, which is not versioned")
        )
        self.local_tools_only.SetValue(settings.local_tools_only)
        self.incognito = wx.CheckBox(
            self,
            label=_(
                "Each new conversation is &incognito: Claude has no memory in it, and it is "
                "erased once you leave it"
            ),
        )
        self.incognito.SetValue(settings.incognito_conversations)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self.hide_system_messages, 0, wx.ALL, 6)
        sizer.Add(self.local_tools_only, 0, wx.ALL, 6)
        sizer.Add(self.incognito, 0, wx.ALL, 6)
        self._add_long_conversation(sizer, settings)
        self.SetSizer(sizer)
        self._update_threshold()

    def _add_long_conversation(self, sizer: wx.BoxSizer, settings: Settings) -> None:
        """What is done when the conversation grows long, and from which size."""
        long_text = _("Long &conversation")
        long_label = wx.StaticText(self, label=long_text)
        self.long_choice = wx.Choice(
            self,
            choices=[_(_LONG_NAMES[choice]) for choice in long_conversation.CHOICES],
            name=accessible_name(long_text),
        )
        self.long_choice.SetSelection(long_conversation.CHOICES.index(settings.long_conversation))
        self.long_choice.Bind(wx.EVT_CHOICE, lambda _event: self._update_threshold())
        threshold_text = _("&Threshold, in thousands of tokens")
        threshold_label = wx.StaticText(self, label=threshold_text)
        self.threshold = wx.SpinCtrl(
            self,
            min=long_conversation.THRESHOLD_THOUSANDS.start,
            max=long_conversation.THRESHOLD_THOUSANDS.stop - 1,
            initial=settings.long_conversation_thousands,
            name=accessible_name(threshold_text),
        )
        sizer.Add(long_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        sizer.Add(self.long_choice, 0, wx.ALL, 6)
        sizer.Add(threshold_label, 0, wx.LEFT | wx.RIGHT, 6)
        sizer.Add(self.threshold, 0, wx.ALL, 6)
        pause_text = _("Long conversation after a &pause")
        pause_label = wx.StaticText(self, label=pause_text)
        self.fresh_choice = wx.Choice(
            self,
            choices=[_(_FRESH_NAMES[choice]) for choice in handoff.CHOICES],
            name=accessible_name(pause_text),
        )
        self.fresh_choice.SetSelection(handoff.CHOICES.index(settings.fresh_start))
        sizer.Add(pause_label, 0, wx.LEFT | wx.RIGHT, 6)
        sizer.Add(self.fresh_choice, 0, wx.ALL, 6)
        self.subagents = wx.CheckBox(
            self, label=_("&Give Claude cheaper subagents (reader on Haiku, worker on Sonnet)")
        )
        self.subagents.SetValue(settings.wxclaude_subagents)
        sizer.Add(self.subagents, 0, wx.ALL, 6)

    def _update_threshold(self) -> None:
        """The threshold is not used when nothing is done."""
        chosen = long_conversation.CHOICES[self.long_choice.GetSelection()]
        self.threshold.Enable(chosen != long_conversation.OFF)

    def apply(self, settings: Settings) -> None:
        settings.hide_system_messages = self.hide_system_messages.GetValue()
        settings.local_tools_only = self.local_tools_only.GetValue()
        settings.incognito_conversations = self.incognito.GetValue()
        settings.long_conversation = long_conversation.CHOICES[self.long_choice.GetSelection()]
        settings.long_conversation_thousands = self.threshold.GetValue()
        settings.fresh_start = handoff.CHOICES[self.fresh_choice.GetSelection()]
        settings.wxclaude_subagents = self.subagents.GetValue()


class AgentPage(PreferencesPage):
    """The agent of a new conversation and the alternative agent."""

    def __init__(
        self, parent: wx.Window, settings: Settings, providers: ProviderStore | None = None
    ) -> None:
        super().__init__(parent)
        self._agents = [settings.default_agent, settings.alternative_agent]
        self._unset_labels = [None, _("(same as the conversation)")]
        self._agent_index = 0

        agent_text = _("&Agent")
        list_label = wx.StaticText(self, label=agent_text)
        self.agent_list = wx.ListBox(
            self,
            choices=[_("Agent of a new conversation"), _("Alternative agent")],
            name=accessible_name(agent_text),
        )
        self.agent_list.SetMinSize(wx.Size(-1, self.agent_list.GetCharHeight() * 2 + 12))
        self.agent_list.SetSelection(0)
        self.agent_list.Bind(wx.EVT_LISTBOX, self._on_agent_chosen)
        self.agent_panel = AgentPanel(
            self, self._agents[0], self._unset_labels[0], providers=providers
        )

        refuse_text = _("&Refuse the requests of Claude to leave the Plan mode")
        self.refuse_plan = wx.CheckBox(self, label=refuse_text)
        self.refuse_plan.SetValue(settings.refuse_plan_mode_exit)

        levels_label = wx.StaticText(self, label=_("Implications of the permission &levels"))
        levels = read_only_field(self, 8, wrap=False)
        levels.SetValue(
            "\n".join(permission_levels_lines())
            + "\n\n"
            + _(
                "Cache: when the alternative agent changes the model, the conversation cache is "
                "lost and the next message is slower and costs more."
            )
            + "\n\n"
            + _(
                "{label}: forces Claude to stay in the Plan mode until the user changes the "
                "permission mode of the agent. Its plan and its structured questions are refused: "
                "it must present the plan and ask its questions in its answer."
            ).format(label=accessible_name(refuse_text))
        )

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(list_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        sizer.Add(self.agent_list, 0, wx.EXPAND | wx.ALL, 8)
        sizer.Add(self.agent_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 2)
        sizer.Add(self.refuse_plan, 0, wx.ALL, 8)
        sizer.Add(levels_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        sizer.Add(levels, 1, wx.EXPAND | wx.ALL, 8)
        self.SetSizer(sizer)

    def _on_agent_chosen(self, _event: wx.CommandEvent) -> None:
        index = self.agent_list.GetSelection()
        if index < 0 or index == self._agent_index:
            return
        self._agents[self._agent_index] = self.agent_panel.agent
        self._agent_index = index
        self.agent_panel.set_agent(self._agents[index], self._unset_labels[index])

    def apply(self, settings: Settings) -> None:
        self._agents[self._agent_index] = self.agent_panel.agent
        settings.default_agent, settings.alternative_agent = self._agents
        settings.refuse_plan_mode_exit = self.refuse_plan.GetValue()


class ScreenReaderPage(PreferencesPage):
    """How the announcements are made, and where each category of announcements goes (the
    logic is in ``presenters/announcements_presenter.py``)."""

    def __init__(self, parent: wx.Window, settings: Settings) -> None:
        super().__init__(parent)
        self._outputs = available_outputs()
        announce_text = _("&Announcements")
        label = wx.StaticText(self, label=announce_text)
        self.output_choice = wx.Choice(
            self,
            choices=[_(output.label) for output in self._outputs],
            name=accessible_name(announce_text),
        )
        current = output_named(settings.screen_reader_output) or default_output()
        self.output_choice.SetSelection(self._outputs.index(current))

        list_text = _("Announcement &categories")
        list_label = wx.StaticText(self, label=list_text)
        self.category_list = wx.ListCtrl(
            self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, name=accessible_name(list_text)
        )
        self.category_list.AppendColumn(_("Category"), width=260)
        self.category_list.AppendColumn(_("Destination"), width=200)
        for category in sorted_categories():
            self.category_list.Append((_(category.label), ""))
        destination_text = _("&Destination of the selected category")
        destination_label = wx.StaticText(self, label=destination_text)
        self.destination_choice = wx.Choice(self, name=accessible_name(destination_text))
        self.default_button = wx.Button(self, label=_("De&fault value"))

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        sizer.Add(self.output_choice, 0, wx.EXPAND | wx.ALL, 8)
        sizer.Add(list_label, 0, wx.LEFT | wx.RIGHT, 8)
        sizer.Add(self.category_list, 1, wx.EXPAND | wx.ALL, 8)
        sizer.Add(destination_label, 0, wx.LEFT | wx.RIGHT, 8)
        sizer.Add(self.destination_choice, 0, wx.EXPAND | wx.ALL, 8)
        sizer.Add(self.default_button, 0, wx.ALL, 8)
        self.SetSizer(sizer)

        self.presenter = AnnouncementsPresenter(self, settings)
        self.category_list.Bind(
            wx.EVT_LIST_ITEM_SELECTED,
            lambda _event: self.presenter.select(self.category_list.GetFirstSelected()),
        )
        self.destination_choice.Bind(
            wx.EVT_CHOICE,
            lambda _event: self.presenter.choose(self.destination_choice.GetSelection()),
        )
        self.default_button.Bind(wx.EVT_BUTTON, lambda _event: self.presenter.restore_default())
        self.category_list.Select(0)

    def show_destinations(self, labels: list[str]) -> None:
        for index, text in enumerate(labels):
            self.category_list.SetItem(index, 1, text)

    def show_choices(self, labels: list[str], selected: int) -> None:
        self.destination_choice.Set(labels)
        self.destination_choice.SetSelection(selected)

    def apply(self, settings: Settings) -> None:
        self.presenter.apply(settings)
        settings.screen_reader_output = self._outputs[self.output_choice.GetSelection()].id
