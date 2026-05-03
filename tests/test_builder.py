"""Tests for generation/builder.py — YAML document construction."""

import pytest
from generation.builder import build_variant_yaml, _generate_variant_id, _estimate_severity
from detection import DetectionSummary, MatchResult


def _match(vid: str = "cam-rec-r1-test", confidence: float = 0.75) -> MatchResult:
    return MatchResult(
        variant_id=vid,
        confidence=confidence,
        match_method="dvfs_sn_exact",
        diff={},
        candidates=[vid],
    )


def _summary(conditions: dict, confidence: float = 0.75) -> DetectionSummary:
    s = DetectionSummary()
    s.conditions = conditions
    s.confidence = confidence
    return s


BASE_CONDITIONS = {
    "sensor_place": "rear",
    "resolution": "UHD",
    "fps": 30,
    "stabilization": "SuperSteady",
    "lme_active": True,
    "camera_mode": None,
    "isp_features": [],
    "is_ssm": False,
    "dvfs_sn": "IS_DVFS_SN_REAR_SINGLE_VIDEO_UHD30_SUPERSTEADY",
    "codec": "HEVC_ENC",
    "hdr": "SDR",
}


class TestBuildVariantYaml:

    def test_output_has_required_schema_fields(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS), _match(), pipeline_base_path, "uc-camera-recording"
        )
        assert doc["schema_version"] == "2.2"
        assert doc["kind"] == "scenario.usecase"
        assert doc["id"] == "uc-camera-recording"
        assert "pipeline" in doc
        assert "variants" in doc

    def test_exactly_one_variant(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS), _match(), pipeline_base_path, "uc-camera-recording"
        )
        assert len(doc["variants"]) == 1

    def test_variant_id_from_match(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS), _match("cam-rec-r1-uhd30-supersteady"),
            pipeline_base_path, "uc-camera-recording"
        )
        assert doc["variants"][0]["id"] == "cam-rec-r1-uhd30-supersteady"

    def test_variant_id_override(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS), _match(),
            pipeline_base_path, "uc-camera-recording",
            variant_id_override="my-custom-variant-id",
        )
        assert doc["variants"][0]["id"] == "my-custom-variant-id"

    def test_routing_switch_present(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS), _match(), pipeline_base_path, "uc-camera-recording"
        )
        v = doc["variants"][0]
        assert "routing_switch" in v
        assert "disabled_nodes" in v["routing_switch"]

    def test_node_configs_present_for_supersteady(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS), _match(), pipeline_base_path, "uc-camera-recording"
        )
        v = doc["variants"][0]
        assert "node_configs" in v
        assert "lme" in v["node_configs"]
        assert v["node_configs"]["lme"]["selected_mode"] == "SuperSteady"

    def test_metadata_includes_confidence(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS, confidence=0.85), _match(confidence=0.85),
            pipeline_base_path, "uc-camera-recording"
        )
        assert doc["metadata"]["match_confidence"] == 0.85

    def test_warnings_included_in_metadata(self, pipeline_base_path):
        s = _summary(BASE_CONDITIONS)
        s.warnings = ["Test warning message"]
        doc = build_variant_yaml(s, _match(), pipeline_base_path, "uc-camera-recording")
        assert "warnings" in doc["metadata"]
        assert "Test warning message" in doc["metadata"]["warnings"]

    def test_no_warnings_key_when_empty(self, pipeline_base_path):
        s = _summary(BASE_CONDITIONS)
        s.warnings = []
        doc = build_variant_yaml(s, _match(), pipeline_base_path, "uc-camera-recording")
        assert "warnings" not in doc["metadata"]

    def test_design_conditions_in_variant(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS), _match(), pipeline_base_path, "uc-camera-recording"
        )
        v = doc["variants"][0]
        assert "design_conditions" in v
        assert v["design_conditions"]["resolution"] == "UHD"

    def test_pipeline_has_21_nodes(self, pipeline_base_path):
        doc = build_variant_yaml(
            _summary(BASE_CONDITIONS), _match(), pipeline_base_path, "uc-camera-recording"
        )
        assert len(doc["pipeline"]["nodes"]) == 21


class TestGenerateVariantId:

    @pytest.mark.parametrize("conditions,expected_parts", [
        # Single rear UHD30 SuperSteady
        ({"sensor_place": "rear", "resolution": "uhd", "fps": 30,
          "stabilization": "SuperSteady", "camera_mode": None,
          "is_ssm": False, "isp_features": [], "hdr": "SDR", "codec": "HEVC_ENC"},
         ["r1", "uhd", "30", "supersteady"]),

        # Front FHD30
        ({"sensor_place": "front", "resolution": "fhd", "fps": 30,
          "stabilization": False, "camera_mode": None,
          "is_ssm": False, "isp_features": [], "hdr": "SDR", "codec": "HEVC_ENC"},
         ["f1", "fhd", "30"]),

        # Rear dual sync UHD30
        ({"sensor_place": "rear", "resolution": "uhd", "fps": 30,
          "stabilization": False, "camera_mode": "dual_sync",
          "is_ssm": False, "isp_features": [], "hdr": "SDR", "codec": "HEVC_ENC"},
         ["r2", "uhd"]),

        # PiP (dual_async)
        ({"sensor_place": "rear_and_front", "resolution": "fhd", "fps": 30,
          "stabilization": False, "camera_mode": "dual_async",
          "is_ssm": False, "isp_features": [], "hdr": "SDR", "codec": "HEVC_ENC"},
         ["pip"]),

        # SSM
        ({"sensor_place": "rear", "resolution": "fhd", "fps": 240,
          "stabilization": False, "camera_mode": None,
          "is_ssm": True, "isp_features": [], "hdr": "SDR", "codec": "HEVC_ENC"},
         ["ssm"]),

        # UHD30 HF
        ({"sensor_place": "rear", "resolution": "uhd", "fps": 30,
          "stabilization": False, "camera_mode": None,
          "is_ssm": False, "isp_features": ["HF"], "hdr": "SDR", "codec": "HEVC_ENC"},
         ["hf"]),
    ])
    def test_variant_id_contains_expected_parts(self, conditions, expected_parts):
        vid = _generate_variant_id(conditions)
        for part in expected_parts:
            assert part in vid, f"Expected '{part}' in variant_id '{vid}'"

    def test_variant_id_starts_with_cam_rec(self):
        vid = _generate_variant_id({"sensor_place": "rear", "resolution": "fhd",
                                     "fps": 30, "stabilization": False,
                                     "camera_mode": None, "is_ssm": False,
                                     "isp_features": [], "hdr": "SDR", "codec": "HEVC_ENC"})
        assert vid.startswith("cam-rec-")


class TestEstimateSeverity:

    @pytest.mark.parametrize("conditions,expected", [
        ({"resolution": "8K", "fps": 30, "stabilization": False}, "heavy"),
        ({"resolution": "UHD", "fps": 120, "stabilization": False}, "heavy"),
        ({"resolution": "UHD", "fps": 60, "stabilization": False}, "heavy"),
        ({"resolution": "UHD", "fps": 30, "stabilization": False}, "medium"),
        ({"resolution": "FHD", "fps": 30, "stabilization": "SuperSteady"}, "medium"),
        ({"resolution": "FHD", "fps": 30, "stabilization": "SWVDIS"}, "medium"),
        ({"resolution": "FHD", "fps": 30, "stabilization": False}, "light"),
        ({"resolution": "HD",  "fps": 30, "stabilization": False}, "light"),
    ])
    def test_severity_estimation(self, conditions, expected):
        assert _estimate_severity(conditions) == expected
