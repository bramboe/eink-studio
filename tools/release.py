"""Prepare a reviewed release, verify version copies, or publish the merged tag."""

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "eink_studio/config.yaml"
VERSION = r"(\d+\.\d+\.\d+)"
COPIES = {
    CONFIG: rf'^version: "{VERSION}"',
    ROOT / "eink_studio/app/eink_studio/__init__.py": rf'^__version__ = "{VERSION}"',
    ROOT
    / "eink_studio/app/eink_studio/integration/custom_components/eink_studio/manifest.json": rf'"version": "{VERSION}"',
}
CHANGELOG = ROOT / "eink_studio/CHANGELOG.md"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def versions():
    return {path: re.search(pattern, path.read_text(), re.M)[1] for path, pattern in COPIES.items()}


def check():
    values = versions()
    version = values[CONFIG]
    if (
        set(values.values()) != {version}
        or re.search(r"^## (.+)$", CHANGELOG.read_text(), re.M)[1] != version
    ):
        raise SystemExit("Version copies or changelog disagree with config.yaml")
    if not re.search(r"^image: ghcr\.io/bramboe/\{arch\}-eink-studio$", CONFIG.read_text(), re.M):
        raise SystemExit(
            "config.yaml does not name the published images, so Home Assistant would build the app"
        )
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action", required=True)
    cmd.add_parser("check")
    prepare = cmd.add_parser("prepare")
    prepare.add_argument("version")
    prepare.add_argument("--notes-file", type=Path, required=True)
    cmd.add_parser("publish")
    args = parser.parse_args()
    version = check()
    if args.action == "check":
        return
    git("fetch", "origin", "main", "--tags")
    if args.action == "prepare":
        if git("branch", "--show-current") == "main":
            raise SystemExit("Prepare releases on a branch")
        if not re.fullmatch(VERSION, args.version) or tuple(map(int, args.version.split("."))) <= tuple(
            map(int, version.split("."))
        ):
            raise SystemExit("Choose a newer semantic version")
        if git("tag", "--list", "v" + args.version):
            raise SystemExit("Release tag already exists")
        notes = args.notes_file.read_text().strip()
        if not notes:
            raise SystemExit("Supply release notes")
        for path, pattern in COPIES.items():
            text = path.read_text()
            match = re.search(pattern, text, re.M)
            path.write_text(text[: match.start(1)] + args.version + text[match.end(1) :])
        CHANGELOG.write_text(
            CHANGELOG.read_text().replace(
                "# Changelog\n", f"# Changelog\n\n## {args.version}\n\n{notes}\n", 1
            )
        )
        check()
    else:
        if (
            git("status", "--porcelain")
            or git("rev-parse", "HEAD") != git("rev-parse", "origin/main")
            or git("branch", "--show-current") != "main"
        ):
            raise SystemExit("Publish from clean, merged main")
        tag = "v" + version
        git("tag", "-a", tag, "-m", "E-Ink Studio " + version)
        git("push", "origin", "refs/tags/" + tag)


if __name__ == "__main__":
    main()
