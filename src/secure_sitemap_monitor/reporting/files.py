"""UTF-8 report output with atomic replacement and explicit overwrite policy."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def write_report(path: str | Path, content: str, *, overwrite: bool = False) -> None:
    """Atomically write in an existing parent directory; refuse overwrite by default."""
    destination = Path(path)
    parent = destination.parent
    if not parent.exists() or not parent.is_dir():
        raise FileNotFoundError("report parent directory does not exist")
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=parent,
            prefix=".sitemap-report-",
            delete=False,
        ) as stream:
            temporary = stream.name
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, destination)
        elif os.name == "nt":
            # Windows rename is atomic and fails if the destination already exists.
            os.rename(temporary, destination)
        else:
            os.link(temporary, destination)
            os.unlink(temporary)
        temporary = None
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
