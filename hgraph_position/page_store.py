"""
Keeps the pages each person has made, one file a person.

What is in them is the screen's business.  They hold names from the deals the person sees, so nobody is given another's.
"""

import json
import os
import threading
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

__all__ = ("LARGEST", "PageStore", "PagesChanged")

LARGEST = 1_000_000  # bytes


class PagesChanged(Exception):
    """The pages were saved from somewhere else since they were read."""


class PageStore:
    """Only one program may use a folder at a time.

    :param check: Called with the user ID before anything is read or saved.  Raises ``NoAccess`` if they may see nothing.
    """

    def __init__(self, folder: Path, check: Callable[[str], Any]):
        self._folder = folder
        self._check = check
        self._lock = threading.Lock()

    def read(self, user_id: str) -> dict[str, Any]:
        """Return the pages, or ``None`` if none are saved yet, and a version to save them with.

        :raises ValueError: If the file has been damaged.
        """
        self._check(user_id)
        with self._lock:
            return self._read(user_id)

    def save(self, user_id: str, body: bytes) -> dict[str, Any]:
        """Save ``{"version": ..., "saved": ...}``, all of it or nothing, and return the new version.

        :raises PagesChanged: If the version is not the latest, so that nobody's work is lost without a word.
        """
        self._check(user_id)
        asked = json.loads(body)
        if not isinstance(asked, dict) or not isinstance(asked.get("saved"), dict):
            raise ValueError("These are not pages")
        with self._lock:
            version = self._read(user_id)["version"]
            if asked.get("version") != version:
                raise PagesChanged
            self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = self._path(user_id)
            unfinished = path.with_suffix(".new")
            with os.fdopen(os.open(unfinished, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
                json.dump({"user_id": user_id, "version": version + 1, "saved": asked["saved"]}, file)
                file.flush()
                os.fsync(file.fileno())
            unfinished.replace(path)
        return {"version": version + 1}

    def _path(self, user_id: str) -> Path:
        # A user ID may hold anything, also a path to another file
        return self._folder / f"{sha256(user_id.encode()).hexdigest()}.json"

    def _read(self, user_id: str) -> dict[str, Any]:
        try:
            found = json.loads(self._path(user_id).read_text("utf-8"))
        except FileNotFoundError:
            return {"version": 0, "saved": None}
        except ValueError:
            found = None
        if not isinstance(found, dict) or not isinstance(found.get("version"), int) or "saved" not in found:
            raise ValueError("The file they are in is damaged")
        return {"version": found["version"], "saved": found["saved"]}
