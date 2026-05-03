"""Match detected conditions against known catalog variants."""

from __future__ import annotations
from pathlib import Path
import yaml

from detection import DetectionSummary, MatchResult


def _conditions_from_summary(summary: DetectionSummary) -> dict:
    """Consolidate detection results into a flat conditions dict."""
    c: dict = {}

    if summary.dvfs:
        d = summary.dvfs
        c["sensor_place"] = d.sensor_place
        c["resolution"] = d.resolution
        c["fps"] = d.fps
        c["stabilization"] = d.stabilization
        c["lme_active"] = d.lme_active
        c["camera_mode"] = d.camera_mode
        c["isp_features"] = d.isp_features
        c["is_ssm"] = d.is_ssm
        c["dvfs_sn"] = d.dvfs_sn

    # hwmap overrides lme_active (hwmap is the ground truth for HW state)
    if summary.hwmap:
        hw = summary.hwmap
        prev_lme = c.get("lme_active")
        c["lme_active"] = hw.lme_active
        if prev_lme is not None and prev_lme != hw.lme_active:
            summary.warnings.append(
                f"lme_active mismatch: DVFS says {prev_lme}, hwmap says {hw.lme_active}. "
                "Using hwmap value."
            )

    if summary.mfc:
        mfc = summary.mfc
        c["codec"] = mfc.codec
        if c.get("resolution") == "FHD" and mfc.resolution_name == "QHD":
            c["resolution"] = "QHD"
            summary.warnings.append("Resolution upgraded FHD→QHD based on MFC info.")
        elif not c.get("resolution"):
            c["resolution"] = mfc.resolution_name
        if not c.get("fps"):
            c["fps"] = mfc.fps

    return c


def _score(conditions: dict, variant: dict) -> tuple[float, dict]:
    """Return (confidence_score, diff_dict) for a variant against conditions."""
    score = 0.0
    diff: dict = {}
    vd = variant.get("design_conditions", {})

    # dvfs_sn exact match is the strongest signal
    if conditions.get("dvfs_sn") and vd.get("dvfs_sn"):
        if conditions["dvfs_sn"] == vd["dvfs_sn"]:
            score += 0.50
        else:
            diff["dvfs_sn"] = (conditions["dvfs_sn"], vd["dvfs_sn"])

    # lme_active
    if "lme_active" in conditions and "lme_active" in vd:
        if conditions["lme_active"] == vd["lme_active"]:
            score += 0.15
        else:
            diff["lme_active"] = (conditions["lme_active"], vd["lme_active"])

    # codec / resolution from MFC
    if "codec" in conditions and "codec" in vd:
        if conditions["codec"] == vd["codec"]:
            score += 0.10
        else:
            diff["codec"] = (conditions["codec"], vd["codec"])

    if "resolution" in conditions and "resolution" in vd:
        if conditions["resolution"] == vd["resolution"]:
            score += 0.10
        else:
            diff["resolution"] = (conditions["resolution"], vd["resolution"])

    # stabilization
    if "stabilization" in conditions and "stabilization" in vd:
        if conditions["stabilization"] == vd["stabilization"]:
            score += 0.10
        else:
            diff["stabilization"] = (conditions["stabilization"], vd["stabilization"])

    # camera_mode
    if "camera_mode" in conditions and "camera_mode" in vd:
        if conditions["camera_mode"] == vd["camera_mode"]:
            score += 0.05
        else:
            diff["camera_mode"] = (conditions["camera_mode"], vd["camera_mode"])

    return score, diff


def find_variant(
    summary: DetectionSummary,
    catalog_path: str | Path,
) -> MatchResult:
    """Find the best matching variant from catalog for the detected conditions."""
    with open(catalog_path) as f:
        catalog: list[dict] = yaml.safe_load(f) or []

    conditions = _conditions_from_summary(summary)
    summary.conditions = conditions

    scored: list[tuple[float, dict, str]] = []
    for variant in catalog:
        vid = variant.get("id", "")
        s, diff = _score(conditions, variant)
        scored.append((s, diff, vid))

    scored.sort(key=lambda x: x[0], reverse=True)
    top3 = [v[2] for v in scored[:3]]

    if not scored or scored[0][0] < 0.01:
        return MatchResult(
            variant_id=None,
            confidence=0.0,
            match_method="none",
            diff={},
            candidates=[],
        )

    best_score, best_diff, best_id = scored[0]
    method = "dvfs_sn_exact" if best_score >= 0.50 else "conditions_fuzzy"

    if best_score < 0.3:
        summary.warnings.append(
            f"Very low match confidence ({best_score:.2f}). "
            "Results may be unreliable — consider using 'interactive' mode."
        )
    elif best_score < 0.7:
        summary.warnings.append(
            f"Moderate match confidence ({best_score:.2f}). "
            "Verify the output manually."
        )

    summary.confidence = best_score

    return MatchResult(
        variant_id=best_id,
        confidence=best_score,
        match_method=method,
        diff=best_diff,
        candidates=top3,
    )
