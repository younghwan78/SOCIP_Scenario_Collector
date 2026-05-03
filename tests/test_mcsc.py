"""Tests for detection/mcsc.py — MCSC output DMA state parsing."""

import pytest
from detection.mcsc import parse_mcsc_outputs


def _out_line(port: int) -> str:
    return (
        f"[ 1.0] [@][0:---][HW:MCSC0]set_wdma_format: output[{port}] YUV420"
    )

def _hwfc_line() -> str:
    return "[ 1.0] [@][0:---][HW:MCSC0]set_hwfc: enable"


class TestParseMcscOutputs:

    def test_both_outputs_active(self):
        lines = [_out_line(0), _out_line(1)]
        result = parse_mcsc_outputs(lines)
        assert result is not None
        assert result.out0_dma is True
        assert result.out1_dma is True
        assert result.hwfc_enabled is False

    def test_preview_only(self):
        lines = [_out_line(0)]
        result = parse_mcsc_outputs(lines)
        assert result is not None
        assert result.out0_dma is True
        assert result.out1_dma is False

    def test_video_only(self):
        lines = [_out_line(1)]
        result = parse_mcsc_outputs(lines)
        assert result is not None
        assert result.out0_dma is False
        assert result.out1_dma is True

    def test_hwfc_detected(self):
        lines = [_out_line(0), _out_line(1), _hwfc_line()]
        result = parse_mcsc_outputs(lines)
        assert result is not None
        assert result.hwfc_enabled is True

    def test_no_mcsc_lines_returns_none(self):
        lines = ["unrelated log line"]
        result = parse_mcsc_outputs(lines)
        assert result is None

    def test_empty_lines_returns_none(self):
        result = parse_mcsc_outputs([])
        assert result is None

    def test_multiple_calls_same_port_idempotent(self):
        """Seeing output[0] twice should still result in out0_dma=True."""
        lines = [_out_line(0), _out_line(0), _out_line(0)]
        result = parse_mcsc_outputs(lines)
        assert result is not None
        assert result.out0_dma is True
        assert result.out1_dma is False
