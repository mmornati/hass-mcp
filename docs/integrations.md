# Integrations Tools

Manage Home Assistant integrations - list, configure, and reload them.

## Available Tools

### Listing and reading

| To do this | Call |
|------------|------|
| List integrations | `list_items(item_type="integration")` (optional `domain`) |
| Read one integration | `get_item(item_type="integration", item_id="<entry ID>")` |
| Enable, disable, reload, delete | `manage_item(action="...", item_type="integration", item_id="<entry ID>")` |
| Errors reported by integrations | `diagnose(type="integration_errors")` |

`get_item` returns the integration's domain, state (`loaded`, `setup_error`...) and
options. Credentials stored in the configuration are never returned.

```
User: "What integrations are configured in my Home Assistant?"
Claude: [Uses list_items with item_type="integration"]
- MQTT (loaded)
- Philips Hue (loaded)
- TP-Link (loaded)
```

### `reload_integration_tool`

Reload an integration.

**Parameters:**
- `entry_id` (required): The integration entry ID to reload

**Example Usage:**
```
User: "Reload the MQTT integration"
Claude: [Uses reload_integration_tool]
✅ Integration 'MQTT' reloaded
```

## Use Cases

### Integration Management

```
"List all my integrations"
"Show me the configuration for Philips Hue"
"Reload the TP-Link integration"
```

### Troubleshooting

```
"What's the status of my MQTT integration?"
"Check the configuration for the Zigbee integration"
"Show me integrations with errors"
```
