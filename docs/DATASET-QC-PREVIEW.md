# Data analysis workspace

Run the separate React preview from `frontend`.

```sh
npm ci
npm run dev -- --open /qc-preview.html
```

Build just the preview with `npx vite build --config vite.qc-preview.config.ts`.
The build emits `dist/qc-preview/qc-preview.html`.

The preview opens with a sample snapshot. A local copy of the HTML can include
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

The Studio inventory page opens the data analysis workspace at
`/#/data-analysis`. Select **数据采集** beneath the overview, or open
`/#/data-analysis?view=collection`. The same section in the offline preview
supports plan editing and JSON export.

The analysis workspace has its own collection console. Studio reads status,
task suggestions, and episode metadata from the active PiPER console. Its
controls request connection, teaching, recording, episode metadata updates and
conversion through the existing capture relay. Dual camera previews are opened
explicitly by the operator. Each write checks the current capture state first
and uses the existing Studio device context. Collection plans are browser-local
planning records; they do not configure the recorder.

The console expects the [PiPER capture API](CAPTURE.md) with episode listing,
metadata edits and conversion. The legacy recorder variant has a narrower API.
The standalone preview shows the controls in their offline state. It can save
and export a collection plan without contacting the device.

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
