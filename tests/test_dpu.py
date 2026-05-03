"""Tests for detection/dpu.py — DPU composer state parsing."""

import pytest
from detection.dpu import parse_dpu_state
from tests.conftest import DPU_STATE_NV12, DPU_STATE_NO_NV12, DPU_STATE_MANY_PLANES


class TestParseDpuState:

    def test_nv12_present_is_dpu_direct(self):
        result = parse_dpu_state(DPU_STATE_NV12)
        assert result is not None
        assert result.dpu_composer == "DPU_DIRECT"

    def test_no_nv12_is_gpu_fallback(self):
        result = parse_dpu_state(DPU_STATE_NO_NV12)
        assert result is not None
        assert result.dpu_composer == "GPU_FALLBACK"

    def test_many_planes_is_gpu_fallback(self):
        """More than 12 planes indicates GPU composition regardless of format."""
        result = parse_dpu_state(DPU_STATE_MANY_PLANES)
        assert result is not None
        assert result.plane_count == 14
        assert result.dpu_composer == "GPU_FALLBACK"

    def test_plane_count_correct(self):
        result = parse_dpu_state(DPU_STATE_NV12)
        assert result is not None
        assert result.plane_count == 3  # DPU_STATE_NV12 has 3 plane[ lines

    def test_empty_content_returns_none(self):
        result = parse_dpu_state("")
        assert result is None

    def test_whitespace_only_returns_none(self):
        result = parse_dpu_state("   \n  \n  ")
        assert result is None

    def test_nv21_also_triggers_dpu_direct(self):
        content = "plane[0]: ...\n  format: NV21\n"
        result = parse_dpu_state(content)
        assert result is not None
        assert result.dpu_composer == "DPU_DIRECT"
