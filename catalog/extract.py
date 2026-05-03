"""Extract catalog and pipeline base from db_fixtures_modified YAML files.

Run this script to regenerate recording_variants.yaml and pipeline_base.yaml:
    python catalog/extract.py [--config ../config.yaml]
"""

from __future__ import annotations
import argparse
from pathlib import Path
import yaml


def _load_yaml(path: Path) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def _save_yaml(data, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


def extract_variants(source_yaml: Path) -> list[dict]:
    """Extract lightweight variant catalog from a db_fixtures_modified usecase YAML."""
    doc = _load_yaml(source_yaml)
    variants = doc.get("variants", [])
    catalog = []
    for v in variants:
        entry = {
            "id": v["id"],
            "severity": v.get("severity"),
            "design_conditions": v.get("design_conditions", {}),
        }
        catalog.append(entry)
    return catalog


def extract_pipeline(source_yaml: Path) -> dict:
    """Extract the pipeline section from a db_fixtures_modified usecase YAML."""
    doc = _load_yaml(source_yaml)
    return doc.get("pipeline", {})


def main() -> None:
    parser = argparse.ArgumentParser(description="Regenerate catalog from db_fixtures_modified")
    parser.add_argument("--config", default=str(Path(__file__).parent.parent / "config.yaml"))
    args = parser.parse_args()

    config = _load_yaml(Path(args.config))
    db_path = Path(args.config).parent / config["db_fixtures_modified_path"]
    definition_dir = db_path / "02_definition"
    catalog_dir = Path(args.config).parent / Path(config.get("catalog_path", "catalog/recording_variants.yaml")).parent

    # Main recording usecase
    source = definition_dir / f"{config['usecase_id']}.yaml"
    variants = extract_variants(source)
    pipeline = extract_pipeline(source)

    out_variants = catalog_dir / "recording_variants.yaml"
    out_pipeline = catalog_dir / "pipeline_base.yaml"

    _save_yaml(variants, out_variants)
    print(f"Wrote {len(variants)} variants → {out_variants}")

    _save_yaml(pipeline, out_pipeline)
    print(f"Wrote pipeline ({len(pipeline.get('nodes', []))} nodes) → {out_pipeline}")

    # APV variant
    apv_id = config.get("usecase_apv_id")
    if apv_id:
        apv_source = definition_dir / f"{apv_id}.yaml"
        if apv_source.exists():
            apv_variants = extract_variants(apv_source)
            apv_pipeline = extract_pipeline(apv_source)

            out_apv_variants = catalog_dir / "recording_variants_apv.yaml"
            out_apv_pipeline = catalog_dir / "pipeline_base_apv.yaml"

            _save_yaml(apv_variants, out_apv_variants)
            print(f"Wrote {len(apv_variants)} APV variants → {out_apv_variants}")

            _save_yaml(apv_pipeline, out_apv_pipeline)
            print(f"Wrote APV pipeline → {out_apv_pipeline}")


if __name__ == "__main__":
    main()
