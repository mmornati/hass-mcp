# Zones

Manage the zones Home Assistant uses for location tracking.

| To do this | Call |
|------------|------|
| List zones | `list_items(item_type="zone")` |
| Read one zone | `get_item(item_type="zone", item_id="work")` |
| Create | `manage_item(action="create", item_type="zone", config={...})` |
| Update | `manage_item(action="update", item_type="zone", item_id="...", config={...})` |
| Delete | `manage_item(action="delete", item_type="zone", item_id="...")` |

`config` keys: `name`, `latitude`, `longitude`, `radius` (metres), `icon`, `passive`. For an
update, give only the keys to change.

```
User: "Create a zone called Gym at 52.5400, 13.4200 with a 100 m radius"
Claude: [Uses manage_item with action="create", item_type="zone",
         config={"name": "Gym", "latitude": 52.54, "longitude": 13.42, "radius": 100}]
Zone created
```

Zones are read over Home Assistant's WebSocket API. The `home` zone defined in the general
settings can be read but is changed in Home Assistant's settings, not here.

`manage_item` is hidden in [read-only mode](read-only.md).

## Things to ask

```
"What zones do I have configured?"
"Make the Work zone 50 metres wider"
"Who is at home right now?"
```
