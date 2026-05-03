"""Tests for detection/mfc.py — MFC codec and resolution parsing."""

import pytest
from detection.mfc import parse_mfc_info
from tests.conftest import (
    MFC_UHD30_HEVC, MFC_FHD30_HEVC, MFC_QHD30_HEVC,
    MFC_8K24_HEVC, MFC_FHD30_H264, MFC_UHD30_APV,
)


class TestParseMfcInfo:

    def test_uhd30_hevc(self):
        result = parse_mfc_info(MFC_UHD30_HEVC)
        assert result is not None
        assert result.codec == "HEVC_ENC"
        assert result.resolution_w == 3840
        assert result.resolution_h == 2160
        assert result.fps == 30
        assert result.resolution_name == "UHD"

    def test_fhd30_hevc(self):
        result = parse_mfc_info(MFC_FHD30_HEVC)
        assert result is not None
        assert result.codec == "HEVC_ENC"
        assert result.resolution_name == "FHD"
        assert result.fps == 30

    def test_qhd30_hevc(self):
        """QHD 2560×1440 — critical for distinguishing from FHD SuperSteady."""
        result = parse_mfc_info(MFC_QHD30_HEVC)
        assert result is not None
        assert result.resolution_w == 2560
        assert result.resolution_h == 1440
        assert result.resolution_name == "QHD"

    def test_8k24_hevc(self):
        result = parse_mfc_info(MFC_8K24_HEVC)
        assert result is not None
        assert result.resolution_name == "8K"
        assert result.fps == 24

    def test_h264_codec(self):
        result = parse_mfc_info(MFC_FHD30_H264)
        assert result is not None
        assert result.codec == "H264_ENC"

    def test_apv_codec(self):
        result = parse_mfc_info(MFC_UHD30_APV)
        assert result is not None
        assert result.codec == "APV"

    def test_empty_content_returns_none(self):
        result = parse_mfc_info("")
        assert result is None

    def test_irrelevant_content_returns_none(self):
        result = parse_mfc_info("no mfc info here\njust some lines")
        assert result is None

    def test_multiline_uses_first_ctx(self):
        content = (
            "[CTX:0] HEVC Normal, YUV420, size: 3840x2160@30fps\n"
            "[CTX:1] H264 Normal, YUV420, size: 1920x1080@60fps\n"
        )
        result = parse_mfc_info(content)
        assert result is not None
        assert result.codec == "HEVC_ENC"
        assert result.resolution_name == "UHD"

    @pytest.mark.parametrize("w,h,expected", [
        (7680, 4320, "8K"),
        (3840, 2160, "UHD"),
        (2560, 1440, "QHD"),
        (1920, 1080, "FHD"),
        (1280,  720, "HD"),
    ])
    def test_resolution_name_mapping(self, w, h, expected):
        content = f"[CTX:0] HEVC Normal, YUV420, size: {w}x{h}@30fps\n"
        result = parse_mfc_info(content)
        assert result is not None
        assert result.resolution_name == expected
