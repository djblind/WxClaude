# WxClaude help

WxClaude is a desktop interface for the Claude Code command line, used in non-interactive mode (`claude -p`).
It is designed for use with a screen reader and the keyboard alone.
It uses the native controls of Windows.
It is not a terminal.

## Installation and setup

### Claude Code (claude -p)

WxClaude needs the Claude Code program.
Install it by following the [Claude Code documentation](https://code.claude.com/docs/en/overview).

Check the installation in a terminal with `claude --version`.

If you have the Claude application for Windows, there is nothing to install: it holds its own copy of Claude Code, which WxClaude finds by itself when `claude` is not in the PATH.
If it finds several (for example one per account, if you open the application with two accounts), it takes the most recent: it is the same program.
The Claude account WxClaude uses does not depend on that copy: it is the one you signed in with in WxClaude (Tools menu, Sign in to Claude).

To use Claude Code, you must sign in:

- in a terminal, run `claude auth login` and follow the instructions;
- check with `claude auth status`.

### Claude in WxClaude

In the "Claude" tab of the preferences, you will be able to set how the Claude Code program is used.

In particular, the interface type is the way Claude's permission questions reach WxClaude.
It applies to the next message and can be changed at any time.

- **Stdio protocol** (default):
all the permission questions, the structured questions of Claude and the approval of its plans.
- **HTTP hook**:
the permission questions about tools. For this, WxClaude starts a local HTTP server on 127.0.0.1.

With the HTTP hook, a question that is not answered within the waiting time is refused by Claude Code. Set this time (1 to 10 minutes) on the same page.

In the permission mode *Do not ask*, nothing is asked, whatever the type: anything that a rule does not allow beforehand is refused. For Claude to act without asking you, choose the mode *Automatic* instead, which blocks only the dangerous actions.

## How it works

### Workspaces

A workspace is simply the folder where Claude is going to work.
So it is important to set limits for it in this space.
For this, the Workspace settings let you define permission rules and environment variables.
All these settings are natively shared with the Claude Code application.

However, these settings could be modified without any real warning, for example after a Git operation, an overwrite, etc.
This is why these settings files are monitored, so that any change made outside WxClaude can be reported.
If in doubt, the application can work in restricted mode, which means that the agents will be limited in their actions.
To go back to normal operation, you only have to approve the folder in the workspace settings.

- File > Open from Claude projects lists the folders already used with Claude Code.
- At startup, the last workspace is reopened. You can turn this off in the Preferences, General page.

### Conversations

A conversation always belongs to a workspace. Opening a workspace loads its remembered conversation, otherwise the most recent one. A conversation is never created automatically.

- Conversation > Resume a conversation lists those of the workspace, the most recent first.
- Conversation > Refresh the conversation reads the session file again.
- Conversation > New conversation branch copies the conversation under another name. The text stays on screen. Claude Code makes the copy with the first message of the branch; the original conversation does not change.
- Conversation > Delete the conversation moves what Claude Code keeps of the conversation to the Windows Recycle Bin, after a confirmation. You can get it back from the Recycle Bin.
- Conversation > Modify the agent changes the agent of the current conversation.
Changing the model loses the prompt cache of the conversation. Changing the effort or the permission mode does not.

#### Incognito conversations

Check Preferences > Workspace > Each new conversation is incognito so that every new conversation is. A branch of an incognito conversation is incognito too. In an incognito conversation:

- the title of the window says "(incognito)" after its name;
- Claude has no memory: it neither reads its notes on you nor writes new ones;
- while it is open, Claude remembers everything you said to each other;
- as soon as you leave it (another conversation, another workspace, closing WxClaude), what Claude Code keeps of it is erased for good, without the Recycle Bin. It is no longer in the list of conversations.

As with the incognito chats of claude.ai, what Anthropic keeps on its side follows the privacy settings of your account, not WxClaude. So that your conversations do not train the models, turn off model improvement in the privacy settings of claude.ai.

#### Long conversation

Claude reads the whole conversation again at every message. The longer it is, the more each message uses your quota, even a short question. A first message already reads about 50,000 tokens: the instructions and the tools of Claude Code.

WxClaude measures the size of the conversation after each answer. The Statistics dialog gives it. When it goes over a threshold, WxClaude does what the setting Preferences > Workspace > Long conversation says:

- Do nothing.
- Warn me (the default): WxClaude says it once. Then open a new conversation, or type /compact to replace the conversation by a summary.
- Compact it automatically: WxClaude sends /compact by itself. Claude keeps a summary and may lose details.

The threshold is set in thousands of tokens, from 20 to 1000. It is 100 by default.

#### Taking up after a pause

Claude keeps what it already read for one hour at most. Taking up a long conversation after a pause is therefore expensive: it must read everything again.

If you send a message in a long conversation left for more than an hour, WxClaude proposes to go on in a new conversation. Answer Yes (the default choice): the new conversation, named "(continued)", gets the last exchanges of the old one, and Claude goes on with the work directly. This summary is made by WxClaude and costs no token.

Preferences > Workspace > Long conversation after a pause: propose (the default), go on without asking (useful when you are not at the computer) or keep the conversation.

#### Cheaper subagents

WxClaude gives Claude two cheaper helpers: a reader on Haiku, which reads and searches without changing anything, and a worker on Sonnet, for repetitive work. Claude decides when to use them; the heaviest work then uses less quota. You can remove them in Preferences > Workspace.

### Agents

An agent is a set of characteristics, specific to a provider.
For WxClaude, it is limited to a model, an effort and a permission mode.

- Each conversation has its own main agent.
It can be configured, independently of the other conversations, in a dedicated dialog box.
- Each workspace has its own alternative agent.
It can be configured in the workspace settings.
It is useful, for example, to quickly send messages with a low effort level, without having to change the main agent of the conversation.

In the preferences, you can define:

- the main agent, the default for a new conversation;
- the alternative agent, the default for a new workspace.

### Permissions

When Claude wants to use a tool that the permission mode does not allow, a dialog box asks the question. The status bar announces it.

- *Allow* allows the tool this time.
- *Always allow* writes a rule in `.claude/settings.local.json`, as Claude Code does. This button appears when Claude Code proposes a rule.
- *Deny* refuses. You can type an explanation that is sent to Claude.

Closing the box with Escape is a refusal. The first field describes the request and receives the initial focus.

The workspace settings let you give each tool an allow, ask or deny rule. Deny prevails over ask, and ask over allow.

## User interface

### Conversation area

The conversation area shows the exchange in read-only form.
Your prompts (messages) are under a level 1 heading.
Claude's answers are under a level 2 heading.
The usual web navigation keyboard shortcuts can be used (heading, list, table).
Suitable display windows make some elements easier to read (see the context menu).

### Prompt

The prompt is the field where you write your message to Claude.
It can hold several lines. Its context menu is the one of Windows.
It is greyed out as long as there is no active conversation.

The *Attach files…* button (Alt+L), right after the prompt, gives files to the model with your message: an image, a text, a PDF…
It is also in the context menu of the prompt.
It opens the file choice of Windows, in the workspace; you can choose several files.
Their paths are written in the prompt, at the caret, as @"C:\folder\image.png".
The focus then comes back to the prompt: you go on with your message.
To remove a file, erase its path.
An image is only useful with a model that can see images: Claude can; for a local model, it must be a vision model, loaded with its image file.

Two buttons send the message: one with the agent of the conversation, the other with the alternative agent.
While Claude answers, you can still send a message to help it or correct its course, without stopping it.
Write it in the prompt, then press *Send* (or its shortcut).
Claude reads it after the action it is doing, with the result of that action.
If it was writing its last answer, it answers your message right after.
WxClaude says "Message given to Claude, who will read it after its current action.", then "Claude has read your message." when Claude takes it.
The button *Send with the alternative agent* stays greyed during an answer: the message goes to the agent that is answering.
*Send* is also greyed while a local model is being loaded.

To stop Claude at once instead, use *Interrupt Claude*, then send your message.

The *Interrupt Claude* button stops the answer and the programs started by Claude.
It is only active during an answer.

### Activity

The *Activity* field (Alt+Y) shows what Claude does while it answers, one line per action:
- the tool used, with the file or the command ("Claude: Bash python -I verif.py");
- what Claude writes between two actions;
- the subagents it launches, then what they do ("Subagent traducteur: Write dial_zh_03.json").

It comes after the send buttons with the Tab key. It is read-only: move in it with the arrows.
A new line never moves you, and nothing is announced: read it when you like.
While you are in this field, in a dialog such as the Preferences or in another application, "Claude is thinking" and "Claude uses the tool…" are not spoken, so that your reading is not cut. In the main window they are spoken at most once every 5 seconds. They always stay in the status bar.
It is emptied at each message sent. It costs no token: WxClaude receives all this anyway.
The thinking of Claude is not there, because Claude Code does not give its text.

#### Following a file

A long work that runs without Claude (a build, a test bench, a translation started apart) often writes what it does in a log file.
Tools > Follow a file…: choose that file; its last 5 lines, then each new line, show in the Activity field, after the name of the file.
You can follow several files. Tools > Stop following the files stops everything. It costs no token.

### Status bar

The status bar has three zones. It does not take the focus: use the command of your screen reader to read it.

- The position: `Message 3 of 8` gives the message where the cursor is among yours. It is empty if there are none.
- The step: `Step 2 of 5: subject` gives the task of Claude's list that it has just started. It is empty if there is none and when WxClaude waits for your message.
- The message: the last announcement.
When WxClaude is ready to receive messages, it says so with the gauges of your subscription and the time the 5-hour limit resets, for example `Ready, gauge at 9 %, resets at 13:40`. The details of all the gauges are in Tools > Usage gauge (Ctrl+Shift+U).

### Announcements

WxClaude tells your screen reader what is happening. The announcements are grouped in categories.

In the "Announcements" tab of the preferences, you choose for each category what is done.
Depending on the category: nothing, a message, reading the line, a dialog box or a sound.
The *Announcements* choice turns the sending to the screen reader off or on.

Errors from Claude always open a dialog box.
Whatever the output setting of the announcements, they are all kept in a history, which can be viewed from the Help menu.

#### Gauge alerts

The Claude Code subscription has two gauges: the 5-hour window and the week.
Each alert is spoken the first time the gauge reaches or passes its threshold.
The thresholds are those of Claude Code: 90 % for the 5 hours, 25, 50 and 75 % for the week.

With other providers, the gauges and alerts will not be available.
Only the balance, or credit, can be consulted in the gauge dialog box, for the providers that supply it.

### Tasks, plans and usage

Three information windows open on request. They show what WxClaude knows when they open.

- The task list gives the tasks that Claude set itself for the conversation: number, subject and state (pending, in progress, completed). A line also says what blocks it. The details of the chosen task are below.
- The plans are those that Claude wrote in the permission mode *Plan only*. They are read-only: there is nothing to approve here.
- The usage shows the gauges of the subscription and their reset. It also gives information about the tokens used.

## Other AI providers

A provider is a source of models other than your Claude subscription: a remote service (DeepSeek, GLM, OpenRouter) or a server on your machine (Ollama, LM Studio).
Only the providers that support the Anthropic API can be used with WxClaude. It should be possible to widen the list by using a relay, such as LiteLLM.

Claude is always present, it is the default choice, and it can be neither modified nor deleted.
Providers are shared by the whole application, not specific to a workspace.
Using WxClaude with a provider is possible without being signed in with a Claude Code account.

In the preferences, the form of a provider lets you define:

- a name and an address (URL);
- an API key, or "none" for a local server;
- the list of available models and configuration variables.
- the engine: Claude Code, the Agent SDK for the API credits of the plan, or another Claude account (see below);
- the loading of the models, for a local LM Studio server (see below).

### Several Claude accounts

If you have several Claude accounts (for example a personal account and a team account), WxClaude can use them all without signing out: when the quota of one account is reached, you go on with the same conversation on another.

1. In the preferences, page Providers, add a provider and choose the engine "Claude account (another account of a plan)". The address and the models are not used: they are those of Claude.
2. Press the button "Sign in to the account". WxClaude opens the sign-in page of Claude in your browser.
3. In the browser, sign in with the account to add and allow it. If the browser is already signed in to another account, switch accounts on claude.ai or copy the address into a private window.
4. The page shows a code: copy it, paste it in the field Code of WxClaude and send it.
5. Accept the form with OK.

The account then appears in the Agent dialog (Ctrl+Shift+A), with the models and the efforts of Claude.
The conversations and their history stay the same for all accounts.

The sign-in of an account lasts a year; then remove it and sign in again with the same button.
It is encrypted with your Windows account, like the keys of the other providers. It is not hidden from the commands of Claude, so that every permission mode works, Automatic included.
The usage gauges (Ctrl+Shift+U) stay those of the main account, the one of "Sign in to Claude".

### Using the API credits of the plan

The Max, Ultra and Team plans give credits for the Anthropic API every month.
These credits do not pay for Claude Code, but they pay for the Agent SDK, which WxClaude can rely on.
Once the quota of your plan is reached, you can go on with these credits.

1. On claude.ai, in the billing settings of the organization, turn on the "API credits" and link an organization of the console.
2. On platform.claude.com, create an API key.
3. In the preferences of WxClaude, add a provider: address `https://api.anthropic.com`, engine "Agent SDK (API credits of the plan)", key saved by WxClaude, and the full names of the models (for example `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5`).
4. Choose this provider in an agent, for example the alternative agent (Shift+Enter).

The conversation stays the same: Claude Code and the Agent SDK share the history.
Without a card saved on the console nothing is charged: once the credits of the month are spent, the answer says that the balance is too low.
The "Relayed" transmission does not apply to this engine: the key is then passed masked.

An API key cannot ask for the balance left. So WxClaude adds up the cost of each message sent by this engine itself, at list price.
The gauge dialog tells, for each Agent SDK provider, what it spent this month, for example "API: 3.42 dollars spent this month from the API credits".
The balance itself is on the console of Anthropic: platform.claude.com, Billing page.

### Switching local models without restarting WxClaude

A local server keeps its models in the memory of the computer, which rarely has room for two big models.
With LM Studio, WxClaude can load the model of each message itself: in the form of the provider, choose "LM Studio" in the list "Model loading".

Before each message, WxClaude then checks that the chosen model is loaded.
If it is not, it looks whether there is enough memory left next to the models already loaded; if not, it unloads them, then it loads the right model.
WxClaude says it: "Not enough memory: unloading…", then "Loading the model…, please wait".
The first message after a change of model therefore waits for the loading, which can take a few minutes for a big model.
Meanwhile, every 10 seconds, WxClaude says how far the loading is, in the status bar and in the Activity field:
- with LM Studio, the percentage and the time left, for example "Loading qwen4: 45 %, 12 s elapsed, about 15 s left";
- with a llama.cpp server, which gives no percentage, the time spent and how long the last load of the same model took, for example "Loading qwen4: 12 s elapsed; the last load took 20 s".

At the end, it says "Model qwen4 loaded in 23 s.".

- The names of the models of the provider are the names in LM Studio, for example `qwen3.5-122b-a10b-claudecode`.
- The variable `CLAUDE_CODE_MAX_CONTEXT_TOKENS` of the provider gives the size of the context the model is loaded with, for example 131072.
- If the server of LM Studio does not answer, WxClaude starts it.
- When you close WxClaude, it unloads from LM Studio the models it used, to free the graphics card. A model you loaded yourself and WxClaude never used stays loaded.

#### A model served by llama.cpp

Some models do not open in LM Studio yet and run with the server of llama.cpp (`llama-server`).
WxClaude can start it too: in the form of the provider, choose "llama.cpp server (command)" in the list "Model loading", and paste in the field "Server command" the whole command line of the server (with `--port` and `--alias`).

- The address of the provider is the one of the server, for example `http://127.0.0.1:8080`, and the name of the model is the one given by `--alias`.
- Before a message, if the server does not answer, WxClaude unloads the models of LM Studio to free the graphics card, starts the server and waits until it is ready.
- Before loading a model of LM Studio, WxClaude stops the server it started. It also stops it when you quit WxClaude.
- WxClaude never stops a server you started yourself.

#### A local model that works for a long time

Claude Code gives up an answer when the server sends nothing for 5 minutes, and it stops a command after 2 minutes (10 at most).
A slow local model, or one that reads a long context, can thus stop in the middle of its work.
In the form of the provider, give these variables a value in milliseconds, for example 86400000 for 24 hours:

- `API_TIMEOUT_MS`: the wait for the answer of the server;
- `CLAUDE_STREAM_IDLE_TIMEOUT_MS`: the wait without any data from the server;
- `BASH_DEFAULT_TIMEOUT_MS`: the time of a command when the model gives none;
- `BASH_MAX_TIMEOUT_MS`: the longest time the model may give a command.

They apply to this provider only: Claude keeps the usual limits.
The llama.cpp server has its own limit too, one hour: add `--timeout 86400` to its command.

Then just open WxClaude normally: in the Agent dialog (Ctrl+Shift+A), you choose Claude on your plan, the Agent SDK on the API credits, or one of your local models.

### Protection of API keys

The authorization keys of the providers are encrypted with your Windows account.
Several methods of passing the keys to Claude Code are possible:

- Masked (default): the commands that Claude runs do not see the key, but the CLI then forces the manual permission mode. The Plan, Accept edits, Auto and Do not ask modes do not apply. This does not concern a Claude account: its sign-in is never masked, so that every mode works (the one of the main account is anyway in a file that the commands can read).
- Shared: all modes work, but the commands of Claude can read the key, and an instruction hidden in a file or a web page could make Claude reveal it.
- Relayed: the key stays only in WxClaude, behind a small relay on your computer (`127.0.0.1`). All modes work, at the price of a more complex mechanism.

### Privacy

- For a provider other than Claude, telemetry and non-essential traffic to Anthropic are turned off.
- Also, the prompts and the answers will not go through Anthropic's servers.

### Particularities

- With a provider other than Anthropic's, the agent will always answer in the name of Claude.

## Delegating tasks to a local AI

For economic or privacy reasons, it is possible to use a local AI with Claude Code.
Claude remains your interlocutor, and will be able to outsource some tasks.
WxClaude offers no configuration for this way of working, but some announcements are dedicated to it.

Simplified procedure:

- Install and set up a local AI (LM Studio, Ollama, ...).
- Install and set up an MCP server (MCP in LM Studio, ollama-mcp, ...).
- Declare the MCP server to Claude Code,
either with Claude Code, in its interface or on the command line,
or directly with the files `.claude.json` or `.mcp.json`.
- In WxClaude, ask Claude to use the local AI for some tasks.
