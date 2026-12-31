"""
A file of every deal message received, one a line.

It outlives the topic the messages came on, which only keeps them for a while, and is itself a deals file.
"""

import os
from pathlib import Path

__all__ = ("Journal",)


class Journal:
    """Only one program may add to a file at a time."""

    def __init__(self, path: Path):
        self._path = path
        self._held: set[str] = set()
        data = path.read_bytes() if path.exists() else b""
        # A line without an end was cut short by a crash. It stays, but the next must not join it
        self._needs_end = bool(data) and not data.endswith(b"\n")
        self._held.update(data.decode(errors="replace").split("\n"))

    def add(self, messages: list[bytes]) -> int:
        """Write those not held already, and return how many there were.  They are on disk when this returns."""
        lines = dict.fromkeys(self._line(message) for message in messages)
        new = [line for line in lines if line.strip() and line not in self._held]
        if new:
            with self._path.open("ab") as file:
                file.write((b"\n" if self._needs_end else b"") + "".join(f"{line}\n" for line in new).encode())
                file.flush()
                os.fsync(file.fileno())
            self._needs_end = False
            self._held.update(new)
        return len(new)

    @staticmethod
    def _line(message: bytes) -> str:
        """JSON only breaks lines between its parts, so a space there changes nothing."""
        return message.decode(errors="replace").replace("\r", " ").replace("\n", " ")
