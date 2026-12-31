"""Crash-safe file writes for user data.

write_text() truncates the file first; if BUCS or the PC stops mid-write, the
file is left cut short and the next load falls back to defaults — silently
losing passwords, memory or notes. atomic_write_text writes a sibling temp
file, flushes it to disk, then swaps it in with os.replace (atomic on Windows
and POSIX), so a reader always sees either the old or the new file.
"""

import os
from pathlib import Path


def put_aside(path) -> None:
    """A database that SQLite can't read becomes <name>.broken, with its journal, and a new one can start. Nothing is deleted: an older broken one keeps its name."""
    path, n = Path(path), 1
    while path.with_name(f"{path.name}.broken{n if n > 1 else ''}").exists():
        n += 1
    for end in ("", "-wal", "-shm"):
        old = path.with_name(path.name + end)
        if old.exists():
            os.replace(old, path.with_name(f"{path.name}.broken{n if n > 1 else ''}{end}"))
    print(f"[store] {path.name} could not be read and was put aside as {path.name}.broken")


def drop_database(path) -> None:
    """The database, its journal and what was put aside of it: "delete everything" means all of it."""
    path = Path(path)
    for end in ("", "-wal", "-shm"):
        path.with_name(path.name + end).unlink(missing_ok=True)
    drop_aside(path)


def drop_aside(path) -> None:
    """Only what was put aside."""
    path = Path(path)
    for f in path.parent.glob(path.name + ".broken*"):
        f.unlink(missing_ok=True)


def atomic_write_text(path, text: str, encoding: str = "utf-8") -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding=encoding, newline="") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
