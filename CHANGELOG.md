# Changelog

## [0.2.0] — 2027-01-01

- Added `--short-check` for 30-second editorial QC and subsecond black flash detection.
- Added an independent maximum duration check.
- Added source integrated loudness, true peak, and loudness range measurement with configurable criteria.
- Added optional decoder and filter thread limits.
- Added a synthetic short-flash regression fixture and loudness edge cases.
- Added a local installable command and CI configuration for Linux, Windows and macOS.
- Retained the offline, read-only, no-runtime-Python-dependencies workflow.

## [0.1.0] — 2027-01-01

- Initial offline video quality check CLI: metadata, expected delivery format, audio track, decode, black/silence detection, and JSON output.
