"""Where data comes from: the commit of a Data-Extraction checkout, and what ``SOURCE`` records of it."""

import subprocess
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "SOURCE"


def checkout_commit(source: Path) -> str | None:
    """The commit of a checkout, marked where files differ from it; nothing for a snapshot."""
    if not (source / ".git").exists():
        return None
    command = ["git", "-C", source, "describe", "--always", "--dirty", "--abbrev=8", "--exclude=*"]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


def recorded() -> dict[str, str]:
    """What the committed ``SOURCE`` says."""
    lines = SOURCE.read_text().splitlines() if SOURCE.is_file() else []
    return dict(line.split(": ", 1) for line in lines if ": " in line)
