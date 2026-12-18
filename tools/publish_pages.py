from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BRANCH = "gh-pages"
MESSAGE = "Publish production build"
REQUIRED_FILES = ("index.html", "en/index.html", "sah/index.html", ".nojekyll")


def run_git(directory: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments],
        cwd=directory,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise SystemExit(
            f"git {' '.join(arguments)} failed:\n{result.stdout}{result.stderr}"
        )
    return result.stdout.strip()


def main() -> None:
    missing = [name for name in REQUIRED_FILES if not (DIST / name).exists()]
    if missing:
        raise SystemExit("dist is incomplete: run npm run build first; missing " + ", ".join(missing))

    remote_url = run_git(ROOT, "remote", "get-url", "origin")
    with tempfile.TemporaryDirectory(prefix="olonkho-pages-") as temporary:
        work = Path(temporary)
        shutil.copytree(DIST, work, dirs_exist_ok=True)
        run_git(work, "init", "-b", BRANCH)
        run_git(work, "add", "--all")
        run_git(work, "commit", "-m", MESSAGE)
        run_git(work, "remote", "add", "origin", remote_url)
        run_git(work, "push", "--force", "origin", f"HEAD:refs/heads/{BRANCH}")
    print(f"published dist to {BRANCH}")


if __name__ == "__main__":
    main()
