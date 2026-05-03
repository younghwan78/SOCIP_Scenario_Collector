"""Guided measurement workflow.

사용자가 카메라 앱에서 원하는 시나리오를 직접 설정하고,
도구가 측정을 진행해 결과를 비교·생성하는 워크플로우.

모든 단계에서 ADB 없이 수동 입력으로 fallback 가능.
"""

from __future__ import annotations
import sys
from pathlib import Path

import click
import yaml

from detection import DetectionSummary, MatchResult
from detection.reader import DmesgReader, DebugFsReader, AdbUnavailableError
from detection.dvfs import extract_dvfs_scenario
from detection.hwmap import parse_hwmap
from detection.mfc import parse_mfc_info
from detection.ip_checker import IpChecker


# ── Guide helpers ─────────────────────────────────────────────────────────────

def _load_yaml(path: Path) -> dict | list:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _build_setup_steps(conditions: dict, guide: dict) -> list[str]:
    """Translate design_conditions into ordered setup steps for the user."""
    cond_guide = guide.get("conditions", {})
    steps: list[str] = []
    steps += guide.get("pre_conditions", [])
    steps.append("")

    order = [
        "sensor_place", "camera_mode", "resolution", "fps",
        "stabilization", "is_ssm", "isp_features", "hdr", "codec_mfc",
    ]
    for key in order:
        val = conditions.get(key)
        if val is None or val is False or val == [] or val == "null":
            continue
        section = cond_guide.get(key, {})
        # isp_features is a list
        if key == "isp_features" and isinstance(val, list):
            for feature in val:
                entry = section.get(feature)
                if entry:
                    steps.append(f"[{key}={feature}]  {entry['label']}")
                    steps += [f"  {s}" for s in entry.get("steps", [])]
            continue
        entry = section.get(str(val)) if section else None
        if entry:
            steps.append(f"[{key}={val}]  {entry['label']}")
            steps += [f"  {s}" for s in entry.get("steps", [])]

    steps.append("")
    steps += guide.get("measurement_prep", [])
    return steps


def _print_setup_box(variant_id: str, steps: list[str]) -> None:
    width = 64
    click.echo("\n" + "─" * width)
    click.echo(f"  시나리오: {variant_id}")
    click.echo("─" * width)
    click.echo("  📱 카메라 앱 설정 순서:")
    click.echo()
    for step in steps:
        if step == "":
            click.echo()
        elif step.startswith("["):
            click.echo(f"  ▸ {step}")
        elif step.startswith("  "):
            click.echo(f"    {step.strip()}")
        else:
            click.echo(f"  • {step}")
    click.echo("─" * width + "\n")


def _print_comparison(conditions: dict, summary: DetectionSummary) -> None:
    """Show expected vs detected side-by-side."""
    detected = summary.conditions
    compare_keys = [
        "sensor_place", "resolution", "fps", "stabilization",
        "lme_active", "camera_mode", "is_ssm", "codec", "hdr",
    ]
    click.echo("\n  Expected (catalog)     Detected               Match")
    click.echo("  " + "─" * 60)
    all_pass = True
    for key in compare_keys:
        exp = conditions.get(key)
        det = detected.get(key)
        if exp is None and det is None:
            continue
        ok = exp == det
        if not ok:
            all_pass = False
        mark = "✓" if ok else "✗"
        exp_s = str(exp)[:20] if exp is not None else "(–)"
        det_s = str(det)[:20] if det is not None else "(not detected)"
        click.echo(f"  {mark}  {key:<20} {exp_s:<22} {det_s}")
    click.echo("  " + "─" * 60)
    return all_pass


# ── Measurement collection ────────────────────────────────────────────────────

def _collect_via_adb(
    config: dict, config_path: Path, serial: str | None
) -> tuple[DmesgReader | None, str | None, str | None]:
    """Try ADB collection. Returns (dmesg_reader, mfc_content, dpu_content)."""
    try:
        click.echo("  dmesg 수집 중 (ADB)…")
        dmesg = DmesgReader.from_adb(serial)
    except AdbUnavailableError as e:
        click.echo(f"  ✗ ADB dmesg 실패: {e}", err=True)
        return None, None, None

    mfc_content = None
    try:
        mfc_content = DebugFsReader.from_adb("/sys/kernel/debug/mfc/mfc_info", serial).content
        click.echo("  ✓ MFC info 수집 완료")
    except AdbUnavailableError:
        click.echo("  ✗ MFC info 수집 실패 (수동 fallback 필요)")

    dpu_content = None
    try:
        dpu_content = DebugFsReader.from_adb("/sys/kernel/debug/dri/0/state", serial).content
        click.echo("  ✓ DPU state 수집 완료")
    except AdbUnavailableError:
        click.echo("  ✗ DPU state 수집 실패 (스킵)")

    return dmesg, mfc_content, dpu_content


def _collect_via_files(
    dmesg_path: str | None, mfc_path: str | None, dpu_path: str | None
) -> tuple[DmesgReader | None, str | None, str | None]:
    dmesg = DmesgReader.from_file(dmesg_path) if dmesg_path else None
    mfc_content = DebugFsReader.from_file(mfc_path).content if mfc_path else None
    dpu_content = DebugFsReader.from_file(dpu_path).content if dpu_path else None
    return dmesg, mfc_content, dpu_content


def _collect_manual(config: dict, config_path: Path) -> tuple[DmesgReader, str | None, str | None]:
    """Full manual collection: print commands, ask user to paste or type values."""
    checker = IpChecker.load(config_path.parent / config["ip_checks_path"])

    click.echo("\n  수동 측정 모드 — 아래 명령어를 기기에서 실행하세요.\n")
    checker.print_manual_commands()

    click.echo("\n  값을 직접 입력하려면 아래 프롬프트를 따르세요.")
    check_results = checker.run_manual(["dvfs", "hwmap", "mfc"])

    # Build synthetic dmesg lines from manually entered values
    synthetic_lines: list[str] = []
    dvfs_res = check_results.get("dvfs")
    if dvfs_res and dvfs_res.success:
        nm = dvfs_res.fields.get("scenario_nm", "")
        synthetic_lines.append(
            f"[@][DVFS] static scenario(0)-[{nm}]"
        )

    hwmap_res = check_results.get("hwmap")
    if hwmap_res and hwmap_res.success:
        hex_val = hwmap_res.raw_value or "0x0"
        synthetic_lines.append(
            f"[@][0:---][HW]apply_setfile: hw_map ({hex_val})"
        )

    mfc_res = check_results.get("mfc")
    mfc_content = None
    if mfc_res and mfc_res.success:
        mfc_content = mfc_res.raw_value  # raw paste from user

    return DmesgReader(synthetic_lines), mfc_content, None


# ── Detection pipeline ────────────────────────────────────────────────────────

def _run_detection(
    config: dict, config_path: Path,
    dmesg: DmesgReader,
    mfc_content: str | None,
    dpu_content: str | None,
) -> DetectionSummary:
    dvfs_table = config_path.parent / config["dvfs_table_path"]
    hwmap_bits = config_path.parent / config["hwmap_bits_path"]

    summary = DetectionSummary()
    lines = dmesg.lines

    summary.dvfs = extract_dvfs_scenario(lines, dvfs_table)
    if not summary.dvfs:
        summary.warnings.append("DVFS 로그 없음 — detection 신뢰도 낮음")

    summary.hwmap = parse_hwmap(lines, hwmap_bits, config.get("soc_name", "s5e9965"))
    if not summary.hwmap:
        summary.warnings.append("hw_map 로그 없음")

    if mfc_content:
        summary.mfc = parse_mfc_info(mfc_content)

    return summary


# ── Main guided session ───────────────────────────────────────────────────────

class GuidedSession:
    """Step-by-step guided measurement session."""

    def __init__(self, config: dict, config_path: Path):
        self.config = config
        self.config_path = config_path

    def run(
        self,
        source: str = "adb",
        serial: str | None = None,
        dmesg_path: str | None = None,
        mfc_path: str | None = None,
        dpu_path: str | None = None,
        output_dir: str = "output",
    ) -> None:
        catalog_path = self.config_path.parent / self.config["catalog_path"]
        guide_path = self.config_path.parent / self.config.get(
            "scenario_guide_path", "workflow/scenario_guide.yaml"
        )
        pipeline_base_path = self.config_path.parent / self.config["pipeline_base_path"]

        catalog: list[dict] = _load_yaml(catalog_path)  # type: ignore
        guide: dict = _load_yaml(guide_path)  # type: ignore

        # ── Step 1: Select scenario ──────────────────────────────────────
        variant = self._select_variant(catalog)
        if variant is None:
            return

        conditions = variant.get("design_conditions", {})
        variant_id = variant["id"]

        # ── Step 2: Show setup instructions ─────────────────────────────
        steps = _build_setup_steps(conditions, guide)
        _print_setup_box(variant_id, steps)

        if not click.confirm("  위 설정을 완료하고 녹화 중인가요?", default=True):
            click.echo("측정을 취소합니다.")
            return

        # ── Step 3: Collect measurements ─────────────────────────────────
        click.echo("\n  📡 측정 수집 중…")
        dmesg, mfc_content, dpu_content = self._collect(
            source, serial, dmesg_path, mfc_path, dpu_path
        )
        if dmesg is None:
            click.echo("\n  ADB를 통한 수집에 실패했습니다. 수동 모드로 전환합니다.")
            dmesg, mfc_content, dpu_content = _collect_manual(
                self.config, self.config_path
            )

        # ── Step 4: Run detection ─────────────────────────────────────────
        summary = _run_detection(
            self.config, self.config_path, dmesg, mfc_content, dpu_content
        )

        from mapping.matcher import find_variant
        match = find_variant(summary, catalog_path)

        # ── Step 5: Compare results ──────────────────────────────────────
        click.echo("\n  📊 측정 결과 비교:")
        all_pass = _print_comparison(conditions, summary)

        click.echo(f"\n  신뢰도: {match.confidence:.2f}  방법: {match.match_method}")
        if all_pass:
            click.echo("  결과: ✓ PASS\n")
        else:
            click.echo("  결과: ✗ 불일치 항목 있음 — 위 표 확인\n")
            if not click.confirm("  그래도 YAML을 생성하겠습니까?", default=True):
                return

        if summary.warnings:
            click.echo("  경고:")
            for w in summary.warnings:
                click.echo(f"    ⚠  {w}")

        # ── Step 6: Generate YAML ─────────────────────────────────────────
        from generation.builder import build_variant_yaml
        from generation.formatter import write_yaml_file

        codec = summary.conditions.get("codec", "HEVC_ENC")
        if codec == "APV":
            pipeline_base_path = self.config_path.parent / self.config.get(
                "pipeline_base_apv_path", "catalog/pipeline_base_apv.yaml"
            )
            usecase_id = self.config.get("usecase_apv_id", "uc-camera-recording-apv")
        else:
            usecase_id = self.config.get("usecase_id", "uc-camera-recording")

        doc = build_variant_yaml(summary, match, pipeline_base_path, usecase_id,
                                  variant_id_override=variant_id)

        out_path = Path(output_dir) / f"{variant_id}.yaml"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_yaml_file(doc, str(out_path))
        click.echo(f"  💾 출력 파일: {out_path}\n")

    # ── Helpers ───────────────────────────────────────────────────────────

    def _select_variant(self, catalog: list[dict]) -> dict | None:
        """Show numbered variant list and let user pick one."""
        click.echo("\n" + "═" * 64)
        click.echo("  시나리오 선택 — 측정할 시나리오 번호를 입력하세요")
        click.echo("═" * 64)

        page_size = 20
        page = 0
        while True:
            start = page * page_size
            end = min(start + page_size, len(catalog))
            for i, v in enumerate(catalog[start:end], start=start + 1):
                dc = v.get("design_conditions", {})
                stab = dc.get("stabilization", "–")
                click.echo(
                    f"  {i:3d}.  {v['id']:<45}  "
                    f"{dc.get('resolution','?'):<5}@{dc.get('fps','?'):<4}  "
                    f"stab={stab}"
                )
            if end < len(catalog):
                click.echo(f"\n  (총 {len(catalog)}개 중 {end}개 표시 — 'n' 입력시 다음 페이지)")
            click.echo()

            raw = click.prompt(
                "  번호 입력 (q=종료, n=다음 페이지, f=검색)",
                default="",
                show_default=False,
            ).strip()

            if raw.lower() == "q":
                return None
            if raw.lower() == "n":
                if end < len(catalog):
                    page += 1
                continue
            if raw.lower().startswith("f "):
                keyword = raw[2:].lower()
                filtered = [
                    v for v in catalog
                    if keyword in v["id"].lower()
                    or keyword in str(v.get("design_conditions", {})).lower()
                ]
                if filtered:
                    click.echo(f"\n  검색 결과 ({len(filtered)}개):")
                    for i, v in enumerate(filtered, 1):
                        click.echo(f"    {i:3d}. {v['id']}")
                    idx_s = click.prompt("  번호", default="1")
                    try:
                        return filtered[int(idx_s) - 1]
                    except (ValueError, IndexError):
                        continue
                else:
                    click.echo("  검색 결과 없음.")
                continue
            try:
                idx = int(raw) - 1
                if 0 <= idx < len(catalog):
                    return catalog[idx]
                click.echo(f"  1–{len(catalog)} 범위의 번호를 입력하세요.")
            except ValueError:
                click.echo("  숫자를 입력하세요.")

    def _collect(
        self,
        source: str,
        serial: str | None,
        dmesg_path: str | None,
        mfc_path: str | None,
        dpu_path: str | None,
    ) -> tuple[DmesgReader | None, str | None, str | None]:
        if source == "adb":
            return _collect_via_adb(self.config, self.config_path, serial)
        elif source == "file":
            return _collect_via_files(dmesg_path, mfc_path, dpu_path)
        else:  # manual
            return None, None, None
