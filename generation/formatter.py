"""YAML formatter using ruamel.yaml for schema-consistent output."""

from __future__ import annotations
import io
from ruamel.yaml import YAML


def to_yaml_string(data: dict) -> str:
    """Serialize data dict to YAML string (2-space indent, block style)."""
    yml = YAML()
    yml.default_flow_style = False
    yml.indent(mapping=2, sequence=4, offset=2)
    yml.width = 120
    buf = io.StringIO()
    yml.dump(data, buf)
    return buf.getvalue()


def write_yaml_file(data: dict, path: str) -> None:
    """Write data to a YAML file."""
    yml = YAML()
    yml.default_flow_style = False
    yml.indent(mapping=2, sequence=4, offset=2)
    yml.width = 120
    with open(path, "w", encoding="utf-8") as f:
        yml.dump(data, f)
