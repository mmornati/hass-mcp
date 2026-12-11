# Scenes & Scripts

List, read, create, change and run scenes and scripts.

## Scenes

| To do this | Call |
|------------|------|
| List scenes | `list_items(item_type="scene")` |
| Read one scene | `get_item(item_type="scene", item_id="movie_time")` |
| Activate | `manage_item(action="activate", item_type="scene", item_id="movie_time")` |
| Create | `manage_item(action="create", item_type="scene", config={...})` |
| Update | `manage_item(action="update", item_type="scene", item_id="...", config={...})` |
| Delete | `manage_item(action="delete", item_type="scene", item_id="...")` |
| Reload from YAML | `manage_item(action="reload", item_type="scene")` |

To create a scene, `config` holds `name`, `entity_ids` (the entities it covers) and
optionally `states` (the state each entity should take).

```
User: "Activate the Movie Time scene"
Claude: [Uses manage_item with action="activate", item_type="scene", item_id="movie_time"]
Scene activated
```

## Scripts

| To do this | Call |
|------------|------|
| List scripts | `list_items(item_type="script")` |
| Read one script | `get_item(item_type="script", item_id="good_night")` |
| Run | `run_script_tool(script_id="good_night", variables={...})` |
| Create | `manage_item(action="create", item_type="script", item_id="new_script_id", config={...})` |
| Update | `manage_item(action="update", item_type="script", item_id="...", config={...})` |
| Delete | `manage_item(action="delete", item_type="script", item_id="...")` |
| Reload from YAML | `manage_item(action="reload", item_type="script")` |

Creating a script needs `item_id`: it becomes the script ID. `config` is a Home Assistant
script configuration (`alias`, `sequence`, optional `fields` and `mode`).

`run_script_tool` accepts `variables`, passed to the script as its fields.

```
User: "Run the cleanup script for the kitchen"
Claude: [Uses run_script_tool with script_id="cleanup", variables={"room": "kitchen"}]
Script started
```

To see what a script did step by step, use `get_traces(item_id="script.good_night",
domain="script")`, described in [Automations](automations.md#traces-why-did-it-not-run).

IDs are given without the `scene.` or `script.` prefix. `manage_item` and
`run_script_tool` are hidden in [read-only mode](read-only.md).

## Things to ask

```
"List all my scenes"
"What does the Good Night script do?"
"Create a scene with the living room lights at 30 %"
"Run the backup script"
```
