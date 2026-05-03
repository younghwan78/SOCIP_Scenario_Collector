"""Extract DVFS scenario from dmesg lines."""

from __future__ import annotations
import re
from pathlib import Path
import yaml

from detection import DvfsResult

_DVFS_RE = re.compile(
    r'\[@\]\[DVFS\].*static scenario\(\d+\)-\[([^\]]+)\]'
)


def _load_dvfs_table(table_path: str | Path) -> dict:
    with open(table_path) as f:
        return yaml.safe_load(f)


def extract_dvfs_scenario(
    lines: list[str],
    table_path: str | Path,
) -> DvfsResult | None:
    """Parse dmesg lines for Pablo DVFS logs and return the last detected scenario.

    Uses the last match to handle scenario transitions during recording.
    Returns None if no recording DVFS log is found.
    """
    table = _load_dvfs_table(table_path)

    last_nm: str | None = None
    match_count = 0

    for line in lines:
        m = _DVFS_RE.search(line)
        if m:
            nm = m.group(1)
            if nm in table:
                last_nm = nm
                match_count += 1

    if last_nm is None:
        return None

    entry = table[last_nm]
    return DvfsResult(
        raw_nm=last_nm,
        dvfs_sn=entry["dvfs_sn"],
        sensor_place=entry["sensor_place"],
        resolution=entry.get("resolution"),
        fps=entry.get("fps"),
        stabilization=entry.get("stabilization", False),
        lme_active=entry.get("lme_active", False),
        camera_mode=entry.get("camera_mode"),
        isp_features=entry.get("isp_features", []),
        is_ssm=entry.get("is_ssm", False),
        resolution_ambiguous=entry.get("resolution_ambiguous", False),
    )
