"""Detection result dataclasses for scenario_collector."""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class DvfsResult:
    raw_nm: str               # e.g. "rear_single_video_uhd30_supersteady_"
    dvfs_sn: str              # e.g. "IS_DVFS_SN_REAR_SINGLE_VIDEO_UHD30_SUPERSTEADY"
    sensor_place: str         # "rear" | "front" | "rear_and_front"
    resolution: str | None    # "HD" | "FHD" | "QHD" | "UHD" | "8K" | None (SSM)
    fps: int | None           # None when SSM or ambiguous
    stabilization: str | bool # "SuperSteady" | "SWVDIS" | "OIS" | False
    lme_active: bool
    camera_mode: str | None   # "dual_sync" | "dual_async" | "triple" | None
    isp_features: list[str]   # ["HF"] or []
    is_ssm: bool
    resolution_ambiguous: bool  # True → QHD/FHD share SN, need MFC to distinguish


@dataclass
class HwmapResult:
    raw_hex: str
    lme_active: bool          # bit 16 (DEV_HW_LME0)
    mtnr0_active: bool        # bit 39
    msnr_active: bool         # bit 41
    active_hw_names: list[str]


@dataclass
class MfcResult:
    codec: str                # "HEVC_ENC" | "H264_ENC" | "APV"
    resolution_w: int
    resolution_h: int
    fps: int
    resolution_name: str      # "UHD" | "FHD" | "QHD" | "HD" | "8K"


@dataclass
class McscResult:
    out0_dma: bool            # preview path active
    out1_dma: bool            # video path active
    hwfc_enabled: bool


@dataclass
class DpuResult:
    plane_count: int
    dpu_composer: str         # "DPU_DIRECT" | "GPU_FALLBACK"


@dataclass
class MatchResult:
    variant_id: str | None
    confidence: float         # 0.0–1.0
    match_method: str         # "dvfs_sn_exact" | "conditions_fuzzy" | "none"
    diff: dict                # {field: (detected, catalog)} mismatched fields
    candidates: list[str]     # top 3 candidate variant IDs


@dataclass
class DetectionSummary:
    dvfs: DvfsResult | None = None
    hwmap: HwmapResult | None = None
    mcsc: McscResult | None = None
    mfc: MfcResult | None = None
    dpu: DpuResult | None = None
    conditions: dict = field(default_factory=dict)
    confidence: float = 0.0
    warnings: list[str] = field(default_factory=list)
