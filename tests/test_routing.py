"""Tests for generation/routing.py — routing rule engine.

This module is the most complex in the codebase and requires thorough coverage.
Each test case corresponds to a known variant pattern from uc-camera-recording.yaml.
"""

import pytest
from generation.routing import compute_routing, RoutingResult


def _cond(**kwargs) -> dict:
    """Base conditions with safe defaults; override via kwargs."""
    base = {
        "sensor_place": "rear",
        "camera_mode": None,
        "stabilization": False,
        "lme_active": False,
        "fps": 30,
        "is_ssm": False,
        "isp_features": [],
        "codec": "HEVC_ENC",
        "hdr": "SDR",
    }
    base.update(kwargs)
    return base


def _edge(f, t):
    return {"from": f, "to": t}


# ── Node disable helpers ──────────────────────────────────────────────────────

def _has_node(r: RoutingResult, node: str) -> bool:
    return node in r.disabled_nodes

def _has_edge(r: RoutingResult, f: str, t: str) -> bool:
    return {"from": f, "to": t} in r.disabled_edges


# ── Single rear — no stabilization ───────────────────────────────────────────

class TestSingleRearNoStab:

    def test_rear_sensors_disabled(self):
        r = compute_routing(_cond())
        assert _has_node(r, "sensor_rear2")
        assert _has_node(r, "sensor_rear3")
        assert _has_node(r, "sensor_front")

    def test_rear_sensor_not_disabled(self):
        r = compute_routing(_cond())
        assert not _has_node(r, "sensor_rear")

    def test_sensor_edges_disabled(self):
        r = compute_routing(_cond())
        assert _has_edge(r, "sensor_rear2", "csispdp")
        assert _has_edge(r, "sensor_rear3", "csispdp")
        assert _has_edge(r, "sensor_front", "csispdp")

    def test_npu_always_disabled(self):
        r = compute_routing(_cond())
        assert _has_node(r, "npu")
        assert _has_edge(r, "csispdp", "npu")
        assert _has_edge(r, "npu", "mtnr")

    def test_lme_disabled_when_inactive(self):
        r = compute_routing(_cond(lme_active=False))
        assert _has_node(r, "lme")
        assert _has_edge(r, "lme", "mtnr")

    def test_eis_disabled_when_no_stabilization(self):
        r = compute_routing(_cond(stabilization=False))
        assert _has_node(r, "eis")
        assert _has_edge(r, "mcsc", "eis")
        assert _has_edge(r, "eis", "gdc_m")
        assert _has_edge(r, "eis", "gdc_o")

    def test_no_node_configs_for_basic_sdr(self):
        r = compute_routing(_cond(codec=None))
        assert "lme" not in r.node_configs
        assert "eis" not in r.node_configs


# ── SuperSteady ───────────────────────────────────────────────────────────────

class TestSuperSteady:

    def test_lme_not_disabled(self):
        r = compute_routing(_cond(stabilization="SuperSteady", lme_active=True))
        assert not _has_node(r, "lme")

    def test_eis_disabled(self):
        r = compute_routing(_cond(stabilization="SuperSteady", lme_active=True))
        assert _has_node(r, "eis")
        assert _has_edge(r, "mcsc", "eis")
        assert _has_edge(r, "eis", "gdc_m")
        assert _has_edge(r, "eis", "gdc_o")

    def test_lme_mode_is_supersteady(self):
        r = compute_routing(_cond(stabilization="SuperSteady", lme_active=True))
        assert r.node_configs.get("lme", {}).get("selected_mode") == "SuperSteady"

    def test_mcsc_to_gdc_direct_not_disabled(self):
        """SuperSteady: mcsc goes directly to gdc (no eis bypass)."""
        r = compute_routing(_cond(stabilization="SuperSteady", lme_active=True))
        assert not _has_edge(r, "mcsc", "gdc_m")
        assert not _has_edge(r, "mcsc", "gdc_o")


# ── SWVDIS (recursive) ────────────────────────────────────────────────────────

class TestSWVDIS:

    def test_eis_not_disabled(self):
        """EIS node is active for SWVDIS — it's the stabilization engine."""
        r = compute_routing(_cond(stabilization="SWVDIS", lme_active=True))
        assert not _has_node(r, "eis")

    def test_mcsc_direct_gdc_edges_disabled(self):
        """Direct mcsc→gdc paths are replaced by mcsc→eis→gdc."""
        r = compute_routing(_cond(stabilization="SWVDIS", lme_active=True))
        assert _has_edge(r, "mcsc", "gdc_m")
        assert _has_edge(r, "mcsc", "gdc_o")

    def test_eis_edges_not_disabled(self):
        r = compute_routing(_cond(stabilization="SWVDIS", lme_active=True))
        assert not _has_edge(r, "eis", "gdc_m")
        assert not _has_edge(r, "eis", "gdc_o")

    def test_lme_not_disabled(self):
        r = compute_routing(_cond(stabilization="SWVDIS", lme_active=True))
        assert not _has_node(r, "lme")

    def test_lme_mode_is_normal(self):
        r = compute_routing(_cond(stabilization="SWVDIS", lme_active=True))
        assert r.node_configs.get("lme", {}).get("selected_mode") == "Normal"


# ── OIS (optical only, no EIS/LME) ───────────────────────────────────────────

class TestOIS:

    def test_eis_disabled(self):
        r = compute_routing(_cond(stabilization="OIS", lme_active=False))
        assert _has_node(r, "eis")

    def test_lme_disabled(self):
        r = compute_routing(_cond(stabilization="OIS", lme_active=False))
        assert _has_node(r, "lme")


# ── Front camera ─────────────────────────────────────────────────────────────

class TestFrontCamera:

    def test_rear_sensors_disabled(self):
        r = compute_routing(_cond(sensor_place="front"))
        assert _has_node(r, "sensor_rear")
        assert _has_node(r, "sensor_rear2")
        assert _has_node(r, "sensor_rear3")

    def test_front_sensor_not_disabled(self):
        r = compute_routing(_cond(sensor_place="front"))
        assert not _has_node(r, "sensor_front")

    def test_rear_edges_disabled(self):
        r = compute_routing(_cond(sensor_place="front"))
        assert _has_edge(r, "sensor_rear", "csispdp")

    def test_high_speed_front_sensor_mode(self):
        r = compute_routing(_cond(sensor_place="front", fps=120))
        assert r.node_configs.get("sensor_front", {}).get("selected_mode") == "high_speed"


# ── Dual sync (rear dual) ─────────────────────────────────────────────────────

class TestDualSync:

    def test_rear3_and_front_disabled(self):
        r = compute_routing(_cond(camera_mode="dual_sync"))
        assert _has_node(r, "sensor_rear3")
        assert _has_node(r, "sensor_front")

    def test_rear1_and_rear2_not_disabled(self):
        r = compute_routing(_cond(camera_mode="dual_sync"))
        assert not _has_node(r, "sensor_rear")
        assert not _has_node(r, "sensor_rear2")


# ── Triple camera ─────────────────────────────────────────────────────────────

class TestTriple:

    def test_only_front_disabled(self):
        r = compute_routing(_cond(camera_mode="triple"))
        assert _has_node(r, "sensor_front")
        assert not _has_node(r, "sensor_rear")
        assert not _has_node(r, "sensor_rear2")
        assert not _has_node(r, "sensor_rear3")


# ── PiP / dual_async ─────────────────────────────────────────────────────────

class TestDualAsync:

    def test_rear2_rear3_disabled(self):
        r = compute_routing(_cond(camera_mode="dual_async", sensor_place="rear_and_front"))
        assert _has_node(r, "sensor_rear2")
        assert _has_node(r, "sensor_rear3")

    def test_rear1_and_front_active(self):
        r = compute_routing(_cond(camera_mode="dual_async", sensor_place="rear_and_front"))
        assert not _has_node(r, "sensor_rear")
        assert not _has_node(r, "sensor_front")


# ── High frame rate ───────────────────────────────────────────────────────────

class TestHighFrameRate:

    def test_fps120_sets_highspeed(self):
        r = compute_routing(_cond(fps=120))
        assert r.node_configs.get("sensor_rear", {}).get("selected_mode") == "high_speed"
        assert r.node_configs.get("mtnr", {}).get("selected_mode") == "HighSpeed"

    def test_fps240_sets_highspeed(self):
        r = compute_routing(_cond(fps=240))
        assert r.node_configs.get("mtnr", {}).get("selected_mode") == "HighSpeed"

    def test_fps30_no_highspeed(self):
        r = compute_routing(_cond(fps=30))
        assert r.node_configs.get("sensor_rear", {}).get("selected_mode") != "high_speed"
        assert r.node_configs.get("mtnr", {}).get("selected_mode") != "HighSpeed"

    def test_ssm_sets_highspeed(self):
        r = compute_routing(_cond(is_ssm=True, fps=None))
        assert r.node_configs.get("mtnr", {}).get("selected_mode") == "HighSpeed"

    def test_mfc_highspeed_on_120fps(self):
        r = compute_routing(_cond(fps=120, codec="HEVC_ENC"))
        assert r.node_configs.get("mfc_enc", {}).get("selected_mode") == "HighSpeed"

    def test_mfc_normal_on_30fps(self):
        r = compute_routing(_cond(fps=30, codec="HEVC_ENC"))
        assert r.node_configs.get("mfc_enc", {}).get("selected_mode") == "Normal"


# ── HDR ───────────────────────────────────────────────────────────────────────

class TestHDR:

    def test_hdr10_buffer_override(self):
        r = compute_routing(_cond(hdr="HDR10"))
        overrides = [o for o in r.buffer_overrides if o.get("buffer_id") == "GDC_O_MFC_BUF"]
        assert len(overrides) == 1
        assert overrides[0]["bitdepth"] == 10

    def test_hdr10plus_buffer_override(self):
        r = compute_routing(_cond(hdr="HDR10_PLUS"))
        overrides = [o for o in r.buffer_overrides if o.get("buffer_id") == "GDC_O_MFC_BUF"]
        assert len(overrides) == 1

    def test_sdr_no_buffer_override(self):
        r = compute_routing(_cond(hdr="SDR"))
        assert len(r.buffer_overrides) == 0


# ── ISP features ─────────────────────────────────────────────────────────────

class TestIspFeatures:

    def test_hf_sets_mtnr_flag(self):
        r = compute_routing(_cond(isp_features=["HF"]))
        assert r.node_configs.get("mtnr", {}).get("hf_enabled") is True

    def test_no_hf_no_flag(self):
        r = compute_routing(_cond(isp_features=[]))
        assert not r.node_configs.get("mtnr", {}).get("hf_enabled")


# ── MFC codec config ──────────────────────────────────────────────────────────

class TestMfcCodecConfig:

    def test_hevc_codec_set(self):
        r = compute_routing(_cond(codec="HEVC_ENC"))
        assert r.node_configs.get("mfc_enc", {}).get("codec") == "HEVC_ENC"

    def test_h264_codec_set(self):
        r = compute_routing(_cond(codec="H264_ENC"))
        assert r.node_configs.get("mfc_enc", {}).get("codec") == "H264_ENC"


# ── Edge cases ────────────────────────────────────────────────────────────────

class TestEdgeCases:

    def test_no_duplicate_disabled_nodes(self):
        r = compute_routing(_cond())
        # No duplicates
        assert len(r.disabled_nodes) == len(set(r.disabled_nodes))

    def test_no_duplicate_disabled_edges(self):
        r = compute_routing(_cond())
        seen = set()
        for e in r.disabled_edges:
            key = (e["from"], e["to"])
            assert key not in seen, f"Duplicate edge: {key}"
            seen.add(key)

    def test_result_is_routingresult_instance(self):
        r = compute_routing(_cond())
        assert isinstance(r, RoutingResult)
