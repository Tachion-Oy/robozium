# Historical evaluation recovery

This is a one-time tool for the reviewed v3–v6 exports. Keep these branches
separate from the production application. Work locally with trusted inputs.
The logs and the resulting Hub contain private conversation content.

Run from the checkout with Python 3.13 and the locked dependencies.
Supply the absolute path of the original Hub recorded by Trash, the
freedesktop Trash directory, each complete Hub copy and each SQLite export.

```sh
uv run python -m scripts.recovery \
  --hub "$ORIGINAL_HUB" --output "$NEW_HUB" --trash "$TRASH" \
  --copy "$HUB_COPY" --dump "$SQLITE_EXPORT"
```

Repeat `--copy` and `--dump` for additional sources. Choose a new sibling
directory outside the inputs. The original Hub supplies a read-only SQLite
snapshot and the identity of trashed month folders. The snapshot can
include active conversations. The converter does not ingest live log files.

The converter retains original blobs and indexes converted copies. It
preserves existing usable v6 conversations. A recorded project ID must
agree with the project mapping. Older files use the known folder names.
An identical copy under a retired name can reuse the project established
by the original month folder.

Invocation IDs derive from the conversation and event IDs. Where the old
logger omitted successful tool events, the recorded result identifies the
tool. Request starts estimated from completion timestamps and durations,
provider refusals, omitted message IDs and both digests are recorded in
`recovery.jsonl` beside the archive. Keep the report private.

A failure can leave an empty destination. Retry with a fresh name.
Compare reported counts and the manifest against the source inventory.
Select the new directory in **Environment → Hub folder** to run evaluations
from a new project. Keep the original raw logs outside this Hub's project
tree to avoid importing two versions of the same conversation.

## Stage selected history for the current Hub

Quit Robozium and check that its backend has stopped. Use a fresh private
sibling directory on the same filesystem as the current Hub.

```sh
umask 077
uv run python -m scripts.recovery.migrate \
  --hub "$ORIGINAL_HUB" --recovery "$NEW_HUB" --work "$WORK"
```

This leaves both Hubs untouched. `original` contains the offline database
backup. `candidate` contains a rebuilt database and the minimum project
inputs for testing sync. Only conversations in the recovery manifest are
copied from the standalone archive. Check the counts and `backup.json`
before installing. A failed run can leave an incomplete work directory.

Keep Robozium stopped. Recheck all hashes and current project inputs.
Move only the listed originals to the corresponding paths under `original`.
Atomically replace only the analytics database with the candidate. Keep
the backup. If verification fails, restore the database from a copy of the
backup and return the logs to their original paths before reopening.
