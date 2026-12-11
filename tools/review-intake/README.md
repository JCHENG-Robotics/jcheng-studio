# Studio review intake

This deployment scans recorder metadata over a restricted SSH command. Review
previews are generated on the recorder when requested. SQLite stores review
history and training release decisions on the workbench host.

- Set `JCHENG_REVIEW_WORKSPACE` to the pilot workspace containing its private
  `outputs/` and `work/` artifacts. Set `JCHENG_REVIEW_STATE` to a private
  writable directory with the restricted `scan_key`. The recorder connection
  can be overridden with `JCHENG_REVIEW_RECORDER`.
- Deploy `scan.py` on the recorder using a dedicated SSH key whose forced
  command is the recorder's Python interpreter followed by `scan.py`.
  Its pilot roots and Learning environment are configured at the top of the
  scanner and in the Learning dispatch handler. The scanner only reads the
  source directories.
- Run `register.py` periodically under the application user's service manager.
  The review API uses the existing `jcheng-studio-intake-5090.service` unit for
  whole-recorder retry. Run `workflow.py` on loopback port 4178.
- Build the Studio SPA with `VITE_STUDIO_LIVE_REVIEW` set to the URL of the
  deployed review catalog. Build the review and capture entry points with
  `vite.qc-preview.config.ts` and `VITE_STUDIO_HOME_URL` set to the operator
  Studio homepage. The capture build uses `--mode capture`.
- From the pilot workspace, invoke `package-studio-qc.py` with the preview
  build directory and local dataset classification JSON. It uses the existing
  catalog snapshot and review artifacts under that workspace. Dataset records,
  review decisions, videos and generated pages are deployment artifacts.
- An optional MinIO inventory scan uses `requirements-minio.txt` installed
  into `minio-deps` under the state directory. Keep `minio.json` there with
  mode 0600 and use bucket-scoped ListBucket credentials. Configuration fields
  are `endpoint`, `bucket`, `prefix`, `region`, `access_key` and
  `secret_key`. A separate `minio.template.json` can expose the candidate
  endpoint and bucket name in Settings while credentials are pending.
