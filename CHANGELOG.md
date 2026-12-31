# Changelog

## Unreleased

## 0.7.12 - 2026-12-31

- Fix evaluation queries that returned the source list instead of running
  the query. Pass a single SQLite `SELECT` in `value` to `query_evaluations`.
  Unknown arguments, including `sql`, now give a validation error.
- Explain how to restore files from the hub's trash and when permanent
  deletion requires fresh approval.
- Refresh the Runs Overview and Current Run screenshots. The hub diagram
  now shows which files one project's tools can read or change, including
  data saved by tools and skills.

## 0.7.11 - 2026-12-31

- Arrange captioned photos in borderless galleries that wrap to fit the HUD.
  Single photos are centered, and captions and source links appear below them.
- Center headings directly above photos by default. Ordinary text headings
  stay left-aligned, and photo headings can be left-aligned on request.
- Simplify the agent's image layout instructions and make captioned galleries
  the default for multiple photos.

## 0.7.10 - 2026-12-30

- Revise saved evaluation charts without rerunning the query. A revision saves
  a new chart and keeps the original. Charts show their caption and query time.
- Export a complete agent reply as an A4 PDF from the HUD.
- Update to RoboZ 0.37.3. Robozium uses the sandbox to protect tool storage and
  keep data such as email signatures across projects and imports. The default
  storage stays in `tool-data/` inside the hub. Custom storage must also live
  inside the hub, separate from the project, shared and read-only areas.

## 0.7.9 - 2026-12-30

- Evaluation charts now resize with the HUD and follow the active theme.
  Inspect values with the keyboard or pointer, expand a chart, or export it
  as a PNG. New charts save their underlying data by default.
- Compare weekly first-response rejection rates, time to first content, and
  streaming throughput with sample counts. Existing archives retain their
  rows when upgraded. Calls without content timing still show it as
  unavailable.
- Use RoboZ 0.37.2 to record the first and last content arrival times on
  successful chat streams.

## 0.7.8 - 2026-12-28

- Ask a project agent to compare model responses across conversations. See
  how often responses needed correction, how long they took, and how many
  tokens they used. Ask for the SQL or a table to check the results.
- Show comparisons as inline bar charts or trends as time series. Follow up
  to change the grouping or date range. Charts are saved as PNG files in the
  current project's `evaluations/` folder.
- Explore the Librarian's published evaluation tables and views with read-only
  SQL. The model output view separates automatic corrections from provider
  retries and marks unknown validation outcomes as unavailable.

## 0.7.7 - 2026-12-25

- Conversation analytics now rebuilds every dimension and fact from the three
  `raw_*` tables. Project names and archive flags survive rebuilds even when a
  project has no conversations or its folder has been removed.
- Before upgrading an existing analytics database, close Robozium, back up
  `conversations.sqlite3` and convert it to the new layout. This is a one-time
  external migration. Fresh databases use the new layout automatically.

## 0.7.6 - 2026-12-25

- Require imported tools and skills to declare their version and supported
  RoboZ range. Robozium starts with compatible imports and shows why each
  disabled folder failed in Environment. Remove the old folder there, import
  a compatible version, and restart.
- Retry startup once with imports off for the session if loading them crashes
  or freezes the backend. Save available diagnostics to a private log.

## 0.7.5 - 2026-12-25

- The background Librarian updates each project's conversation analytics
  before snapshotting, memory consolidation, and log cleanup.
- Collect new and changed conversations in batches. The on-demand analytics
  tool can still rebuild analytics across the hub from the retained archive.
- Update to RoboZ 0.37.1 and use its shared Librarian preset. Custom hub
  configurations must anchor relative sandbox roots to the configuration file.

## 0.7.4 - 2026-12-22

- Conversation analytics requires a fresh database. Back up the old database
  with the app closed before starting fresh. Only logs still in the hub can
  be collected again.
- Index RoboZ schema v6 logs using recorded agent identities. Keep unsupported
  log versions and invalid conversations in the raw archive and continue
  indexing valid conversations.
- Validate links between tool invocations, model calls, and messages. Count
  retries as part of the original model call and exclude informational notices
  from model-call totals.

## 0.7.3 - 2026-12-22

- The next conversation analytics update removes the `operation` column from
  `fact_messages`. Use `action` for the requested tool and read tool arguments
  such as `operation` from the original JSON in `content`.

## 0.7.2 - 2026-12-22

- Filter messages, tool calls and model calls by the producing tool's type.
  Conversation analytics keeps separate counts for active, passive (chained)
  and default tools even when they share a name.
- Use RoboZ 0.36.0 to record tool types. Updating the database rebuilds the
  analytics tables and marks unclassified calls as `unknown`.

## 0.7.1 - 2026-12-22

- Preserve project identity across folder renames. Conversation analytics now
  tracks project name, archive status and the first observed conversation.
- Classify agent runs and messages. Analytics distinguishes confirmed replies
  from prompt timeouts and extracts assistant actions and operations.
- Keep a malformed conversation from blocking analytics rebuilds.
- Use RoboZ 0.35.0 to record project and prompt metadata through its
  persistence API. Keep those fields out of desktop lifecycle events.

## 0.7.0 - 2026-12-21

- Enable `conversation_analytics` in a live project's Details and ask the
  agent to update the conversation database. The tool archives finished
  conversations across the hub in SQLite and builds tables for messages,
  tool invocations and model calls. Repeat updates skip unchanged logs.
- Update to RoboZ 0.34.1. On startup, the agent skips pending snapshots
  from the previous conversation if it was cancelled and resumes that work
  only on request. The conversation log remains searchable.

## 0.6.42 - 2026-12-21

- Update to RoboZ 0.34.0. Conversation logs use v6 to link each tool
  invocation to its model calls and resulting messages. Existing v5 logs
  remain readable by startup memory and Librarian snapshots.
- Keep tool and model lifecycle events for every agent. The Librarian
  continues to omit its chat messages from conversation logs.

## 0.6.41 - 2026-12-21

- Update to RoboZ 0.33.2. Hidden operations no longer age validation errors
  out of context, and malformed control characters in replies trigger repair.
- Show control characters as visible escapes in HUD prose. When an earlier
  event is disputed, the agent checks the conversation log.

## 0.6.40 - 2026-12-21

- New messages in the desktop log type in without flashing the full text first.
  Script output keeps typing as more output arrives, and each animation frame
  updates only the newest row.

## 0.6.39 - 2026-12-21

- Mistral 5 Flash is available in the desktop model selector through OpenRouter.

## 0.6.38 - 2026-12-19

- Update to RoboZ 0.33.1. The file tool instructions show how to combine
  short flags and when an option value needs its own token.

## 0.6.37 - 2026-12-19

- Update to RoboZ 0.33.0. The agent can sort, deduplicate and select
  fields in file pipelines, filter files by modification date, and
  limit ripgrep output. File pipelines now carry up to 100 MB, and
  commands accept combined short flags such as `sort -nr`.

## 0.6.36 - 2026-12-18

- The app shows its version: under the "Environment" heading, under the
  ROBOZIUM title in the message log when nothing is running, and on the splash
  while Robozium updates.

## 0.6.35 - 2026-12-17

- The agent's file tools gain `base64` and `sed`. The agent can embed a file
  as base64 and edit files by line range or pattern without asking for a
  shell command. `sed` always runs in sandbox mode and changes only the files
  the project's permissions allow.
- Data piped from one file command to the next no longer counts towards the
  100,000-character output limit, so a large file can be written in one
  command. One pipe carries at most 10 MB.
- The agent checks its file tools before it proposes a script, and says why
  the script is the better way when it proposes one. After a declined command
  or a "no shell" from the user it does not ask again.
- Chat logs are smaller. They no longer hold tool step events or the
  Librarian's chat, and a file command's input is no longer repeated at every
  step.
- This release comes with RoboZ 0.32.0. Imported Robozify skills keep working
  and need no new import.

## 0.6.34 - 2026-12-17

- Memory is written by DeepSeek V4.1 Flash at high reasoning effort instead
  of GLM-5.4.

## 0.6.33 - 2026-12-17

- The model list is up to date with OpenRouter. DeepSeek V4.1 Flash, now its
  1214 version, is the default model, and GLM-5.4 writes the memory. New
  models: GLM-5.4, MiniMax M4, Claude Opus 5.5 and Qwen4 35B-A3B. Removed:
  GLM-5.3, GLM-5.3 Flash, GLM-5.3 FlashX, Kimi K3, Qwen4 Max, Gemini 4 Argon
  and Grok 4.7. MiniMax M3.1 Flash and Kimi K3.1 Pro show their current
  prices.

## 0.6.32 - 2026-12-17

- The message log shows the text of every `startup_context` row at the start
  of a chat. Before, only the memory row had text; the rows with the note on
  the previous chat and the project context showed only their name.
- This release comes with RoboZ 0.31.3. Imported Robozify skills keep working
  and need no new import.

## 0.6.31 - 2026-12-16

- A chat summary or memory file that lacks one of its sections is no longer
  saved. The model is asked again, up to three times. Before, a summary that
  held only `...` was saved, and memory kept an outdated state of the work.
- Every new chat is told where the previous chat's log is and how to search
  it, not only after a crash. Asked what was said earlier, the agent finds
  it with one search.
- When the agent finishes, the round indicator in the footer becomes a solid
  disc in its own colour, green in dark and violet in light, and one ring
  expands from it.
- On the Dependencies screen, programs the app starts on your computer have
  their own table with status, name, socket and log path, and message. Each
  table has its own count.
- This release comes with RoboZ 0.31.2. Imported Robozify skills keep working
  and need no new import.

## 0.6.30 - 2026-12-13

- A chat that ended unexpectedly is no longer forgotten. The next chat in the
  project also gets the summaries that had not reached memory yet. It is told
  that the last chat crashed and how to look up what is only in that chat's log.
  Opening a project takes no longer than before.
- Memory no longer treats a chat that ended as finished work: what is still
  left to do, also by you, stays open.
- Memory leaves out notes on how to operate the agent's tools. Your own
  instructions stay.
- Subagents are no longer started without a task of their own, and read each
  other's notes while they work instead of before they start.
- This release comes with RoboZ 0.31.1. Imported Robozify skills keep working
  and need no new import.

## 0.6.29 - 2026-12-13

- In the light theme, the **Live runs** button under the message log and its
  menu are now a bright royal blue, outline and text alike, instead of a faint
  grey-blue with near-black text. The page buttons, page count and context
  figure beside it match.
- This release comes with RoboZ 0.31.0. Choosing tools and skills, and how a
  skill loads, work as before.
- Imported Robozify skills must be updated and imported again: with older
  copies, parallel web search no longer hands the searchers' notes to the
  agent on its own.
- A local tool created with `roboz tool init` before RoboZ 0.31 no longer
  loads: remove the `default=...` line from its `__init__.py`, and write
  `@tool(default=True)` in `tool.py` if it should run before the model.

## 0.6.28 - 2026-12-12

- A running project's tools and skills can be changed. **Details**, on the
  project's row or in the run's header, now lets you switch the selectable
  chips off and on while the run lives; a skill switched on loads on demand.
  While the chips differ from the run, the Selectable box is labelled
  **Changed** and the buttons are **Update** and **Cancel**. **Update** sends
  the change to the run and saves it for the next launch. The agent takes it
  at its next step and reads what changed with its own inspection tool, so
  tell it when you have added something. This comes with RoboZ 0.30.1.
- A run no longer ends when a model call fails with five invalid replies in a
  row, a provider outage, an unclassified provider error or a timeout. The
  failure is shown, the run waits for your reply and then asks the model
  again, so you can choose another model first.
- Imported Robozify skills must be updated and imported again: parallel web
  search in older copies uses a RoboZ call that 0.28 removed.

## 0.6.27 - 2026-12-11

- For developers: `uv run roboz inventory generate` works again from a
  checkout. It refused to replace
  `src/robozium/model_catalogue/providers.py` because the file had lost the
  first line that marks it as generated. Nothing changes in the app.

## 0.6.26 - 2026-12-11

- The agent can report and reduce its context use when asked. It tells the
  tokens used out of the model's context window and the room left before the
  automatic compaction at 60%, and it compacts the conversation at once on
  request. This comes with RoboZ 0.27.0.
- The message log shows how full the model's context is. Its bottom row ends
  with a line such as `CONTEXT 245K / 1049K (23%)`: the estimated tokens of
  the conversation, the context window of the run's model and the percentage
  used. It follows the run chosen in the log's own selector, and a model
  switch for that run changes the window.
- In dark mode the message log's bottom row uses a lighter blue that is
  easier to read.
- The newest row of the message log types in only once. Expanding or
  shrinking it restarted the typing from the first character; now its text
  switches at once.

## 0.6.25 - 2026-12-10

- An error toast stays until **Dismiss** is pressed, so a failure such as a
  provider account without credit can be read. Info, warning and success
  toasts still expire after five seconds and pause while hovered.

## 0.6.24 - 2026-12-10

- A reply can be sent while the agent works. **Send** queues it: the text
  turns gray, a **Queued** label appears beside **User**, and the reply is
  delivered the moment the agent asks for input. With the agent already
  waiting, **Send** works as before.
- A queued reply is locked. Typing, **Record**, adding and removing files and
  **Clear** are off, and the Send button reads **Edit**. **Edit** turns the
  reply back into a draft, which is not sent until **Send** is pressed again.
- While a recording or its transcription runs and the agent works, **Send**
  is disabled until the transcript is in the draft.
- Opening another run, or the end of the run, discards a queued reply together
  with the draft.

## 0.6.23 - 2026-12-09

- Projects can be archived. **Archive** on a project's Edit screen takes it
  off Runs Overview; the **Archive** switch in the overview's bottom right
  corner lists the archived projects instead of the active ones. An archived
  project cannot be launched: **Unarchive** on its Edit screen brings it back.
  The archive is the empty file `.robozium/archived` in the project folder,
  so it survives a restart and a rename.
- A new project name is saved by clicking **Rename** a second time as well as
  with Enter.
- The white box around the Edit screen's heading after a rename is gone.
- The capability chips no longer flash "Loading capabilities…" when a project
  is renamed.

## 0.6.22 - 2026-12-09

- RoboZ 0.26.1. When an agent starts a new team of subagents while members of
  the previous team are still running, it is told which members were
  cancelled and that their unread notes are discarded.
- The view menu no longer jumps when a run ends while it is open. Every entry
  is always listed, grayed out when unavailable, and the folder button stays
  on every screen: it opens the run's project on Current Runs and the hub
  folder elsewhere.
- Toasts appear under the HUD's header instead of over it, so an error no
  longer covers the model selector.
- The message log's run selector, its menu and the page buttons use the
  outlined style of SCRIPT, readable in both themes, and keep the same gap
  between text and ring as SYSTEM.

## 0.6.21 - 2026-12-09

- RoboZ 0.26.0. Its tool for parallel subagents now also stops them, so an
  agent can stop the subagents it started and carry on.
- Imported tools must be written for RoboZ 0.26, whose `start_subagents` is
  now `control_subagents`. A Robozify folder imported before this release is
  listed as broken and none of its skills are offered. Remove it in
  **Environment**, import the current Robozify, and restart.

## 0.6.20 - 2026-12-08

- The agent is told how to lay out images in a message: a caption or link
  under an image, images side by side, images side by side with a caption
  under each, and text beside an image. Before, it often put a link on the
  line after an image, where it lands beside the image, level with its
  middle. It also learns that an image wrapped in `<div>`, `<span>`,
  `<figure>` or `<figcaption>` is not shown.
- Desktop tests check how tables and images sit in an agent message: tables
  wrap their cells, a table too wide for the panel scrolls on its own, and
  the message panel never scrolls sideways.

## 0.6.19 - 2026-12-03

- A variable or secret saved in **Environment** is in use at once. The app no
  longer locks until **Restart app** after a save, and the password is not
  asked again: a save unlocks the secrets with the password it was given. The
  next tool call reads the new value.
- Variables can be saved while runs are active. The hub folder, the key file,
  tool and skill imports and **Reset environment** still wait for runs to stop
  and apply after **Restart app**; a toast names them while runs are active.
- Dependencies are checked again after every save, so a saved key shows as
  available without **Check Now**.
- RoboZ 0.25.0. A model key changed in **Environment** is used by the next
  request; before, the first key stayed until a restart.
- Imported tools must be written for RoboZ 0.25, whose `HttpServiceDependency`
  takes `api_key=EnvironmentVariable(...)`. A Robozify folder imported before
  this release is listed as broken and none of its skills are offered. Remove
  it in **Environment**, import the current Robozify, and restart.

## 0.6.18 - 2026-12-02

- The Environment panel labels a suggested setting with the folder its example
  file is in: `SPOTIFY_CLIENT_ID [spotify]`. A setting from an imported folder
  with several skills showed every skill and tool of that folder.

## 0.6.17 - 2026-12-02

- RoboZ 0.24.0. It adds a ready dependency resource for an HTTP API behind a
  key; Robozium's behavior does not change.

## 0.6.16 - 2026-11-25

- The dark theme's text is easier to read. The text in the Agent and User
  panels is slightly larger and set tighter, in its letters and its lines. All
  the HUD's text has a thin glow in place of the wide haze, and a little more
  blue in its ink. The scan lines behind the text are fainter.
- Project rows in the dark theme are taller, and so are the small buttons in
  them, in the Environment panel and in the tool lists: at 100% zoom a row is
  38px high instead of 34px, a button 23px instead of 18px.
- The message log shows each question once. Since 0.6.15 a question the agent
  asked appeared twice: in the agent's `prompt_user` call and again in a row
  directly below it. A question a tool asks (a command approval, the web search
  plan) has no row in the log, as before 0.6.15; the top panel still shows it
  and keeps it in its history.

## 0.6.15 - 2026-11-24

- Agents on the OpenRouter models run in JSON mode. In text mode DeepSeek V4.1
  Flash often answered with its native tool-call markup instead of a JSON
  action, which showed as an empty reply and an error: 42 of 204 calls in one
  evening, against 3 of 347 in JSON mode. The mode is `output_format` on each
  model in `models.json`; GPT-OSS-120B on Cerebras stays in text mode.
- Paging back through the top panel shows every question the run asked, also
  after it is answered: the web search plan, email and timesheet
  confirmations, command approvals, the interrupt prompt. Before, only a
  question the agent asked itself stayed.
- A SCRIPT row in the message log shows the name of the tool that printed it,
  as a tag above the output. Output of another tool starts a row of its own.
- The speed and picture icons in the model selector sit level with the capital
  letters, in the trigger and in the open list. They sat too low.
- RoboZ 0.23.0. A format error stays in the agent's conversation after the
  retry succeeds, so the model still sees it on later turns; it is removed 100
  messages later. A reply with no text gets its own error message instead of
  the unparsable-JSON one. A question to the user has its own message kind,
  `user_prompt`, and script output names the tool that printed it.

## 0.6.14 - 2026-11-23

- The model picker shows a picture icon for models that accept pasted images,
  then each model's input and output price in US dollars per 1M tokens, then
  its provider: `GLM-5.3 Flash ⚡ 🖼 · ($0.0399 / $0.074) · OpenRouter`.
  OpenRouter prices are OpenRouter's listed price, its cheapest provider's;
  a request can cost more on the provider it is routed to.
- RoboZ 0.21.0. A catalogue model can carry its input and output prices, and
  the app does not start if a selectable model has none.
- OpenRouter models move to their newer versions: DeepSeek V4.1 Flash 1017,
  GPT-6.2 Sol and Qwen4 Max. Gemini 4 Neon joins the fast models.
- While the model thinks after a tool call, a line with the time and the run's
  model appears every 5 seconds under the tool call, as under **Agent is
  working...**. The lines appear only while a model call runs and has shown
  no text yet.

## 0.6.13 - 2026-11-23

- Script output in the message log keeps one line per entry instead of running
  together on one line, and a long block shows its newest lines rather than its
  first ones.
## 0.6.12 - 2026-11-22

- The startup progress bar during an update fills as the backend build does its
  work. Steps reused from the previous build no longer count, so it no longer
  starts a few segments in, waits, and jumps to most of the way.

## 0.6.11 - 2026-11-22

- RoboZ 0.20.0. Capabilities are written differently: each is a subclass that
  states its own name and settings, and `ToolLabel`, `SkillLabel` and
  `Capability(label=..., value=...)` are gone.
- An imported folder written for RoboZ 0.19 stops loading. It shows as a
  broken import in the Environment panel, and its tools and skills are gone
  until the folder is updated and imported again. The app starts normally.
  Robozify needs its RoboZ 0.20 version.
- A skill can bring a tool that runs before each of the agent's turns.
  Robozify's parallel web search uses it to hand the searchers' notes to the
  agent without the agent asking, and to wait for the searchers by itself.
- The `sleep` tool no longer prints the time waited and left.

## 0.6.10 - 2026-11-21

- The project name on Current Runs is a blue dropdown that lists every live
  run and opens another without going back to Runs Overview. "Current Run" is
  renamed "Current Runs".
- The message log has its own run selector at its bottom left, beside the
  pages. It lists the live runs and shows the chosen run's messages without
  changing the HUD. Switching screens keeps the log's run; opening or
  launching a run shows that run in the log again.
- The message log leaves out messages the agent never sees, such as the
  Librarian's background status.
- The root agent always has the `sleep` tool, so it can wait for background
  work, such as parallel web searchers, and check on it again. Each wait
  prints the time waited and left every 3 seconds, and the user can interrupt
  it. The Librarian's wait is the same tool, now named `sleep` instead of
  `sleep_between_runs` (RoboZ 0.19.0).

## 0.6.9 - 2026-11-19

- A skill chip in the capability selector steps through off, on demand and
  always on. On demand is amber, always on is green, and a legend under the
  project title names the three colours.
- Scrolled up in the message log, the row being read stays in place as
  messages arrive one by one.
- A message arriving while the log still has room no longer makes the rows
  above drop and slide back up. Once the log is full, rows slide only by the
  part that did not fit.

## 0.6.8 - 2026-11-17

- A file search or other file command no longer fills the agent's view with
  its intermediate steps. Only the final result stays, so one search over a
  large project adds about 5,000 tokens instead of about 250,000 (RoboZ
  0.18.0).
- A failed model call shows a toast that names the model and the cause, for
  example "The request to openrouter/z-ai/glm-5.3 failed: the provider account
  does not have enough credit for it. Add credit or choose a model from
  another provider, then send a message to continue." The causes it tells
  apart are missing credit, a rejected API key, a rate limit, a conversation
  too long for the model, the provider's content filter and an image the model
  cannot take. The panel keeps the last output, and a reply continues the run
  (RoboZ 0.18.0).
- Switching to a model the conversation does not fit is refused with a toast,
  for example "The conversation is about 125k tokens. gpt-oss-120b has room
  for 111k (its 131k window less a margin). Choose a model with a larger
  window, or start a new run." Switching while a specialist works is refused
  too.
- Compaction summarises what the model sees, so its request is no larger than
  the conversation that triggered it (RoboZ 0.18.0).
- One logged message holds at most 1,000,000 characters; a longer one is cut
  and says how much was kept (RoboZ 0.18.0).

## 0.6.7 - 2026-11-16

- The agent is told to treat shell commands as a last resort. It uses the file
  tools, the web skill and the PDF reader first, and proposes a shell command
  only for what none of them can do, such as unpacking an archive or
  base64-encoding a file. It does not delete, move or overwrite files through
  the shell, or use it to get around a refusal.
- Every shell command the agent proposes starts with a line saying in plain
  words what it does, so the approval prompt shows that line above the
  command. A command has one purpose, without loops or chains of separate
  steps. The agent announces a job that needs several commands before the
  first one, and does not propose a declined command again in another form.
- Dark theme: **New Project**, **Start Here** and **Launch** are green
  cut-corner buttons and the Edit screen's **Cancel** an amber one, matching
  the light keys.
- Light theme: the Edit screen no longer has a striped screen around the whole
  project. Its Project, Tools and Skills groups stand as their own screens, as
  they do in dark and in Environment.

## 0.6.6 - 2026-11-15

- Shell commands the agent runs see only `PATH`, `LANG` and `HOME`, so the API
  keys unlocked in the app can no longer be printed with a command such as
  `env`. Their output appears in the HUD while they run, **Cancel** ends a
  running command, nothing a command starts keeps running after it, and a
  command may run for 10 minutes (RoboZ 0.17.0).
- The backend container has everyday tools for shell commands: git, curl,
  wget, zip, unzip, bzip2, xz, jq, file, tree, less and an SSH client. The
  agent is told that commands run in the container, not on your computer,
  which programs are there, and how to run Python with extra packages.
- An error the agent made, such as a malformed reply, stays in its view for
  20 messages instead of 5, so it can still say what went wrong and avoid
  repeating it (RoboZ 0.17.0).

## 0.6.5 - 2026-11-15

- While the agent works, a line with the time and the run's model appears under
  **Agent is working...** every 5 seconds, so a long model call no longer looks
  frozen. Models that stream their reasoning add a token estimate to the line
  (RoboZ 0.16.2).
- New optional **shell_commands** capability: the agent can ask to run any Bash
  command in the hub folder, inside the app's container. Each request pauses
  the run on a prompt showing the exact command, and only a `yes` or `y` reply
  runs it.
- Code blocks in messages and prompts wrap long lines instead of scrolling
  sideways.
- Projects can be renamed. The projects row's **Tools** button reads **Edit**,
  and the Edit screen has a **Rename** button beside its title. The project's
  logs, memory, saved capabilities and files move with it. The Edit screen is
  grouped into sections, as Environment is.
- The run footer's **Stop** reads **Cancel** and is red, and its **Cancel**
  reads **Interrupt** and is amber; what each does is unchanged. Cancelling a
  run is called cancel everywhere. Short dividers group the edge columns'
  buttons, and the dark working pulse is stronger.
- Web images an agent embeds load even when their site sends no CORS headers,
  instead of showing **Image unavailable**.

## 0.6.4 - 2026-11-15

- In dark, the working indicator pulses with one small glow, so the mark stays
  sharp instead of blurring.
- The text in the agent and reply panels is set a little tighter, the same in
  both themes. In dark, the agent's message and the reply now match.
- In light, the project list's scroll bar stays visible, so it can be grabbed.
- The × that removes an attachment is centred in its button.
- In light, the panels' corners no longer show a white line outside their edge.

## 0.6.3 - 2026-11-14

- The app starts again after a tool or skill has saved something. Since 0.6.1,
  the first save, such as setting the email signature, created `tool-data/` in
  the hub, and the next start stopped with "Robozium could not start". What was
  saved is still there.
- In dark, the message log's and the startup screen's scan lines fade towards
  the sides instead of running flat to the edges.

## 0.6.2 - 2026-11-14

- The release's model check runs again. Since 0.6.1 it stopped on a setting
  only the app's container provides; the app itself was not affected.
- Passing desktop test runs in CI no longer print every app launch's harmless
  startup errors.

## 0.6.1 - 2026-11-14

- Tools and skills keep what they save for themselves in `tool-data/` in the
  hub, one folder each, so removing or importing them again no longer deletes
  it. Robozify's email skill keeps its signature there once it is updated, so
  the signature is set once and stays. The agent's file commands can read the
  folder but not change it.

## 0.6.0 - 2026-11-14

- Both themes have a new look.
- Dark: the run view's panels and text are redrawn, and the buttons have
  cut corners with a halo. Runs Overview and Environment sit in panels, dialogs
  are panels too, and pictures are framed with square corners.
- Light: purple ink, brighter colours and panels sunk into the screen. The HUD
  is set in Sono, every button has one raised body, and names sit on grape
  plates. The stripes keep one width at every zoom, on the log and on the
  screens. Environment's sections are framed, and pictures are framed as
  stickers, enlarged ones included.
- The Agent and User labels have room above them in both themes instead of
  almost touching the buttons and the panel above.
- If the app is killed, crashes or fails to shut down, the backend container
  and the host services stop with it, so the API port is free for the next
  launch.
- Returning to Environment after a run was stopped no longer flashes the
  **Editing paused** toast.
- The footer buttons no longer end up a fraction of a pixel out of place after
  the run view slides in, so Record no longer shifts when recording starts.

## 0.5.19 - 2026-11-12

- The message log shows a long run 50 messages at a time, so scrolling stays
  smooth however long the run gets. The newest page follows new messages; a
  bar under the log steps to older pages, which stay put while the run goes
  on. The top and bottom fade no longer dims the scrollbar.
- The project folder button sits at the end of the header, after the model and
  view selectors, framed and sized like them.
- The theme toggle shows the theme a click switches to: the sun in dark, the
  moon in light.
- The onboarding guide shows one set of copy and clear buttons instead of two.

## 0.5.18 - 2026-11-12

- A folder button beside the project name, top left during a run, opens the
  project's folder in your file manager, so the files a run makes are one click
  away.
- The onboarding guide is now one markdown file that ships with the app. Its
  header reads **onboarding**, and the same button shows `onboarding.md` in your
  file manager.
- The guide's stale text is refreshed: where the Environment button sits, how to
  import a key file, the current default model, and where a run's files live.

## 0.5.17 - 2026-11-10

- The app opens at 100% zoom on every start, as it already opens at one window
  size. A zoom remembered from an earlier session made the window open too
  large, so each project's buttons wrapped onto lines of their own. A reload
  still keeps the session's zoom.
- Zoom in and out from the left edge: **+** and **−** buttons sit above the
  theme toggle and step the zoom as Ctrl+plus and Ctrl+minus do, disabling at
  50% and 300%.
- The theme toggle shows a sun in light mode and a crescent moon in dark mode,
  lit like the other edge buttons, instead of a dot that always glowed.

## 0.5.16 - 2026-11-08

- Dropping a whole checkout on the import row works, whatever else the folder
  holds. The drop read every file under the folder before keeping the ones its
  `robozium.json` lists, so a checkout with a virtual environment took its time
  and failed as soon as Chromium refused one entry, such as a symbolic link,
  while **Browse folder** on the same folder worked. A drop now opens only the
  catalog, the example files and the listed packages. Dropping several items,
  or a folder without a catalog, says so.

## 0.5.15 - 2026-11-08

- Web images show in the HUD. An agent's `![alt](https://…)` renders the
  picture inline, with click-to-view and **Open original** kept, where every
  web image used to arrive as a "Remote image" link. A failed load or a plain
  http address still shows the link.
- The run says when its model cannot read images: switching to a text-only
  model mid-run raises one toast with the runtime's message. Every runtime
  error reaches the user the same way, as a toast and a row in the message
  log, instead of being dropped.
- Imported tools can save web files. A downloading tool, such as robozify's
  `download_web_file`, writes into the run's attachment folder, where pasted
  files already land and the HUD serves them; the folder goes when the run
  stops, so the agent moves a file into the project to keep it. The
  inline-image instructions now say which images render and that attachment
  files are temporary.

## 0.5.14 - 2026-11-07

- Dependencies no longer shows cat, grep and the other local tools as timed
  out while the network is down. Local checks run ahead of the network ones,
  and a check is only timed once it runs, so only the network dependencies go
  red (RoboZ 0.16.1).

## 0.5.13 - 2026-11-07

- The backend container uses the same DNS servers as the computer it runs on,
  loopback resolver included, instead of a copy of the upstream list taken at
  launch. Turning a VPN on or off after launch no longer leaves every model,
  search tool and dictation unavailable until the app restarts.
- A failed dictation says why: the error toast names the provider and the
  failure, such as a connection error, and the backend logs the cause.

## 0.5.12 - 2026-11-07

- Dark mode's waiting insignia glows in the HUD's blue instead of lime, at the
  same ring width and glow strength.
- Environment shows a variable or secret that still has no value in the amber
  the runs overview uses for waiting runs, so the keys an imported tool or
  skill needs stand out until they are filled in.
- Delete on an environment variable asks first, with Yes, delete and Keep in
  the row, so one stray click cannot drop an API key.

## 0.5.11 - 2026-11-06

- **Restart app** and **Reset environment** answer every click. Restart app
  was disabled while its "Unsaved changes" question was up, and dismissing that
  toast, or saving the edits meanwhile, left the button dead. A click with
  unsaved edits now shows a toast asking to save or undo them, and once they
  are saved the click restarts. Reset environment resets on its click.
- Links in light mode take a deeper blue, readable on the cream panel.
- Secret is a switch: a pill whose knob slides right and fills red when on,
  instead of a button whose two states looked alike.
- An import's pulsing mark stays centred on the HUD pane while the message log
  is open.
- Light mode's working indicator pulses in the theme's green; dark mode's
  waiting state glows a little brighter, with a lime ring.

## 0.5.10 - 2026-11-06

- A save that Environment refuses because the saved settings still hold a
  variable the app controls, such as `ROBOZIUM_HUB_ROOT`, now names that
  variable and says to delete it. Before, every save failed with no hint
  which row to remove.

## 0.5.9 - 2026-11-06

- Replies take any file. Static PNG, JPEG, WebP and GIF images still go to the
  model with the reply. Every other file, PDFs included, reaches the agent as a
  link, so it reads PDFs and text on demand and can copy any file into the
  project. The composer shows these files as a tile labelled with their
  extension.
- The window opens at 1080×720 instead of 960×640, so the runs overview keeps
  each project's buttons on one row beside it when the app is zoomed in. It
  still shrinks to fit a small screen.

## 0.5.8 - 2026-11-05

- Update RoboZ to 0.16.0. The agent can read PDF pages as images, so it sees
  layouts, tables and charts drawn as vector graphics. Reading text only stays
  the default, and pasted PDFs are still read as text first.

## 0.5.7 - 2026-11-05

- Replies take PDFs by paste, drop or the add button, next to images, up to
  four files of 10 MiB each. The agent reads them with the text PDF reader, so
  models without image input can use them. The `ATTACHMENTS` limits are now
  named `max_files` and `max_file_bytes`.
- The window opens at 960x640, shrunk only when the screen cannot fit it. On
  GNOME under Wayland at 200% scaling it no longer opens maximized.

## 0.5.6 - 2026-11-05

- Update RoboZ to 0.15.2. The agent reads PDFs, and can attach the images
  embedded in the pages it reads, up to 20 at a time. Models that cannot read
  images get the text with a notice.

## 0.5.5 - 2026-11-04

- Update RoboZ to 0.15.1. The agent's system message carries the session's
  start time, so the agent knows when the session began before its first
  reply.

## 0.5.4 - 2026-11-04

- The window opens at half the screen's width and height on every start, so
  the app no longer fills a laptop screen. Its size is not remembered; theme
  and zoom still are.

## 0.5.3 - 2026-11-04

- **Cancel** in the password dialog locks the secrets again. Before, an unlock
  whose answer came late showed as failed while the secrets were loaded, so a
  run could still start after **Cancel**.
- Unlocking answers as soon as the secrets load. Before, it waited for every
  provider check, so on a slow network the HUD gave up after ten seconds.
- The backend tries IPv4 first. On a network that announces IPv6 but does not
  carry it, every model call waited about 30 seconds before starting.

## 0.5.2 - 2026-11-04

- Dropping a tool and skill folder on the import row imports it. Before,
  nothing happened. A folder that can't be read says why.
- A refused **Encrypt and save**, such as a wrong password, closes the
  password dialog and shows the reason. Before, the dialog stayed open with
  the reason hidden behind it, and **Restart app** could not be reached.
- Restarting or closing no longer flashes an error toast over **Stopping**.
- Importing a folder again after removing it works every time. Before, a
  second removal and re-import was refused as an existing capability.
- A variable name that starts with a digit is told so, not about the
  `_ENCRYPTED` suffix.
- The Environment screen is laid out in sections, and an import or a save
  shows its wait over the screen.
- **Restart backend** and **Recreate backend** are removed. **Restart app**
  starts a new container, which also rereads `.env`.

## 0.5.1 - 2026-11-03

- Closing the window stops every run the way **Stop** does, then stops the
  backend. Before, the backend waited on the runs' open connections until
  Podman killed it after 30 seconds, so the runs were never cancelled and the
  next launch took that long to start.
- The window stays open and reads **Stopping** until the app exits, also when
  closing during the launch animation or while **Restart backend** runs.
  Launching Robozium while it closes brings that window forward instead of
  doing nothing.
- **Restart backend** and **Recreate backend** stop the runs the same way
  before the container restarts.

## 0.5.0 - 2026-11-03

- An imported tool and skill folder lists what it provides in a
  `robozium.json` file at its top level: the tool and skill packages, and
  their `env.example` or `.env.example` files. Only the listed files are
  uploaded; hidden entries such as `.venv`, `.git` and `.env`, and
  `__pycache__`, are left out. The README describes the file.
- A folder imported in 0.4.0 or earlier has no `robozium.json`. Environment
  shows it as **Not loaded** with the reason; remove it there and import the
  folder again once it has a catalog. An imported folder that fails to load,
  for example because a capability reuses a built-in name, is skipped the same
  way instead of stopping the app.
- Drop a tool and skill folder on the import row in Environment, or choose it
  with **Browse folder**.
- After saving settings, adopting a key file, resetting, or importing or
  removing a tool or skill, only Environment stays open until **Restart app**.
  New runs and dependency checks wait for the restart, so a run never mixes
  the changes with the code already loaded. More settings and imports are
  still possible.
- The message log highlights the tool name on tool rows again, and every run
  status except DORMANT is bold in Runs Overview.
- Runs Overview keeps the same gap above the table before, during and after a
  run, and the last opened project's name no longer glows.

## 0.4.0 - 2026-11-01

- The desktop app runs its backend in a rootless Podman container as your own
  user instead of Docker: no daemon, no `docker` group and no root access. apt
  installs Podman, `uidmap` and `catatonit` with the app. Files the backend
  creates in the hub folder belong to you. After upgrading from 0.3.1 or
  earlier, remove the old Docker containers before the first start, as the
  README describes; projects and keys carry over.
- Claude Sonnet 5.5 is offered again. RoboZ 0.15.0's agent prompt no longer
  makes it answer with empty replies.

## 0.3.1 - 2026-11-01

- Update RoboZ to 0.15.0. Tool results now carry their producer and a local
  timestamp, so agents know the current time and how much time has passed.
  Content-filter refusals ask you to choose another model instead of failing
  after repeated output repairs.
- The README explains how to install Docker before Robozium.

## 0.3.0 - 2026-10-31

- The desktop app is now the only Robozium app. The browser HUD, the
  `./start` and `start.cmd` Docker launcher, and the root Compose setup are
  removed. On Debian and Ubuntu, install the desktop app from the signed apt
  repository described in the README. Projects in an existing hub folder carry
  over: choose that folder in **Environment → Hub folder**.
- Opening the desktop message log adds it beside the HUD instead of taking
  width from the HUD, and closing it gives that width back. The HUD's
  contents, including the header menus, no longer shift while the window
  resizes. A window resized while the log is open closes to its HUD column,
  and the app remembers that size for the next start.
- Hovering a Runs overview row highlights the whole row again.
- Reply text belongs to one run: opening another run or ending the current
  one clears it, so old typed or dictated text no longer reappears in a later
  run.
- The README is illustrated again, with desktop screenshots and the hub
  permissions diagram, and covers the desktop app only.

## 0.2.3 - 2026-10-30

- Remove Claude Sonnet 5.5 from the deep reasoning models and the model
  catalogue. Its content filter refuses every request that carries the
  orchestrator's system prompt, so it answered with an empty reply and the run
  failed.
- The live model check tries each text and image probe up to three times and
  fails a model only when every attempt does, so one stray reply, such as the
  empty image reply from DeepSeek V4.1 Flash in the 0.2.2 check, no longer fails
  it.

## 0.2.2 - 2026-10-30

- Show **Updating** and a progress bar on the desktop loader while the backend
  image rebuilds after an update. The bar follows the build's Dockerfile steps
  and apt's package counts, then the label fades to **Loading**. A first launch
  keeps its first-launch message, and starts without a build show neither.
- Stop the desktop working pulse from repainting every frame. It now fades a
  static copy of the mark with opacity only, which ends the white flashes from
  i915 GPU hangs on Intel graphics in power-saver mode.
- Keep agent error messages, such as a reply the backend could not parse, out of
  the desktop HUD. They stay in the message log, and the next attempt's stream
  replaces the failed one, as on the web.
- Scroll the desktop message log smoothly: a row arriving at the tail slides in,
  and while scrolled up the row being read stays in place.
- Desktop visual tweaks: Markdown tables wrap within the panel, overview row
  buttons line up, the model and view menus fit the window and scroll inside
  themselves, and hover feedback is instant. Model labels draw Fast and Deep
  reasoning as icons, and the app icon takes the indicator's colours.
- The live model check sends each selectable model the orchestrator's full
  system prompt and requires a tool call the application accepts, so a model
  whose content filter refuses that prompt fails the check.

## 0.2.1 - 2026-10-28

- Fix Kimi K3.1 Pro, Claude Sonnet 5.5 and GPT-6.1 Sol, which failed every
  request in 0.2.0 with "No endpoints found that can handle the requested
  parameters". None of their OpenRouter providers accept `temperature`, so
  their catalogue entries now set `accepts_temperature: false` and requests
  leave it out.
- Update RoboZ to 0.14.0, which adds `accepts_temperature` and sends at most the
  latest eight images in each vision-model request.
- The model check also compares `accepts_temperature` with OpenRouter's
  published parameters, so this mismatch fails before any model is called.

## 0.2.0 - 2026-10-28

- Own the model catalogue in `src/robozium/model_catalogue/models.json`, edited
  as JSON and generated into `providers.py` with `roboz inventory generate`.
  Correct the GLM-5.3 context limits to 1,048,576 tokens.
- Add twelve OpenRouter models. The model menu labels each one **Fast** (low
  reasoning effort: GLM-5.3 FlashX, DeepSeek V4.1 Flash, Kimi K3, Qwen3.8
  Flash, MiniMax M3.1 Flash) or **Deep reasoning** (high effort, for hard
  tasks: DeepSeek V4 Pro, Kimi K3.1 Pro, Qwen3.8 Max, Gemini 4 Argon, Claude
  Sonnet 5.5, GPT-6.1 Sol, Grok 4.7). GLM-5.3, GLM-5.3 Flash and GPT-OSS-120B
  are labelled Fast.
- Add a live model check, `uv run python scripts/model_check.py`, run by the
  Model check workflow on each `v*` tag and on manual dispatch. Every
  selectable model and the memory model must answer a text prompt and, when
  image-capable, name the colour of a small image, and must match OpenRouter's
  published image support, context limit and tool support.
- The API reports the installed package version instead of a second
  hard-coded copy.
- Show problems, statuses and confirmations in the desktop app as toasts, never
  as lines that move the layout. Toasts that need an answer carry their action,
  such as **Retry**.
- Run host services beside the desktop backend on Linux, starting with safe
  scripts, so the safe-scripts dependency is available in the desktop app.
- Ask for the secrets password only in one modal dialog: at startup with locked
  secrets, before a launch or reply that needs them, and when encrypting. The
  header's secrets menu is gone; **Reset environment** still deletes them.
- Build the Robozium mark from one SVG, used by the HUD indicator, the startup
  loader and the app icon, and switch to the striped mark.
- Tidy the desktop HUD: a single header row, the project badge only on Current
  Run, and the small controls at the edges.
- Remove the desktop preview mode. To work on the UI without Docker, start a
  backend and pass `--backend-url=http://127.0.0.1:<port>`.
- Name the built interface folder once, in `backend-layout.json`.

## 0.1.0 - 2026-10-25

- Explain dictation that cannot run yet instead of reporting a failure. Without
  a transcription key the API answers 409 naming the provider ("Dictation needs
  an API key for groq. Add it under Environment, then record again."), and
  disabled transcription answers 409 rather than 503. The web HUD shows these
  and locked keys as a **Dictation unavailable** notice, and so does the
  desktop HUD.
- Dictate desktop replies with **Record**, as in the reference: a live audio
  meter while recording, then the transcript joins the draft. Only the app's own
  window may use the microphone, and only for audio.
- Open links in desktop agent messages: web links in the default browser, and
  hub files such as generated artifacts with their default application. Only
  http and https links leave the app, and a file opens only if it resolves
  inside the hub, symlinks included.
- Switch the open run's model from the desktop's Current Run, as in the web HUD,
  so a reply with images can go to a vision model mid-run. Other screens still
  set the default for new runs. A desktop profile whose `settings.json` was
  created by saving the theme or window size, without an installation
  identifier, no longer fails to start.

- Attach images to desktop replies by pasting, dropping or choosing them with
  **image**, as in the web HUD: thumbnails while they upload, remove and
  **Retry images**, the same limits and messages, and image-only replies. Staged
  images stay when you switch views and return when the run is reopened.

- Display saved and web images inline in browser HUD responses, with compact
  previews, an accessible larger viewer, and an original-image link. Preserve
  image previews while output streams and show a fallback when images cannot load.
- Show the dependency monitor in the desktop Dependencies view: sortable records,
  **Check Now**, and copyable diagnostics, with **Restart backend** and
  **Recreate backend** for this installation's API container. In both apps the
  diagnostic's **Copy diagnostic** button now stays at body size in dark mode.

- Guide fresh live starts through API key setup in the web HUD. Without `.env` or
  `.env.encrypt`, the API reports `setup_required` from `GET /credentials` and
  holds provider actions; the HUD disables projects and header controls and
  replaces **New Project** with **Start Here**, an onboarding guide paged with the
  run view's message arrows. The guide adds keys in **Environment**, the only other
  view available during setup; the first save loads them into the API and unlocks
  the HUD without a restart. Mock mode is unaffected.

- Grow the desktop window to fit the message log when it opens, side by side or
  stacked, and restore the earlier size when it closes unless you resized it.
  Open at 1260×780 or the last size, zoom in 10% steps, remember size and zoom
  across launches, and bring the open window forward on a second launch.

- Show the desktop message log beside the HUD, or below it in narrow windows,
  from the toggle on the HUD's right edge. It lists the displayed run's
  messages, script output and agent lifecycle banners as in the reference, and
  shows the reference placeholder log when no run is active.

- Show desktop notifications as the reference toasts in both themes, with error,
  warning and success tones, Dismiss, and a five-second lifetime that pauses on
  hover. Preserve reply focus and use no inline styles under the renderer CSP.
  Show the backend error when an accepted run fails during execution.

- Send pasted, dropped, or selected images in web replies, including image-only
  replies. Upload while a run is processing, restore pending previews after
  refresh, and remove or clear pending images through standard DELETE endpoints.
  Keep drafts on failure, avoid duplicate uploads on retry, and retain accepted
  files until the run's workers stop.

- Preview pasted, dropped, or selected images in the web reply composer, with
  run-scoped drafts and removal/clearing controls.

- Start selected projects from the desktop HUD and display live output, prompts,
  history, and completion. Preserve drafts and output on errors, keep one session
  across views, and retry output without creating another run. Standalone preview
  remains available; replies and cancellation controls are still deferred.
  Separate run reconciliation from desktop HUD selection, clear abandoned model
  attempts, keep active prompts and settling progress visible, and process token
  updates without rebuilding completed history. Keep recovered script entries
  uniquely selectable, apply repeated events to stale live text, and preserve
  script boundaries across prompts and history recovery.

- Connect desktop Runs Overview to backend project listing, creation, and selection,
  and the model dropdown to the backend default. Preserve drafts and confirmed
  selections on failure, keep model refresh separate from write retry, and reload
  backend model state after reconnect. Retain the local mock history under Preview run.

- Display image-omission notices as information and keep the chat usable while
  unsupported attachments are omitted. Integration tests cover restoring uploads
  after switching back to a vision model. Pin the published RoboZ 0.14.0a1 release
  that supplies the graceful image handling.

- Connect the desktop renderer directly to the Python API with HTTP/SSE transport,
  desktop Host/Origin checks, readiness polling, and connection Retry that preserves
  the mounted HUD and does not restart Docker.

- Stage pasted images in a run's temporary folder and attach them when its JSON
  reply is submitted, using RoboZ 0.14.0a1. Clean temporary files after workers
  stop and remove leftovers on hub startup. Configure image limits through
  `ATTACHMENTS` in `hub.config.py`. RoboZ handles model compatibility when
  preparing requests. Stream text and file links without inline image
  payloads in SSE messages.

- Manage desktop backend startup and shutdown from Electron main, with image
  reuse, startup status and retry, cancellation, and ownership-checked shutdown
  that preserves runtime data. Pin the selected Docker context through retries and
  cleanup so context switches cannot leave the original backend running. Keep a
  separate Docker-free UI preview command.


- Add desktop-owned Docker configuration for manual live and mock API startup,
  with isolated runtime data, credential-free build staging, and restart checks.

- Open each selected desktop history message at the top while preserving the
  reply draft, editor scroll position, and text selection.

- Add the desktop Current Run footer with three-message history, Clear reply,
  exact native clipboard copying, accessible success/failure feedback, and
  centered controls that wrap while retaining focus. Sending and run actions
  remain disabled previews.

- Keep both desktop selectors stable across label changes while shrinking in
  narrow windows, center the divider arrows in square light-theme buttons, and
  animate panel resizing with the web HUD’s 220ms easing.

- Start a desktop mock run from Runs Overview, with opaque message/reply panels,
  a retained multiline draft, and keyboard-accessible three-position divider controls.

- Enable desktop model/view selectors with keyboard navigation and local choices;
  show placeholder panels for Runs Overview, Dependencies, and Environment.

- Add the desktop HUD header with shared buttons, disabled model/secrets/view
  previews, and a working theme toggle that fits narrow windows and native zoom.
- Make desktop Ctrl zoom shortcuts work with plus/equal and keypad keys.

- Add the full-window Robozium frame with dark and light themes and bundled HUD typography.

- Keep the web HUD outer glow at full strength while waiting, streaming, and after completion.

- Render the Robozium Electron app with React and Vite, serving bundled assets through
  a restricted local protocol while keeping the browser application independent.

- Add a Linux Electron scaffold with a native window, a typed version bridge,
  and required native startup, isolation, and shutdown checks.

- Wrap HUD table headers and cells within the panel, keeping readable minimum
  column widths and horizontal scrolling for tables with too many columns.
- Keep dependency metadata and diagnostics within their table cells in both themes.

- Show Environment save confirmations and example-file errors through toasts.

- Add a confirmed Environment reset for forgotten passwords. Delete saved settings
  and secrets without the old password; retain imported packages and manual `.env` settings.

- Keep the Environment encryption password fields inactive until there are changes to save.

- Add the Environment editor with browser folder uploads into fixed
  `local/imports/` storage. Validate package files and exported capabilities,
  confirm their actual names immediately, and activate them after restart.
  Preserve the Environment UI and use RoboZ 0.11 for encrypted variable editing;
  recreate legacy encrypted settings using `_ENCRYPTED` storage names. Mark the
  initial application variables `[required]` and prefill editable example defaults.
  Validate upload paths before copying, preserve quoted example values, and detect
  concurrent settings changes before replacing the file.
  Report invalid edits, passwords, and imports through error toasts. Match the
  Secret toggle to the other action buttons and use the red style.

- Remove built-in email construction and registration. Import optional email and
  timesheets packages through the HUD; capability settings come from the
  application root environment. Docker loads root `.env.encrypt` and `.env`
  generically while preserving container-owned settings.

- Load private packages from `local/`; import external packages through the HUD.
  Resolve all requirements together and fail startup on incompatible dependencies.

- Discover CLI-created capability packages in `local/tools/` and `local/skills/`
  on each API restart. Create them with `uv run --locked roboz tool init` or
  `uv run --locked roboz skill init`, then select them in live mode. Migrate
  existing registries to individual packages exporting `CAPABILITY`, preserving
  label names for saved selections. Parent registries are no longer executed;
  private source files are preserved. Remove shipped private samples and launcher
  registration copying. Mock mode keeps its scripted capabilities.

- Own the Robozium deployment recipe and HUD guidance skill in
  `robozium.hub.deployment` and `robozium.hub.skills`. These replace the
  application-specific imports from RoboZ's Shed. Pin RoboZ `0.9.1` with the
  unified CLI. Agent behavior and persistence paths are unchanged.

- Use Docker host networking to connect directly to a host-installed Proton Mail
  Bridge. Bind API and web listeners to localhost. Docker Desktop users must
  enable host networking in version 4.34 or newer.

- Show external dependency failure messages and linked causes in the HUD, with
  a Copy diagnostic action. Preserve the same diagnostic in backend technical
  logs through RoboZ's shared dependency checker. Pin RoboZ 0.7.0a1 for the
  shared dependency-check contract.

- Separate capability discovery and project selection persistence into a
  capabilities router with catalogue, read, and write endpoints. Store choices
  in project JSON independently of run creation and retain them across restarts.
  Wire the HUD through the BFF: Tools restores saved choices, direct Launch uses
  them, and Cancel discards edits. Save before launching, retain skill loading
  modes, and allow failed launches to retry without recreating the project.
- Reject duplicate project creation to protect existing choices.

- Add a per-launch HUD capability selector for new and existing projects, with
  fixed defaults shown in faded green and saved optional choices restored.
- Add blue Tools row actions for capability selection and green Launch actions
  for starting with saved choices, compact the runs table, and remove the redundant
  Agent column.
- Add hover feedback to HUD launch controls without changing their size, and
  prevent Enter in the project name field from starting a run.
- Make the light-mode HUD frame shadow dimmer and symmetric.
- Keep Launch as a separate HUD view, retain drafts across view changes, and
  report launch failures even when the HUD has been dismissed.
- Retain model choices per scope when switching between Launch and active-run
  views, including model saves that finish after switching views.
- Remove the redundant `current_agent_name` field from project-list summaries.
- Offer selectable mock tool and skill examples and cover capability changes
  when relaunching a project with existing memory.
- Ship an optional Simpsons quote capability and seed ignored local registration
  from a commented template without overwriting private configuration.
- Document the RoboZ `0.6.1a1` migration for private capabilities and supply a
  working selectable skill example, validated during Docker onboarding.

- Pin RoboZ `0.6.1a1` for deployment capability selection and built-in tools.

- Accept orchestrator capability choices when creating a run, expose the
  capability catalog and effective run selection, and keep choices in memory.
  Built-ins belong to Robozium's deployment definition; app additions come from
  `local/`. SafeScripts and Proton Bridge email are selectable.

- Keep the HUD above the title in both themes when returning from a run or
  resizing into an overlap, and fade the returning title in smoothly.

- Pin RoboZ `0.5.0rc1`. Guarded file tool reports now preserve permission
  questions, exact replies, and decisions, including declined approvals.

- Coordinate frontend polling and stream-recovery snapshots so delayed responses
  cannot restore an older run status or prompt. Show failed replies in a toast
  while keeping the draft available for retry. Remove browser-generated lifecycle
  timestamps that changed when reopening a run.

- Upgrade RoboZ to `0.5.0a1` with its tagged file-command CLI for guarded
  discovery, reading, writing, transfers, and deletion. Include `gio trash`
  support in the API container. Saved calls using the old CLI input must be
  converted before replay; existing hub data is preserved.

- Render the landing title glow independently of clipped accessibility text.
  Scale the title to narrow viewports and keep the landing HUD below it as
  the browser's reported visible viewport changes. Keep hover glow updates
  static to avoid animating blur filters.
  Let the landing page scroll when the visible viewport cannot fit the HUD's
  minimum height, keeping its controls reachable when a keyboard appears.

- Start Docker Compose directly; missing Process Compose or failed optional host
  processes no longer prevent live or mock application startup.

- Add bottom padding to background message logs so the final badge and inline
  tag effects are not clipped in either theme.

- Enable Groq Whisper voice transcription in the default live configuration.

- Private `LocalTool` declarations now install their own Python requirements at
  API startup before their capabilities are loaded.

- Include LibreOffice in the API container for document conversion tools.

- Supervise RoboZ's SafeScripts service on Linux live runs
  through the Process Compose inventory. Keep mock runs isolated from host services.

## Published (through 2026-09-27)

- Update the pinned RoboZ dependency to `0.2.1a1` and adapt encrypted credential
  loading to its `load_secrets` API and native `*_SECRET` names. Check for future
  RoboZ updates daily with Dependabot.

- Require successful WebKit tests alongside Chromium and Firefox. Preserve
  streamed message IDs in HTTP snapshots so recovered completion clears the
  HUD stream and history navigation remains correct when polling arrives first.

- Load private capabilities from a Git-ignored root `local/` package without
  editing tracked configuration. Mount the package read-only into the Docker
  API and keep it out of application images and distributions.

- Document repository-based use and public contributions. Expand the README
  with application concepts, configuration, module boundaries, and license
  information; add contribution, code-style, testing-practices, and security
  guides plus a PR template. Clarify validation and maintainer branch protection
  setup without changing runtime behavior.

- Rename the application and its runtime identifiers to Robozium. Replace the
  bundled display webfont with complete Pirulen outline artwork while retaining
  the Anurati A in the HUD. Pin RoboZ `0.1.2a2`, which includes the renamed
  recipe and consolidated Shed and Endpoints modules.

- Reduce PR CI to one job for unit tests, lint, and type checks. Run the complete
  browser, distribution, and Docker checks after merges to main or manually on
  a selected branch. Reuse one browser setup/build, cancel superseded runs, and
  upload only failure reports. Remove version/architecture matrices and WebKit
  stress repetitions.

- Add Docker Compose as the supported single-repository installation path on
  Windows, macOS, and Linux. Production API and standalone web images run as
  non-root users, persist mock and live hub state separately, publish only the web
  port on `6969`, and include one start interface with an explicit `--mock` flag plus a containerized
  first-use and restart-recovery browser gate. Startup remains attached for
  logs and Ctrl+C shutdown; mock mode advertises only its local mock endpoint.
  Remove the former native install, development, and aggregate-test launchers.

- Update Next.js and its matching ESLint configuration from 16.2.4 to 16.3.5
  to remove the critical production advisory reported for the previous pin.

- Migrate to concrete Roboz endpoints and typed `LLMEndpointRoute` selection.
  Each run retains its live model getter while fixed memory endpoints remain
  concrete. Replace dependency checker registrations with resources that own
  `check()`, and combine built-agent dependencies with selectable models and
  optional standalone resources in the health monitor. Deployment build,
  invocation, model switching, persistence, and cancellation order are preserved.

- Previously consume separate RoboZ, Shed, and Endpoints packages. Call Shed's
  `robozium()` recipe with the scoped project and deployment choices for each
  new run. Project context, agent defaults, and persistence stay in Shed;
  replies, model switching, cancellation, and streaming retain their lifecycle.
  Remove the obsolete `INTERACTION_MODE` configuration value; interaction is
  now bound by the API host per invocation, and deterministic agents use the
  explicit Roboz agent mode.

- Adopt shared `Deployment` and `DeployableAgent` composition with one fresh,
  project-scoped Sandbox per run. Paths and permissions come from that instance;
  the Python configuration retains all deployment choices and project context.
  Shared agent/tool definitions and host lifecycle behavior are unchanged.

- Replace the split workspace and persistence configuration with one `SANDBOX`.
  It is the sole source of project paths and tiered tool permissions; the API's
  `Project` remains an application-owned identity/lifecycle value. The default
  sandbox root is now `../Robozium`, outside the checkout, while tier names,
  project persistence names, and permission behavior remain unchanged.

- Install the tested Roboz, Shed, and Endpoints releases from PyPI. Development
  setup and installed browser tests no longer need a sibling Roboz checkout or
  a private-repository dependency token.

- Add a credential-free model-selection mock scenario and HTTP/browser checks that verify actual provider requests after active-run switching and isolation between runs.

- Type configuration exports with `HubValues` and select the shared `robozium` orientation/HUD skill. The shared deployment derives actual paths from `Sandbox` and the current project slug at construction time.

- Replace the split Python/JSON configuration with one editable `hub.config.py` containing named constants. Hub holds validated inputs and runtime selection directly; loading and slug helpers live in `hub.utils`. Logging defaults live in `hub.logging`.
- Consume shared deployment recipes, sandbox permissions, dependency routing, model selection, and health monitoring. The shared Robozium recipe binds capability choices to each project; local construction layers are removed.
- Select lazy endpoints from the RoboZ Endpoints inventory directly. Display labels map to endpoint objects, primitive identities drive model selection, and all advertised models are monitored.
- `create_app` accepts only Hub. Configure capabilities, policies, paths, health timings, transcription, and dependency registrations through the Python constants. JSON, builder exports, HubConfig wrappers, local endpoint schemas, and app-level overrides are removed.

### Fixed

- Keep projects syncing until the Librarian's final snapshot and memory
  consolidation complete after foreground agents stop, so terminal conversation
  facts are persisted before project actions resume.

- Pin the Shed development snapshot so configuration loading,
  tests, and frontend builds can import the concrete `robozium()` recipe.

- Provision the frontend CI job with Python and the resolved Roboz dependencies before loading `hub.config.py`; keep transcription assertions and generated test configuration isolated.

- Report completed WebKit test failures as advisory warnings with successful CI job checks, while retaining required setup and runner failures.

- Keep local editor reports, frontend build output, and development artifacts out of Python source distributions.

### Changed

- Test against the exact Roboz releases locked from PyPI. Full E2E builds fresh application candidates for installation and browser checks after merges or on manual request.

- Use RoboZ Shed for automatic context compaction, restoring the full continuation prompts and forwarding run cancellation and optional timeouts. Python consumers import the builder from `roboz.shed.tools`.

- Verify installed backends with the production frontend in Chromium, Firefox, and WebKit. E2E runs retain diagnostics and clean up their services and temporary data after failures or interruption.
