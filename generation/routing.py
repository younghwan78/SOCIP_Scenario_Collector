"""Compute routing_switch and node_configs from design conditions.

Rules are derived from db_fixtures_modified/02_definition/uc-camera-recording.yaml.
Pipeline baseline: 21-node graph (sensor_rear/rear2/rear3/front, csispdp, n3aa,
byrp, rgbp, yuvsc, mtnr, msnr, yuvp, mcsc, lme, npu, eis, gdc_m, gdc_o,
mfc_enc, dpu, panel).
"""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class RoutingResult:
    disabled_nodes: list[str] = field(default_factory=list)
    disabled_edges: list[dict] = field(default_factory=list)
    node_configs: dict = field(default_factory=dict)
    buffer_overrides: list[dict] = field(default_factory=list)


def _edge(from_: str, to: str) -> dict:
    return {"from": from_, "to": to}


def compute_routing(conditions: dict) -> RoutingResult:
    """Translate flat design_conditions dict into routing_switch + node_configs."""
    r = RoutingResult()
    c = conditions

    sensor_place = c.get("sensor_place", "rear")
    camera_mode = c.get("camera_mode")          # dual_sync | dual_async | triple | None
    stabilization = c.get("stabilization", False)  # SuperSteady | SWVDIS | OIS | false
    lme_active = c.get("lme_active", False)
    fps = c.get("fps") or 0
    is_ssm = c.get("is_ssm", False)
    isp_features = c.get("isp_features", [])
    resolution = c.get("resolution")
    codec = c.get("codec", "HEVC_ENC")
    hdr = c.get("hdr", "SDR")

    # ── Sensor enable/disable ──────────────────────────────────────────────

    if sensor_place == "front":
        # Front camera: disable all rear sensors
        r.disabled_nodes += ["sensor_rear", "sensor_rear2", "sensor_rear3"]
        r.disabled_edges += [
            _edge("sensor_rear", "csispdp"),
            _edge("sensor_rear2", "csispdp"),
            _edge("sensor_rear3", "csispdp"),
        ]
    elif camera_mode == "dual_sync":
        # Two rear cameras active (main + tele/ultra); sensor_front disabled
        r.disabled_nodes += ["sensor_rear3", "sensor_front"]
        r.disabled_edges += [
            _edge("sensor_rear3", "csispdp"),
            _edge("sensor_front", "csispdp"),
        ]
    elif camera_mode == "triple":
        # All three rear cameras; sensor_front disabled
        r.disabled_nodes += ["sensor_front"]
        r.disabled_edges += [_edge("sensor_front", "csispdp")]
    elif camera_mode == "dual_async":
        # PiP: rear + front; sensor_rear2/rear3 disabled
        r.disabled_nodes += ["sensor_rear2", "sensor_rear3"]
        r.disabled_edges += [
            _edge("sensor_rear2", "csispdp"),
            _edge("sensor_rear3", "csispdp"),
        ]
    else:
        # Default: single rear camera
        r.disabled_nodes += ["sensor_rear2", "sensor_rear3", "sensor_front"]
        r.disabled_edges += [
            _edge("sensor_rear2", "csispdp"),
            _edge("sensor_rear3", "csispdp"),
            _edge("sensor_front", "csispdp"),
        ]

    # ── NPU ────────────────────────────────────────────────────────────────

    # NPU disabled except in specific AI-enhanced scenarios (not in base recording)
    r.disabled_nodes.append("npu")
    r.disabled_edges += [
        _edge("csispdp", "npu"),
        _edge("npu", "mtnr"),
    ]

    # ── LME ────────────────────────────────────────────────────────────────

    if not lme_active:
        r.disabled_nodes.append("lme")
        r.disabled_edges.append(_edge("lme", "mtnr"))

    # ── EIS / Stabilization ────────────────────────────────────────────────

    if stabilization == "SWVDIS":
        # EIS node active: mcsc → eis → gdc_m/gdc_o
        # Direct mcsc→gdc paths are replaced by eis-mediated paths
        r.disabled_edges += [
            _edge("mcsc", "gdc_m"),   # direct path disabled; goes via eis instead
            _edge("mcsc", "gdc_o"),
        ]
        if lme_active:
            r.node_configs["lme"] = {"selected_mode": "Normal"}
    elif stabilization == "SuperSteady":
        # EIS node disabled; LME handles SuperSteady internally
        r.disabled_nodes.append("eis")
        r.disabled_edges += [
            _edge("mcsc", "eis"),
            _edge("eis", "gdc_m"),
            _edge("eis", "gdc_o"),
        ]
        if lme_active:
            r.node_configs["lme"] = {"selected_mode": "SuperSteady"}
    else:
        # No EIS: disable eis and all eis edges; mcsc → gdc directly
        r.disabled_nodes.append("eis")
        r.disabled_edges += [
            _edge("mcsc", "eis"),
            _edge("eis", "gdc_m"),
            _edge("eis", "gdc_o"),
        ]

    # ── High-frame-rate sensor mode ────────────────────────────────────────

    if fps >= 120 or is_ssm:
        sensor_node = "sensor_front" if sensor_place == "front" else "sensor_rear"
        r.node_configs.setdefault(sensor_node, {})["selected_mode"] = "high_speed"
        r.node_configs.setdefault("mtnr", {})["selected_mode"] = "HighSpeed"

    # ── SSM / very high fps: disable NPU if not already ───────────────────
    # (already handled above for all recording variants)

    # ── MFC codec config ───────────────────────────────────────────────────

    if codec:
        r.node_configs.setdefault("mfc_enc", {})["codec"] = codec
        mode = "Normal"
        if fps >= 120 or is_ssm:
            mode = "HighSpeed"
        r.node_configs["mfc_enc"]["selected_mode"] = mode

    # ── HDR buffer override ────────────────────────────────────────────────

    if hdr in ("HDR10", "HDR10_PLUS"):
        r.buffer_overrides.append({
            "buffer_id": "GDC_O_MFC_BUF",
            "bitdepth": 10,
        })

    # ── HF (High Framerate / High Fidelity) feature ────────────────────────
    if "HF" in isp_features:
        r.node_configs.setdefault("mtnr", {})["hf_enabled"] = True

    return r
