# Tags

Manage RFID and NFC tags, and find the automations each tag triggers.

| To do this | Call |
|------------|------|
| List tags | `list_items(item_type="tag")` |
| Read one tag | `get_item(item_type="tag", item_id="ABC123")` |
| Create | `manage_item(action="create", item_type="tag", config={"tag_id": "ABC123", "name": "Front door"})` |
| Delete | `manage_item(action="delete", item_type="tag", item_id="ABC123")` |
| Find the automations a tag triggers | `get_tag_automations_tool(tag_id="ABC123")` |

```
User: "What automations are triggered by tag ABC123?"
Claude: [Uses get_tag_automations_tool]
Automations triggered by tag ABC123:
- automation.front_door_unlock (enabled)
- automation.lights_on (enabled)
```

`manage_item` is hidden in [read-only mode](read-only.md); listing tags and finding their
automations still works.

## Things to ask

```
"List all my tags"
"Create a tag for the garage"
"Which tags do not trigger any automation?"
```
