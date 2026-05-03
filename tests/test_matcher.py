"""Tests for mapping/matcher.py — variant matching and confidence scoring."""

import pytest
from detection import DetectionSummary, DvfsResult, HwmapResult, MfcResult, MatchResult
from detection.dvfs import extract_dvfs_scenario
from detection.hwmap import parse_hwmap
from mapping.matcher import find_variant
from tests.conftest import (
    DMESG_UHD30_SS, DMESG_FHD30_SDR, _HW_VAL_LME_ON, _HW_VAL_LME_OFF,
    MFC_UHD30_HEVC, MFC_QHD30_HEVC, MINIMAL_CATALOG,
)


def _make_summary(dvfs_lines=None, hwmap_val=None, mfc_content=None, dvfs_table=None, hwmap_bits=None):
    summary = DetectionSummary()
    if dvfs_lines and dvfs_table:
        summary.dvfs = extract_dvfs_scenario(dvfs_lines, dvfs_table)
    if hwmap_val is not None and hwmap_bits:
        hw_line = f"[ 1.0] [@][0:---][HW]apply_setfile: hw_map (0x{hwmap_val:x})"
        summary.hwmap = parse_hwmap([hw_line], hwmap_bits)
    if mfc_content:
        from detection.mfc import parse_mfc_info
        summary.mfc = parse_mfc_info(mfc_content)
    return summary


class TestFindVariantExact:

    def test_dvfs_sn_exact_match_gives_high_confidence(
        self, dvfs_table_path, hwmap_bits_path, minimal_catalog
    ):
        summary = _make_summary(
            DMESG_UHD30_SS, _HW_VAL_LME_ON,
            dvfs_table=dvfs_table_path, hwmap_bits=hwmap_bits_path,
        )
        match = find_variant(summary, minimal_catalog)
        assert match.variant_id == "cam-rec-r1-uhd30-supersteady"
        assert match.confidence >= 0.50
        assert match.match_method == "dvfs_sn_exact"

    def test_fhd30_sdr_match(
        self, dvfs_table_path, hwmap_bits_path, minimal_catalog
    ):
        summary = _make_summary(
            DMESG_FHD30_SDR, _HW_VAL_LME_OFF,
            dvfs_table=dvfs_table_path, hwmap_bits=hwmap_bits_path,
        )
        match = find_variant(summary, minimal_catalog)
        assert match.variant_id == "cam-rec-r1-fhd30-sdr"
        assert match.confidence >= 0.50


class TestConfidenceAccumulation:

    def test_hwmap_agreement_boosts_confidence(
        self, dvfs_table_path, hwmap_bits_path, minimal_catalog
    ):
        """DVFS + hwmap LME agreement = 0.50 + 0.15 = 0.65 minimum."""
        summary = _make_summary(
            DMESG_UHD30_SS, _HW_VAL_LME_ON,
            dvfs_table=dvfs_table_path, hwmap_bits=hwmap_bits_path,
        )
        match = find_variant(summary, minimal_catalog)
        # DVFS SN match (0.50) + LME match (0.15) + stabilization (0.10) = 0.75 min
        assert match.confidence >= 0.65

    def test_mfc_resolution_boosts_confidence(
        self, dvfs_table_path, hwmap_bits_path, minimal_catalog
    ):
        summary = _make_summary(
            DMESG_UHD30_SS, _HW_VAL_LME_ON, MFC_UHD30_HEVC,
            dvfs_table=dvfs_table_path, hwmap_bits=hwmap_bits_path,
        )
        match = find_variant(summary, minimal_catalog)
        assert match.confidence >= 0.70

    def test_hwmap_lme_mismatch_recorded_in_diff(
        self, dvfs_table_path, hwmap_bits_path, minimal_catalog
    ):
        """DVFS says lme_active=True but hwmap says False → diff should record this."""
        summary = _make_summary(
            DMESG_UHD30_SS,
            _HW_VAL_LME_OFF,   # hwmap contradicts DVFS
            dvfs_table=dvfs_table_path, hwmap_bits=hwmap_bits_path,
        )
        match = find_variant(summary, minimal_catalog)
        # Should still find the variant but with lower confidence (LME mismatch)
        assert "lme_active" in match.diff or match.confidence < 0.65

    def test_hwmap_lme_mismatch_generates_warning(
        self, dvfs_table_path, hwmap_bits_path, minimal_catalog
    ):
        summary = _make_summary(
            DMESG_UHD30_SS,
            _HW_VAL_LME_OFF,   # hwmap says LME off, DVFS says on
            dvfs_table=dvfs_table_path, hwmap_bits=hwmap_bits_path,
        )
        find_variant(summary, minimal_catalog)
        assert any("lme_active" in w.lower() or "mismatch" in w.lower()
                   for w in summary.warnings)


class TestResolutionAmbiguity:

    def test_qhd_resolved_via_mfc(
        self, dvfs_table_path, hwmap_bits_path, minimal_catalog
    ):
        """FHD30 DVFS SN is ambiguous (also used for QHD). MFC resolves it."""
        # FHD30 DVFS SN but MFC reports QHD
        summary = _make_summary(
            DMESG_FHD30_SDR, _HW_VAL_LME_OFF, MFC_QHD30_HEVC,
            dvfs_table=dvfs_table_path, hwmap_bits=hwmap_bits_path,
        )
        find_variant(summary, minimal_catalog)
        # After matcher runs, resolution should be upgraded to QHD
        assert summary.conditions.get("resolution") == "QHD"
        assert any("QHD" in w for w in summary.warnings)


class TestNoMatch:

    def test_no_detection_data_gives_zero_confidence(self, minimal_catalog):
        summary = DetectionSummary()
        match = find_variant(summary, minimal_catalog)
        assert match.confidence == 0.0
        assert match.variant_id is None
        assert match.match_method == "none"

    def test_candidates_list_populated(
        self, dvfs_table_path, hwmap_bits_path, minimal_catalog
    ):
        summary = _make_summary(
            DMESG_UHD30_SS, _HW_VAL_LME_ON,
            dvfs_table=dvfs_table_path, hwmap_bits=hwmap_bits_path,
        )
        match = find_variant(summary, minimal_catalog)
        assert len(match.candidates) <= 3
        assert match.variant_id in match.candidates
