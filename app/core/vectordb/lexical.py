"""Word-based entity search over the home graph.

This is the part of entity search that always works: it needs no vector database and
no model. A query such as "lumière du salon" or "living room temperature" is split
into words; each word is matched against the entity's name, ID, aliases, area, floor,
device and labels, and against the *kind* of entity the word designates ("lumière" and
"light" both mean the ``light`` domain; "température" means a temperature sensor).

Rare words weigh more than common ones, an entity must explain the whole query to rank
high, and configuration or diagnostic entities rank below the ones people use.
"""

import math
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.core.homegraph import PRIMARY_DOMAINS, EntityNode, HomeGraph

# Words that carry no meaning for finding an entity (French, English, Italian), and
# the verbs of a command ("allume", "turn on"): the target is what remains.
STOPWORDS = frozenset(
    [
        "a",
        "au",
        "aux",
        "d",
        "de",
        "des",
        "du",
        "en",
        "et",
        "l",
        "la",
        "le",
        "les",
        "un",
        "une",
        "dans",
        "sur",
        "pour",
        "par",
        "avec",
        "chez",
        "ce",
        "cette",
        "ces",
        "mon",
        "ma",
        "mes",
        "son",
        "sa",
        "ses",
        "qui",
        "que",
        "quel",
        "quelle",
        "quels",
        "quelles",
        "est",
        "sont",
        "il",
        "elle",
        "y",
        "ou",
        "the",
        "of",
        "in",
        "on",
        "at",
        "to",
        "for",
        "and",
        "or",
        "is",
        "are",
        "my",
        "all",
        "any",
        "this",
        "that",
        "these",
        "those",
        "what",
        "which",
        "where",
        "how",
        "it",
        "its",
        "please",
        "me",
        "with",
        "from",
        "il",
        "lo",
        "gli",
        "i",
        "del",
        "della",
        "dei",
        "delle",
        "nel",
        "nella",
        "per",
        "con",
        "allume",
        "allumer",
        "allumez",
        "eteins",
        "eteindre",
        "eteignez",
        "ouvre",
        "ouvrir",
        "ouvrez",
        "ferme",
        "fermer",
        "fermez",
        "mets",
        "mettre",
        "mettez",
        "regle",
        "regler",
        "baisse",
        "baisser",
        "monte",
        "monter",
        "augmente",
        "augmenter",
        "diminue",
        "diminuer",
        "active",
        "activer",
        "desactive",
        "desactiver",
        "lance",
        "lancer",
        "arrete",
        "arreter",
        "montre",
        "montrer",
        "affiche",
        "afficher",
        "donne",
        "donner",
        "trouve",
        "trouver",
        "cherche",
        "chercher",
        "liste",
        "lister",
        "combien",
        "etat",
        "turn",
        "set",
        "show",
        "list",
        "find",
        "search",
        "get",
        "give",
        "tell",
        "open",
        "close",
        "start",
        "stop",
        "enable",
        "disable",
        "increase",
        "decrease",
        "raise",
        "lower",
        "dim",
        "status",
        "state",
        "current",
        "toutes",
        "tous",
        "tout",
        "qu",
        "fait",
        "faire",
        "ya",
        "there",
    ]
)

# A concept is a kind of entity. ``terms`` are the words people use for it; an entity
# belongs to the concept through its domain or its device class. A device class can be
# limited to one domain as ``"domain/class"``: Home Assistant gives some classes a
# different meaning per domain (``moisture`` is a humidity level on a sensor, and
# "wet or dry", a leak, on a binary sensor).
CONCEPTS: dict[str, dict[str, Sequence[str]]] = {
    "light": {
        "terms": [
            "lumiere",
            "lampe",
            "light",
            "lamp",
            "eclairage",
            "lighting",
            "spot",
            "plafonnier",
            "ampoule",
            "bulb",
            "luce",
            "luci",
            "lampada",
            "lampadaire",
            "applique",
            "led",
        ],
        "domains": ("light",),
        "device_classes": (),
    },
    "cover": {
        "terms": [
            "volet",
            "store",
            "shutter",
            "blind",
            "cover",
            "rideau",
            "curtain",
            "shade",
            "tapparella",
            "persienne",
            "roulant",
            "portail",
            "gate",
        ],
        "domains": ("cover",),
        "device_classes": ("shutter", "blind", "curtain", "shade", "awning", "gate"),
    },
    "climate": {
        "terms": [
            "chauffage",
            "thermostat",
            "radiateur",
            "climatisation",
            "clim",
            "climatiseur",
            "heating",
            "heater",
            "climate",
            "ac",
            "hvac",
            "riscaldamento",
            "termostato",
        ],
        "domains": ("climate", "water_heater"),
        "device_classes": (),
    },
    "temperature": {
        "terms": ["temperature", "temp", "temperatura"],
        "domains": (),
        "device_classes": ("temperature",),
    },
    "humidity": {
        "terms": ["humidite", "humidity", "umidita", "hygrometrie"],
        "domains": ("humidifier",),
        "device_classes": ("humidity", "sensor/moisture"),
    },
    "motion": {
        "terms": [
            "mouvement",
            "motion",
            "presence",
            "occupancy",
            "occupation",
            "detecteur",
            "movimento",
            "quelqu",
            "someone",
            "anyone",
            "anybody",
        ],
        "domains": (),
        "device_classes": ("motion", "occupancy", "presence"),
    },
    "opening": {
        "terms": [
            "porte",
            "fenetre",
            "door",
            "window",
            "ouverture",
            "opening",
            "contact",
            "porta",
            "finestra",
        ],
        "domains": (),
        "device_classes": ("door", "window", "opening", "garage_door"),
    },
    "plug": {
        "terms": ["prise", "plug", "outlet", "socket", "presa"],
        "domains": (),
        "device_classes": ("outlet",),
    },
    "switch": {
        "terms": ["interrupteur", "switch", "commutateur", "interruttore"],
        "domains": ("switch", "input_boolean"),
        "device_classes": ("switch",),
    },
    "battery": {
        "terms": ["batterie", "pile", "battery", "batteria"],
        "domains": (),
        "device_classes": ("battery",),
    },
    "power": {
        # "Consommation" is said of both the instant power and the energy used.
        "terms": [
            "puissance",
            "power",
            "watt",
            "potenza",
            "consommation",
            "consumption",
            "consumo",
        ],
        "domains": (),
        "device_classes": ("power",),
    },
    "energy": {
        "terms": ["energie", "energy", "consommation", "consumption", "kwh", "energia", "consumo"],
        "domains": (),
        "device_classes": ("energy",),
    },
    "illuminance": {
        "terms": ["luminosite", "illuminance", "lux", "luminosita"],
        "domains": (),
        "device_classes": ("illuminance",),
    },
    "media": {
        "terms": [
            "tv",
            "tele",
            "television",
            "televiseur",
            "enceinte",
            "speaker",
            "musique",
            "music",
            "media",
            "audio",
            "radio",
            "chromecast",
        ],
        "domains": ("media_player",),
        "device_classes": ("tv", "speaker", "receiver"),
    },
    "camera": {
        "terms": ["camera", "cam", "videosurveillance", "telecamera"],
        "domains": ("camera",),
        "device_classes": (),
    },
    "lock": {
        "terms": ["serrure", "verrou", "lock", "serratura"],
        "domains": ("lock",),
        "device_classes": ("lock",),
    },
    "vacuum": {
        "terms": ["aspirateur", "vacuum", "robot", "aspirapolvere"],
        "domains": ("vacuum",),
        "device_classes": (),
    },
    "fan": {
        "terms": ["ventilateur", "fan", "ventilation", "vmc", "ventilatore"],
        "domains": ("fan",),
        "device_classes": (),
    },
    "alarm": {
        "terms": ["alarme", "alarm", "sirene", "siren", "allarme"],
        "domains": ("alarm_control_panel", "siren"),
        "device_classes": (),
    },
    "smoke": {
        "terms": ["fumee", "smoke", "fumo", "incendie"],
        "domains": (),
        "device_classes": ("smoke", "carbon_monoxide", "gas"),
    },
    "leak": {
        "terms": ["fuite", "leak", "inondation"],
        "domains": (),
        "device_classes": ("binary_sensor/moisture",),
    },
    "air_quality": {
        "terms": ["co2", "qualite", "air", "pm25", "cov", "voc"],
        "domains": (),
        "device_classes": (
            "carbon_dioxide",
            "aqi",
            "pm25",
            "pm10",
            "volatile_organic_compounds",
        ),
    },
    "person": {
        "terms": ["personne", "person", "people", "persona"],
        "domains": ("person",),
        "device_classes": (),
    },
    "weather": {
        "terms": ["meteo", "weather"],
        "domains": ("weather",),
        "device_classes": (),
    },
    "automation": {
        "terms": ["automatisation", "automation", "automazione"],
        "domains": ("automation",),
        "device_classes": (),
    },
    "script": {"terms": ("script",), "domains": ("script",), "device_classes": ()},
    "scene": {
        "terms": ["scene", "ambiance", "scena"],
        "domains": ("scene",),
        "device_classes": (),
    },
    "update": {
        "terms": ["update", "updates", "firmware"],
        "domains": ("update",),
        "device_classes": (),
    },
}

# Words for the same place or appliance in several languages. A query word matches an
# entity when any word of its group does: "kitchen" finds the area named "Cuisine".
SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("livingroom", "salon", "sejour", "lounge", "soggiorno"),
    ("kitchen", "cuisine", "cucina"),
    ("bedroom", "chambre"),
    ("bathroom", "bain", "sdb", "bagno", "shower", "douche"),
    ("office", "bureau", "study", "ufficio"),
    ("garden", "jardin", "yard", "giardino"),
    ("basement", "cellar", "cave", "cantina", "soussol"),
    ("attic", "grenier", "comble", "loft"),
    ("entrance", "entree", "hall", "ingresso"),
    ("hallway", "corridor", "couloir"),
    ("stair", "staircase", "escalier", "scala"),
    ("toilet", "wc", "toilette", "restroom"),
    ("diningroom", "manger"),
    ("terrace", "terrasse", "patio", "deck"),
    ("upstair", "etage"),
    ("groundfloor", "downstair", "rez"),
    ("outside", "outdoor", "dehor", "exterieur", "externe"),
    ("laundry", "buanderie"),
    ("roof", "toit"),
    ("library", "bibliotheque"),
    ("dressing", "closet", "wardrobe"),
    ("garage", "box"),
    ("washingmachine", "lavelinge", "laver", "lavatrice", "washer"),
    ("dryer", "sechelinge", "seche"),
    ("dishwasher", "lavevaisselle", "vaisselle"),
    ("fridge", "refrigerator", "frigo", "refrigerateur", "frigidaire"),
    ("oven", "four"),
    ("boiler", "chaudiere", "ballon", "chauffeeau"),
    ("car", "voiture", "auto", "vehicule"),
    ("pool", "piscine"),
    ("mailbox", "boite"),
    ("doorbell", "sonnette"),
)

# Expressions of several words that name one thing; they become one word.
_PHRASES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), compound)
    for pattern, compound in (
        (r"\bliving[\s_-]*room\b", "livingroom"),
        (r"\bdining[\s_-]*room\b", "diningroom"),
        (r"\bbed[\s_-]+room\b", "bedroom"),
        (r"\bbath[\s_-]+room\b", "bathroom"),
        (r"\bwashing[\s_-]*machine\b", "washingmachine"),
        (r"\blave[\s_-]*linge\b", "lavelinge"),
        (r"\bseche[\s_-]*linge\b", "sechelinge"),
        (r"\blave[\s_-]*vaisselle\b", "lavevaisselle"),
        (r"\bdish[\s_-]+washer\b", "dishwasher"),
        (r"\bground[\s_-]*floor\b", "groundfloor"),
        (r"\bsous[\s_-]*sol\b", "soussol"),
        (r"\bchauffe[\s_-]*eau\b", "chauffeeau"),
        (r"\bwater[\s_-]*heater\b", "chauffeeau"),
        (r"\bdoor[\s_-]*bell\b", "doorbell"),
        (r"\bair[\s_-]*conditioning\b", "clim"),
    )
)

_TOKEN = re.compile(r"[a-z]+|[0-9]+")
_PREFIX_MIN = 4
_PREFIX_TAIL = 3

# How much a match in each field counts.
_WEIGHTS = {
    "name": 3.0,
    "alias": 3.0,
    "concept": 3.0,
    "area": 2.5,
    "id": 2.0,
    "label": 2.0,
    "domain": 2.0,
    "floor": 1.5,
    "device": 1.5,
    "maker": 1.0,
}


def fold(text: str) -> str:
    """Lowercase and remove accents: "Lumière" becomes "lumiere"."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def stem(word: str) -> str:
    """Remove a plural ending: "lumieres" and "lights" lose their "s"."""
    if len(word) > _PREFIX_MIN - 1 and word[-1] in "sx" and not word.endswith("ss"):
        return word[:-1]
    return word


def _compounds(folded: str) -> list[str]:
    """Compound words for the multi-word expressions found in a text."""
    return [compound for pattern, compound in _PHRASES if pattern.search(folded)]


def tokenize(text: str | None) -> list[str]:
    """Split text into folded, singular words. Underscores and digits separate words.

    A multi-word expression ("lave-linge") adds its compound word ("lavelinge") to
    the words it is made of.
    """
    if not text:
        return []
    folded = fold(text)
    return [stem(word) for word in _TOKEN.findall(folded)] + _compounds(folded)


def query_terms(query: str) -> list[str]:
    """Return the meaningful words of a query, without duplicates, in order.

    A multi-word expression counts as one word: "living room" is a single term.
    """
    folded = fold(query)
    for pattern, compound in _PHRASES:
        folded = pattern.sub(f" {compound} ", folded)
    seen: dict[str, None] = {}
    for word in _TOKEN.findall(folded):
        if word in STOPWORDS:
            continue
        token = stem(word)
        if token and token not in STOPWORDS:
            seen.setdefault(token)
    return list(seen)


_SYNONYMS: dict[str, tuple[str, ...]] = {}
for _group in SYNONYM_GROUPS:
    for _word in _group:
        _SYNONYMS[_word] = tuple(dict.fromkeys((*_SYNONYMS.get(_word, ()), *_group)))


def variants(term: str) -> tuple[str, ...]:
    """A query word and the words that mean the same ("kitchen", "cuisine", ...).

    For a word that designates a kind of entity, the other words for that kind are
    included: "plug" also finds an entity labelled "Prise".
    """
    words = dict.fromkeys(_SYNONYMS.get(term, (term,)))
    for concept in _TERM_TO_CONCEPTS.get(term, ()):
        words.update(dict.fromkeys(stem(fold(t)) for t in CONCEPTS[concept]["terms"]))
    return tuple(words)


_TERM_TO_CONCEPTS: dict[str, list[str]] = {}
for _concept, _definition in CONCEPTS.items():
    for _term in _definition["terms"]:
        _TERM_TO_CONCEPTS.setdefault(stem(fold(_term)), []).append(_concept)


def concepts_for(term: str) -> list[str]:
    """Concepts a query word designates ("lumiere" -> ["light"])."""
    return _TERM_TO_CONCEPTS.get(term, [])


def concepts_of(entity: EntityNode) -> set[str]:
    """Concepts an entity belongs to, from its domain and device class."""
    found = set()
    classes = (
        {entity.device_class, f"{entity.domain}/{entity.device_class}"}
        if entity.device_class
        else set()
    )
    for concept, definition in CONCEPTS.items():
        if entity.domain in definition["domains"] or classes & set(definition["device_classes"]):
            found.add(concept)
    return found


def concept_words(entity: EntityNode, limit: int = 6) -> list[str]:
    """Words describing the kind of entity, in several languages (for embeddings)."""
    words: list[str] = []
    for concept in sorted(concepts_of(entity)):
        words.extend(CONCEPTS[concept]["terms"][:limit])
    return words


@dataclass
class _Document:
    """The searchable words of one entity, by field."""

    entity: EntityNode
    fields: dict[str, frozenset[str]]
    concepts: frozenset[str]
    name_size: int
    vocabulary: frozenset[str] = field(default_factory=frozenset)


def _document(entity: EntityNode) -> _Document:
    object_id = entity.entity_id.split(".", 1)[-1]
    fields = {
        "name": frozenset(tokenize(entity.name)),
        "alias": frozenset(t for alias in entity.aliases for t in tokenize(alias)),
        "id": frozenset(tokenize(object_id)),
        "area": frozenset(tokenize(entity.area_name)),
        "floor": frozenset(tokenize(entity.floor_name)),
        "device": frozenset(tokenize(entity.device_name)),
        "label": frozenset(t for label in entity.labels for t in tokenize(label)),
        "domain": frozenset(tokenize(entity.domain) + tokenize(entity.device_class)),
        "maker": frozenset(tokenize(entity.manufacturer) + tokenize(entity.model)),
    }
    vocabulary = frozenset().union(*fields.values())
    return _Document(
        entity=entity,
        fields=fields,
        concepts=frozenset(concepts_of(entity)),
        name_size=len(fields["name"]) or 1,
        vocabulary=vocabulary,
    )


def _matches(term: str, words: frozenset[str]) -> bool:
    """A word matches when equal, or when one starts with the other (4 letters or more)."""
    if term in words:
        return True
    if len(term) < _PREFIX_MIN or term.isdigit():
        return False
    # Endings only ("parent"/"parentale"): a longer tail is another word.
    return any(
        len(word) >= _PREFIX_MIN
        and abs(len(word) - len(term)) <= _PREFIX_TAIL
        and (word.startswith(term) or term.startswith(word))
        for word in words
    )


@dataclass
class LexicalHit:
    """One search result."""

    entity: EntityNode
    score: float
    matched: dict[str, str]

    def as_dict(self) -> dict[str, Any]:
        """Return the hit as a plain dictionary."""
        return {**self.entity.summary(), "score": round(self.score, 3), "matched": self.matched}


class LexicalIndex:
    """Searchable view of a home graph."""

    def __init__(self, graph: HomeGraph):
        self.graph = graph
        self.documents = [_document(entity) for entity in graph.entities.values()]

    def _best_field(self, term: str, document: _Document) -> tuple[str, float] | None:
        best: tuple[str, float] | None = None
        if any(concept in document.concepts for concept in concepts_for(term)):
            best = ("concept", _WEIGHTS["concept"])
        for word in variants(term):
            if word not in document.vocabulary and len(word) < _PREFIX_MIN:
                continue
            for name, words in document.fields.items():
                weight = _WEIGHTS[name]
                if (best is None or weight > best[1]) and _matches(word, words):
                    best = (name, weight)
        return best

    def search(
        self,
        query: str,
        domain: str | None = None,
        area_id: str | None = None,
        floor_id: str | None = None,
        limit: int = 20,
        include_hidden: bool = False,
    ) -> list[LexicalHit]:
        """Rank entities against a query.

        Args:
            query: Free text, in any of the supported languages.
            domain: Keep only this domain.
            area_id: Keep only entities of this area.
            floor_id: Keep only entities of this floor.
            limit: Maximum number of results.
            include_hidden: Also return entities hidden in Home Assistant.

        Returns:
            Hits ordered by decreasing score, each between 0 and 1. An entity that
            matches none of the query words is not returned.
        """
        terms = query_terms(query)
        candidates = [
            d
            for d in self.documents
            if (not domain or d.entity.domain == domain)
            and (not area_id or d.entity.area_id == area_id)
            and (not floor_id or d.entity.floor_id == floor_id)
            and (include_hidden or not d.entity.hidden)
        ]
        if not terms:
            return []

        per_document: list[tuple[_Document, dict[str, tuple[str, float]]]] = []
        frequency = dict.fromkeys(terms, 0)
        for document in candidates:
            found: dict[str, tuple[str, float]] = {}
            for term in terms:
                best = self._best_field(term, document)
                if best:
                    found[term] = best
                    frequency[term] += 1
            if found:
                per_document.append((document, found))

        total = max(len(candidates), 1)
        rarity = {t: math.log(1.0 + total / (1.0 + frequency[t])) for t in terms}
        ceiling = sum(rarity[t] * _WEIGHTS["name"] for t in terms) or 1.0

        wanted_concepts = {c for t in terms for c in concepts_for(t)}
        ranked: list[tuple[float, LexicalHit]] = []
        for document, found in per_document:
            raw = sum(rarity[t] * weight for t, (_, weight) in found.items())
            coverage = len(found) / len(terms)
            score = (raw / ceiling) * coverage * coverage
            # An entity whose own name is mostly explained by the query is a closer
            # answer than one that merely contains the words.
            in_name = sum(1 for _, (name, _) in found.items() if name in ("name", "alias"))
            score += 0.15 * coverage * (in_name / document.name_size)
            entity = document.entity
            if wanted_concepts:
                # "lumière du salon" asks for lights: an automation that only has the
                # word in its name is a weaker answer than a light.
                if wanted_concepts & document.concepts:
                    score += 0.1 * coverage
                else:
                    score *= 0.7
            if entity.category in ("config", "diagnostic"):
                score *= 0.6
            if entity.hidden:
                score *= 0.5
            if entity.domain not in PRIMARY_DOMAINS:
                score *= 0.85
            # The two bonuses above add up to 0.25: bring a perfect match back to 1.
            score /= 1.25
            hit = LexicalHit(
                entity=entity,
                score=score,
                matched={term: name for term, (name, _) in found.items()},
            )
            ranked.append((score, hit))

        ranked.sort(key=lambda r: (-r[0], len(r[1].entity.name), r[1].entity.entity_id))
        return [hit for _, hit in ranked[:limit]]


def describe_entity(entity: EntityNode) -> str:
    """Text used to embed an entity: what it is and where, never its current state.

    The state changes all the time and says nothing about what the entity is; leaving
    it out keeps the index valid until the registries change.
    """
    kind = " ".join(
        dict.fromkeys([entity.domain, entity.device_class or "", *concept_words(entity)])
    )
    parts = [entity.name]
    if entity.aliases:
        parts.append(", ".join(entity.aliases))
    parts.append(kind.replace("_", " ").strip())
    if entity.area_name:
        where = f"{entity.area_name}"
        if entity.floor_name:
            where += f", {entity.floor_name}"
        parts.append(where)
    if entity.device_name and fold(entity.device_name) != fold(entity.name):
        maker = " ".join(p for p in (entity.manufacturer, entity.model) if p)
        parts.append(f"{entity.device_name} ({maker})" if maker else entity.device_name)
    if entity.labels:
        parts.append(", ".join(entity.labels))
    if entity.unit:
        parts.append(entity.unit)
    return ". ".join(p for p in parts if p)
