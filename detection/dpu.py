"""Parse DPU composer state from /sys/kernel/debug/dri/0/state."""

from __future__ import annotations
import re

from detection import DpuResult

_PLANE_RE = re.compile(r'^plane\[')
_NV12_RE = re.compile(r'NV12|NV21', re.IGNORECASE)
_AR24_RE = re.compile(r'AR24|ARGB8888', re.IGNORECASE)


def parse_dpu_state(content: str) -> DpuResult | None:
    """Heuristically determine DPU composer from debugfs state."""
    if not content.strip():
        return None

    lines = content.splitlines()
    plane_lines = [l for l in lines if _PLANE_RE.match(l.strip())]
    plane_count = len(plane_lines)

    has_nv12 = bool(_NV12_RE.search(content))

    # >12 planes or no NV12 (pure GPU composition) → GPU_FALLBACK
    if plane_count > 12 or (plane_count > 0 and not has_nv12):
        composer = "GPU_FALLBACK"
    elif has_nv12:
        composer = "DPU_DIRECT"
    else:
        composer = "GPU_FALLBACK"

    return DpuResult(plane_count=plane_count, dpu_composer=composer)
