"""The home graph: how floors, areas, devices and entities relate.

Home Assistant keeps this in its registries, not in entity states: a state has no
area and no device. An entity usually has no area of its own either; it inherits the
area of its device. This module joins the registries once and gives every entity its
full context:

    floor -> area -> device -> entity   (plus labels and aliases)

It is the base for search (``app.core.vectordb.search``), for related-entity
suggestions and for the ``get_home_structure`` tool. Nothing here needs the optional
vector database.
"""

import asyncio
import logging
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# The registries change rarely; the graph is rebuilt after this many seconds.
GRAPH_TTL_SECONDS = 300.0

# Domains a person usually means when they talk about their home.
PRIMARY_DOMAINS = frozenset(
    {
        "light",
        "switch",
        "cover",
        "climate",
        "fan",
        "lock",
        "media_player",
        "vacuum",
        "camera",
        "sensor",
        "binary_sensor",
        "alarm_control_panel",
        "scene",
        "script",
        "automation",
        "water_heater",
        "humidifier",
        "valve",
        "siren",
        "person",
        "weather",
    }
)


@dataclass
class EntityNode:
    """An entity with everything the registries say about it."""

    entity_id: str
    name: str
    domain: str
    device_class: str | None = None
    unit: str | None = None
    area_id: str | None = None
    area_name: str | None = None
    floor_id: str | None = None
    floor_name: str | None = None
    device_id: str | None = None
    device_name: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    labels: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    category: str | None = None
    hidden: bool = False
    platform: str | None = None

    def summary(self) -> dict[str, Any]:
        """Return the fields worth showing, without empty ones."""
        data = {
            "entity_id": self.entity_id,
            "name": self.name,
            "domain": self.domain,
            "device_class": self.device_class,
            "area": self.area_name,
            "floor": self.floor_name,
            "device": self.device_name,
            "labels": self.labels or None,
            "aliases": self.aliases or None,
        }
        return {k: v for k, v in data.items() if v is not None}


@dataclass
class HomeGraph:
    """Floors, areas, devices and entities, joined."""

    floors: dict[str, dict[str, Any]] = field(default_factory=dict)
    areas: dict[str, dict[str, Any]] = field(default_factory=dict)
    devices: dict[str, dict[str, Any]] = field(default_factory=dict)
    entities: dict[str, EntityNode] = field(default_factory=dict)
    built_at: float = 0.0

    def in_area(self, area_id: str) -> list[EntityNode]:
        """Entities located in an area, directly or through their device."""
        return [e for e in self.entities.values() if e.area_id == area_id]

    def on_device(self, device_id: str) -> list[EntityNode]:
        """Entities that belong to a device."""
        return [e for e in self.entities.values() if e.device_id == device_id]

    def find_area(self, text: str) -> str | None:
        """Resolve an area ID, name or alias to an area ID (case and accents ignored)."""
        if text in self.areas:
            return text
        return _find(self.areas, text)

    def find_floor(self, text: str) -> str | None:
        """Resolve a floor ID, name or alias to a floor ID (case and accents ignored)."""
        if text in self.floors:
            return text
        return _find(self.floors, text)


def _plain(text: Any) -> str:
    """Lower-case, without accents, with punctuation as single spaces."""
    decomposed = unicodedata.normalize("NFKD", str(text).lower())
    kept = "".join(c if c.isalnum() else " " for c in decomposed if not unicodedata.combining(c))
    return " ".join(kept.split())


def _find(items: dict[str, dict[str, Any]], text: str) -> str | None:
    wanted = _plain(text)
    if not wanted:
        return None
    for item_id, item in items.items():
        names = [item_id, item.get("name") or "", *(item.get("aliases") or [])]
        if any(wanted == _plain(name) for name in names):
            return item_id
    return None


def _as_list(value: Any) -> list[dict[str, Any]]:
    """Registry answers are lists; an error answer becomes an empty list."""
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict) and "error" not in item]
    return []


def build_graph(
    floors: list[dict[str, Any]],
    areas: list[dict[str, Any]],
    labels: list[dict[str, Any]],
    devices: list[dict[str, Any]],
    registry: list[dict[str, Any]],
    states: list[dict[str, Any]],
) -> HomeGraph:
    """Join registry lists and states into a graph.

    Args:
        floors: Floor registry entries.
        areas: Area registry entries.
        labels: Label registry entries.
        devices: Device registry entries.
        registry: Entity registry entries.
        states: Entity states, used for the display name, device class and unit.

    Returns:
        The graph. Disabled entities are left out; hidden ones are kept and marked.
    """
    graph = HomeGraph(built_at=time.monotonic())
    graph.floors = {f["floor_id"]: f for f in floors if f.get("floor_id")}
    graph.areas = {a["area_id"]: a for a in areas if a.get("area_id")}
    graph.devices = {d["id"]: d for d in devices if d.get("id")}
    label_names = {
        lb["label_id"]: lb.get("name") or lb["label_id"] for lb in labels if "label_id" in lb
    }
    state_by_id = {s["entity_id"]: s for s in states if s.get("entity_id")}

    def node(entity_id: str, entry: dict[str, Any]) -> EntityNode:
        attributes = (state_by_id.get(entity_id) or {}).get("attributes") or {}
        device = graph.devices.get(entry.get("device_id") or "") or {}
        area_id = entry.get("area_id") or device.get("area_id")
        area = graph.areas.get(area_id or "") or {}
        floor = graph.floors.get(area.get("floor_id") or "") or {}
        label_ids = [*(entry.get("labels") or []), *(device.get("labels") or [])]
        name = (
            entry.get("name")
            or attributes.get("friendly_name")
            or entry.get("original_name")
            or entity_id.split(".", 1)[-1].replace("_", " ")
        )
        return EntityNode(
            entity_id=entity_id,
            name=str(name),
            domain=entity_id.split(".", 1)[0],
            device_class=attributes.get("device_class") or entry.get("original_device_class"),
            unit=attributes.get("unit_of_measurement"),
            area_id=area_id if area else None,
            area_name=area.get("name"),
            floor_id=floor.get("floor_id"),
            floor_name=floor.get("name"),
            device_id=device.get("id"),
            device_name=device.get("name_by_user") or device.get("name"),
            manufacturer=device.get("manufacturer"),
            model=device.get("model"),
            labels=sorted({label_names.get(i, i) for i in label_ids}),
            aliases=[str(a) for a in (entry.get("aliases") or []) if a],
            category=entry.get("entity_category"),
            hidden=bool(entry.get("hidden_by")),
            platform=entry.get("platform"),
        )

    seen: set[str] = set()
    for entry in registry:
        entity_id = entry.get("entity_id")
        if not entity_id or "." not in entity_id:
            continue
        seen.add(entity_id)
        if entry.get("disabled_by"):
            continue
        graph.entities[entity_id] = node(entity_id, entry)
    # Entities that exist only as states (YAML without unique_id, for example).
    for entity_id in state_by_id:
        if entity_id not in seen and "." in entity_id:
            graph.entities[entity_id] = node(entity_id, {})
    return graph


_graph: HomeGraph | None = None
_lock = asyncio.Lock()


async def get_home_graph(refresh: bool = False) -> HomeGraph:
    """Return the home graph, building it from Home Assistant when needed.

    Args:
        refresh: Rebuild even if the current graph is recent.

    Returns:
        The graph. If Home Assistant cannot be reached and a graph was built before,
        the previous one is returned.
    """
    global _graph
    if _graph and not refresh and time.monotonic() - _graph.built_at < GRAPH_TTL_SECONDS:
        return _graph

    # Imported here: the API layer imports from app.core.
    from app.api.areas import get_areas  # noqa: PLC0415
    from app.api.entities import get_entities  # noqa: PLC0415
    from app.api.entity_registry import list_device_registry, list_entity_registry  # noqa: PLC0415
    from app.api.floors import get_floors  # noqa: PLC0415
    from app.api.labels import get_labels  # noqa: PLC0415

    async with _lock:
        if _graph and not refresh and time.monotonic() - _graph.built_at < GRAPH_TTL_SECONDS:
            return _graph
        results = await asyncio.gather(
            get_floors(),
            get_areas(),
            get_labels(),
            list_device_registry(),
            list_entity_registry(),
            get_entities(
                limit=0,
                fields=["attr.friendly_name", "attr.device_class", "attr.unit_of_measurement"],
            ),
            return_exceptions=True,
        )
        failures = [r for r in results if isinstance(r, BaseException)]
        floors, areas, labels, devices, registry, states = (_as_list(r) for r in results)
        if not registry and not states:
            reason = failures[0] if failures else "no entity returned"
            if _graph:
                logger.warning(f"Home graph not refreshed ({reason}); keeping the previous one")
                return _graph
            raise RuntimeError(f"Cannot read the Home Assistant registries: {reason}")
        _graph = build_graph(floors, areas, labels, devices, registry, states)
        logger.info(
            f"Home graph built: {len(_graph.floors)} floors, {len(_graph.areas)} areas, "
            f"{len(_graph.devices)} devices, {len(_graph.entities)} entities"
        )
        return _graph


def reset_home_graph() -> None:
    """Forget the current graph (used by tests and after registry changes)."""
    global _graph
    _graph = None


def describe_structure(
    graph: HomeGraph, area_id: str | None = None, floor_id: str | None = None
) -> dict[str, Any]:
    """Summarise the home: floors, their areas, and what each area contains.

    Args:
        graph: The home graph.
        area_id: Limit the answer to one area and list its devices and entities.
        floor_id: Limit the answer to one floor.

    Returns:
        A dictionary with floors, each holding its areas with entity counts by domain.
        With ``area_id``, the area's devices and entities are listed in full.
    """

    def area_summary(a_id: str, detailed: bool) -> dict[str, Any]:
        area = graph.areas[a_id]
        members = [e for e in graph.in_area(a_id) if not e.hidden]
        main = [e for e in members if e.category is None]
        counts: dict[str, int] = {}
        for entity in main:
            counts[entity.domain] = counts.get(entity.domain, 0) + 1
        summary: dict[str, Any] = {
            "area_id": a_id,
            "name": area.get("name"),
            "aliases": area.get("aliases") or None,
            "entity_count": len(main),
            "domains": dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        }
        if detailed:
            devices: dict[str, dict[str, Any]] = {}
            loose: list[dict[str, Any]] = []
            for entity in sorted(main, key=lambda e: (e.domain, e.name)):
                item = {
                    "entity_id": entity.entity_id,
                    "name": entity.name,
                    "device_class": entity.device_class,
                }
                item = {k: v for k, v in item.items() if v is not None}
                if entity.device_id:
                    device = devices.setdefault(
                        entity.device_id,
                        {
                            "device_id": entity.device_id,
                            "name": entity.device_name,
                            "manufacturer": entity.manufacturer,
                            "model": entity.model,
                            "entities": [],
                        },
                    )
                    device["entities"].append(item)
                else:
                    loose.append(item)
            summary["devices"] = list(devices.values())
            summary["entities_without_device"] = loose
            summary["configuration_and_diagnostic_entities"] = len(members) - len(main)
        return {k: v for k, v in summary.items() if v is not None}

    if area_id:
        area = graph.areas[area_id]
        floor = graph.floors.get(area.get("floor_id") or "") or {}
        return {"floor": floor.get("name"), "area": area_summary(area_id, detailed=True)}

    floors: list[dict[str, Any]] = []
    ordered = sorted(
        graph.floors.values(),
        key=lambda f: (f.get("level") is None, f.get("level") or 0, f.get("name") or ""),
    )
    for floor in ordered:
        if floor_id and floor["floor_id"] != floor_id:
            continue
        floors.append(
            {
                "floor_id": floor["floor_id"],
                "name": floor.get("name"),
                "level": floor.get("level"),
                "areas": [
                    area_summary(a_id, detailed=False)
                    for a_id, area in sorted(
                        graph.areas.items(), key=lambda kv: kv[1].get("name") or ""
                    )
                    if area.get("floor_id") == floor["floor_id"]
                ],
            }
        )
    result: dict[str, Any] = {"floors": floors}
    if not floor_id:
        result["areas_without_floor"] = [
            area_summary(a_id, detailed=False)
            for a_id, area in sorted(graph.areas.items(), key=lambda kv: kv[1].get("name") or "")
            if not area.get("floor_id") or area.get("floor_id") not in graph.floors
        ]
        located = sum(1 for e in graph.entities.values() if e.area_id)
        result["totals"] = {
            "floors": len(graph.floors),
            "areas": len(graph.areas),
            "devices": len(graph.devices),
            "entities": len(graph.entities),
            "entities_with_area": located,
            "entities_without_area": len(graph.entities) - located,
        }
    return result
