"""Check the repository's documents for two mistakes that have shipped before:

- an install command naming `voxa[...]`: on PyPI `voxa` is an unrelated, abandoned package, so
  following it installs someone else's code (Voxa is `voxa-dub`);
- a Markdown link to a file in the repository that isn't there.

Only files git tracks are read. docs/audit/ is left out: it quotes such mistakes as evidence;
so is CHANGELOG.md from the first check, as it tells of the times the name was wrong.
Exits 1 and lists what it found, else 0. CI runs it with ruff.

    python scripts/check_docs.py
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT = {".md", ".txt", ".py", ".ps1", ".sh", ".toml", ".yml", ".yaml", ".nsi", ".tsx", ".ts"}
SKIP = ("docs/audit/",)
# Files the name check leaves out: the changelog, and this check and its test, which hold the
# wrong name on purpose.
NAME_SKIP = {"CHANGELOG.md", "check_docs.py", "test_check_docs.py"}
WRONG_NAME = re.compile(r"install\b[^\n]*?(?<![\w-])voxa\[")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def tracked(root: Path = ROOT) -> list[Path]:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True,
                         check=True).stdout
    return [root / line for line in out.splitlines()
            if Path(line).suffix in TEXT and not line.startswith(SKIP)]


def wrong_names(path: Path, text: str) -> list[str]:
    """Each line of `text` that tells someone to install `voxa[...]`. Pure but for the name."""
    return [f"{path}:{n}: install `voxa-dub[...]`, not `voxa[...]`"
            for n, line in enumerate(text.splitlines(), 1) if WRONG_NAME.search(line)]


def broken_links(path: Path, text: str) -> list[str]:
    """Each relative Markdown link in `text` to a file that isn't there."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for target in LINK.findall(line):
            target = target.split("#")[0]
            if not target or re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("/"):
                continue
            if not (path.parent / target).exists():
                out.append(f"{path}:{n}: link to {target}, which isn't there")
    return out


def check(paths: list[Path], root: Path = ROOT) -> list[str]:
    problems = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        shown = path.relative_to(root) if path.is_relative_to(root) else path
        if path.name not in NAME_SKIP:
            problems += [p.replace(str(path), str(shown), 1) for p in wrong_names(path, text)]
        if path.suffix == ".md":
            problems += [p.replace(str(path), str(shown), 1) for p in broken_links(path, text)]
    return problems


def main() -> int:
    problems = check(tracked())
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problem(s) in the documents" if problems else "documents: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
