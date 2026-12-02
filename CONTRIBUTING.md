# Contributing

Fetch main and tags, create a branch, and open a pull request. Keep product copy in English and record product decisions in [Decisions](docs/Decisions.md). Use synthetic data in tests. Keep personal identifiers, captures, URLs and credentials out of commits.

Run the same unit, browser and lint checks as CI. Group related changes in one release. Prepare its version on the branch with `python tools/release.py prepare X.Y.Z --notes-file release-notes.txt`. Review the diff, merge after CI passes, then fast-forward local main. Only `python tools/release.py publish` creates the release tag. Wait for both images and publish the GitHub release. Use untagged PR builds for work in progress.
