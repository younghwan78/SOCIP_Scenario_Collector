"""Interactive manual scenario entry wizard."""

from __future__ import annotations
import click

from detection import DetectionSummary, DvfsResult, MfcResult, MatchResult


_SENSOR_PLACES = ["rear", "front", "rear_and_front"]
_RESOLUTIONS = ["HD", "FHD", "QHD", "UHD", "8K"]
_STABILIZATIONS = ["false", "OIS", "SWVDIS", "SuperSteady"]
_CAMERA_MODES = ["null", "dual_sync", "dual_async", "triple"]
_CODECS = ["HEVC_ENC", "H264_ENC", "APV"]
_HDR_OPTIONS = ["SDR", "HDR10", "HDR10_PLUS"]


def _choice(prompt: str, options: list[str], default: str) -> str:
    choices_str = "/".join(options)
    while True:
        val = click.prompt(f"{prompt} [{choices_str}]", default=default)
        if val in options:
            return val
        click.echo(f"  Invalid choice. Pick one of: {choices_str}")


def _int_prompt(prompt: str, default: int) -> int:
    while True:
        val = click.prompt(prompt, default=str(default))
        try:
            return int(val)
        except ValueError:
            click.echo("  Please enter a number.")


class ManualWizard:
    """Step-by-step wizard for manually specifying a recording scenario."""

    def run(self) -> tuple[DetectionSummary, MatchResult]:
        click.echo("\n=== Manual Scenario Entry Wizard ===")
        click.echo("Press Enter to accept defaults.\n")

        sensor_place = _choice("Sensor placement", _SENSOR_PLACES, "rear")
        resolution = _choice("Resolution", _RESOLUTIONS, "FHD")
        fps = _int_prompt("Frame rate (fps)", 30)
        stabilization_s = _choice("Stabilization", _STABILIZATIONS, "false")
        stabilization = False if stabilization_s == "false" else stabilization_s

        camera_mode_s = _choice("Camera mode", _CAMERA_MODES, "null")
        camera_mode = None if camera_mode_s == "null" else camera_mode_s

        lme_active = click.confirm("LME active?", default=False)
        is_ssm = click.confirm("SSM (Super Slow Motion)?", default=False)
        hf = click.confirm("HF (High Fidelity) ISP feature?", default=False)

        codec = _choice("MFC codec", _CODECS, "HEVC_ENC")
        hdr = _choice("HDR mode", _HDR_OPTIONS, "SDR")
        dpu_layer_count = _int_prompt("DPU layer count", 3)
        audio = click.confirm("Audio recording?", default=True)

        # Build synthetic DVFS SN from manual inputs
        sn_parts = []
        if sensor_place == "rear_and_front":
            sn_parts.append("PIP_DUAL_VIDEO")
        elif sensor_place == "front":
            sn_parts.append("FRONT_SINGLE_VIDEO")
        elif camera_mode == "dual_sync":
            sn_parts.append("REAR_DUAL_VIDEO")
        elif camera_mode == "triple":
            sn_parts.append("TRIPLE_VIDEO")
        else:
            sn_parts.append("REAR_SINGLE_VIDEO" if not is_ssm else "REAR_SINGLE_SSM")

        if not is_ssm:
            sn_parts.append(f"{resolution}{fps}")
            if stabilization == "SuperSteady":
                sn_parts.append("SUPERSTEADY")
            elif stabilization == "SWVDIS":
                sn_parts.append("RECURSIVE")
            if hf:
                sn_parts.append("HF")

        dvfs_sn = "IS_DVFS_SN_" + "_".join(sn_parts)

        dvfs = DvfsResult(
            raw_nm="(manual)",
            dvfs_sn=dvfs_sn,
            sensor_place=sensor_place,
            resolution=resolution,
            fps=fps,
            stabilization=stabilization,
            lme_active=lme_active,
            camera_mode=camera_mode,
            isp_features=["HF"] if hf else [],
            is_ssm=is_ssm,
            resolution_ambiguous=False,
        )

        mfc = MfcResult(
            codec=codec,
            resolution_w=0,
            resolution_h=0,
            fps=fps,
            resolution_name=resolution,
        )

        conditions = {
            "sensor_place": sensor_place,
            "resolution": resolution,
            "fps": fps,
            "stabilization": stabilization,
            "lme_active": lme_active,
            "camera_mode": camera_mode,
            "isp_features": ["HF"] if hf else [],
            "is_ssm": is_ssm,
            "dvfs_sn": dvfs_sn,
            "codec": codec,
            "hdr": hdr,
            "dpu_layer_count": dpu_layer_count,
            "audio": audio,
        }

        summary = DetectionSummary(dvfs=dvfs, mfc=mfc, conditions=conditions)
        summary.confidence = 1.0

        match = MatchResult(
            variant_id=None,
            confidence=1.0,
            match_method="manual",
            diff={},
            candidates=[],
        )

        click.echo("\nScenario configured:")
        for k, v in conditions.items():
            click.echo(f"  {k}: {v}")
        click.echo()

        return summary, match
