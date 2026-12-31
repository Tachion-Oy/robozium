<div align="center">
  <img alt="" src="docs/assets/robozium-icon.svg" width="128"><br><br>

  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/robozium-title-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/robozium-title-light.svg">
    <img alt="Robozium" src="docs/assets/robozium-title-light.svg" width="95%">
  </picture><br><br>

  <p><strong>Durable agentic projects with custom tools</strong></p>

  <br>

  <p>
    <img src="docs/assets/robozium-runs-overview.png" alt="Runs Overview showing running, waiting, and dormant projects in the light theme" width="45.5%" align="top">
    <img src="docs/assets/robozium-current-run.png" alt="Current Run showing evaluation charts beside the agent and tool message log in the dark theme" width="53%" align="top">
  </p>

  <br>
</div>

Robozium is a multi-agent desktop application built on
[RoboZ](https://github.com/Tachion-Oy/roboz). It creates and runs agentic
projects in parallel, each with its own memory and scoped tools. RoboZ's guard
layer keeps one project's agents from changing another's files. You can add
your own tools and skills as the agent's capabilities.

[![CI](https://github.com/Tachion-Oy/robozium/actions/workflows/ci.yml/badge.svg)](https://github.com/Tachion-Oy/robozium/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

> [!NOTE]
> Robozium and its RoboZ dependency are early-stage software. Configuration,
> behavior, and interfaces may change. See the [changelog](CHANGELOG.md).

## Table of contents

- [How it works](#how-it-works)
- [What is it for?](#what-is-it-for)
- [Install on Debian and Ubuntu](#install-on-debian-and-ubuntu)
  - [Install Robozium](#install-robozium)
  - [Optional encrypted credentials](#optional-encrypted-credentials)
- [Hub files and permissions](#hub-files-and-permissions)
- [Run capabilities](#run-capabilities)
- [Private capabilities](#private-capabilities)
- [Host scripts](#host-scripts)
- [Configuration](#configuration)
- [Development and contributions](#development-and-contributions)
- [Module map](#module-map)
- [Troubleshooting](#troubleshooting)
- [License and credits](#license-and-credits)

## How it works

Robozium is an Electron app with a React Head-Up Display (HUD). It runs its
Python API in a rootless Podman container on your machine, listening only on
loopback.

Creating or restarting a project launches an orchestrator agent and a background
Librarian agent, with [scoped tool permissions](#hub-files-and-permissions) for
that project. From the HUD you can run several projects in parallel and move
between their runs. The Librarian updates conversation analytics, snapshots
conversations and consolidates persistent memory for later runs in that project.

RoboZ supplies the agent runtime and tool composition. Shed supplies the
orchestrator, Librarian maintenance tools, guarded file tools, skills, and capabilities.
Endpoints supplies provider adapters and model catalogues. Robozium owns the
deployment recipe, HUD guidance skill, desktop interface, HTTP API, run
lifecycle, credentials, and application choices. See
[RoboZ's documentation](https://github.com/Tachion-Oy/roboz#shed) for the
underlying agent and tool concepts.

## What is it for?

Robozium is for long-lived projects, each focused on one theme or task. Each
project keeps its own memory, and fine-grained tool policies stop its agents
from changing other projects. A [shared workspace and a read-only
folder](#hub-files-and-permissions) let agents collaborate in a controlled way.

RoboZ's tool chaining lets you build your own tools and mostly deterministic
workflows. You don't have to rely on an off-the-shelf agent that uses low-level
tools over many steps and may not follow the rules in its system prompt and
skills.

## Install on Debian and Ubuntu

The app needs an x86-64 (amd64) machine running Ubuntu 22.04 or newer, or
Debian 12 or newer. It runs its backend in a rootless
[Podman](https://podman.io/) container as your own user: no daemon, no
`docker` group and no root access. apt installs Podman with the app.

### Install Robozium

The app installs with apt and upgrades with `sudo apt upgrade`. Add the signed
repository once:

```sh
sudo install -d /etc/apt/keyrings
curl -fsSL https://raw.githubusercontent.com/Tachion-Oy/robozium/main/desktop/packaging/robozium-archive-keyring.asc \
  | sudo tee /etc/apt/keyrings/robozium.asc >/dev/null
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/robozium.asc] https://github.com/Tachion-Oy/robozium/releases/latest/download ./" \
  | sudo tee /etc/apt/sources.list.d/robozium.list
sudo apt update && sudo apt install robozium-desktop
```

Start **Robozium** from the application menu, or run `robozium --mock` for a
mock backend that needs no keys. The first start builds the backend image, which
needs internet access and can take several minutes. The first live start locks
the HUD. **Start Here** walks you through adding provider keys in the
**Environment** panel, and saving them unlocks the HUD without a restart.

Versions up to 0.3.1 ran the backend in Docker. After an upgrade, the app builds
its image with Podman and keeps your projects and keys. Before the first start
after the upgrade, remove the old Robozium containers: one still running holds
the backend's port, and the new backend cannot start. The second command removes
the old images, which you can keep if you still want them:

```sh
docker ps -aq --filter label=fi.tachion.robozium.desktop.installation | xargs -r docker rm -f
docker images --format '{{.Repository}}' | grep '^robozium-desktop-' | xargs -r docker rmi
```

The default configuration offers OpenRouter and Cerebras models. The
librarian's memory model also uses OpenRouter. Voice input uses Groq Whisper and
needs `GROQ_API_KEY`.

Upgrades replace only the installed program. Settings, environment variables,
encrypted keys and installed tools stay in `~/.config/Robozium`, and projects
stay in the hub folder. `sudo apt remove robozium-desktop` keeps both.

### Optional encrypted credentials

In the HUD's **Environment** panel, save API keys as secrets in `.env.encrypt`.
They are in use at once; after a restart, unlock them through **Secrets**.
Manual `.env` values override saved values. Secret values stay masked, and saving secrets requires an
encryption password.

If you forget the password, stop all runs, open **Environment** and choose
**Reset environment**. Confirming it permanently deletes the saved settings and
secrets without asking for the old password. Imported packages and `.env`
remain. Enter the settings again and save with a new password.

Before granting a coding agent access to your files, encrypt API keys and
remove plaintext `.env`. Keep the unlock password out of the agent's reach:
outside its files, its prompts, and its shell environment. Git ignore rules do
not prevent file reads. Encryption protects stored files; a running backend can
still use unlocked values.

## Hub files and permissions

Projects live in the hub folder, `~/Robozium-Hub` by default:

```text
~/Robozium-Hub/
├── readonly/         # reference files
├── workspace/        # shared working files
├── projects/         # project files, history, snapshots, memory
└── tool-data/        # what tools and skills save, such as the email signature
```

**Environment → Hub folder** shows its path, opens it, and changes it with the
folder picker; a new folder applies after a restart. If the folder goes missing,
the app asks you to reconnect it or choose another instead of starting with an
empty hub. The app never moves or deletes a hub folder. Mock mode keeps its own
throwaway hub.

Each project's file tools can read within the hub and write in that project's
folder. Writes to `workspace/` ask for confirmation. Writes to other projects,
`readonly/` and `tool-data/` are denied. These are agent file-tool permissions, not an
operating-system sandbox; custom Python tools must enforce their own bounds.

A tool or skill that keeps something of its own between runs saves it in its
subfolder of `tool-data/`, where only that tool changes it. Use a real directory
for tool storage. Robozium gives RoboZ’s `Sandbox` the hub-relative name of
the backend’s `ROBOZIUM_TOOL_DATA_DIR`. The folder must stay inside the hub,
separate from projects, shared and read-only areas, without crossing symlinks. Removing
or replacing an import preserves its saved data, such as an email signature.

When an agent uses `trash`, the file tool reports a recovery folder under
`tool-data/trash/` in your hub. Open the hub from **Environment → Hub folder**,
then find the file or folder in the reported recovery folder. Each recovery
folder preserves the original paths relative to the hub. Move the item back to
its original location by hand after checking for a name conflict. If your hub
uses a custom tool storage directory, look for `trash/` there. Permanent
deletion with `rm` requires confirmation and leaves no copy in the trash.

![Three example projects and their permitted, prompted, and denied file paths inside the hub sandbox](docs/assets/sandbox-permissions.svg)

The hub is ordinary user data outside Git. Back it up yourself.

## Run capabilities

In the HUD, **New Project** opens the capability selector with a project-name
field. A dormant project's **Details** button opens the same selector with its
last saved choices; **Rename** there gives the project, and its folder in the
hub, a new name. Change the optional capabilities, then **Launch** saves the
selection and starts the run. A row's **Launch** button reuses the saved
choices directly. While a project runs, **Details**, on its row or in the
run's header, shows the selector with the run's tools and skills. The
selectable ones can be switched off and on there; a skill switched on loads
on demand. A change shows **Changed** on the Selectable box, **Update** sends
it to the run and saves it for the next launch, and **Cancel** drops it. The
agent takes the change at its next step and reads what changed with its
self-inspection tool, so tell it when you have added something. Relaunching keeps the project's memory while allowing a
different set of capabilities.

Filesystem, PDF reading, stop, compactification, and the Robozium skill are
always included.
SafeScripts, user-approved shell commands, conversation analytics, and imported
capabilities are optional. With shell commands selected, the agent can propose any Bash command;
the run pauses on a prompt showing the exact command, and only a `yes` or `y`
reply runs it. Commands run inside the backend container with the hub as
working directory, not on your computer: they see the hub and the app's own
data, not your other files or programs. The container has everyday tools such
as git, curl, zip, jq, Python and LibreOffice. The agent is told to propose a
shell command only when no other tool can do the job, and to start each command
with a line saying what it does. New optional capabilities
start unchecked, and newly selected skills follow their declared loading mode.
Mock mode offers harmless **mock information** and **mock guidance** examples.

### Project identity

Each project keeps a UUID in `.robozium/project.json` inside its folder.
The ID survives renaming. Creating another project under the old name
assigns a new ID. Existing projects get an ID on launch, rename or analytics
discovery. When copying a folder as a new project, leave its project ID file
behind. Duplicate IDs in a hub are reported during analytics discovery.

### Conversation analytics

In live mode, the Librarian automatically updates the shared SQLite database
at `tool-data/conversation_analytics/conversations.sqlite3` in the hub. Project
file tools can read it. Each cycle checks the current project's logs, including
earlier runs. This works with the optional `conversation_analytics` capability
turned off.

Rows with `status = 'running'` and `interrupted = 0` are provisional. The
Librarian refreshes them as the conversation grows. Its final sweep normally
collects the orchestrator's last events. The Librarian's own last events
and any updates missed during cancellation or shutdown can wait until the
project next runs. After a crash, the next sync marks a stable running log
without an activity marker as interrupted. Finalized conversations are immutable.

For a **manual backfill and rebuild**, open **Details**, enable
`conversation_analytics`, and launch the project or update its running agent.
Ask “Update the conversation database and tell me what changed.” The
`update_conversation_analytics` tool collects finished logs across the hub,
including dormant and archived projects. It skips active logs, reports
conflicting versions and rebuilds all derived tables from the archive in one
transaction. It returns import counts, totals and any issues.
A dormant project's provisional rows can persist indefinitely
until a backfill or another launch.

After syncing, the Librarian generates snapshots, consolidates memory and
keeps the newest 2,000 JSON logs, 100 snapshots and 10 memory files per project.
SQLite history has no retention limit. If a sync fails, maintenance continues
and the next cycle retries surviving files. Retention can remove a log
before its final version reaches SQLite.

The three `raw_*` tables persist across rebuilds. `raw_conversations` preserves
log bytes, including unsupported logs and unreadable headers.
`raw_conversation_metadata` indexes readable v6 headers. `raw_projects` keeps
each project's last observed name and archive flag, even after folder removal.
A rebuild recreates every `dim_*` and `fact_*` table from these three tables.
A malformed replacement leaves the previous valid version intact. Rebuilding
reports inconsistent references and excludes those conversations from derived results.

Join `dim_conversation` to `dim_project` using `project_id` for the latest observed
name and archive flag. The name at launch is in `raw_conversation_metadata.project`.
The earliest recorded conversation is `first_conversation_at`. `dim_agent` uses
the recorded agent name, launch type and family.

Each invocation is identified by `(conversation_id, tool_call_id)`. Only system
messages, independent errors, startup context and automatic skill banners can
omit the invocation ID. Errors raised by a tool keep their link. An automatically
loaded skill's result also needs a link. `fact_messages.message_kind` preserves
explicit kinds and otherwise classifies the message using its role, caller and
recorded prompt outcome. Use `human_reply` to count confirmed replies. Tool
arguments remain in the assistant message's `content` JSON. Check
`fact_tool_calls` for actual execution.

`dim_tool` groups calls by name and type. To read only messages produced by
chained tools, filter on `passive`.

```sql
SELECT m.*, t.name, t.tool_type
FROM fact_messages m
JOIN fact_tool_calls c USING (conversation_id, tool_call_id)
JOIN dim_tool t USING (tool_id)
WHERE t.tool_type = 'passive';
```

Use `active` for directly callable tools or `default` for scheduled tools.
Assistant actions belong to the default `prompt_llm` call that produced them.
Their `action` field names the requested tool. Every invocation must record a
name and one of these three types.

For model calls, replace `fact_messages` with `fact_llm_calls` in the query.
Each call links to its producing invocation and a model identified by endpoint
and name. Retries count toward the same call. Informational notices are
excluded. `observed_llm_calls` counts calls per tool name and type.

#### Evaluating LLM outputs

Ask the project agent “Compare DeepSeek and GLM weekly.”
and follow up with “Show that by day.” The on-demand `evaluations` skill reads
the Librarian's latest hub-wide data. Specify a project to narrow the scope.
The weekly comparison uses one saved result for grouped error-rate columns
and lines for median latency (ms) and median streaming speed (tokens/s).
Ask for the mean or nearest-rank P95 to change the timing summaries.
Charts with no usable measurements are omitted.

The agent answers simple questions directly and can show inline bar charts or
time-series charts, grouped by model, endpoint, project or tool. Charts adapt
to the HUD theme and available space. Hover over a chart or focus it and use
the arrow keys to inspect values. Click to expand it, use **Export PNG** to
save the chart in the current theme and press Escape to return.
Switch between vertical columns and horizontal bars in the expanded chart.
For additive parts, choose grouped, stacked or 100% stacked bars. These controls
use the saved data. They leave the original chart unchanged.

Select a completed agent reply and choose **Export PDF** beside **Copy agent
output** to save the full reply, including charts, tables and images. This
works for messages in history too. The PDF uses a white A4 layout in both
themes. Missing charts and images are marked unavailable, including images
that time out during export.

For example, to compare weekly outcomes in `plot_evaluations`, select one row
per week, model and outcome with a count. Set `x="week"`, `y="calls"`,
`hue="model_name"`, `segment="outcome"`, `orientation="vertical"` and
`bar_mode="stacked"`. Use `bar_mode="percent"` for shares within each model.
For any metric, include its sample count as `<y>_n` to show it during inspection.

Use a short title and axis labels. Set `caption` to explain the measurement,
aggregation and any gaps. The caption appears below the chart and in PNGs.
Each chart saves the caption, query time (`queried_at`), labels and values
in a `.chart.json` file under the current project's `evaluations/` folder.
Keep the file there to revisit the chart in message history. Regenerate
older charts with a new query to use the current format.

Ask to see or explain saved charts in a later conversation. The agent can
reuse their paths or use `revise_evaluation_chart` to save a new copy with
different labels, caption or bar layout. Revisions keep the measurements and
query time. A refresh or a change from weekly to daily requires a new query.
Ask for SQL, a detailed table or a different chart of the latest result in
the same run.

Call `query_evaluations` without `value` to list available tables, views and
columns in `sources`. Pass one SQLite `SELECT` in `value` to get a `result_id`,
columns, row count and preview. Unknown arguments, including `sql`, trigger
a validation error so the agent can correct its call. Discovery and errors
preserve the last successful result.

Only published [SQL definitions](src/robozium/analytics/database/sql)
that match the archive are available.
Set table and view names in [relations.py](src/robozium/analytics/database/relations.py).
The tool and skill discover the published names automatically.

The model output view returns one row per response, including empty and
rejected responses. Each automatic correction produces another row. Failed
and incomplete provider calls remain in `fact_llm_calls`. The next analytics
sync adds the view to existing databases. It reads current facts on each query,
including provisional conversations. A manual rebuild replaces its definition.

| Columns | SQLite type | Meaning |
|---|---|---|
| `conversation_id`, `project_name` | TEXT | Conversation and latest observed project name |
| `agent_name`, `agent_type`, `agent_family` | TEXT | Agent identity recorded at launch |
| `conversation_started_at`, `created_at` | TEXT | ISO 8601 start times of the conversation and model request, respectively |
| `endpoint`, `model_name` | TEXT | Provider endpoint and model used for this response |
| `tool_name`, `tool_type` | TEXT | Tool that invoked the model |
| `action` | TEXT | Tool requested by an accepted assistant action, otherwise NULL |
| `token_input`, `token_output`, `reasoning_tokens` | INTEGER | Provider-reported token counts |
| `duration_ms` | INTEGER | Elapsed request time including provider retries |
| `tokens_per_second` | REAL | Output tokens divided by elapsed seconds, NULL for zero duration |
| `first_content_ms`, `last_content_ms` | INTEGER | Arrival of the successful stream's first and last content, measured from request start including retries |
| `stream_duration_ms` | INTEGER | Last content time minus first content time |
| `visible_tokens` | INTEGER | Completion tokens excluding reported reasoning tokens on supported endpoints |
| `stream_tokens_per_second` | REAL | Estimated streaming speed, (visible tokens − 1) × 1000 / stream duration in ms |
| `stream_ms_per_token` | REAL | Stream duration in ms / (visible tokens − 1) |
| `finish_reason` | TEXT | Provider's reason for ending generation |
| `provider_retries` | INTEGER | Retries within this request |
| `reprompts` | INTEGER | Earlier rejected outputs in the same default `prompt_llm` invocation |
| `output_rejected` | INTEGER | 1 for a validation error, 0 for an accepted action, NULL for an unknown outcome |

Call duration runs from request start to completion. Latency ends at first
visible content. Output throughput counts all output tokens per second of call
duration. For the visible-token rate use `visible_tokens * 1000.0 / nullif(duration_ms, 0)`.
Streaming speed measures only the interval between first and last content.

The next analytics sync upgrades the previous archive transactionally. Existing
facts and raw logs stay intact. Historical calls without content timestamps have
no latency or streaming speed. A single chunk can contain many tokens, so speed
is an estimate. It needs a positive stream duration and at least two visible
tokens. The view uses [OpenRouter's reported reasoning breakdown](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)
and leaves visible counts and speed NULL for missing or inconsistent breakdowns
and unsupported endpoints.

Missing token counts, timing and finish reasons are NULL. Only the default
`prompt_llm` tool has action validation, so other tools have NULL for
`action`, `reprompts` and `output_rejected`. A later tool execution failure
does not change an accepted action's outcome.

Error rate counts every rejected output, including corrections, divided by
all validated outputs. Four errors followed by one success give 80%.
Use `reprompts` for diagnostics. Weeks begin on Monday in UTC.
For related charts, select all metrics in one query and reuse its `result_id`.
Replace `{outputs}` with the double-quoted model output source from discovery.

```sql
SELECT date(created_at, '-6 days', 'weekday 1') AS week, model_name,
       count(output_rejected) AS validated, sum(output_rejected) AS rejected,
       round(100.0 * sum(output_rejected) / nullif(count(output_rejected), 0), 2) AS error_pct
FROM {outputs}
GROUP BY week, model_name
ORDER BY week, model_name;
```

<details>
<summary>Conversation analytics relationships</summary>

```mermaid
erDiagram
    raw_conversations ||--o| raw_conversation_metadata : raw_id
    raw_projects ||--o{ raw_conversation_metadata : project_id
    raw_projects ||--|| dim_project : project_id
    raw_conversation_metadata ||--o| dim_conversation : conversation_id
    dim_project ||--o{ dim_conversation : project_id
    dim_agent ||--o{ dim_conversation : agent_id
    dim_conversation ||--o{ fact_tool_calls : conversation_id
    dim_tool ||--o{ fact_tool_calls : tool_id
    dim_conversation ||--o{ fact_messages : conversation_id
    fact_tool_calls |o--o{ fact_messages : "conversation_id, tool_call_id"
    dim_conversation ||--o{ fact_llm_calls : conversation_id
    fact_tool_calls ||--o{ fact_llm_calls : "conversation_id, tool_call_id"
    dim_model ||--o{ fact_llm_calls : model_id
```

</details>

## Private capabilities

In **Environment**, drop a folder of tools and skills on the import row, or
select **Browse folder**. Its root must contain `robozium.json`, which lists
what to import:

```json
{
  "version": "1.0.0",
  "requires_roboz": ">=0.37.3,<0.38",
  "tools": ["tools/search"],
  "skills": ["skills/email"],
  "env": ["skills/email/.env.example"]
}
```

Declare the package version and a tested Python version specifier for RoboZ in
`requires_roboz`. Robozium checks both before importing or starting a saved copy.
Unversioned or incompatible imports stay disabled until you replace them in **Environment**.

Each `tools` or `skills` path is a self-contained Python package inside the
folder: it may import only its own modules and its requirements. `env` lists
optional example settings files. Only these paths are read and uploaded, without
hidden entries such as `.venv` or `.git` and without `__pycache__`, so the folder
can be a whole checkout, virtual environment included. Avoid symbolic links to folders: the app reads each
folder once, so of two paths to the same folder only the first is uploaded,
and the folder a link points to is copied in even when it is outside the
imported folder. A listed file that is not uploaded refuses the import, but a
file missing deeper inside a package only fails when the package loads. A
package declares its dependencies in its own `requirements.txt`; pin exact
versions to get the environment it was tested with, since Robozium installs
them in its own environment.
Robozium validates the folder, copies it to
`~/.config/Robozium/<mode>/local/imports/<folder-name>/`, and shows the
discovered capabilities and example settings. The source folder is not linked.
Restart to activate the copy, then select its tools or skills when launching a
project.

The app discovers each listed package's exported RoboZ `Capability` instances,
and subclasses that take no constructor arguments. `__all__` limits the exports
when present. A package listed under `tools` must export only tools, and one
under `skills` only skills. Folders above a listed package are never executed. Discovery doesn't run capability builders or tools, and importing
never loads a package's `.env`. Requirements are resolved against the pinned
application dependencies before the code is imported. Incompatible dependencies,
invalid exports or duplicate capability names are rejected.

An imported folder that fails to load at startup, for example an old folder
without `robozium.json`, code that raises, or a capability named like a
built-in after an update, is skipped and marked **Not loaded** with the
reason. Other imports still start. If loading freezes or exits, the desktop
retries once with imports off for that session. Open **Environment** to replace
the failing folder and restart. Packages in `local/tools/` and `local/skills/` are not
imports: a broken one still stops startup.

To update an import, select **Remove** next to it, import the new version,
then restart. Removing deletes only the copy; its saved settings remain.
Imported code runs as part of the application, so import only trusted packages.
[Robozify](https://github.com/Tachion-Oy/robozify) offers email, timesheets and web research.

## Host scripts

The SafeScripts capability runs trusted `.sh` files from the hub's
`readonly/safe-scripts/` as your user, with the hub as working directory. In
live mode on Linux the app starts this host service before the backend and
stops it afterwards. It needs [uv](https://docs.astral.sh/uv/) on `PATH` or in
`~/.local/bin`. The backend reaches it through a private Unix socket and cannot
write to the script folder. Ask the agent to call `run_shell_script` without a
script name to list the scripts. **Dependencies** shows whether the service is
running and why it is not.

## Configuration

[hub.config.py](hub.config.py) contains the application choices:

| Configuration | Purpose |
| --- | --- |
| `NAME`, `SANDBOX` | Application name, hub layout, and persistence folders. |
| `MODELS`, `DEFAULT_MODEL` | Models offered in the HUD and the initial selection. |
| `MEMORY_ENDPOINT` | The librarian's model, independent of the project model. |
| `SUBAGENTS` | Specialist agent definitions. |
| `TRANSCRIPTION_ENDPOINT` | Groq Whisper speech-to-text by default; `None` disables transcription. |
| `ADDITIONAL_DEPENDENCIES`, `DEPENDENCY_HEALTH` | Extra monitored resources and health-check timing. |
| `ATTACHMENTS` | Limits for files attached to replies. |
| `LOGGING` | Technical log location. |

Configuration is executable Python tracked by Git, and the installed app uses
the copy it was built with. To change it, edit it in a checkout and run or
package the app from there.

For a custom `SANDBOX`, anchor relative roots to `Path(__file__).parent` in
the configuration file. Use `sandbox.copy(root=...)` to change roots and
`sandbox.for_project(slug)` to access the project's resolved `logs`,
`snapshots` and `memory` paths. Robozium keeps all three inside the project.

## Development and contributions

Bug reports, fixes, examples, and documentation improvements are welcome. Small
fixes may go directly to a PR; substantive changes need an approved issue first.
Read [Contributing](CONTRIBUTING.md) for setup, proposal approval, and the PR
flow.

To run the app from a checkout, install Podman (`sudo apt install podman uidmap
catatonit`), Node.js 22.18 or newer, and npm, then run:

```sh
npm --prefix desktop ci
npm --prefix desktop start -- --mock
```

The [desktop README](desktop/README.md) covers live mode, packaging and
diagnostics. See [Code style](docs/code-style.md),
[Testing](docs/testing.md), and [Testing practices](docs/testing-practices.md)
for checks. Full E2E must pass in CI before merging.

## Module map

| Location | Provides |
| --- | --- |
| `desktop/src` | Electron main process, preload bridge, and backend lifecycle. |
| `desktop/renderer` | React HUD. |
| `desktop/packaging` | Debian package and signed apt repository tooling. |
| `src/robozium/hub` | Configuration loading, project paths, local capabilities, and deployment bindings. |
| `src/robozium/api` | HTTP routes, runs, prompts, SSE events, credentials, and dependency health. |
| `src/robozium/mock` | Scripted agent and model behavior for demos and tests. |
| `src/robozium/model_catalogue` | Provider model catalogue offered in the HUD. |
| `hub.config.py`, `desktop/Dockerfile`, `desktop/src/backend-layout.json` | Application choices and the backend container. |
| `tests`, `desktop/tests`, `scripts` | Backend checks, desktop suites, and helpers. |

## Troubleshooting

For provider failures, open **Dependencies** in the HUD and select **Check
Now**. Failed dependencies show their error and cause. **Copy diagnostic**
copies the dependency ID, check time, reason, and safe connection details to
share with a coding agent. Backend logs are in
`~/.config/Robozium/<mode>/.runtime/logs/`; see the
[desktop README](desktop/README.md) for container diagnostics.

Each project's `conversation_logs/` stores tool and model lifecycle events,
including successful calls, retries, and failures. The Librarian's log omits
its chat messages. Other agents' logs contain conversation text, so treat
them as private project data.

Report bugs with the version, mode, operating system, and sanitized logs in an
[issue](https://github.com/Tachion-Oy/robozium/issues). Report vulnerabilities
privately through [Security](SECURITY.md).

## License and credits

Robozium is licensed under the [Apache License 2.0](LICENSE).

Brand lettering uses Pirulen artwork by Raymond Larabie
([usage terms](https://typodermicfonts.com/license/)). The HUD status mark uses
Anurati A. Third-party assets retain their respective usage terms.
