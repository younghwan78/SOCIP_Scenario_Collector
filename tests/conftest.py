"""Shared pytest fixtures for scenario_collector tests."""

import sys
from pathlib import Path

# Make scenario_collector/ importable regardless of where pytest is invoked
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pytest
import yaml

# ── Mapping file paths ────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def dvfs_table_path():
    return ROOT / "mapping" / "dvfs_table.yaml"


@pytest.fixture(scope="session")
def hwmap_bits_path():
    return ROOT / "mapping" / "hwmap_bits.yaml"


@pytest.fixture(scope="session")
def ip_checks_path():
    return ROOT / "mapping" / "ip_checks.yaml"


@pytest.fixture(scope="session")
def catalog_path():
    p = ROOT / "catalog" / "recording_variants.yaml"
    if not p.exists():
        pytest.skip("recording_variants.yaml not generated. Run: python3 catalog/extract.py")
    return p


@pytest.fixture(scope="session")
def pipeline_base_path():
    p = ROOT / "catalog" / "pipeline_base.yaml"
    if not p.exists():
        pytest.skip("pipeline_base.yaml not generated. Run: python3 catalog/extract.py")
    return p


# ── Sample dmesg lines ────────────────────────────────────────────────────────

# Canonical recording scenario: Rear UHD30 SuperSteady
# hw_map value: bits 1,7,14,16,18,23,39,41 → 3AA0,MCSC0,YPP,LME0,BYRP0,RGBP0,MTNR0,MSNR
_HW_VAL_LME_ON  = (1<<1)|(1<<7)|(1<<14)|(1<<16)|(1<<18)|(1<<23)|(1<<39)|(1<<41)
_HW_VAL_LME_OFF = (1<<1)|(1<<7)|(1<<14)|          (1<<18)|(1<<23)|(1<<39)|(1<<41)

DMESG_UHD30_SS = [
    "[ 100.000] [@][DVFS] static scenario(39)-[rear_single_video_uhd30_supersteady_]",
    f"[ 101.000] [@][0:---][HW]apply_setfile: hw_map (0x{_HW_VAL_LME_ON:x})",
]

DMESG_FHD30_SDR = [
    "[ 100.000] [@][DVFS] static scenario(1)-[rear_single_video_fhd30_]",
    f"[ 101.000] [@][0:---][HW]apply_setfile: hw_map (0x{_HW_VAL_LME_OFF:x})",
]

DMESG_FHD30_SWVDIS = [
    "[ 100.000] [@][DVFS] static scenario(3)-[rear_single_video_fhd30_recursive_]",
    f"[ 101.000] [@][0:---][HW]apply_setfile: hw_map (0x{_HW_VAL_LME_ON:x})",
]

DMESG_FRONT_FHD30 = [
    "[ 100.000] [@][DVFS] static scenario(71)-[front_single_video_fhd30_]",
    f"[ 101.000] [@][0:---][HW]apply_setfile: hw_map (0x{_HW_VAL_LME_OFF:x})",
]

DMESG_TRANSITION = [
    # Two DVFS lines — only last should be used
    "[ 50.000] [@][DVFS] static scenario(1)-[rear_single_video_fhd30_]",
    "[ 100.000] [@][DVFS] static scenario(39)-[rear_single_video_uhd30_supersteady_]",
    f"[ 101.000] [@][0:---][HW]apply_setfile: hw_map (0x{_HW_VAL_LME_ON:x})",
]

# ── Sample MFC content ────────────────────────────────────────────────────────

MFC_UHD30_HEVC  = "[CTX:0] HEVC Normal, YUV420, size: 3840x2160@30fps\n"
MFC_FHD30_HEVC  = "[CTX:0] HEVC Normal, YUV420, size: 1920x1080@30fps\n"
MFC_QHD30_HEVC  = "[CTX:0] HEVC Normal, YUV420, size: 2560x1440@30fps\n"
MFC_8K24_HEVC   = "[CTX:0] HEVC Normal, YUV420, size: 7680x4320@24fps\n"
MFC_FHD30_H264  = "[CTX:0] H264 Normal, YUV420, size: 1920x1080@30fps\n"
MFC_UHD30_APV   = "[CTX:0] APV Normal, YUV420, size: 3840x2160@30fps\n"

# ── Sample DPU state ──────────────────────────────────────────────────────────

DPU_STATE_NV12 = "\n".join([
    "plane[0]: ...",
    "  format: NV12",
    "plane[1]: ...",
    "  format: AR24",
    "plane[2]: ...",
    "  format: AR24",
])

DPU_STATE_NO_NV12 = "\n".join([
    "plane[0]: ...",
    "  format: AR24",
    "plane[1]: ...",
    "  format: AR24",
])

DPU_STATE_MANY_PLANES = "\n".join(
    [f"plane[{i}]: ..." for i in range(14)]
)

# ── Minimal in-memory catalog for matcher tests ───────────────────────────────

MINIMAL_CATALOG = [
    {
        "id": "cam-rec-r1-fhd30-sdr",
        "severity": "light",
        "design_conditions": {
            "dvfs_sn": "IS_DVFS_SN_REAR_SINGLE_VIDEO_FHD30",
            "sensor_place": "rear",
            "resolution": "FHD",
            "fps": 30,
            "stabilization": False,
            "lme_active": False,
            "camera_mode": None,
            "codec": "HEVC_ENC",
        },
    },
    {
        "id": "cam-rec-r1-uhd30-supersteady",
        "severity": "medium",
        "design_conditions": {
            "dvfs_sn": "IS_DVFS_SN_REAR_SINGLE_VIDEO_UHD30_SUPERSTEADY",
            "sensor_place": "rear",
            "resolution": "UHD",
            "fps": 30,
            "stabilization": "SuperSteady",
            "lme_active": True,
            "camera_mode": None,
            "codec": "HEVC_ENC",
        },
    },
    {
        "id": "cam-rec-r1-fhd30-vdis",
        "severity": "light",
        "design_conditions": {
            "dvfs_sn": "IS_DVFS_SN_REAR_SINGLE_VIDEO_FHD30_RECURSIVE",
            "sensor_place": "rear",
            "resolution": "FHD",
            "fps": 30,
            "stabilization": "SWVDIS",
            "lme_active": True,
            "camera_mode": None,
            "codec": "HEVC_ENC",
        },
    },
    {
        "id": "cam-rec-f1-fhd30",
        "severity": "light",
        "design_conditions": {
            "dvfs_sn": "IS_DVFS_SN_FRONT_SINGLE_VIDEO_FHD30",
            "sensor_place": "front",
            "resolution": "FHD",
            "fps": 30,
            "stabilization": False,
            "lme_active": False,
            "camera_mode": None,
            "codec": "HEVC_ENC",
        },
    },
    {
        "id": "cam-rec-r2-uhd30",
        "severity": "medium",
        "design_conditions": {
            "dvfs_sn": "IS_DVFS_SN_REAR_DUAL_VIDEO_UHD30",
            "sensor_place": "rear",
            "resolution": "UHD",
            "fps": 30,
            "stabilization": False,
            "lme_active": False,
            "camera_mode": "dual_sync",
            "codec": "HEVC_ENC",
        },
    },
]


@pytest.fixture(scope="session")
def minimal_catalog(tmp_path_factory):
    """Write minimal catalog to a temp file, return its path."""
    p = tmp_path_factory.mktemp("catalog") / "variants.yaml"
    p.write_text(yaml.dump(MINIMAL_CATALOG))
    return p
