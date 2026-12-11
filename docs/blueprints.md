# Blueprints

Find the blueprints installed in Home Assistant, import new ones and create automations
from them.

| To do this | Call |
|------------|------|
| List blueprints | `list_items(item_type="blueprint")` |
| Read one blueprint | `get_item(item_type="blueprint", item_id="motion_light.yaml")` |
| Import a blueprint | `import_blueprint_tool(url="https://...")` |
| Create an automation from a blueprint | `create_automation_from_blueprint_tool(blueprint_id="...", inputs={...})` |

`list_items` accepts `domain` to filter (`automation` or `script`).

## Importing

`import_blueprint_tool` takes the URL of the blueprint.

Only `https` URLs from known sources are accepted, and the blueprint is saved under a safe
path. A URL that points anywhere else is refused before any request is made.

## Creating an automation

`create_automation_from_blueprint_tool`:

- `blueprint_id` (required): the blueprint, as returned by `list_items`
- `inputs` (required): the values of the blueprint's inputs
- `domain` (optional): the blueprint's domain

Read the blueprint first with `get_item`: its definition lists the inputs it expects.

```
User: "Create an automation from the motion_light blueprint for the hallway"
Claude: [Uses get_item to read the inputs, then create_automation_from_blueprint_tool]
Automation created from blueprint
```

Both write tools are hidden in [read-only mode](read-only.md).
