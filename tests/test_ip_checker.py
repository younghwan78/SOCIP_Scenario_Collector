"""Tests for detection/ip_checker.py — extensible IP check runner."""

import pytest
import yaml
from detection.ip_checker import IpChecker
from tests.conftest import _HW_VAL_LME_ON


def _hwmap_line(hex_val: int) -> str:
    return f"[ 101.0] [@][0:---][HW]apply_setfile: hw_map (0x{hex_val:x})"


class TestIpCheckerLoad:

    def test_loads_from_yaml(self, ip_checks_path):
        checker = IpChecker.load(ip_checks_path)
        assert checker is not None

    def test_known_checks_present(self, ip_checks_path):
        checker = IpChecker.load(ip_checks_path)
        for name in ["dvfs", "hwmap", "mfc", "mcsc", "dpu"]:
            assert name in checker._checks, f"Missing check: {name}"

    def test_disabled_checks_excluded_from_run(self, ip_checks_path):
        """GDC is disabled=false in ip_checks.yaml — should not appear in run()."""
        checker = IpChecker.load(ip_checks_path)
        lines = []
        results = checker.run(lines=lines)
        assert "gdc" not in results


class TestIpCheckerDmesgRun:

    def test_dvfs_check_extracts_scenario_nm(self, ip_checks_path):
        checker = IpChecker.load(ip_checks_path)
        lines = ["[ 1.0] [@][DVFS] static scenario(39)-[rear_single_video_uhd30_supersteady_]"]
        results = checker.run(lines=lines)
        assert "dvfs" in results
        r = results["dvfs"]
        assert r.success is True
        assert r.fields["scenario_nm"] == "rear_single_video_uhd30_supersteady_"

    def test_dvfs_builds_dvfs_sn(self, ip_checks_path):
        checker = IpChecker.load(ip_checks_path)
        lines = ["[ 1.0] [@][DVFS] static scenario(39)-[rear_single_video_uhd30_supersteady_]"]
        results = checker.run(lines=lines)
        r = results["dvfs"]
        assert r.fields.get("dvfs_sn") == "IS_DVFS_SN_REAR_SINGLE_VIDEO_UHD30_SUPERSTEADY"

    def test_hwmap_check_extracts_hex(self, ip_checks_path):
        checker = IpChecker.load(ip_checks_path)
        lines = [_hwmap_line(_HW_VAL_LME_ON)]
        results = checker.run(lines=lines)
        assert "hwmap" in results
        r = results["hwmap"]
        assert r.success is True
        assert r.fields.get("lme_active") is True

    def test_hwmap_lme_inactive(self, ip_checks_path):
        from tests.conftest import _HW_VAL_LME_OFF
        checker = IpChecker.load(ip_checks_path)
        lines = [_hwmap_line(_HW_VAL_LME_OFF)]
        results = checker.run(lines=lines)
        r = results["hwmap"]
        assert r.fields.get("lme_active") is False

    def test_missing_pattern_returns_failure(self, ip_checks_path):
        checker = IpChecker.load(ip_checks_path)
        lines = ["no matching content here"]
        results = checker.run(lines=lines)
        assert results["dvfs"].success is False
        assert results["hwmap"].success is False

    def test_result_source_is_dmesg(self, ip_checks_path):
        checker = IpChecker.load(ip_checks_path)
        lines = ["[ 1.0] [@][DVFS] static scenario(1)-[rear_single_video_fhd30_]"]
        results = checker.run(lines=lines)
        assert results["dvfs"].source == "dmesg"


class TestIpCheckerManualCommands:

    def test_print_manual_commands_runs_without_error(self, ip_checks_path, capsys):
        checker = IpChecker.load(ip_checks_path)
        checker.print_manual_commands()
        out = capsys.readouterr().out
        # Should contain all enabled check names
        for name in ["dvfs", "hwmap", "mfc"]:
            assert name in out

    def test_print_single_ip(self, ip_checks_path, capsys):
        checker = IpChecker.load(ip_checks_path)
        checker.print_manual_commands("dvfs")
        out = capsys.readouterr().out
        assert "dvfs" in out
        assert "adb shell dmesg" in out


class TestIpCheckerExtensibility:

    def test_add_custom_check_via_yaml(self, tmp_path, ip_checks_path):
        """Adding a new entry to ip_checks.yaml should be picked up immediately."""
        import yaml
        with open(ip_checks_path) as f:
            data = yaml.safe_load(f)

        data["checks"]["test_custom"] = {
            "description": "Custom test check",
            "source": "dmesg",
            "enabled": True,
            "pattern": r'\[CUSTOM\] value=(\d+)',
            "capture_group": 1,
            "capture_field": "custom_value",
            "strategy": "last",
            "manual_fallback": {"commands": ["adb shell dmesg | grep CUSTOM"]},
        }
        custom_yaml = tmp_path / "ip_checks_custom.yaml"
        custom_yaml.write_text(yaml.dump(data))

        checker = IpChecker.load(custom_yaml)
        lines = ["[ 1.0] [CUSTOM] value=42"]
        results = checker.run(lines=lines)

        assert "test_custom" in results
        assert results["test_custom"].success is True
        assert results["test_custom"].fields["custom_value"] == "42"
