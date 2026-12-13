# LAN web workbench

The web console and review sidecar share a workbench sidebar. Devices remain in the Studio router, including the per-device tools and existing gateway controls. The review sidecar owns the shared catalog, claims, review revisions, training evidence and manifests.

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

The sidecar is loopback-only. The LAN deployment must apply its subnet, Host and Origin admission before dispatching the `/review-workbench/` path to `app.dataset_review.lan_bridge.serve_review`. `/review-workbench/` is the landing page: the bridge and the sidecar both serve `shared.html` there instead of returning 404. Install `tools/studio/lan_navigation.js` as a synchronous script in the LAN Studio shell. Existing device and recording routes remain served by Studio. The existing catalog service can also mount `app.dataset_review.http.serve` in its loopback handler to keep its own intake and preview integration.

## Access and training export

Issue and revoke review access keys through the approved local manager session. The optional deployment-only `STUDIO_QC_LAN_ACCESS_ALIAS_FILE` points to a mode 0600 external JSON file containing `alias` and `access_key`. Set the latter to an issued key. The alias is accepted only when the request came through the same-origin LAN bridge. Keep this setting disabled on any shared or untrusted network. The configured alias grants the same review privileges as its backing account; it does not configure device or gateway authority.

Formal export requires an eligible review result and a current, fully qualified Learning report for the matching source fingerprint. Candidate lists record pending or failed evidence. Use the frame-evidence builder with the Learning environment if the deployment maintains pinned frame evidence.

## Desktop retirement

The default branch ships the browser frontend and web service. There is no desktop packaging or release job on this branch. The historical Ubuntu desktop wrapper and package builder are retired separately on the legacy packaging branch; their Git history is retained.
