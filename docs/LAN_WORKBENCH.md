# LAN web workbench

The LAN application uses Studio's hash router for devices, recording, batch playback and shared review. The review service still owns claims, review revisions, training evidence and manifests. The device gateway retains control authority.

## Capture and review

- Open `/#/data-review?view=home` for the overview. Older LAN bookmarks to `/review-workbench/` and `/review-workbench/shared.html` redirect into Studio. Both `tab=database` and `view=database` resolve to the catalog.
- The device workspace links to its recorder through `/#/capture-workbench?target=...`. The recorder selection is scoped to the tab. An unknown target requires manual selection. Navigating to capture never starts a recording.
- Open **采集批次** for recorder inventory, Thor playback, ckw initial review and shared dataset checks. LAN Thor playback is read-only. Browser history can be exported. ckw initial reviews remain keyed by episode and save time in the existing recorder database.
- `GET /_studio-lan/capture-batches` returns the latest scan of local snapshots and the intake catalog. A unique match requires the same source episode IDs, frame counts, and both cameras' relative file paths and exact start and end times. Renaming a parent directory is supported. Missing, ambiguous, malformed or partial matches provide no shared task link. An index match only suggests a destination. It does not verify media bytes, copy decisions, create tasks or grant training approval.
- A manager can use **批次派发** to plan work on the selected shared dataset. The task pool only contains tasks available to the current reviewer. An explicit dataset ID that has disappeared must be resolved in **数据总库**. No alternative dataset is selected implicitly for that link.
- The LAN frontend calls `/review-workbench/api/shared-qc/` on the same origin, including media and downloads. In a unified deployment the sidecar serves the review API. Browser bookmarks open the authenticated Studio application. Keep the LAN launcher script, frontend assets and bridge from the same release. Restore the previous release as a unit for rollback. No database migration is needed.

### Consolidating old entry points

For a pinned shared source, add `--studio-endpoint IP:PORT` to `lan_release.py activate`. Choose an existing LAN listener. This sends old loopback review and Studio pages to the same login and workspace. The local review API remains available for operator recovery. Use **数据来源与交付** for scanner status and **账号管理** for account administration. Other LAN listeners use the same shell and keep their own origin for cookies.

If the host also runs the legacy ArmPi watchdog, add `--redirect-watchdog`. Stop that user service along with Studio during the switch. The drop-in changes only its frontend directory to a small redirect page. Device APIs and the watchdog health check stay local. Restore the same backup, reload the user service manager and restart the affected services to roll back.

Review links use `/#/data-review?view=pool&dataset=DATASET&revision=REVISION&task=ID`. Opening a link checks the signed-in account, dataset, revision and visible task list before requesting evidence. Legacy capture links keep their recorder target. Local ckw links include the episode index and save time. The `batch=task-f` link opens a local snapshot file picker for managers and never registers that file as a shared dataset.

## Registration and review progress

The LAN lifespan task polls every 30 seconds. It reads finalized ckw files, configured recorder episode lists, Thor conversion snapshots and the shared intake catalog. A legacy recorder may supply a saved list through its status endpoint. The scan issues no device commands. An unavailable recorder is displayed separately from a successful read of an empty list.

Studio writes only metadata to `STUDIO_LAN_STATE/capture-registry.sqlite3`. The `active` table points at the current versions. The append-only `registration` table retains earlier observations across disconnects. Repeated identical scans reuse the same versions. Restrict the state directory to the service account. Back up the file while stopped if the observation history must be retained.

- Native episode IDs are scoped by recorder. ckw binds the episode index to the save timestamp and checks the number of stored observations. A reusable v1 position within a named recording is provisional and cannot inherit a verdict. Missing identities, duplicate slots and excluded records do not enter the active batch list.
- The shared index has separate keys for source batches, source episodes and review groups. A source batch can be split by task. The group revision is computed over the ordered mapping between source identities, review positions and upstream fingerprints. The browser checks the supplied revision when opening a group and sends the current revision on edits.
- A shared-source scan checks unique identifiers, positive frame counts, fingerprint format, camera paths, file metadata and time spans. Invalid groups are withheld from dispatch. A failed scan suspends new work on the affected shared catalog until a successful scan. A successful index check only describes metadata. The shared scanner owns discovery and video duration checks. External import operators own any media transfer.
- Initial decisions remain scoped to the source. Studio stores verdicts without notes in the registration history. Older browser annotations remain on that browser. Managers can create manual plans for shared sources. Verified archives enter the unassigned queue automatically when the archive worker is enabled. Managers handle dispatch and reconsideration. Their progress view counts the latest task version for each current fingerprint once, including pending approval and newly opened reviews. Reviewers retain their existing scoped view.

When embedding the shared handler in another service, pass the full catalog through `app.dataset_review.registration.catalog_groups` in its group callback. This propagates scan errors for `shared-source-v1`. Update the review service and the LAN app together. Rollback leaves the separate registration file unused and requires no edits to either review database.

## Sites using one shared review source

Pass `--source-state STATE --ffmpeg FFMPEG --review-host HOST --review-root /absolute/path` to the release activator to pin the scanner identity on the LAN server, review sidecar and archive worker. Stop and disable the old archive timer before switching. Enable only `jcheng-studio-review-scan.timer` for catalog refresh. The current catalog is `catalog.json`. The former name `catalog-intake-5090.json` remains a read alias. Check `sourceHost`, `sourceRoot`, `catalogMode` and `scannedAt` to identify the actual source.

A pinned deployment reads only a recent, successful `shared-source-v1` scan. Unavailable, mismatched or expired indexes block dispatch. Always call `catalog_groups` on the full scan in the site adapter, including on errors. Serve camera previews only from that source. New originals stay on their recorders until an authorized import. Web recovery, periodic raw transfers and automatic task creation for independent archives are disabled. Existing originals, evidence and reviews remain in place.

### Review coverage audit

Run `/usr/bin/python3 -m app.review_intake.audit` from the release backend with the same pinned review host, root, source state, intake catalog, LAN database and frame evidence settings as the review service. Redirect stdout to a private local file. The command opens the existing SQLite database in read-only mode, counts work against current fingerprints, and emits a JSON snapshot without account keys or individual verdict notes. It makes no remote requests.

The audit rejects stale scans, invalid groups and cache fingerprints that do not match the catalog. For each dataset compare the review progress with `candidates` and `trainingEligible`. A missing or failed Learning report blocks training. `overlaps` reports identical scanner telemetry digests or matching state/action sequences, including the scanner's single-frame edge trims. Check both originals, camera frames and provenance before deciding which to keep. The audit does not remove data or issue training approvals.

### Request a handoff

1. Collectors or managers open **采集批次** and expand saved recordings. **申请入库** rechecks the recorder and records the source IDs and revision locally. Provisional IDs cannot be submitted. A collector sees their own requests and may withdraw a waiting request.
2. After a separate authorized import, a manager opens **数据来源与交付 → 入库核对**. Verify the external receipt against both endpoints and select the actual destination. Matching frame counts only narrow the choices. A multi-episode request requires an exact group with matching source indexes in order. A single recording may select a single episode within a larger group.
3. Confirmation pins the shared dataset, registration revision and mapped episode fingerprints. The application rechecks both sides. A source and destination can each have only one active association. Unlinking closes the association and retains its audit record and related work.
4. The manager plans work separately. The request tracks only its mapped episodes. The catalog counts the entire current group. Expired scans or changed versions suspend the corresponding links. Frame diagnostics and training evidence require their own checks.

`GET /_studio-lan/intake` lists authorized requests. POST actions are `request`, `withdraw`, `confirm` and `unlink`. The first mutation initializes two tables in the local review database. Neither a request nor a confirmation writes to the shared drive, issues a recorder command or creates tasks.

For a renamed Thor batch, use `build_review_evidence.py` with the original capture session in `--capture-session` and an independently produced inventory in `--shared-inventory`. The inventory records `host`, absolute `source` and the complete relative-path map `files` with `sha256`, `size` and `mtimeNs`. Build into a new directory. Check the native provenance, original file hashes, all video windows and versioned frame fingerprints before using `--frame-evidence` at activation. Configure both services with the same evidence path. Historical playback refuses a stale or ambiguous match. Diagnostics alone do not qualify training.

## Optional independent capture archives

Use this mode only on sites that explicitly operate a separate raw archive. Skip this section when using a pinned shared source.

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

Site-specific batch names, routing tables, notes and the Thor default revision live in
`configs/review_intake_site.json` (override with `STUDIO_REVIEW_SITE_CONFIG`); code
contains only the generic rules.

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

The sidecar listens on loopback. Apply subnet, Host and Origin checks before dispatching requests to `app.dataset_review.lan_bridge.serve_review`. Load `tools/studio/lan_navigation.js` synchronously in the Studio shell. The standalone development sidecar can serve `shared.html` when the public endpoint is unset. An existing catalog service may mount `app.dataset_review.http.serve` in its loopback handler to keep its own intake and preview integration.

## Access and training export

### Unified LAN accounts

Set `STUDIO_LAN_ACCOUNTS` on the Studio LAN service to the absolute path of the shared review SQLite database. Provision a manager first using the trusted loopback review session. Keep that listener local. Remove `STUDIO_QC_LAN_ACCESS_ALIAS_FILE` from the review service when deploying unified accounts. Without `STUDIO_LAN_ACCOUNTS` the launcher retains its legacy subnet-based behavior. Check that `/api/auth/status` reports `unified: true` and that a fresh browser receives 401 for `/_studio-lan/capture-batches` after rollout.

Use **账号管理** to issue individual keys, rotate an existing account or disable access. A manager needs another manager or the local operator to reissue their own key. Transfer assigned work before changing an active reviewer to a collector.

| Role | LAN access |
|---|---|
| 主管 | Device workspace, capture, shared review, dispatch, approvals, accounts, exports and service controls |
| 采集员 | Capture operations, recorder inventory, batch playback and initial ckw review |
| 审核员 | Shared catalog, personal review tasks and requests. Task access and decisions remain scoped by the review service. |

Studio exchanges the issued key for an opaque eight-hour HttpOnly SameSite cookie. Sessions are in memory and end on logout or web process restart. Studio checks current role and credential validity on each protected request and periodically during live streams. Only the server-side review bridge receives the review credential. The unified listener rejects aliases and ignores legacy review cookies. Same-origin device stop and capture pause requests still reach the existing safety gates when a session expires. The trusted loopback UI keeps its original access model. The lab listener uses HTTP. Keep it on an isolated trusted network and treat keys as sensitive.

**后台服务** reads a fixed list of local systemd user units. A manager can start an inactive or failed review service or data timer and request a single archive or intake pass. The server rechecks state, rate limits starts and submits a fixed unit name. Device, tunnel and motion services have status only. Check the capture registry for the remote endpoint state. Starting a local unit does not establish device readiness.

### Optional direct recording sources

The archive worker can fetch finalized recordings using a provisioned read-only SSH account with Python 3 and rsync. Pin host keys, restrict the identity to the relevant source and use an absolute path to a dedicated directory. The deployment can continue using its local import directories independently.

| Target | Worker environment variables |
|---|---|
| `orin-ti5robot` | `STUDIO_ARCHIVE_ORIN_HOST`, `STUDIO_ARCHIVE_ORIN_ROOT`, `STUDIO_ARCHIVE_ORIN_IDENTITY` |
| `titan-agx` | `STUDIO_ARCHIVE_AGX_HOST`, `STUDIO_ARCHIVE_AGX_ROOT`, `STUDIO_ARCHIVE_AGX_IDENTITY` |

Use `user@host`, the absolute remote directory and an absolute local identity file path respectively. Pause recording during initialization. With the existing worker environment and base archive baseline in place, run `python3 -m tools.archive_capture --baseline-direct orin-ti5robot` or `python3 -m tools.archive_capture --baseline-direct titan-agx` once per configured source. This records finalized filenames and marker sizes and modification times without copying old data. It refuses to overwrite prior receipts. The regular worker then copies new recordings through private temporary storage, verifies source and copy checksums and runs the same video and archive checks as inbox imports. A changed source location, a reused filename with a changed marker, or a failed transfer needs investigation. Keep finalized packages immutable. AGX writes its completion marker last. An unavailable direct source is reported separately from its inbox.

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
  Keep this directory outside the checkout. The Thor preview uses
  `thor-preview.sshpass` with strict SSH host key checking.
- `STUDIO_THOR_SSH_HOST`, `STUDIO_THOR_SOURCE` and `STUDIO_THOR_REMOTE_REGISTRY`
  configure the Thor source. `STUDIO_LAN_FFMPEG` selects the local encoder.
- `STUDIO_INTAKE_CATALOG` points to the JSON catalog generated by the
  installed catalog scanner. Dataset manifests, video and review database
  stay in their existing storage.

For a parallel check, choose unused LAN and loopback ports. The candidate can
use the same recording and review services for read-only checks. Confirm
`/api/devices`, the capture status API, `/catalog.json`,
`/_studio-lan/thor-datasets`, both camera previews for an existing batch, and
`/review-workbench/` before pointing the resident service at the candidate.
Keep the previous service configuration available for rollback.

## Delivery operations for optional independent archives

Managers open **数据来源与交付** to view the last archive pass, source status, destination, individual attempts and current review counts. The recorder inventory shows whether a recorder can answer requests. A healthy import directory does not imply connectivity to a remote device. The archive worker keeps its own `delivery.sqlite3` in `STUDIO_ARCHIVE_STATE`. The view records the last stage reached and actual package size when known. The UI shows up to five recent attempts. Time, stage and a safe reason are retained on failure. The next locked pass records unfinished work as interrupted. A resolved scan entry can mean the source recovered or the item was removed. Only verified, published groups have review links.

**重新扫描并重试** schedules the regular archive job. It processes new files as well as retryable failures. Review tasks are keyed to the current verified recording. Review and reconsideration progress comes from the shared database. The service endpoint accepts a fixed job name and enforces manager access, a state check and a cooldown. If a local preview is missing or changed after publication, check the verified archive separately before rebuilding the preview. Retrying ingestion never overwrites a published copy.

From an archived item open **场景与导出**. A manager can record the actual scene for this registration revision. The first save creates the classification table in the review database. Edits require the previous scene and matching revision. The original recordings and catalog remain unchanged. Scene assignment cannot issue technical evidence or training approval. A manifest count describes past deliveries. Before downloading a formal training manifest Studio checks the current review and Learning evidence again.

### Read-only Orin recorder adapter

The SQLite recorder on Orin can supply files over its existing SSH loopback forward. The device extension is `backend/tools/recorder_export.py`. Install a copy next to the site's `ckw_capture.py` and launch the extension instead of the original script using the existing recorder interpreter and arguments. It delegates the app lifecycle to the installed recorder. The recorder stays on loopback. No extra port, SSH identity or grant on the recording directory is required.

- Provision a separate 32-byte random hexadecimal credential as a private file on both sides. The recorder takes the file path from `STUDIO_RECORDER_EXPORT_KEY`. The worker takes its path from `STUDIO_ARCHIVE_ORIN_RECORDER_KEY` and uses `STUDIO_ARCHIVE_ORIN_RECORDER_PORT` (default 18089). Keep these credentials out of the release, repository and browser.
- Test the listing without and with archive authorization. The worker checks size, modification time, SHA-256 and the source listing after transfer. The adapter refuses links, active journals and non-final filenames. With recordings idle, initialize the direct baseline once using the normal worker environment. Choose either this adapter or direct SSH pull for Orin. An import directory can remain active alongside either one.
- To revert the remote adapter, stop the idle recorder, restore its previous launcher, reload the user service manager and start the original recorder. Restore the worker settings separately. Retain archive receipts and backups for any later reactivation.

## Field release and rollback

Build on the same Python 3.12, Node and npm toolchain. The builder uses a Git archive of HEAD, installs the locked frontend dependencies, compiles both web entries and seals the package with a per-file SHA-256 inventory. Device views, shared-source scanner, image registration and loopback API live in the repository. Keep all credentials and mutable state outside the build.

1. Run `python3 tools/studio/lan_release.py build --output "$BUNDLE"` in the checkout. Repeat into a second new path and use `cmp`. Retain the digest separately. Check it before extracting into a fresh private directory and run `python3 tools/studio/lan_release.py verify --root "$RELEASE"`.
2. Keep the existing LAN service environment, database and SSH host pins. Give the scanner its own virtual environment: `/usr/bin/python3 -m venv "$SCANNER_VENV"`, then `"$SCANNER_VENV/bin/pip" install -r backend/app/review_intake/scanner-requirements.txt`. The scanner needs NumPy 2. Do not install it into the system or user site-packages, because ROS Jazzy packages such as `cv_bridge` use the system NumPy 1.26. The private source directory contains `source.json` with `host`, `root`, `user`, `namespace`, absolute local `askpass` helper path, and remote `python` and `ffmpeg` paths. Retain existing `legacy-review-group-ids.json`, `shared-source-years.json` and `review-source-proofs.json` for continuity. Keep the directory private. Set `STUDIO_REVIEW_HOST`, `STUDIO_REVIEW_ROOT`, `STUDIO_REVIEW_STATE` and `STUDIO_INTAKE_CATALOG="$STUDIO_REVIEW_STATE/catalog.json"` and run `"$SCANNER_VENV/bin/python" -m app.review_intake.scan` from the release backend. Compare the fresh scan and previous catalog, excluding the scan time.
3. Check recorder, workstation and lease status. Record the active units, pause timers, let current jobs finish and stop the LAN and affected units. Back up review databases, registry and receipts. Disable the old scan and archive timers. Use absolute paths below. Omit the frame evidence option at sites without verified evidence.

```bash
python3 tools/studio/lan_release.py activate --root "$RELEASE" \
  --units "$UNITS" --admin "$SOURCE_STATE/admin" --backup "$ROLLBACK" \
  --database "$DATABASE" --source-state "$SOURCE_STATE" --ffmpeg "$FFMPEG" \
  --scanner-python "$SCANNER_VENV/bin/python" \
  --review-host "$HOST" --review-root "$ROOT" --frame-evidence "$EVIDENCE"
```

4. Reload the user service manager. Check effective working directories and commands. Start `jcheng-studio-review-scan.service`, verify its output and enable the new timer. Resume the remaining prior active units with the LAN listener last. Check login enforcement, roles, recorder inventory, catalog identity, gallery, previews and the next scheduled refresh.
5. To roll back, stop the affected units, disable the new timer and wait for the scanner. Run `python3 tools/studio/lan_release.py restore --units "$UNITS" --admin "$SOURCE_STATE/admin" --backup "$ROLLBACK"` from this version. Reload the user manager and restore the previous scanner and active set. Keep raw archiving disabled. Restore checks all six targets for independent changes first. It preserves review history, intake requests and hashed assets.
