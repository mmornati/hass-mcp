"""The tool reference in the documentation lists exactly the tools the server exposes."""

import re
from pathlib import Path

import app.server  # noqa: F401  (registers the tools)
from app.core.registry import TOOL_REGISTRY, WRITE

DOCS = Path(__file__).resolve().parents[2] / "docs"
ROW = re.compile(r"^\| `([a-z_]+)` \| :material-([a-z-]+): \|(.*)$", re.MULTILINE)
ICONS = {
    "eye-outline": "read",
    "pencil-outline": "write",
    "swap-horizontal": "mixed",
}


def _kind(entry: dict) -> str:
    if entry["access"] == WRITE:
        return "write"
    return "mixed" if entry["write_actions"] else "read"


def test_tool_reference_lists_every_tool_with_its_access():
    documented = {
        name: ICONS[icon] for name, icon, _ in ROW.findall((DOCS / "tools.md").read_text())
    }
    expected = {name: _kind(entry) for name, entry in TOOL_REGISTRY.items()}

    assert documented == expected


def test_tool_reference_names_the_write_actions_of_mixed_tools():
    rows = {name: rest for name, _, rest in ROW.findall((DOCS / "tools.md").read_text())}

    for name, entry in TOOL_REGISTRY.items():
        for values in entry["write_actions"].values():
            for value in values:
                assert f"`{value}`" in rows[name], f"{name}: write action {value} is missing"


def test_tool_reference_counts_match():
    text = (DOCS / "tools.md").read_text()
    kinds = [_kind(entry) for entry in TOOL_REGISTRY.values()]

    assert f"**{len(kinds)} tools.**" in text
    assert f"{kinds.count('read')} only read" in text
    assert f"{kinds.count('write')} only write" in text
    assert f"{kinds.count('mixed')} do both" in text
