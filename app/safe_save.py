"""Save a file so that a crash can't damage it: write a complete new copy, then swap it in."""
from __future__ import annotations

import os
import threading
from pathlib import Path


def write_text(path, text: str):
    """Replace the file's contents. If anything goes wrong, the old file stays as it was and the error is raised."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")  # two saves never share one
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())  # on the disk before the swap, so losing power can't leave an empty file
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
