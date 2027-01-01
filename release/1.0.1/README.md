# Release artifacts — jcheng-studio 1.0.1 (candidate)

> Status: **not released.** No tag, no reviewer sign-off. The released set is
> [`release/1.0.0/`](../1.0.0/README.md), which is left unchanged.

The candidate carries the scanner dependency security update described in
[`CHANGELOG.md`](../../CHANGELOG.md). Files and commands are the same as for
[1.0.0](../1.0.0/README.md); `python3 tools/studio/release_artifacts.py check`
verifies this directory.

## Scanner check (2027-01-01)

The scanner's parser and image preview code ran in a virtual environment holding
only `numpy==2.2.6`, `pyarrow==26.0.1` and `Pillow==13.0.0`, and with the
previous versions (1.26.4, 23.0.1, 13.0.0). Inputs were synthetic: three
LeRobot v3 episodes written with each of snappy, zstd, brotli, gzip and no
compression, by both pyarrow versions, plus 8-bit and 16-bit instance masks.
Parsed episodes, fingerprints and preview pixels were identical. The shared
review source was not read.
