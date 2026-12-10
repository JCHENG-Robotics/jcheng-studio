# Dataset quality workspace preview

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

The workspace supports batch navigation, filtering, paging, video time
references, local review history, and JSON exports. Manual review records are
stored by dataset ID and revision in the browser. They retain reviewer, verdict,
note and timestamp. A candidate export includes episodes with both technical
and visual pass states.

## Studio integration

- Mount [QcWorkspace](../frontend/src/features/dataset-qc/QcWorkspace.tsx) from
  the Studio data area. Fetch the inventory through its existing read-only route
  and adapt Learning QC snapshots into the preview's view model. Version the
  server DTO independently of this preview schema.
- Serve authorized, bounded playback for the selected camera and episode
  through a Studio media endpoint. The UI uses relative references and
  time ranges. Media access and any review writes belong behind Studio auth.
- Replace browser review persistence with an authenticated append-only
  review endpoint. Bind receipts to the dataset revision and episode ID and
  check concurrent edits against the current revision.
- Keep batch visual review, structure verification and formal dataset
  admission as separate fields. Learning remains the authority for training
  admission and the final export.
