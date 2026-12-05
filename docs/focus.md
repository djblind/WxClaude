# Keyboard focus and caret

Where the keyboard focus and the caret go is decided by four general rules. The particular cases
that differ are listed after them. Every new feature follows a rule, or adds its case here.

## General rules

**A. A dialog closes: the focus goes back where it was.**
Every dialog and message of the application (Preferences, Workspace settings, Find, names, agent, task list, export,
"no more occurrence", errors, warnings, the permission questions) is shown through
`Feedback.modal` (`ui/feedback.py`): it remembers the focused control and puts the focus back once the dialog is
destroyed, unless the action that followed has deliberately moved the focus inside the window
(rule B or C). It applies to a dialog that opens by itself (an error at the end of an answer) as
much as to one the user opened.

**B. The user loads, sends or refreshes the conversation: the focus goes to the conversation view,
the caret to the start of the last prompt of the user** (`ConversationView.focus_last_prompt`).
This is the case of:

- starting the application;
- opening a workspace (from the menu, from the recent list, from the Claude projects), which
  selects its remembered conversation, else the most recent one;
- resuming a conversation;
- refreshing the conversation (F5);
- sending a prompt (the prompt just sent is then the last one), also a message added while Claude
  answers.

The last prompt is the last *visible* one: a hidden system message ("continue") is skipped. A
conversation without any prompt puts the caret at the start of the text.

**C. The user moves inside the text: the focus is on the conversation view, on the target.**
Search (Ctrl+F, F3, Shift+F3) selects the occurrence and announces its line; the keys of movement (`H`, `1` to `6`, `T`, `L`, `I`) move the caret, in a view that already has the focus.

**D. An update the user did not ask for moves neither the focus nor the caret.**
(When the text has to be rebuilt, as for the summary of the tools under the answers, the
caret stays on its message, at the same place in it. The messages shown live and the ones read from
the session file have different identifiers, so after an answer the message is found by its rank among
the messages of its role.)
The end of an answer (the session file is read again and the view rebuilt if it differs) leaves the
focus where it is, so the user can type the next prompt; changing the option "Hide the system
messages" rebuilds the text and keeps the caret on its message.

**E. The user leaves the window (Alt+Tab) and comes back: the focus returns to the control it was on**
(`ui/focus_keeper.py`). The control that has the focus is remembered when the window loses the
foreground, and it gets the focus again when the window is activated, once (what was remembered is
never kept for a later return). Three limits keep the rule simple:

- a **button** is never returned to, and neither is a control that is greyed or hidden by then (as
  *Interrupt Claude* once the answer ended): the focus goes to the **default control**, the prompt when
  it can be typed in, else the conversation view (`MainWindow._default_focus`);
- a window **blocked by a dialog** is not an Alt+Tab: nothing is remembered, rule A gives the focus back;
- when the focus was not in the window, or the window is closing, nothing is done.

Then, at every return to the foreground (Alt+Tab, a dialog that closes), the control that has the focus
is announced with `NotifyWinEvent(EVENT_OBJECT_FOCUS, hwnd, OBJID_CLIENT, CHILDID_SELF)`, even when the
focus did not move. Windows sends that event only when the focus changes: a control that already had
it, or got it before the window was really in the foreground, left NVDA on the window (keys and arrows
not read, NVDA+Tab saying the window) until a menu was opened and closed. Found by LavaKri.

## Particular cases

| Case | Focus | Why |
|---|---|---|
| New conversation (Ctrl+N) | the prompt field | there is nothing to read; the only action is to type |
| *Attach files…* closed (files chosen or not) | the prompt field, the caret after the paths written | the user goes on writing the message |
| Workspace without any conversation | the (empty) conversation view, with the announcement "No conversation in this workspace." | the prompt and the buttons are greyed, so they cannot take the focus; the message tells what to do |
| Start with a last workspace that has no conversation | same as above | |
| Permission question of Claude (a dialog during an answer) | the description of the request inside the dialog; rule A when it closes | the user may be anywhere when it opens |
| A conversation that cannot be read | unchanged (rule A, an error dialog) | nothing was loaded |
| Second launch of the application | unchanged in the first window, which is brought to the front | |
| New conversation branch | rule B: the conversation view, at the last prompt (the text stays) | the branch shows the conversation it copies |
| Delete a conversation | rule B on the most recent conversation left; without any, the case "workspace without any conversation" | the deleted one cannot be shown any more |
| Offer to approve a folder (a dialog once the window shows) | the button *Keep restricted*; rule A when it closes | the safe answer is the default, so a stray Enter approves nothing |
| Alert about changed watched files | the list of the changed files, with their differences under it; rule A when it closes | the user reads what changed before deciding; Close decides nothing |
| State of a folder said when it opens ("restricted mode") | unchanged | an announcement never moves the focus |
| Workspace settings (when it opens) | the first tab (the tab control, so that the screen reader says which tab it is) | the dialog has several tabs: the user chooses where to go; Tab reaches the controls of the tab |
| Tab *Alternative agent* | the field *Provider*, reached with Tab from the tab control | the first field, as in the Agent dialog |
| Tab *Security* of the Workspace settings | the check box *Trusted folder* | the first decision of the tab |
| Tab *Environment variables* | the list of the variables | what the tab is for; the explanation is read-only and reached with Tab |
| Page *Providers* of the Preferences | the list of the providers | |
| Form of a provider | the name | |
| Entry of a key | the password field; with *Show the key* the focus follows the field that holds the text | the key is typed, never read back once saved |
| Agent dialog | the list *Provider* | the first field |
| Announcement history (Help menu) | the read-only text, the caret on its last line; rule A when it closes | the newest announcement is the last line, so the screen reader starts where the user wants to be |
