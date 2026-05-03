"""Log and sysfs readers for scenario detection."""

from __future__ import annotations
import subprocess
import sys
from pathlib import Path


class AdbUnavailableError(Exception):
    pass


class DmesgReader:
    """Read dmesg lines from various sources."""

    def __init__(self, lines: list[str]):
        self._lines = lines

    @classmethod
    def from_file(cls, path: str | Path) -> "DmesgReader":
        with open(path, encoding="utf-8", errors="replace") as f:
            return cls(f.read().splitlines())

    @classmethod
    def from_adb(cls, serial: str | None = None) -> "DmesgReader":
        cmd = ["adb"]
        if serial:
            cmd += ["-s", serial]
        cmd += ["shell", "dmesg"]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            raise AdbUnavailableError(
                "adb not found in PATH. Use --dmesg to specify a log file instead."
            )
        except subprocess.TimeoutExpired:
            raise AdbUnavailableError("adb dmesg timed out after 30s.")
        if result.returncode != 0:
            raise AdbUnavailableError(
                f"adb dmesg failed (rc={result.returncode}): {result.stderr.strip()}\n"
                "Ensure a device is connected and adb is authorized."
            )
        return cls(result.stdout.splitlines())

    @classmethod
    def from_stdin(cls) -> "DmesgReader":
        return cls(sys.stdin.read().splitlines())

    @property
    def lines(self) -> list[str]:
        return self._lines


class DebugFsReader:
    """Read debugfs / sysfs files from device or local path."""

    def __init__(self, content: str):
        self._content = content

    @classmethod
    def from_file(cls, path: str | Path) -> "DebugFsReader":
        with open(path, encoding="utf-8", errors="replace") as f:
            return cls(f.read())

    @classmethod
    def from_adb(cls, device_path: str, serial: str | None = None) -> "DebugFsReader":
        cmd = ["adb"]
        if serial:
            cmd += ["-s", serial]
        cmd += ["shell", f"cat {device_path}"]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except FileNotFoundError:
            raise AdbUnavailableError("adb not found in PATH.")
        if result.returncode != 0:
            raise AdbUnavailableError(
                f"Failed to read {device_path}: {result.stderr.strip()}"
            )
        return cls(result.stdout)

    @property
    def content(self) -> str:
        return self._content
