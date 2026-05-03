# scenario_collector

Detect the active camera recording scenario from board logs and generate a
`db_fixtures_modified` v2.2 YAML fixture automatically.

## Requirements

```bash
pip install -r requirements.txt
```

## First-time setup

Generate the variant catalog from `db_fixtures_modified`:

```bash
python catalog/extract.py
```

## Usage

### Auto-detect (ADB)

Device must be actively recording when this is run.

```bash
python collect.py auto --source adb [--serial SERIAL] [--output output/result.yaml]
```

### Auto-detect (log files)

Collect logs from the device first:

```bash
# On device
adb shell dmesg > logs/dmesg.txt
adb shell cat /sys/kernel/debug/mfc/mfc_info > logs/mfc_info.txt   # optional but recommended
adb shell cat /sys/kernel/debug/dri/0/state > logs/dri_state.txt   # optional

# Then detect
python collect.py auto \
  --dmesg logs/dmesg.txt \
  --mfc-info logs/mfc_info.txt \
  --dpu-state logs/dri_state.txt \
  --output output/detected.yaml
```

### Manual wizard

```bash
python collect.py manual --output output/manual.yaml
```

### Interactive (auto-detect + confirm)

```bash
python collect.py interactive --dmesg logs/dmesg.txt
```

### List known variants

```bash
python collect.py list
python collect.py list --sensor rear --resolution UHD
python collect.py list --codec HEVC_ENC
```

## Output

A single-variant `db_fixtures_modified` schema v2.2 YAML file containing:
- Full 21-node pipeline definition
- `routing_switch` (disabled_nodes, disabled_edges)
- `node_configs` (codec, selected_mode, etc.)
- `design_conditions` (dvfs_sn, resolution, fps, stabilization, …)

## Confidence levels

| Score | Meaning |
|---|---|
| ≥ 0.70 | High confidence — output is reliable |
| 0.30–0.70 | Moderate — check warnings in output |
| < 0.30 | Too low — use `interactive` or `manual` mode |

## Troubleshooting

**No DVFS log found**: Ensure dmesg was captured while recording was active.
Log appears as: `[@][DVFS] static scenario(N)-[parse_scenario_nm]`

**LME mismatch warning**: DVFS and hw_map disagree on LME state.
hw_map is the ground truth. Check `[@][N:STATE][HW]apply_setfile: hw_map (0x…)` in dmesg.

**QHD/FHD ambiguous**: `rear_single_video_fhd30_supersteady_` DVFS SN is shared
between FHD and QHD. Provide `--mfc-info` to resolve.

**Catalog not found**: Run `python catalog/extract.py` to generate it.
