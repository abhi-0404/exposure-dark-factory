"""Durable request journal: an append-only JSON-lines file, fsynced before a response is sent.

Every state-changing request that the application handled is appended as one record. The state
of the service is the replay of the journal, so a response that was sent is never contradicted
after a crash. A torn last line (the process died mid-write) was never answered, so it is dropped.
"""
from __future__ import annotations

import json
import os


class Journal:
    """The records of the requests since the last reset, kept on disk."""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self.directory = os.path.dirname(self.path)
        os.makedirs(self.directory, exist_ok=True)
        self.fd = -1

    def load(self) -> list[dict]:
        """Read the intact records, cut off a torn tail, and open the file for appending."""
        records: list[dict] = []
        good = 0
        try:
            with open(self.path, "rb") as handle:
                data = handle.read()
        except FileNotFoundError:
            data = b""
        offset = 0
        while offset < len(data):
            end = data.find(b"\n", offset)
            if end < 0:
                break                                  # no newline: a torn write
            try:
                record = json.loads(data[offset:end])
            except ValueError:
                break
            if not isinstance(record, dict):
                break
            records.append(record)
            offset = good = end + 1
        if good != len(data):
            with open(self.path, "r+b") as handle:
                handle.truncate(good)
                handle.flush()
                os.fsync(handle.fileno())
        self._open()
        return records

    def append(self, entry: dict) -> None:
        """Write one record and force it to disk."""
        line = (json.dumps(entry, separators=(",", ":")) + "\n").encode("utf-8")
        view = memoryview(line)
        while view:
            view = view[os.write(self.fd, view):]
        os.fsync(self.fd)

    def rewrite(self, records: list[dict]) -> None:
        """Atomically make `records` the whole journal."""
        temporary = self.path + ".tmp"
        with open(temporary, "wb") as handle:
            for record in records:
                handle.write((json.dumps(record, separators=(",", ":")) + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
        os.replace(temporary, self.path)
        self._sync_directory()
        self._open()

    def _open(self) -> None:
        self.fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        self._sync_directory()

    def _sync_directory(self) -> None:
        try:
            fd = os.open(self.directory, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)
