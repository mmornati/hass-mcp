# Home Graph and Entity Search

How Hass-MCP knows where things are in your home, and how it finds an entity from a
description such as "lumière du salon" or "upstairs bathroom temperature".

Everything on this page works with the base install. The vector index described at the
end is optional and only adds results that share no word with the query.

## The home graph

An entity state in Home Assistant does not say where the entity is. The location lives
in the registries, and usually on the *device*, not on the entity: in a typical home,
fewer than 1% of entities have an area of their own, and about a third get one through
their device.

Hass-MCP joins the floor, area, device, entity and label registries into one graph:

```mermaid
flowchart LR
    floor["Floor<br/>Etage"] --> area["Area<br/>Chambre Gaia"]
    area --> device["Device<br/>Thermostat, Netatmo"]
    device --> entity["Entity<br/>sensor.chambre_gaia_temperature"]
    area -. "the few entities with an area of their own" .-> entity
    label(["Labels"]) -.-> entity
    alias(["Aliases"]) -.-> area
    alias -.-> entity
```

The names in the figure are an illustration.

Every entity then has its full context: name, domain, device class, unit, area, floor,
device, manufacturer, model, labels and aliases. The graph is read once and kept for
five minutes. Disabled entities are left out; hidden ones are kept but not returned
unless asked for.

### `get_home_structure`

| Call | Returns |
|------|---------|
| `get_home_structure()` | Every floor with its areas, and the number of entities per domain in each area |
| `get_home_structure(floor="Etage")` | The areas of one floor |
| `get_home_structure(area="Salon")` | One area in full: its devices, with the entities of each device |
| `get_home_structure(refresh=True)` | The same, after reading the registries again |

Area and floor arguments accept an ID, a name or an alias, without regard to case or
accents.

## Searching entities

`search_entities` has three modes:

| `search_mode` | Use it for | How it works |
|---------------|-----------|--------------|
| `keyword` (default) | An exact piece of an entity ID or name; listing a domain | Substring match. If nothing contains the text, the query is retried word by word and the answer says so |
| `hybrid` | A description in natural language | Word search over the home graph, plus the vector index when it is ready |
| `semantic` | Ranking by meaning only | The vector index alone when it is ready; otherwise the same as `hybrid` |

```
search_entities(query="lumière du salon", search_mode="hybrid")
search_entities(query="temperature", search_mode="hybrid", area_id="Chambre Gaia")
search_entities(query="volets", search_mode="hybrid", floor="Etage", state="open")
```

```mermaid
flowchart TD
    q(["lumière du salon"]) --> mode{search_mode}
    mode -- keyword --> sub["Substring match on IDs and names"]
    mode -- "hybrid, semantic" --> hg[("Home graph")]
    hg --> words["Word search<br/>names, areas, floors, devices, kinds"]
    hg --> ready{"Vector index<br/>installed and built?"}
    ready -- yes --> vectors["Search by meaning"]
    ready -- "no: words only" --> merge
    words --> merge["Merge and rank"]
    vectors --> merge
    merge --> out(["Results with area, floor, device, state, score<br/>engine: words, words+vectors or vectors"])
    sub --> out
```

Each result carries the entity's area, floor, device and current state, a score between
0 and 1, and what matched (`"matched": {"lumiere": "concept", "salon": "area"}`). The
answer also says which engine produced it: `words`, `words+vectors` or `vectors`.

### What the word search understands

- **Accents, case and plurals**: "Lumières", "lumiere" and "LUMIÈRE" are one word.
- **Technical names**: `salle_bain_etage_04` is read as "salle bain etage 04".
- **Where things are**: the area, floor and device of an entity count as much as its
  name, so "température rez-de-chaussée" finds a sensor whose name says neither.
- **Kinds of things**, in French, English and Italian: "lumière", "lampe", "light" and
  "luce" all designate the `light` domain; "température" designates sensors with the
  temperature device class; "prise" and "plug" designate outlets, and so on for covers,
  heating, motion, doors and windows, power, energy, cameras, locks and more. A device
  class keeps the meaning Home Assistant gives it in each domain: `moisture` is a
  humidity level on a sensor and a leak ("wet or dry") on a binary sensor, so "humidité
  de la cave" finds the humidity sensor and "fuite" finds the leak detector.
- **Rooms across languages**: "living room", "salon" and "soggiorno"; "kitchen" and
  "cuisine"; "upstairs" and "étage"; "washing machine" and "lave-linge".
- **Filler words**: "allume la lumière de la cuisine" searches "lumière cuisine".

Ranking favours entities matching every word, rare words over common ones, the thing
itself over an automation that mentions it, and main entities over configuration and
diagnostic ones.

Words outside this vocabulary are matched literally. Add aliases to areas and entities
in Home Assistant for names particular to your home: aliases are searched.

### `get_entity_suggestions`

Entities related to a given one, with the reason:

| Relation | Meaning |
|----------|---------|
| `same_device` | Other entities of the same physical device |
| `same_area` | Entities in the same area, same kind first |
| `same_kind` | The same domain and device class in other areas, same floor first |
| `similar_name` | Names sharing words |
| `similar_capabilities` | Similar description (needs the vector index) |
| `same_domain` | Any entity of the domain (on request, or when nothing closer exists) |

### `process_natural_language_query`

Reads the intent, action and values of a sentence in English, French or Italian, and
resolves the entities it designates with the search above. For a command, only confident
matches are kept. It executes nothing: it returns a plan.

## The optional vector index

Word search cannot relate "où est-ce qu'il fait froid" to an outdoor temperature sensor.
A vector index can. It is optional:

```bash
uv sync --extra vectordb          # from a checkout
uvx --from "hass-mcp[vectordb]" hass-mcp
```

This installs [Chroma](https://www.trychroma.com/) and a local multilingual embedding
model (`paraphrase-multilingual-MiniLM-L12-v2`, about 470 MB on first use). Nothing is
sent to a third party unless you choose the OpenAI or Cohere embedding provider.

- **Built automatically.** The first `hybrid` or `semantic` search starts the build in
  the background and answers from words in the meantime. A home of 3,000 indexed
  entities took about 15 seconds on a laptop, once the model is downloaded.
- **Kept in step.** Only entities whose description changed (renamed, moved to another
  area, relabelled) are embedded again; removed entities are deleted. A restart with
  nothing changed embeds nothing.
- **What is indexed.** Main entities only, not configuration, diagnostic or hidden ones.
  The text describes the entity (name, kind, area, floor, device, labels), never its
  state.
- **Where.** `~/.cache/hass-mcp/vectordb` (`HASS_MCP_VECTOR_DB_PATH`), readable by its
  owner only. In Docker, point it to a mounted volume to keep the index across restarts.
- **Changing the embedding model** rebuilds the index: vectors from two models cannot be
  compared.

In `hybrid` mode, an entity found by both words and meaning gets a higher score; one
found by meaning only is returned below those the words confirm, and only above a
similarity threshold (`HASS_MCP_VECTOR_DB_SEARCH_SIMILARITY_THRESHOLD`, default 0.35).

### `manage_search_index`

| Action | Effect |
|--------|--------|
| `status` | Whether vector search is available, and how far the index is built |
| `sync` | Index new and changed entities now, and wait |
| `rebuild` | Delete the index and build it again |

The index is local to the server. These actions change nothing in Home Assistant and are
available in read-only mode.

When the extra is not installed, every search answer says so:

```json
"vector_index": {"available": false, "reason": "the 'chromadb' package is not installed (install the 'vectordb' extra)"}
```

See [Vector DB Configuration](vectordb-configuration.md) for all settings.
