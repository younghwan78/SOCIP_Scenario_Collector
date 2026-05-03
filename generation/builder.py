"""Build a complete db_fixtures_modified v2.2 YAML dict from detection results."""

from __future__ import annotations
from pathlib import Path
import yaml
import datetime

from detection import DetectionSummary, MatchResult
from generation.routing import compute_routing, RoutingResult


def _load_yaml(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _routing_to_dict(r: RoutingResult) -> dict:
    d: dict = {}
    if r.disabled_nodes:
        d["disabled_nodes"] = r.disabled_nodes
    if r.disabled_edges:
        d["disabled_edges"] = r.disabled_edges
    return d


def build_variant_yaml(
    summary: DetectionSummary,
    match: MatchResult,
    pipeline_base_path: Path,
    usecase_id: str,
    variant_id_override: str | None = None,
) -> dict:
    """Build a complete db_fixtures_modified usecase document for one variant."""
    conditions = summary.conditions
    pipeline = _load_yaml(pipeline_base_path)
    routing = compute_routing(conditions)

    variant_id = variant_id_override or match.variant_id or _generate_variant_id(conditions)

    variant: dict = {
        "id": variant_id,
        "severity": _estimate_severity(conditions),
        "design_conditions": dict(conditions),
        "routing_switch": _routing_to_dict(routing),
    }

    if routing.node_configs:
        variant["node_configs"] = routing.node_configs

    if routing.buffer_overrides:
        variant["buffer_overrides"] = routing.buffer_overrides

    doc = {
        "id": usecase_id,
        "schema_version": "2.2",
        "kind": "scenario.usecase",
        "project_ref": "proj-sm-s947b",
        "metadata": {
            "name": "Camera Recording (generated)",
            "generated_by": "scenario_collector",
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "match_confidence": round(summary.confidence, 3),
            "match_method": match.match_method,
        },
        "pipeline": pipeline,
        "variants": [variant],
    }

    if summary.warnings:
        doc["metadata"]["warnings"] = summary.warnings

    return doc


def _generate_variant_id(conditions: dict) -> str:
    parts = ["cam-rec"]
    sp = conditions.get("sensor_place", "rear")
    if sp == "front":
        parts.append("f1")
    elif sp == "rear_and_front":
        parts.append("pip")
    else:
        cm = conditions.get("camera_mode")
        if cm == "dual_sync":
            parts.append("r2")
        elif cm == "triple":
            parts.append("r3")
        else:
            parts.append("r1")

    res = conditions.get("resolution", "").lower()
    if res:
        parts.append(res)
    fps = conditions.get("fps")
    if fps:
        parts.append(str(fps))

    stab = conditions.get("stabilization", False)
    if stab == "SuperSteady":
        parts.append("supersteady")
    elif stab == "SWVDIS":
        parts.append("vdis")
    elif stab == "OIS":
        parts.append("ois")

    if conditions.get("is_ssm"):
        parts.append("ssm")

    if "HF" in conditions.get("isp_features", []):
        parts.append("hf")

    hdr = conditions.get("hdr", "SDR")
    if hdr != "SDR":
        parts.append(hdr.lower())

    codec = conditions.get("codec", "HEVC_ENC")
    if codec == "APV":
        parts.append("apv")

    return "-".join(parts)


def _estimate_severity(conditions: dict) -> str:
    fps = conditions.get("fps") or 0
    res = conditions.get("resolution", "FHD")
    stab = conditions.get("stabilization", False)

    if res == "8K" or fps >= 120:
        return "heavy"
    if res == "UHD" and fps >= 60:
        return "heavy"
    if res == "UHD" or stab in ("SuperSteady", "SWVDIS"):
        return "medium"
    return "light"
