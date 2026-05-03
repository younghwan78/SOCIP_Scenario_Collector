"""Parse hw_map bitmask from Pablo apply_setfile dmesg logs."""

from __future__ import annotations
import re
from pathlib import Path
import yaml

from detection import HwmapResult

_HWMAP_RE = re.compile(
    r'\[@\]\[\d+:[^\]]+\]\[HW\]apply_setfile: hw_map \((0x[0-9a-fA-F]+)\)'
)


def _load_bits(bits_path: str | Path, soc: str) -> dict[int, str]:
    with open(bits_path) as f:
        data = yaml.safe_load(f)
    return {int(k): v for k, v in data.get(soc, {}).items()}


def parse_hwmap(
    lines: list[str],
    bits_path: str | Path,
    soc: str = "s5e9965",
) -> HwmapResult | None:
    """Parse the last hw_map value from dmesg apply_setfile log lines.

    Returns None if no hw_map log is found.
    """
    bits = _load_bits(bits_path, soc)

    last_hex: str | None = None
    for line in lines:
        m = _HWMAP_RE.search(line)
        if m:
            last_hex = m.group(1)

    if last_hex is None:
        return None

    value = int(last_hex, 16)
    active: list[str] = []
    for bit, name in sorted(bits.items()):
        if value & (1 << bit):
            active.append(name)

    return HwmapResult(
        raw_hex=last_hex,
        lme_active=bool(value & (1 << 16)),
        mtnr0_active=bool(value & (1 << 39)),
        msnr_active=bool(value & (1 << 41)),
        active_hw_names=active,
    )
