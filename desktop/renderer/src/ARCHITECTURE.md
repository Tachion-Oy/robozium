# Desktop renderer architecture

The renderer is a React application that talks to the Python API over HTTP and
SSE. State lives in **owners**: hooks that hold one domain's data and request
lifetimes. Components render props and call owner operations. Update this file
whenever an owner or a dependency rule changes.

## Folders

Rendered `.tsx` components and their CSS live under `ui/`, grouped by feature.
TypeScript hooks, contracts and state live in the matching folders outside `ui/`.

| Folder | Responsibility |
| --- | --- |
| `ui/` | All rendered components and CSS: app composition, backend startup, the HUD frame, the overview and capability selector, and the run view. |
| `app/` | The navigation reducer (selected screen and selector draft), and which screen and view menu entries the HUD shows for them. |
| `backend/` | IPC connection discovery and HTTP readiness hooks, and when the startup screen covers the app. |
| `projects/` | Project requests and validation, the overview rows (query) and this app's cancel and delete requests (mutations), and the launch command. |
| `capabilities/` | Capability catalogue and saved-selection requests, the selector's reads, and selection resolution. |
| `models/` | Model requests and validation, and the acknowledged backend selection. |
| `run/` | Run contracts, requests, payload decoding and live updates. |
| `session/` | The displayed run's subscription lifetime, the one reducer for its run data and HUD state, and the notices live updates raise. |
| `hud/` | Message projection, history, display selection, the working indicator's thinking lines and layout logic. |
| `dependencies/` | Dependency monitor records and Check Now requests and validation, and the view's owner. |
| `environment/` | Saved settings and secrets requests and validation, the files an import folder's catalog names, the screen's owner and its editor state. |
| `credentials/` | Secrets status, the unlock request and password prompt, and the locked-secrets notice. |
| `attachments/` | Image and PDF staging requests for a run's next reply, and the reply's attachment queue. |
| `dictation/` | Microphone recording, the audio level, and transcription requests. |
| `charts/` | Evaluation chart file validation and grouped loading for HUD messages. |
| `links/` | Opening agent links through the desktop bridge, and reporting failures. |
| `feedback/` | Notifications any owner can raise. |
| `theme/` | The document theme and saving it through the bridge. |
| `zoom/` | Stepping the window zoom through the bridge, and which way it can still move. |
| `api/` | Shared HTTP/SSE transport, request deadlines, client lifetimes and React request state. |

## Owners

| Owner | Holds | Requests |
| --- | --- | --- |
| `models/useModels` | Confirmed model selection | Catalogue read, selection write |
| `projects/useProjectQuery` | Project rows and the first-load error; shows the rows with the pending writes App passes in (mutations and the opening launch) | Listing poll while visible, again after each write |
| `projects/useProjectMutations` | This app's cancel and delete requests per project, shared by the rows and the HUD: requesting, then settling until a listing confirms them; one pending launch and the project it opens | Cancel, delete; create project, read and save capabilities, create run |
| `capabilities/useCapabilities` | The open selector's catalogue and saved choices | Catalogue and selection reads |
| `session/useRunSession` | The displayed run (`RunSession`: its run data and display), its scope, which ends on open, close, retry, a new client or unmount, and the tick App sends every 5 seconds for the thinking lines; a second, silent instance holds the run the message log shows when the user chose another there | Stream and snapshot polling (`run/run-updates`) |
| `session/useRunMutations` | One in-flight reply and one interruption of the displayed run, bound to the session scope; an accepted interruption stays pending until a snapshot shows a prompt or a stopped run | Reply, interrupt |
| `dictation/useDictation` | Recording stops after five minutes or when the run editor or window is hidden. Transcription can finish across views for the same live run. App appends the result to that run’s draft. | Transcribe |
| `attachments/useReplyAttachments` | The displayed run's staged reply files, from selection to acceptance; one queue orders uploads, removal, clearing and the reply that sends them, and a reopened run restores them from the backend | List, upload, delete |
| `environment/useEnvironmentDraft` | The saved settings, polled while the screen is visible, with this app's unsaved edits and the open editor on top; App passes it each write's outcome | Read |
| `environment/useEnvironmentMutations` | One write to the saved settings at a time, and whether a restart is needed | Save, import, remove, key file, reset |
| `dependencies/useDependencies` | The monitor's records with the desktop's host-service states, loading and load failure, and one Check Now at a time | Records and host services (IPC) read when the view opens, check |
| `credentials/useCredentials` | The backend's secrets status (available, locked), whether first-start setup or a restart is required (each locks the HUD: setup on the guide and Environment, a pending restart on Environment), and the open password prompt | Status read, unlock |
| `charts/useCharts` | A group of saved charts with consistent series colors | Hub files for the chart paragraph, cancelled on unmount |
| `feedback/notices` | Notifications and their pause/dismiss lifetimes | None |
| `theme/theme` | The document's theme, applied before first render from the bridge's saved value | Save through `setTheme` (IPC) |
| `zoom/useZoom` | Whether the zoom can move in or out; main owns the factor and resets it to 100% on every start | Read on each window resize and step through `getZoom`/`zoom` (IPC) |

`ui/app/App.tsx` composes the owners and keeps navigation (`app/hud-navigation`:
the selected screen and the selector's draft, which any screen choice
drops, changed only through its events), the reply draft and whether it is queued, divider layout and focus. Send only queues the draft; App sends a queued draft through `useRunMutations.reply` as soon as the run can take a reply, before the next paint, so a reply to a waiting agent is never drawn as queued. `ui/backend/BackendStartup` renders App only once startup has found the
backend, so every owner receives a client. Owners do not import each other; App passes results between them, as when
a launch hands its new run to `useRunSession.open`, the HUD's Cancel uses
`useProjectMutations.cancel`, or the listing marks rows with pending writes. A run that ends or goes missing
leaves Current Runs for the overview: `visibleScreen` in `app/hud-navigation`
decides the screen shown from the selected one, the run and the two locks, and
components take that screen instead of flags derived from it.

```mermaid
flowchart LR
  App["ui/app/App"] --> Models["useModels"]
  App --> Query["useProjectQuery"]
  App --> Mutations["useProjectMutations"]
  Mutations -- "pending, revision, opening" --> App
  App --> Capabilities["useCapabilities"]
  App --> Session["useRunSession"]
  App --> RunMutations["useRunMutations"]
  RunMutations -- "scope, acknowledge" --> Session
  RunMutations --> RunApi
  App --> ReplyAttachments["useReplyAttachments"] --> AttachmentsApi["attachments-api"]
  App -- "attachment queue" --> RunMutations
  Mutations -- "run id" --> App
  Mutations --> ProjectsApi["projects-api"]
  Mutations --> CapabilitiesApi["capabilities-api"]
  Mutations --> RunApi["run-api"]
  Mutations --> Notices["feedback/notices"]
  Session --> Updates["run-updates"] --> RunApi
  Session --> Reducer["session-reducer"] --> HudDisplay["hud-display"]
  Reducer --> HudHistory["hud-history"]
  Query --> ProjectsApi
  Mutations --> ProjectsApi
  Mutations --> Notices
  Capabilities --> CapabilitiesApi
  Models --> ModelsApi["models-api"]
  App --> Dependencies["useDependencies"] --> DependenciesApi["dependencies-api"]
  Dependencies --> Notices
```

## Rules

- **Direction.** `ui/` imports owners; owners and feature modules never import
  `ui/`. Shared `api/` imports no feature module. `run/` imports
  neither `session/` nor `hud/`. `session-reducer` is the only writer of the
  displayed run's state; `hud/` computes from that state and changes nothing.
- **Names.** A variable holding an owner is named after its hook:
  `useProjectQuery` → `projectQuery`, `useEnvironmentDraft` →
  `environmentDraft`. Where an owner is split, the reads keep the area's name
  (`…Query`, `…Session`, `…Draft`) and the writes are `…Mutations`.
- **Contracts.** Exported functions and hooks declare their return types, using
  named interfaces for structured results (`docs/code-style.md`).
- **Endpoints.** Feature API modules own endpoint paths and payload validation.
  Reducers do no I/O.
- **Request lifetimes.** Every request runs under an `AbortSignal` owned by the
  hook that started it and a deadline from `api/request.ts`. A client change or
  unmount aborts it, and late results are ignored. `withDeadline` also ends the
  operation's signal when it settles, so parallel reads cannot outlive a failure.
- **Reconnection.** Reads recover by themselves: `run/run-updates` reconnects a
  closed or failed stream with backoff and keeps polling through failures that
  `api/retry` classes as transient (timeouts, lost connections, 408/425/429/499
  and 5xx). Other failures end the watch with an error and Retry output.
- **Writes.** A write is sent once per user action and never repeated
  automatically. After a failure, the owner reads again instead. Multi-step
  commands report each completed write (such as a created project) so that
  trying again does not repeat it.
- **Errors.** Owners raise `showErrorToast` or `showNotificationToast` from
  `feedback/notices`; `ui/feedback/ToastViewport` renders the toasts
  without inline styles. The store owns tone, replacement, dismissal and hover
  timing. A problem or status that lasts until it is resolved, such as a lost
  connection, a failed read, a required restart or a confirmation, is rendered
  as `<Toast>` (`ui/feedback/Toast`) under its condition, like any element. It
  shows while rendered, updates in place as its props change, and carries
  actions such as Retry beside Dismiss. A dismissed toast stays hidden until its
  content changes or it is rendered again. It takes no space, so no notice
  moves the layout. The
  viewport sits in `BackendStartup`, above the startup screen and the HUD.

## The message log

The desktop shows the message log only occasionally, so it keeps no log state:
`session-reducer` already retains every durable event of the displayed run, and the
HUD keeps only its own projection. The log shows the HUD's run until the user
picks another live run in the log's own selector; App then opens that run in a
second `useRunSession` that raises no notices, and closes it when a run is opened
or launched, which the log follows again. The log is a pure selector over those events,
computed only while the log pane is mounted:

- `log/run-log` `selectLogItems` maps run records to log rows:
  messages with parsed content, consecutive script output of one tool as one row
  titled with that tool's name (a provider retry or a hidden message does not
  split it), and lifecycle banners. A message
  whose truncation removes it at threshold 0 never reaches the agent and gets no
  row. Neither does a question's record (`UserMessageKind.Prompt`): the backend
  writes it for the HUD's history, and a question the agent asked is already
  a row, its `prompt_user` call. `run-payloads` keeps the lifecycle kind, agent,
  status and banner fields and that hidden flag for it.
- Main owns whether the pane is open (`src/message-log-window`), because
  opening it grows the window to fit both panes and closing it restores the
  earlier size unless the user resized meanwhile. `log/useMessageLog` reads and
  changes that state through the `getMessageLog`/`setMessageLog` preload
  operations, so it survives renderer reloads.
- `ui/log/MessageLog` memoizes the selector over the shown run's events and
  renders them with `TerminalStream`, or the placeholder log when that run is
  not live. Its bottom row carries the run selector (`HudRunSelector`'s log
  variant) beside the pages, and at the right end the shown run's context use:
  the estimated tokens of the main agent's conversation, the window of the
  run's model and the percentage, as the last run snapshot reported them.
