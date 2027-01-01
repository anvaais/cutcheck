# Contributing to CutCheck

Bug fixes and useful video quality checks are welcome. Before proposing a
change, check that it works without new Python dependencies unless one is
essential. Keep everything offline and use standard subprocess argument lists.

- Report bugs with your Python and FFmpeg versions, OS, CLI arguments with
  private paths replaced, and a short sample report.
- Prefer generated test video or your own explicitly shareable minimal media.
  Never post private videos, credentials, full local paths, or other sensitive
  data.
- For new checks, document what the tool actually verifies, how thresholds
  work, and what it cannot infer.
- Add tests and run `python3 -m unittest discover -s tests -v`.
- Proposed code is distributed under the project's MIT license.

The project is intentionally small. Focus on reliable export checks, helpful
diagnostics and accessibility rather than expanding into a full editor.
