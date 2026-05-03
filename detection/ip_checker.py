"""Generic IP check runner driven by mapping/ip_checks.yaml.

This module is the extensible layer — add new IP checks in ip_checks.yaml
without modifying Python code.

Usage:
    checker = IpChecker.load("mapping/ip_checks.yaml")
    results = checker.run(lines=dmesg_lines, serial=None)
    results = checker.run_manual()  # pure manual fallback
"""

from __future__ import annotations
import re
import subprocess
from pathlib import Path
from dataclasses import dataclass, field
import yaml

from detection.reader import AdbUnavailableError


@dataclass
class IpCheckResult:
    check_name: str
    success: bool
    source: str              # "dmesg" | "debugfs" | "manual"
    raw_value: str | None
    fields: dict = field(default_factory=dict)
    error: str | None = None


class IpChecker:
    """Runs all enabled IP checks from ip_checks.yaml."""

    def __init__(self, checks: dict):
        self._checks = checks

    @classmethod
    def load(cls, path: str | Path) -> "IpChecker":
        with open(path) as f:
            data = yaml.safe_load(f)
        return cls(data.get("checks", {}))

    # ── Public interface ──────────────────────────────────────────────────

    def run(
        self,
        lines: list[str] | None = None,
        serial: str | None = None,
    ) -> dict[str, IpCheckResult]:
        """Run all enabled checks. Lines = dmesg content already loaded."""
        results: dict[str, IpCheckResult] = {}
        for name, cfg in self._checks.items():
            if not cfg.get("enabled", True):
                continue
            source = cfg.get("source", "dmesg")
            if source == "dmesg":
                results[name] = self._run_dmesg(name, cfg, lines or [])
            elif source == "debugfs":
                results[name] = self._run_debugfs(name, cfg, serial)
        return results

    def run_manual(
        self,
        check_names: list[str] | None = None,
    ) -> dict[str, IpCheckResult]:
        """Interactive manual entry for all (or specified) checks.

        Prints each check's manual_fallback commands and prompts the user
        to paste the output or type the value directly.
        """
        import click
        results: dict[str, IpCheckResult] = {}
        names = check_names or [
            n for n, c in self._checks.items() if c.get("enabled", True)
        ]
        for name in names:
            cfg = self._checks.get(name)
            if not cfg:
                continue
            result = self._prompt_manual(name, cfg)
            results[name] = result
        return results

    def print_manual_commands(self, check_name: str | None = None) -> None:
        """Print the manual shell commands for one or all checks."""
        names = [check_name] if check_name else list(self._checks.keys())
        for name in names:
            cfg = self._checks.get(name)
            if not cfg or not cfg.get("enabled", True):
                continue
            fb = cfg.get("manual_fallback", {})
            print(f"\n[{name}] {cfg.get('description', '')}")
            for cmd in fb.get("commands", []):
                print(f"  $ {cmd}")
            hint = fb.get("parse_hint", "")
            if hint:
                print(f"  → {hint.strip()}")

    # ── Internal runners ──────────────────────────────────────────────────

    def _run_dmesg(
        self, name: str, cfg: dict, lines: list[str]
    ) -> IpCheckResult:
        pattern = cfg.get("pattern")
        if not pattern:
            return IpCheckResult(name, False, "dmesg", None, error="No pattern defined")

        strategy = cfg.get("strategy", "last")
        capture_group = cfg.get("capture_group", 0)
        capture_fields = cfg.get("capture_fields")
        capture_field = cfg.get("capture_field", "value")

        matches: list[str | tuple] = []
        for line in lines:
            m = re.search(pattern, line)
            if m:
                if capture_fields:
                    matches.append(m.groups())
                else:
                    matches.append(m.group(capture_group) if capture_group else m.group(0))

        if not matches:
            return IpCheckResult(name, False, "dmesg", None,
                                  error=f"Pattern not found in {len(lines)} dmesg lines")

        if strategy == "last":
            hit = matches[-1]
        elif strategy == "first":
            hit = matches[0]
        else:  # all
            hit = matches  # type: ignore

        fields: dict = {}
        if capture_fields and isinstance(hit, (tuple, list)):
            fields = dict(zip(capture_fields, hit))
        elif isinstance(hit, list):
            fields = {capture_field: hit}
        else:
            fields = {capture_field: hit}

        # Special post-processing for hwmap
        if name == "hwmap" and "hw_map_hex" in fields:
            fields.update(self._parse_hwmap_bits(fields["hw_map_hex"], cfg))

        # Resolve DVFS table lookup
        if name == "dvfs" and "scenario_nm" in fields:
            fields["dvfs_sn"] = "IS_DVFS_SN_" + fields["scenario_nm"].rstrip("_").upper()

        return IpCheckResult(
            check_name=name,
            success=True,
            source="dmesg",
            raw_value=str(hit),
            fields=fields,
        )

    def _run_debugfs(
        self, name: str, cfg: dict, serial: str | None
    ) -> IpCheckResult:
        path = cfg.get("path")
        if not path:
            return IpCheckResult(name, False, "debugfs", None, error="No path defined")

        cmd = ["adb"]
        if serial:
            cmd += ["-s", serial]
        cmd += ["shell", f"cat {path}"]

        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            content = result.stdout
        except (FileNotFoundError, subprocess.TimeoutExpired) as e:
            return IpCheckResult(name, False, "debugfs", None,
                                  error=f"ADB unavailable: {e}")

        if result.returncode != 0 or not content.strip():
            return IpCheckResult(name, False, "debugfs", None,
                                  error=f"Failed to read {path}")

        pattern = cfg.get("pattern")
        parse_type = cfg.get("parse_type")
        fields: dict = {}

        if pattern:
            m = re.search(pattern, content)
            if m:
                capture_fields = cfg.get("capture_fields")
                if capture_fields:
                    fields = dict(zip(capture_fields, m.groups()))
                else:
                    fields = {cfg.get("capture_field", "value"): m.group(
                        cfg.get("capture_group", 0)
                    )}
        elif parse_type == "dpu_state":
            fields = self._parse_dpu_state(content)

        return IpCheckResult(
            check_name=name,
            success=True,
            source="debugfs",
            raw_value=content[:200],
            fields=fields,
        )

    def _prompt_manual(self, name: str, cfg: dict) -> IpCheckResult:
        """Prompt user to run commands and paste/type the result."""
        import click

        fb = cfg.get("manual_fallback", {})
        click.echo(f"\n── [{name}] {cfg.get('description', '')} ──")

        cmds = fb.get("commands", [])
        if cmds:
            click.echo("  Run these commands on the device:")
            for cmd in cmds:
                click.echo(f"    $ {cmd}")

        hint = fb.get("parse_hint", "")
        if hint:
            click.echo(f"\n  Parse hint: {hint.strip()}")

        example = fb.get("example", "")
        prompt_text = f"  Enter value (or press Enter to skip)"
        if example:
            prompt_text += f" [example: {example}]"

        value = click.prompt(prompt_text, default="", show_default=False)
        if not value.strip():
            return IpCheckResult(name, False, "manual", None, error="Skipped by user")

        fields: dict = {cfg.get("capture_field", "value"): value.strip()}

        # Post-processing for known fields
        if name == "hwmap" and "hw_map_hex" in fields:
            fields.update(self._parse_hwmap_bits(fields["hw_map_hex"], cfg))
        elif name == "dvfs" and "scenario_nm" in fields:
            fields["dvfs_sn"] = "IS_DVFS_SN_" + fields["scenario_nm"].rstrip("_").upper()

        return IpCheckResult(
            check_name=name,
            success=True,
            source="manual",
            raw_value=value.strip(),
            fields=fields,
        )

    # ── Parsers ───────────────────────────────────────────────────────────

    def _parse_hwmap_bits(self, hex_str: str, cfg: dict) -> dict:
        try:
            val = int(hex_str, 16)
        except ValueError:
            return {}
        result: dict = {}
        for field_name, bit_pos in cfg.get("key_bits", {}).items():
            result[field_name] = bool(val & (1 << int(bit_pos)))
        return result

    @staticmethod
    def _parse_dpu_state(content: str) -> dict:
        plane_count = len(re.findall(r'^plane\[', content, re.MULTILINE))
        has_nv12 = bool(re.search(r'NV12|NV21', content, re.IGNORECASE))
        if plane_count > 12 or not has_nv12:
            composer = "GPU_FALLBACK"
        else:
            composer = "DPU_DIRECT"
        return {"plane_count": plane_count, "dpu_composer": composer}
