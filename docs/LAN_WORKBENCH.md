# LAN web workbench

The LAN application uses Studio's hash router for devices, recording, batch playback and shared review. The review service still owns claims, review revisions, training evidence and manifests. The device gateway retains control authority.

## Capture and review

- Open `/#/data-review?view=home` for the overview. Older LAN bookmarks to `/review-workbench/` and `/review-workbench/shared.html` redirect into Studio. Both `tab=database` and `view=database` resolve to the catalog.
- The device workspace links to its recorder through `/#/capture-workbench?target=...`. The recorder selection is scoped to the tab. An unknown target requires manual selection. Navigating to capture never starts a recording.
- Open **采集批次** for recorder inventory, Thor playback, ckw initial review and shared dataset checks. LAN Thor playback is read-only. Browser history can be exported. ckw initial reviews remain keyed by episode and save time in the existing recorder database.
- `GET /_studio-lan/capture-batches` returns the latest scan of local snapshots and the intake catalog. A unique match requires the same source episode IDs, frame counts, and both cameras' relative file paths and exact start and end times. Renaming a parent directory is supported. Missing, ambiguous, malformed or partial matches provide no shared task link. An index match only suggests a destination. It does not verify media bytes, copy decisions, create tasks or grant training approval.
- A manager can use **批次派发** to plan work on the selected shared dataset. The task pool only contains tasks available to the current reviewer. An explicit dataset ID that has disappeared must be resolved in **数据总库**. No alternative dataset is selected implicitly for that link.
- The LAN frontend calls `/review-workbench/api/shared-qc/` on the same origin, including media and downloads. The dedicated loopback review UI remains available to local operators. Keep the LAN launcher script, frontend assets and bridge from the same release. Restore the previous release as a unit for rollback. No database migration is needed.

## Registration and review progress

The LAN lifespan task polls every 30 seconds. It reads finalized ckw files, configured recorder episode lists, Thor conversion snapshots and the shared intake catalog. A legacy recorder may supply a saved list through its status endpoint. The scan issues no device commands. An unavailable recorder is displayed separately from a successful read of an empty list.

Studio writes only metadata to `STUDIO_LAN_STATE/capture-registry.sqlite3`. The `active` table points at the current versions. The append-only `registration` table retains earlier observations across disconnects. Repeated identical scans reuse the same versions. Restrict the state directory to the service account. Back up the file while stopped if the observation history must be retained.

- Native episode IDs are scoped by recorder. ckw binds the episode index to the save timestamp and checks the number of stored observations. A reusable v1 position within a named recording is provisional and cannot inherit a verdict. Missing identities, duplicate slots and excluded records do not enter the active batch list.
- The shared index has separate keys for source batches, source episodes and review groups. A source batch can be split by task. The group revision is computed over the ordered mapping between source identities, review positions and upstream fingerprints. The browser checks the supplied revision when opening a group and sends the current revision on edits.
- A shared-source scan checks unique identifiers, positive frame counts, fingerprint format, camera paths, file metadata and time spans. Invalid groups are withheld from dispatch. A failed scan suspends new work on the affected shared catalog until a successful scan. A successful index check only describes metadata. The intake service still owns media transfer, discovery and video duration checks.
- Initial decisions remain scoped to the source. Studio stores verdicts without notes in the registration history. Older browser annotations remain on that browser. Managers can create manual plans for shared sources. Verified archives enter the unassigned queue automatically when the archive worker is enabled. Managers handle dispatch and reconsideration. Their progress view counts the latest task version for each current fingerprint once, including pending approval and newly opened reviews. Reviewers retain their existing scoped view.

When embedding the shared handler in another service, pass the full catalog through `app.dataset_review.registration.catalog_groups` in its group callback. This propagates scan errors for `shared-source-v1`. Update the review service and the LAN app together. Rollback leaves the separate registration file unused and requires no edits to either review database.

## Verified capture archives

Run `python3 -m tools.archive_capture --baseline` once from the backend with recorders paused. Review the source list first. This records existing identities without transferring them or creating review work. Use `python3 -m tools.archive_capture` for scheduled passes. The deployment uses a user oneshot service and a timer that fires 60 seconds after each pass. File locking prevents overlapping runs. A missing baseline blocks transfer. A new source absent from the baseline stays pending.

The LAN and review processes both read `STUDIO_ARCHIVE_STATE`, a private directory outside the repository. Only the worker needs the following settings.

| Setting | Meaning |
|---|---|
| `STUDIO_REVIEW_DATABASE` | Existing shared review SQLite file |
| `STUDIO_LAN_STATE` | LAN snapshots and existing SSH credential files |
| `JCHENG_CKW_REVIEW_ROOT` | Finalized local SQLite episodes and optional initial annotations |
| `STUDIO_THOR_SOURCE`, `STUDIO_THOR_SSH_HOST` | Dedicated Thor dataset directory and SSH endpoint |
| `STUDIO_ARCHIVE_REMOTE`, `STUDIO_5090_SSH_HOST` | Dedicated absolute archive directory and SSH endpoint on 5090 |
| `STUDIO_LAN_FFMPEG` | Executable with ffprobe in the same directory |
| `STUDIO_ORIN_INBOX`, `STUDIO_AGX_INBOX` | Optional trusted local import directories |

Use Python 3.11 or newer, rsync, sshpass, SSH with pinned host keys, and FFmpeg with H.264 encoding. Restrict local state and credential access to the Studio service account. The local archive holds review clips and receipts. Keep it backed up alongside the review database. The 5090 archive holds raw copies, source manifests and per-file SHA-256 inventories. Only a complete, verified copy is renamed into place. Identical retries reuse the destination. A conflicting destination remains unchanged. The capacity check reserves 5 GiB. Originals are retained.

- ckw and the Orin inbox accept finalized `episode-NNNNNN.sqlite3` files. Hand or wrist JPEG samples, optional top images, timestamps, counts and decoded review frame counts are checked. A preview uses the average recorded frame rate. Consult the original database for timing and non-video sensor streams. The most recent ckw note and verdict are mirrored by exact index and save timestamp.
- Thor requires the recorder's completed conversion snapshot and a matching dataset directory. The worker reads only the named dataset and checks source and staging inventories, frame counts, both camera spans and decoded clips.
- The AGX inbox accepts an imported `studio_YYYYMMDD_HHMMSS_abcdefgh` directory ending in eight lowercase hex digits. Supply `head.mp4`, `left_wrist.mp4`, `right_wrist.mp4` and a final `completed.json` containing the matching episode_id, task, frames, phase completed and package_summary.result PASS. Publish the complete package atomically. Inbox support alone does not transfer remote device files.

New verified records receive an independent archive dataset ID. The worker creates one unassigned v1 task per episode and logs the change in one transaction. Retries skip every existing task version, including finished and reopened work. Assignment, human verdicts and training approval remain separate. The scanner-owned catalog stays untouched. Archived clips are served through the authenticated review media route with checksum and range checks.

To roll back, stop the archive timer and let any active transfer finish. Restore the previous LAN and review services together. Preserve the archive and review files for forward recovery. Older builds cannot resolve archive dataset IDs.

## Build

From `frontend`:

```bash
npm ci
npm run build
npx vite build --config vite.qc-preview.config.ts
cp dist/qc-preview/qc-preview.html dist/qc-preview/shared.html
```

Run the optional catalog sidecar from `backend`. Its catalog is an external JSON object with a `groups` array. Each group has an ID, a task, a scenario and episode records with a stable ID and fingerprint. Keep the catalog, database, recordings and evidence outside the checkout.

```bash
python -m tools.serve_shared_review \
  --assets ../frontend/dist/qc-preview \
  --catalog /path/to/catalog.json \
  --database /path/to/shared-review.sqlite3
```

The sidecar listens on loopback. Apply subnet, Host and Origin checks before dispatching requests to `app.dataset_review.lan_bridge.serve_review`. Load `tools/studio/lan_navigation.js` synchronously in the Studio shell. The standalone sidecar still serves `shared.html` for direct loopback clients. An existing catalog service may mount `app.dataset_review.http.serve` in its loopback handler to keep its own intake and preview integration.

## Access and training export

Issue and revoke review access keys through the approved local manager session. The optional deployment-only `STUDIO_QC_LAN_ACCESS_ALIAS_FILE` points to a mode 0600 external JSON file containing `alias` and `access_key`. Set the latter to an issued key. The alias is accepted only when the request came through the same-origin LAN bridge. Keep this setting disabled on any shared or untrusted network. The configured alias grants the same review privileges as its backing account; it does not configure device or gateway authority.

Formal export requires an eligible review result and a current, fully qualified Learning report for the matching source fingerprint. Candidate lists record pending or failed evidence. Use the frame-evidence builder with the Learning environment if the deployment maintains pinned frame evidence.

## Desktop retirement

The default branch ships the browser frontend and web service. There is no desktop packaging or release job on this branch. The historical Ubuntu desktop wrapper and package builder are retired separately on the legacy packaging branch; their Git history is retained.

## Lab launcher

Build both frontend entry points in `frontend` with `npm ci`, `npm run build`,
and `npx vite build --config vite.qc-preview.config.ts`. From
`backend`, run `python -m app.lan` using the Studio virtual environment with the backend's `lan` extra installed. Supply
the backend token and device/capture configuration through the service's private
environment file. The launcher uses the built Studio frontend, the repository's
review bridge, and the existing loopback review service on port 4178.

- `STUDIO_LAN_HOST` is a comma-separated list of IPv4 addresses with ports.
  `STUDIO_LAN_SUBNET` sets the allowed client subnet. The local entry listens on
  `127.0.0.1` with `STUDIO_LAN_LOOPBACK_PORT` defaulting to `18806`.
- `STUDIO_LAN_STATE` holds Thor snapshots, registry, preview cache, migration
  marker and SSH credential files. Its default is `~/.config/jcheng/studio-lan`.
  Keep this directory outside the checkout. The service reads the original
  password files `thor-preview.sshpass` and `intake-5090.sshpass`, and uses
  strict SSH host key checking.
- `STUDIO_THOR_SSH_HOST` and `STUDIO_5090_SSH_HOST` identify the archive
  hosts as `user@host`. `STUDIO_THOR_SOURCE`, `STUDIO_5090_SOURCE`, and
  `STUDIO_THOR_REMOTE_REGISTRY` override their remote paths if necessary.
  `STUDIO_LAN_FFMPEG` overrides the local `ffmpeg` command.
- `STUDIO_INTAKE_CATALOG` points to the JSON catalog generated by the
  existing 5090 intake service. Dataset manifests, video and review database
  stay in their existing storage.

For a parallel check, choose unused LAN and loopback ports. The candidate can
use the same recording and review services for read-only checks. Confirm
`/api/devices`, the capture status API, `/catalog-intake-5090.json`,
`/_studio-lan/thor-datasets`, both camera previews for an existing batch, and
`/review-workbench/` before pointing the resident service at the candidate.
Keep the previous service configuration available for rollback.
