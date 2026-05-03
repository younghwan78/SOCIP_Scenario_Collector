#!/usr/bin/env python3
"""scenario_collector — detect and generate camera recording scenario YAML.

Usage examples:
    # [권장] 시나리오를 먼저 선택하고 안내에 따라 측정
    python collect.py guided [--source adb|file|manual]

    # Auto-detect from ADB-connected device (recording must be active)
    python collect.py auto --source adb [--serial DEVICE]

    # Auto-detect from saved log files
    python collect.py auto --dmesg ./logs/dmesg.txt [--mfc-info ./logs/mfc_info.txt]

    # Manual interactive entry
    python collect.py manual

    # Auto-detect then let user confirm/edit conditions interactively
    python collect.py interactive --dmesg ./logs/dmesg.txt

    # List known variants
    python collect.py list [--sensor rear] [--resolution UHD] [--codec HEVC_ENC]

    # Show manual measurement commands for a specific IP
    python collect.py show-checks [--ip dvfs|hwmap|mfc|...]
"""

from __future__ import annotations
import sys
import os
from pathlib import Path

import click
import yaml

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from detection.reader import DmesgReader, DebugFsReader, AdbUnavailableError
from detection.dvfs import extract_dvfs_scenario
from detection.hwmap import parse_hwmap
from detection.mfc import parse_mfc_info
from detection.mcsc import parse_mcsc_outputs
from detection.dpu import parse_dpu_state
from detection.ip_checker import IpChecker
from detection import DetectionSummary
from mapping.matcher import find_variant
from generation.builder import build_variant_yaml
from generation.formatter import write_yaml_file, to_yaml_string
from manual.wizard import ManualWizard
from workflow.guided import GuidedSession


def _load_config(config_path: Path) -> dict:
    with open(config_path) as f:
        return yaml.safe_load(f)


def _resolve(config: dict, config_path: Path, key: str) -> Path:
    return (config_path.parent / config[key]).resolve()


def _run_detection(
    config: dict,
    config_path: Path,
    dmesg_reader: DmesgReader,
    mfc_content: str | None,
    dpu_content: str | None,
) -> tuple[DetectionSummary, object]:
    dvfs_table = _resolve(config, config_path, "dvfs_table_path")
    hwmap_bits = _resolve(config, config_path, "hwmap_bits_path")
    catalog = _resolve(config, config_path, "catalog_path")

    summary = DetectionSummary()
    lines = dmesg_reader.lines

    summary.dvfs = extract_dvfs_scenario(lines, dvfs_table)
    if summary.dvfs is None:
        click.echo("WARNING: No DVFS recording scenario found in dmesg.", err=True)
        summary.warnings.append("No DVFS log found — detection unreliable.")

    summary.hwmap = parse_hwmap(lines, hwmap_bits, config.get("soc_name", "s5e9965"))
    if summary.hwmap is None:
        click.echo("WARNING: No hw_map log found in dmesg.", err=True)

    summary.mcsc = parse_mcsc_outputs(lines)

    if mfc_content:
        summary.mfc = parse_mfc_info(mfc_content)

    if dpu_content:
        summary.dpu = parse_dpu_state(dpu_content)

    match = find_variant(summary, catalog)
    return summary, match


def _print_summary(summary: DetectionSummary, match) -> None:
    click.echo("\n── Detection Summary ──────────────────────────────────")
    if summary.dvfs:
        d = summary.dvfs
        click.echo(f"  DVFS scenario : {d.dvfs_sn}")
        click.echo(f"  Sensor        : {d.sensor_place}")
        click.echo(f"  Resolution    : {d.resolution}@{d.fps}fps")
        click.echo(f"  Stabilization : {d.stabilization}")
        click.echo(f"  LME (DVFS)    : {d.lme_active}")

    if summary.hwmap:
        click.echo(f"  LME (hwmap)   : {summary.hwmap.lme_active}  [{summary.hwmap.raw_hex}]")
        click.echo(f"  Active HW     : {', '.join(summary.hwmap.active_hw_names)}")

    if summary.mfc:
        m = summary.mfc
        click.echo(f"  MFC codec     : {m.codec} {m.resolution_w}x{m.resolution_h}@{m.fps}fps")

    click.echo(f"\n  Best match    : {match.variant_id or '(none)'}")
    click.echo(f"  Confidence    : {match.confidence:.2f} [{match.match_method}]")

    if match.diff:
        click.echo("  Diff vs catalog:")
        for field, (detected, catalog_val) in match.diff.items():
            click.echo(f"    {field}: detected={detected!r}, catalog={catalog_val!r}")

    if summary.warnings:
        click.echo("\n  Warnings:")
        for w in summary.warnings:
            click.echo(f"    ⚠  {w}")
    click.echo("───────────────────────────────────────────────────────\n")


def _write_output(doc: dict, output: str, to_stdout: bool = False) -> None:
    yaml_str = to_yaml_string(doc)
    if to_stdout:
        click.echo(yaml_str)
    else:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        write_yaml_file(doc, output)
        click.echo(f"Output written to: {output}")


@click.group()
@click.option("--config", default=str(HERE / "config.yaml"), help="Path to config.yaml")
@click.pass_context
def cli(ctx: click.Context, config: str) -> None:
    ctx.ensure_object(dict)
    config_path = Path(config)
    ctx.obj["config"] = _load_config(config_path)
    ctx.obj["config_path"] = config_path


@cli.command()
@click.option("--source", type=click.Choice(["adb", "file"]), default="file",
              help="Log source: adb (device) or file")
@click.option("--serial", default=None, help="ADB serial (for --source adb)")
@click.option("--dmesg", default=None, type=click.Path(), help="dmesg log file")
@click.option("--mfc-info", default=None, type=click.Path(), help="MFC debug file")
@click.option("--dpu-state", default=None, type=click.Path(), help="DRI state file")
@click.option("--output", default="output/detected.yaml", help="Output YAML path")
@click.option("--stdout", is_flag=True, help="Print output to stdout instead of file")
@click.pass_context
def auto(ctx, source, serial, dmesg, mfc_info, dpu_state, output, stdout):
    """Auto-detect recording scenario from logs and generate YAML."""
    config = ctx.obj["config"]
    config_path = ctx.obj["config_path"]

    try:
        if source == "adb":
            click.echo("Reading dmesg via ADB…")
            dmesg_reader = DmesgReader.from_adb(serial)
        elif dmesg:
            dmesg_reader = DmesgReader.from_file(dmesg)
        else:
            click.echo("Reading dmesg from stdin (pipe dmesg output here)…")
            dmesg_reader = DmesgReader.from_stdin()

        mfc_content: str | None = None
        if source == "adb":
            try:
                mfc_reader = DebugFsReader.from_adb(
                    "/sys/kernel/debug/mfc/mfc_info", serial
                )
                mfc_content = mfc_reader.content
            except AdbUnavailableError as e:
                click.echo(f"  (MFC info unavailable: {e})", err=True)
        elif mfc_info:
            mfc_content = DebugFsReader.from_file(mfc_info).content

        dpu_content: str | None = None
        if source == "adb":
            try:
                dpu_reader = DebugFsReader.from_adb(
                    "/sys/kernel/debug/dri/0/state", serial
                )
                dpu_content = dpu_reader.content
            except AdbUnavailableError as e:
                click.echo(f"  (DPU state unavailable: {e})", err=True)
        elif dpu_state:
            dpu_content = DebugFsReader.from_file(dpu_state).content

    except AdbUnavailableError as e:
        click.echo(f"ERROR: {e}", err=True)
        sys.exit(1)

    summary, match = _run_detection(config, config_path, dmesg_reader, mfc_content, dpu_content)
    _print_summary(summary, match)

    if summary.confidence < 0.3 and match.variant_id is None:
        click.echo(
            "ERROR: Confidence too low to generate output. "
            "Use 'interactive' mode or 'manual' for manual entry.",
            err=True,
        )
        sys.exit(1)

    pipeline_base = _resolve(config, config_path, "pipeline_base_path")
    codec = summary.conditions.get("codec", "HEVC_ENC")
    if codec == "APV":
        pipeline_base = _resolve(config, config_path, "pipeline_base_apv_path")
        usecase_id = config.get("usecase_apv_id", "uc-camera-recording-apv")
    else:
        usecase_id = config.get("usecase_id", "uc-camera-recording")

    doc = build_variant_yaml(summary, match, pipeline_base, usecase_id)
    _write_output(doc, output, stdout)


@cli.command()
@click.option("--output", default="output/manual.yaml", help="Output YAML path")
@click.option("--stdout", is_flag=True)
@click.pass_context
def manual(ctx, output, stdout):
    """Enter scenario conditions interactively via wizard."""
    config = ctx.obj["config"]
    config_path = ctx.obj["config_path"]

    wizard = ManualWizard()
    summary, match = wizard.run()

    pipeline_base = _resolve(config, config_path, "pipeline_base_path")
    codec = summary.conditions.get("codec", "HEVC_ENC")
    if codec == "APV":
        pipeline_base = _resolve(config, config_path, "pipeline_base_apv_path")
        usecase_id = config.get("usecase_apv_id", "uc-camera-recording-apv")
    else:
        usecase_id = config.get("usecase_id", "uc-camera-recording")

    doc = build_variant_yaml(summary, match, pipeline_base, usecase_id)
    _write_output(doc, output, stdout)


@cli.command()
@click.option("--source", type=click.Choice(["adb", "file"]), default="file")
@click.option("--serial", default=None)
@click.option("--dmesg", default=None, type=click.Path())
@click.option("--mfc-info", default=None, type=click.Path())
@click.option("--dpu-state", default=None, type=click.Path())
@click.option("--output", default="output/interactive.yaml")
@click.option("--stdout", is_flag=True)
@click.pass_context
def interactive(ctx, source, serial, dmesg, mfc_info, dpu_state, output, stdout):
    """Auto-detect then let user confirm or override each condition."""
    config = ctx.obj["config"]
    config_path = ctx.obj["config_path"]

    try:
        if source == "adb":
            dmesg_reader = DmesgReader.from_adb(serial)
        elif dmesg:
            dmesg_reader = DmesgReader.from_file(dmesg)
        else:
            dmesg_reader = DmesgReader.from_stdin()

        mfc_content = None
        if mfc_info:
            mfc_content = DebugFsReader.from_file(mfc_info).content

        dpu_content = None
        if dpu_state:
            dpu_content = DebugFsReader.from_file(dpu_state).content

    except AdbUnavailableError as e:
        click.echo(f"ERROR: {e}", err=True)
        sys.exit(1)

    summary, match = _run_detection(config, config_path, dmesg_reader, mfc_content, dpu_content)
    _print_summary(summary, match)

    click.echo("Review detected conditions. Press Enter to accept, or type a new value.\n")
    cond = summary.conditions
    editable_keys = [
        "sensor_place", "resolution", "fps", "stabilization",
        "lme_active", "camera_mode", "is_ssm", "codec", "hdr",
    ]
    for key in editable_keys:
        current = cond.get(key)
        new_val_str = click.prompt(f"  {key}", default=str(current))
        # Simple coercion: bool strings
        if isinstance(current, bool):
            cond[key] = new_val_str.lower() in ("true", "1", "yes")
        elif isinstance(current, int):
            try:
                cond[key] = int(new_val_str)
            except ValueError:
                pass
        elif new_val_str == "null" or new_val_str == "None":
            cond[key] = None
        elif new_val_str == "false" or new_val_str == "False":
            cond[key] = False
        else:
            cond[key] = new_val_str

    # Re-run match with updated conditions
    summary.conditions = cond
    from mapping.matcher import find_variant
    match = find_variant(summary, _resolve(config, config_path, "catalog_path"))

    pipeline_base = _resolve(config, config_path, "pipeline_base_path")
    codec = cond.get("codec", "HEVC_ENC")
    if codec == "APV":
        pipeline_base = _resolve(config, config_path, "pipeline_base_apv_path")
        usecase_id = config.get("usecase_apv_id", "uc-camera-recording-apv")
    else:
        usecase_id = config.get("usecase_id", "uc-camera-recording")

    doc = build_variant_yaml(summary, match, pipeline_base, usecase_id)
    _write_output(doc, output, stdout)


@cli.command()
@click.option("--source", type=click.Choice(["adb", "file", "manual"]), default="adb",
              help="adb=ADB 연결, file=로그 파일, manual=수동 입력")
@click.option("--serial", default=None, help="ADB device serial")
@click.option("--dmesg", default=None, type=click.Path(), help="dmesg 로그 파일 (--source file)")
@click.option("--mfc-info", default=None, type=click.Path())
@click.option("--dpu-state", default=None, type=click.Path())
@click.option("--output-dir", default="output", help="출력 디렉토리")
@click.pass_context
def guided(ctx, source, serial, dmesg, mfc_info, dpu_state, output_dir):
    """[권장] 시나리오를 선택하고 앱 설정 안내 후 측정합니다.

    \b
    사용 흐름:
      1. 측정할 시나리오를 목록에서 선택
      2. 카메라 앱 설정 방법을 단계별로 안내
      3. 녹화 시작 후 Enter → 자동으로 dmesg/MFC/DPU 수집
      4. Expected vs Detected 비교 표 출력
      5. YAML 파일 생성
    """
    config = ctx.obj["config"]
    config_path = ctx.obj["config_path"]

    session = GuidedSession(config, config_path)
    session.run(
        source=source,
        serial=serial,
        dmesg_path=dmesg,
        mfc_path=mfc_info,
        dpu_path=dpu_state,
        output_dir=output_dir,
    )


@cli.command(name="show-checks")
@click.option("--ip", default=None, help="특정 IP 이름 (dvfs, hwmap, mfc, mcsc, dpu, gdc…)")
@click.pass_context
def show_checks(ctx, ip):
    """각 IP 체크의 수동 측정 명령어와 해석 방법을 출력합니다."""
    config = ctx.obj["config"]
    config_path = ctx.obj["config_path"]
    checker = IpChecker.load(config_path.parent / config["ip_checks_path"])
    checker.print_manual_commands(ip)


@cli.command(name="list")
@click.option("--sensor", default=None, help="Filter by sensor_place")
@click.option("--resolution", default=None, help="Filter by resolution")
@click.option("--codec", default=None, help="Filter by codec_mfc")
@click.pass_context
def list_variants(ctx, sensor, resolution, codec):
    """List known variants from the catalog."""
    config = ctx.obj["config"]
    config_path = ctx.obj["config_path"]
    catalog_path = _resolve(config, config_path, "catalog_path")

    if not catalog_path.exists():
        click.echo(
            f"Catalog not found at {catalog_path}.\n"
            "Run: python catalog/extract.py  to generate it first."
        )
        sys.exit(1)

    with open(catalog_path) as f:
        catalog = yaml.safe_load(f) or []

    results = []
    for v in catalog:
        dc = v.get("design_conditions", {})
        if sensor and dc.get("sensor_place") != sensor:
            continue
        if resolution and dc.get("resolution") != resolution:
            continue
        if codec and dc.get("codec_mfc") != codec:
            continue
        results.append(v)

    if not results:
        click.echo("No matching variants.")
        return

    click.echo(f"Found {len(results)} variant(s):\n")
    for v in results:
        dc = v.get("design_conditions", {})
        stab = dc.get("stabilization", False)
        click.echo(
            f"  {v['id']:<45}  "
            f"{dc.get('sensor_place','?'):<18} "
            f"{dc.get('resolution','?'):<5}@{dc.get('fps','?')}fps  "
            f"stab={stab}"
        )


if __name__ == "__main__":
    cli()
