"""Tests for detection/dvfs.py — DVFS scenario extraction."""

import pytest
import yaml
from detection.dvfs import extract_dvfs_scenario
from tests.conftest import (
    DMESG_UHD30_SS, DMESG_FHD30_SDR, DMESG_FHD30_SWVDIS,
    DMESG_FRONT_FHD30, DMESG_TRANSITION,
)


class TestExtractDvfsScenario:

    def test_uhd30_supersteady_basic(self, dvfs_table_path):
        result = extract_dvfs_scenario(DMESG_UHD30_SS, dvfs_table_path)
        assert result is not None
        assert result.dvfs_sn == "IS_DVFS_SN_REAR_SINGLE_VIDEO_UHD30_SUPERSTEADY"
        assert result.sensor_place == "rear"
        assert result.resolution == "UHD"
        assert result.fps == 30
        assert result.stabilization == "SuperSteady"
        assert result.lme_active is True
        assert result.is_ssm is False
        assert result.resolution_ambiguous is False

    def test_fhd30_sdr(self, dvfs_table_path):
        result = extract_dvfs_scenario(DMESG_FHD30_SDR, dvfs_table_path)
        assert result is not None
        assert result.dvfs_sn == "IS_DVFS_SN_REAR_SINGLE_VIDEO_FHD30"
        assert result.stabilization is False
        assert result.lme_active is False
        # FHD30 is resolution_ambiguous (QHD shares same SN)
        assert result.resolution_ambiguous is True

    def test_swvdis_lme_active(self, dvfs_table_path):
        result = extract_dvfs_scenario(DMESG_FHD30_SWVDIS, dvfs_table_path)
        assert result is not None
        assert result.stabilization == "SWVDIS"
        assert result.lme_active is True
        assert result.resolution_ambiguous is False

    def test_front_camera(self, dvfs_table_path):
        result = extract_dvfs_scenario(DMESG_FRONT_FHD30, dvfs_table_path)
        assert result is not None
        assert result.sensor_place == "front"
        assert result.dvfs_sn == "IS_DVFS_SN_FRONT_SINGLE_VIDEO_FHD30"

    def test_transition_uses_last_entry(self, dvfs_table_path):
        """When recording switches scenario, only the last DVFS log is used."""
        result = extract_dvfs_scenario(DMESG_TRANSITION, dvfs_table_path)
        assert result is not None
        # Last line is UHD30 SuperSteady, not FHD30
        assert result.dvfs_sn == "IS_DVFS_SN_REAR_SINGLE_VIDEO_UHD30_SUPERSTEADY"

    def test_no_dvfs_lines_returns_none(self, dvfs_table_path):
        lines = ["[ 100.0] totally unrelated log line"]
        result = extract_dvfs_scenario(lines, dvfs_table_path)
        assert result is None

    def test_empty_lines_returns_none(self, dvfs_table_path):
        result = extract_dvfs_scenario([], dvfs_table_path)
        assert result is None

    def test_non_recording_dvfs_ignored(self, dvfs_table_path):
        """Photo/preview DVFS scenarios are not in the recording table."""
        lines = ["[ 1.0] [@][DVFS] static scenario(5)-[rear_single_photo_]"]
        result = extract_dvfs_scenario(lines, dvfs_table_path)
        assert result is None

    def test_ssm_scenario(self, dvfs_table_path):
        lines = ["[ 1.0] [@][DVFS] static scenario(56)-[rear_single_ssm_]"]
        result = extract_dvfs_scenario(lines, dvfs_table_path)
        assert result is not None
        assert result.is_ssm is True
        assert result.resolution is None
        assert result.fps is None

    def test_dvfs_sn_construction(self, dvfs_table_path):
        """dvfs_sn is always IS_DVFS_SN_ + upper(raw_nm.rstrip('_'))."""
        lines = ["[ 1.0] [@][DVFS] static scenario(16)-[rear_single_video_uhd120_]"]
        result = extract_dvfs_scenario(lines, dvfs_table_path)
        assert result is not None
        assert result.dvfs_sn == "IS_DVFS_SN_REAR_SINGLE_VIDEO_UHD120"
        assert result.raw_nm == "rear_single_video_uhd120_"

    def test_pip_dual_scenario(self, dvfs_table_path):
        lines = ["[ 1.0] [@][DVFS] static scenario(88)-[pip_dual_video_fhd30_]"]
        result = extract_dvfs_scenario(lines, dvfs_table_path)
        assert result is not None
        assert result.sensor_place == "rear_and_front"
        assert result.camera_mode == "dual_async"

    def test_triple_scenario(self, dvfs_table_path):
        lines = ["[ 1.0] [@][DVFS] static scenario(93)-[triple_video_fhd30_]"]
        result = extract_dvfs_scenario(lines, dvfs_table_path)
        assert result is not None
        assert result.camera_mode == "triple"

    def test_dvfs_table_has_all_44_entries(self, dvfs_table_path):
        with open(dvfs_table_path) as f:
            table = yaml.safe_load(f)
        assert len(table) == 44, f"Expected 44 recording entries, got {len(table)}"

    def test_all_entries_have_required_fields(self, dvfs_table_path):
        required = ["dvfs_sn", "sensor_place", "stabilization", "lme_active", "is_ssm"]
        with open(dvfs_table_path) as f:
            table = yaml.safe_load(f)
        for nm, entry in table.items():
            for field in required:
                assert field in entry, f"{nm} missing field: {field}"
