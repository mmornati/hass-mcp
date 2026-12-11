"""A small home used by the home graph and search tests.

Shaped like a real installation: most entities get their area from their device,
names are technical, and there are configuration entities and automations around.
"""

import hashlib
import math
from typing import Any

from app.core.homegraph import HomeGraph, build_graph
from app.core.vectordb.lexical import tokenize

FLOORS = [
    {"floor_id": "rdc", "name": "Rez-de-chaussée", "level": 0, "aliases": ["ground floor"]},
    {"floor_id": "etage", "name": "Etage", "level": 1, "aliases": []},
]
AREAS = [
    {"area_id": "salon", "name": "Salon", "floor_id": "rdc", "aliases": [], "labels": []},
    {"area_id": "cuisine", "name": "Cuisine", "floor_id": "rdc", "aliases": [], "labels": []},
    {
        "area_id": "sdb",
        "name": "Salle de Bain étage",
        "floor_id": "etage",
        "aliases": ["bathroom"],
        "labels": [],
    },
    {"area_id": "gaia", "name": "Chambre Gaia", "floor_id": "etage", "aliases": [], "labels": []},
    {"area_id": "jardin", "name": "Jardin", "floor_id": None, "aliases": [], "labels": []},
]
LABELS = [{"label_id": "prise", "name": "Prise"}, {"label_id": "lampe", "name": "Lampe"}]
DEVICES = [
    {
        "id": "dev_spot",
        "name": "salon_spot_01",
        "area_id": "salon",
        "manufacturer": "Philips",
        "model": "Hue GU10",
    },
    {"id": "dev_motion", "name": "Capteur Salon", "area_id": "salon", "manufacturer": "Aqara"},
    {"id": "dev_plug", "name": "plug_cuisine_01", "area_id": "cuisine", "labels": ["prise"]},
    {"id": "dev_velux", "name": "Velux Gaia", "area_id": "gaia"},
    {"id": "dev_radiateur", "name": "Radiateur", "area_id": "sdb"},
    {"id": "dev_cam", "name": "Reolink", "area_id": "jardin"},
    {"id": "dev_wash", "name": "Lave-linge", "area_id": None, "name_by_user": "Machine à laver"},
]


def _entry(entity_id: str, device_id: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"entity_id": entity_id, "device_id": device_id, "platform": "test", **extra}


REGISTRY = [
    _entry("light.salon_spot_01", "dev_spot", labels=["lampe"]),
    _entry("sensor.salon_spot_01_firmware", "dev_spot", entity_category="diagnostic"),
    _entry("binary_sensor.capteur_salon_motion", "dev_motion"),
    _entry("sensor.capteur_salon_temperature", "dev_motion"),
    _entry("sensor.capteur_salon_battery", "dev_motion", entity_category="diagnostic"),
    _entry("switch.plug_cuisine_01", "dev_plug"),
    _entry("sensor.plug_cuisine_01_power", "dev_plug"),
    _entry("light.cuisine_01", None, area_id="cuisine"),
    _entry("cover.velux_gaia", "dev_velux"),
    _entry("sensor.temperature_sensor_chambre_gaia", None, area_id="gaia"),
    _entry("climate.radiateur", "dev_radiateur"),
    _entry("sensor.radiateur_temperature", "dev_radiateur"),
    _entry("camera.reolink_jardin", "dev_cam"),
    _entry("sensor.lave_linge_power", "dev_wash"),
    _entry("automation.lumieres_salon_soir", None),
    _entry("light.ancienne_lampe", None, disabled_by="user"),
    _entry("light.cachee_salon", None, area_id="salon", hidden_by="user"),
]


def _state(entity_id: str, name: str, device_class: str | None = None, unit: str | None = None):
    attributes = {"friendly_name": name}
    if device_class:
        attributes["device_class"] = device_class
    if unit:
        attributes["unit_of_measurement"] = unit
    return {"entity_id": entity_id, "state": "on", "attributes": attributes}


STATES = [
    _state("light.salon_spot_01", "salon_spot_01"),
    _state("sensor.salon_spot_01_firmware", "salon_spot_01 Firmware"),
    _state("binary_sensor.capteur_salon_motion", "Capteur Salon Motion", "motion"),
    _state("sensor.capteur_salon_temperature", "Capteur Salon Temperature", "temperature", "°C"),
    _state("sensor.capteur_salon_battery", "Capteur Salon Battery", "battery", "%"),
    _state("switch.plug_cuisine_01", "plug_cuisine_01", "outlet"),
    _state("sensor.plug_cuisine_01_power", "plug_cuisine_01 Power", "power", "W"),
    _state("light.cuisine_01", "cuisine_01"),
    _state("cover.velux_gaia", "Velux Gaia", "shutter"),
    _state("sensor.temperature_sensor_chambre_gaia", "Gaia Temperature", "temperature", "°C"),
    _state("climate.radiateur", "Radiateur"),
    _state("sensor.radiateur_temperature", "Radiateur Air temperature", "temperature", "°C"),
    _state("camera.reolink_jardin", "Reolink Jardin"),
    _state("sensor.lave_linge_power", "Lave-linge Power", "power", "W"),
    _state("automation.lumieres_salon_soir", "Lumières salon le soir"),
    _state("light.cachee_salon", "Lampe cachée"),
    # Known to Home Assistant but absent from the registry (YAML entity).
    _state("sun.sun", "Sun"),
]


def make_home() -> HomeGraph:
    """Build the small home."""
    return build_graph(FLOORS, AREAS, LABELS, DEVICES, REGISTRY, STATES)


class WordVectors:
    """A stand-in embedding model: texts sharing words get close vectors.

    Deterministic and instant, so that tests exercise the real index and the real
    vector store without downloading a model.
    """

    name = "word-vectors-test"
    size = 96

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def initialize(self) -> None:
        return None

    def identity(self) -> str:
        return self.name

    async def embed(self, texts: list[str], kind: str = "document") -> list[list[float]]:
        self.calls.append(list(texts))
        vectors = []
        for text in texts:
            vector = [0.0] * self.size
            for word in tokenize(text):
                bucket = int(hashlib.sha256(word.encode()).hexdigest(), 16) % self.size
                vector[bucket] += 1.0
            norm = math.sqrt(sum(v * v for v in vector)) or 1.0
            vectors.append([v / norm for v in vector])
        return vectors

    async def close(self) -> None:
        return None
