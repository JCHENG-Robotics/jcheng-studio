# Data review and capture workbenches

Run the review preview from `frontend`. Open `/capture-preview.html` for the capture preview.

```sh
npm ci
npm run dev -- --open /qc-preview.html
```

Build just the preview with `npx vite build --config vite.qc-preview.config.ts`. Run
`npx vite build --config vite.qc-preview.config.ts --mode capture` afterward
to add the separate capture preview. The preview directory then contains
`qc-preview.html` and `capture-preview.html`.

The review preview opens with a sample snapshot. A local copy of the HTML can include
an application/json script with id `qc-snapshot` to supply
`studio.dataset-qc-preview.v1` data. The type and runtime shape live in
[model.ts](../frontend/src/features/dataset-qc/model.ts). Each snapshot carries
a dataset revision, a batch catalog, and episode structure, video references,
and visual review state. Media references contain a path and a bounded time
range. Malformed snapshots show a recovery message.

## Workspace modules

| Area | Preview behavior |
| --- | --- |
| Workspace and dispatch | Batch progress, staged task generation, reviewer assignment, and daily assignment counts |
| Data library | Episode, batch and task asset views, filters, and local manifest inspection |
| Task type management | Create and edit task types, enable or disable them, and assign batches |
| Manual review and personal queue | Claim work, switch camera references, play a chosen local source file inside the episode interval, and record a verdict and reason |
| Review history | Batch summaries, reason and reviewer breakdowns, local event log, and JSON records |
| Training datasets | Preview batch failure thresholds, freeze candidate ID lists, and download JSON or CSV |
| Accounts, re-review, issues, settings | Local reviewer roster and roles, re-review request and approval, issue status, and workflow defaults |

Browser records are scoped by dataset ID and revision. A manually selected
video is read in the browser. The user must select the matching camera source.
Candidate lists capture episode IDs and the snapshot revision. An episode must
pass both structural and visual checks to enter a candidate list. Formal
training admission is supplied separately.

## Collection on Studio

The Studio sidebar links to **数据审查工作台** at `/#/data-review` and
**数据采集工作台** at `/#/capture-workbench`. Review keeps the data catalog,
quality checks, dispatch and training dataset records. Capture opens directly
to the device controls and shows the local batch plan below them. Earlier
`/#/data-analysis` links redirect to review. The old `?view=collection` form
redirects to capture.

The collection console uses the active PiPER device and the authenticated
[PiPER capture relay](CAPTURE.md). Collection plans stay in the browser. Plans
saved under the old snapshot keys on the same origin can be opened from the
capture page.

| Earlier panel capability | Dedicated collection console |
| --- | --- |
| Connect, disconnect, teaching, task presets, record, save or discard | In-panel controls check fresh service state and wait for observable asynchronous transitions. |
| Camera previews and operator diagnostics | Shows every reported camera, the local preview toggle, the shared Orin preview switch, startup checks, frame count, elapsed time, FPS and loop timing. |
| Orin pause and graceful shutdown | Pause stops following with torque held and leaves recording disposition to the service. Quit requires recording and teaching to stop; then the panel shows service progress and only confirms completion when reported. |
| Studio episode task, note, exclusion and restore | Editable on builds with the episode API. Older builds expose a read-only session list and duration from status. |
| Training conversion | Available on builds with the episode and conversion API. Shows service progress, result, message and output path. Conversion closes the recording session. |

The standalone preview can save and export a collection plan without connecting
to a device. For live capture, configure a recorder on the Studio server with
a loopback URL and an optional token using one of these environment pairs:

| Target | URL variable | Token variable |
| --- | --- | --- |
| Local | `JCHENG_CAPTURE_LOCAL_URL` | `JCHENG_CAPTURE_LOCAL_TOKEN` |
| A | `JCHENG_CAPTURE_REMOTE_A_URL` | `JCHENG_CAPTURE_REMOTE_A_TOKEN` |
| B | `JCHENG_CAPTURE_REMOTE_B_URL` | `JCHENG_CAPTURE_REMOTE_B_TOKEN` |
| C | `JCHENG_CAPTURE_REMOTE_C_URL` | `JCHENG_CAPTURE_REMOTE_C_TOKEN` |

Targets default to unconfigured. Recorder addresses and tokens are supplied
at runtime on the server.

## Studio integration

- [QcWorkspace](../frontend/src/features/dataset-qc/QcWorkspace.tsx) is mounted
  behind Studio authentication. It can import a compatible QC snapshot file.
  A future service adapter can provide Learning snapshots through a versioned
  server DTO.
- Serve authorized, bounded playback for the selected camera and episode
  through a Studio media endpoint. The UI uses relative references and
  time ranges. Media access and any review writes belong behind Studio auth.
- Replace browser review persistence with an authenticated append-only
  review endpoint. Bind receipts to the dataset revision and episode ID and
  check concurrent edits against the current revision.
- Keep batch visual review, structure verification and formal dataset
  admission as separate fields. Learning remains the authority for training
  admission and the final export.

## Ecosystem data catalog

The bundled catalog contains synthetic example entries. Imported snapshots
supply the episode records and review controls. Unrecognized scenario values
from imported snapshots are shown in the confirmation section, with links to
their review queues.

## Episode preview clips

An episode camera reference can include a relative `preview` such as
`episode-media/067-top.mp4`. The player loads that short clip directly and
switches with the selected camera. Keep the media directory alongside the
offline HTML, or serve it beside the Studio entry point when importing the
snapshot into Studio. The original clip location remains expandable for
review of the full episode interval.

Dataset review exports can also include a `reviewMedia` directory in the
snapshot. Each entry has a status and can link to a sibling
`<dataset-id>.review.html` file. Such a file opens directly in episode review
and links back to the data library. Camera references can identify front,
overhead, wrist, left wrist and right wrist views. A missing video leaves its
episode available for review with an explicit media status.
