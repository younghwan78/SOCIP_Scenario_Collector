"""Parse MFC codec and resolution from /sys/kernel/debug/mfc/mfc_info."""

from __future__ import annotations
import re

from detection import MfcResult

# e.g. "[CTX:0] HEVC Normal, YUV420, size: 3840x2160@30fps"
_MFC_RE = re.compile(
    r'\[CTX:\d+\]\s+(\w+)\s+\w+,\s+\w+,\s+size:\s+(\d+)x(\d+)@(\d+)fps'
)

_CODEC_MAP = {
    "HEVC": "HEVC_ENC",
    "H264": "H264_ENC",
    "AVC":  "H264_ENC",
    "APV":  "APV",
}

_RESOLUTION_MAP = [
    (7680, 4320, "8K"),
    (3840, 2160, "UHD"),
    (2560, 1440, "QHD"),
    (1920, 1080, "FHD"),
    (1280,  720, "HD"),
]


def _resolution_name(w: int, h: int) -> str:
    for rw, rh, name in _RESOLUTION_MAP:
        if w >= rw and h >= rh:
            return name
    return f"{w}x{h}"


def parse_mfc_info(content: str) -> MfcResult | None:
    """Parse MFC debug info content. Returns the first encoder context found."""
    for line in content.splitlines():
        m = _MFC_RE.search(line)
        if m:
            raw_codec, w_s, h_s, fps_s = m.groups()
            w, h, fps = int(w_s), int(h_s), int(fps_s)
            codec_key = raw_codec.upper()
            codec = _CODEC_MAP.get(codec_key, raw_codec + "_ENC")
            return MfcResult(
                codec=codec,
                resolution_w=w,
                resolution_h=h,
                fps=fps,
                resolution_name=_resolution_name(w, h),
            )
    return None
