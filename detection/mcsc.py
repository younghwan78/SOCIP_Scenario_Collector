"""Parse MCSC output DMA state from dmesg logs."""

from __future__ import annotations
import re

from detection import McscResult

# Pablo log: [@][N:STATE][HW:MCSC0]set_wdma_format: output[N] ...
_MCSC_OUT_RE = re.compile(
    r'\[@\]\[\d+:[^\]]+\]\[HW:MCSC\d+\]set_wdma_format: output\[(\d+)\]'
)
_HWFC_RE = re.compile(
    r'\[@\]\[\d+:[^\]]+\]\[HW:MCSC\d+\].*hwfc.*(?:enable|on)',
    re.IGNORECASE,
)


def parse_mcsc_outputs(lines: list[str]) -> McscResult | None:
    """Detect which MCSC output DMA ports are active from dmesg."""
    out0 = False
    out1 = False
    hwfc = False

    found_any = False
    for line in lines:
        m = _MCSC_OUT_RE.search(line)
        if m:
            found_any = True
            idx = int(m.group(1))
            if idx == 0:
                out0 = True
            elif idx == 1:
                out1 = True
        if _HWFC_RE.search(line):
            hwfc = True

    if not found_any:
        return None

    return McscResult(out0_dma=out0, out1_dma=out1, hwfc_enabled=hwfc)
