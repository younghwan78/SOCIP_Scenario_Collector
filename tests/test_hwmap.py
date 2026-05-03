"""Tests for detection/hwmap.py — hw_map bitmask parsing."""

import pytest
from detection.hwmap import parse_hwmap
from tests.conftest import _HW_VAL_LME_ON, _HW_VAL_LME_OFF


def _hwmap_line(hex_val: int) -> str:
    return f"[ 101.0] [@][0:---][HW]apply_setfile: hw_map (0x{hex_val:x})"


class TestParseHwmap:

    def test_lme_active_when_bit16_set(self, hwmap_bits_path):
        lines = [_hwmap_line(_HW_VAL_LME_ON)]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is not None
        assert result.lme_active is True

    def test_lme_inactive_when_bit16_clear(self, hwmap_bits_path):
        lines = [_hwmap_line(_HW_VAL_LME_OFF)]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is not None
        assert result.lme_active is False

    def test_mtnr0_active_when_bit39_set(self, hwmap_bits_path):
        val = 1 << 39
        lines = [_hwmap_line(val)]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is not None
        assert result.mtnr0_active is True

    def test_msnr_active_when_bit41_set(self, hwmap_bits_path):
        val = 1 << 41
        lines = [_hwmap_line(val)]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is not None
        assert result.msnr_active is True

    def test_all_key_bits_in_typical_recording(self, hwmap_bits_path):
        """Typical recording: 3AA0(1), MCSC0(7), YPP(14), LME0(16), BYRP0(18), RGBP0(23), MTNR0(39), MSNR(41)."""
        lines = [_hwmap_line(_HW_VAL_LME_ON)]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is not None
        assert result.lme_active is True
        assert result.mtnr0_active is True
        assert result.msnr_active is True
        assert "3AA0" in result.active_hw_names
        assert "MCSC0" in result.active_hw_names
        assert "LME0" in result.active_hw_names
        assert "MTNR0" in result.active_hw_names
        assert "MSNR" in result.active_hw_names

    def test_raw_hex_preserved(self, hwmap_bits_path):
        lines = [_hwmap_line(0x10000)]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is not None
        assert result.raw_hex == "0x10000"

    def test_last_line_used_on_multiple_entries(self, hwmap_bits_path):
        """Multiple apply_setfile lines → last one wins."""
        lines = [
            _hwmap_line(_HW_VAL_LME_OFF),   # LME off
            _hwmap_line(_HW_VAL_LME_ON),    # LME on
        ]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is not None
        assert result.lme_active is True  # last line has LME on

    def test_lme1_bit17_does_not_trigger_lme_active(self, hwmap_bits_path):
        """Bit 17 is LME1, not LME0. Should not set lme_active."""
        val_lme1_only = 1 << 17
        lines = [_hwmap_line(val_lme1_only)]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is not None
        assert result.lme_active is False
        assert "LME1" in result.active_hw_names
        assert "LME0" not in result.active_hw_names

    def test_no_hwmap_line_returns_none(self, hwmap_bits_path):
        lines = ["[ 1.0] some unrelated log"]
        result = parse_hwmap(lines, hwmap_bits_path)
        assert result is None

    def test_empty_lines_returns_none(self, hwmap_bits_path):
        result = parse_hwmap([], hwmap_bits_path)
        assert result is None

    def test_hwmap_bits_yaml_has_s5e9965(self, hwmap_bits_path):
        import yaml
        with open(hwmap_bits_path) as f:
            data = yaml.safe_load(f)
        assert "s5e9965" in data
        bits = data["s5e9965"]
        assert bits[16] == "LME0"
        assert bits[39] == "MTNR0"
        assert bits[41] == "MSNR"
