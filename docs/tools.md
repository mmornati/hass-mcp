# Tool reference

Every tool the server exposes, with what it reads or changes. The names are the ones your
MCP client sees.

**52 tools.** 29 only read, 16 only write, 7 do both depending on the action. In
[read-only mode](read-only.md) the write tools are hidden and the write actions refused.

:material-eye-outline: reads &nbsp;·&nbsp; :material-pencil-outline: writes &nbsp;·&nbsp;
:material-swap-horizontal: reads, and writes for the actions listed

## Entities

| Tool | | What it does |
|------|---|--------------|
| `get_entity` | :material-eye-outline: | State and attributes of one entity, with optional field filtering |
| `search_entities` | :material-eye-outline: | Find entities by exact text, by domain, or from a description in French, English or Italian ("lumière du salon"); also by meaning when the vector index is installed |
| `get_home_structure` | :material-eye-outline: | Floors, the areas of each floor, and the devices and entities of an area |
| `get_entity_suggestions_tool` | :material-eye-outline: | Entities related to another one: same device, same area, same kind in other rooms |
| `manage_search_index` | :material-eye-outline: | Status of the optional vector index of the search; sync or rebuild it (local to the server, changes nothing in Home Assistant) |
| `process_natural_language_query` | :material-eye-outline: | Split a sentence into the entities, action and parameters it names |
| `generate_entity_description` | :material-eye-outline: | A plain-language description of one or several entities |
| `entity_action` | :material-pencil-outline: | Turn an entity on or off, or toggle it |

More: [Entities](entities.md), [Home graph and entity search](home-search.md).

## Automations, scripts, scenes and everything Home Assistant lets you configure

Three tools cover the items Home Assistant manages. `item_type` chooses what they act on.

| Tool | | What it does |
|------|---|--------------|
| `list_items` | :material-eye-outline: | List items of a type |
| `get_item` | :material-eye-outline: | Read one item's configuration |
| `manage_item` | :material-pencil-outline: | Create, update, delete, enable, disable, trigger, activate, reload |

| `item_type` | `list_items` | `get_item` | `manage_item` actions |
|-------------|:---:|:---:|-----------------------|
| `automation` | yes | yes | create, update, delete, enable, disable, trigger |
| `script` | yes | yes | create, update, delete, reload |
| `scene` | yes | yes | create, update, delete, activate, reload |
| `area` | yes | yes | create, update, delete |
| `floor` | yes | yes | create, update, delete |
| `label` | yes | yes | create, update, delete |
| `zone` | yes | yes | create, update, delete |
| `device` | yes | yes | update, delete, enable, disable |
| `entity` | use `search_entities` | use `get_entity` | update (rename, move, relabel), delete, enable, disable |
| `helper` | yes | yes | create, update, delete |
| `integration` | yes | yes | enable, disable, reload, delete |
| `blueprint` | yes | yes | see the blueprint tools below |
| `tag` | yes | yes | create, delete |
| `calendar` | yes | yes | see the calendar tools below |
| `backup` | yes | yes | create, delete |
| `category` | yes | | create, update, delete |
| `group` | yes | | create, update, delete |
| `assist_pipeline` | yes | | create, update, delete, activate |
| `energy` | | | update |
| `dashboard`, `dashboard_resource` | yes | use `get_dashboard` | use `manage_dashboard` |
| `addon`, `update`, `repair`, `todo_list`, `camera`, `hacs_repository` | yes | | use the platform tools below |

Tools specific to one kind of item:

| Tool | | What it does |
|------|---|--------------|
| `validate_automation_config_tool` | :material-eye-outline: | Check an automation configuration without saving it |
| `get_automation_execution_log_tool` | :material-eye-outline: | When an automation ran, from the logbook |
| `get_traces` | :material-eye-outline: | Step-by-step record of the last runs of an automation or a script |
| `run_script_tool` | :material-pencil-outline: | Run a script, with variables |
| `import_blueprint_tool` | :material-pencil-outline: | Import a blueprint from a known `https` source |
| `create_automation_from_blueprint_tool` | :material-pencil-outline: | Create an automation from a blueprint and its inputs |
| `get_item_entities` | :material-eye-outline: | The entities of a device or an area |
| `get_item_summary` | :material-eye-outline: | Summary of devices or areas |
| `update_helper_tool` | :material-pencil-outline: | Set a helper's value |
| `get_tag_automations_tool` | :material-eye-outline: | The automations a tag triggers |
| `reload_integration_tool` | :material-pencil-outline: | Reload one integration |

More: [Automations](automations.md), [Scenes & Scripts](scenes-scripts.md),
[Devices & Areas](devices-areas.md), [Helpers](helpers.md), [Blueprints](blueprints.md),
[Tags](tags.md), [Zones](zones.md), [Integrations](integrations.md).

## History and data

| Tool | | What it does |
|------|---|--------------|
| `get_history` | :material-eye-outline: | Past values of an entity, from minutes to years, read from the right source for the range |
| `get_metrics` | :material-eye-outline: | Long-term data in VictoriaMetrics: query, compare two periods, find series, last values, recorded points |
| `get_statistics` | :material-eye-outline: | Statistics for an entity or a domain, and usage patterns |
| `get_logbook` | :material-eye-outline: | Logbook entries, filtered by entity, text or time |

More: [History & Long-Term Data](history-metrics.md),
[Statistics & Diagnostics](statistics-diagnostics.md), [Logbook](logbook.md).

## Diagnostics and system

| Tool | | What it does |
|------|---|--------------|
| `diagnose` | :material-eye-outline: | Diagnose an entity, its dependencies, automation conflicts or integration errors |
| `get_system_info` | :material-eye-outline: | Version, overview, health, configuration check, repairs, updates, energy, radios, Supervisor |
| `get_system_data` | :material-eye-outline: | Error log, system log, cache statistics, domain summary |
| `get_radio_info` | :material-eye-outline: | State of the Zigbee (ZHA), Z-Wave JS and Thread networks. Network keys are never returned |
| `get_server_mode` | :material-eye-outline: | Whether this server is read-only, and which tools are exposed, hidden or restricted |
| `set_log_level` | :material-pencil-outline: | Change an integration's log level until the next restart |
| `restart_ha` | :material-pencil-outline: | Restart Home Assistant |
| `restore_backup_tool` | :material-pencil-outline: | Restore a backup |

More: [System Management](system.md), [Backups](backups.md).

## Services, templates and events

| Tool | | What it does |
|------|---|--------------|
| `list_services_tool` | :material-eye-outline: | The services Home Assistant offers, with their parameters |
| `call_service_tool` | :material-pencil-outline: | Call any service |
| `call_service_simple_tool` | :material-pencil-outline: | Call a service that takes no data |
| `test_template_tool` | :material-eye-outline: | Render a Jinja2 template |
| `manage_events` | :material-swap-horizontal: | List event types, read recent events. Writes: `fire` |
| `manage_notifications` | :material-swap-horizontal: | List notification services. Writes: `send`, `test` |
| `manage_webhooks` | :material-swap-horizontal: | List webhooks. Writes: `test` |

More: [Services](services.md), [Templates](templates.md), [Events](events.md),
[Notifications](notifications.md), [Webhooks](webhooks.md).

## Calendars and to-do lists

| Tool | | What it does |
|------|---|--------------|
| `get_calendar_events_tool` | :material-eye-outline: | Events of a calendar over a date range |
| `create_calendar_event_tool` | :material-pencil-outline: | Create an event |
| `update_calendar_event_tool` | :material-pencil-outline: | Replace an event |
| `delete_calendar_event_tool` | :material-pencil-outline: | Delete an event |
| `manage_todo` | :material-swap-horizontal: | To-do lists and their items. Writes: `add`, `update`, `remove` |

More: [Calendars](calendars.md).

## Dashboards, add-ons, updates and cameras

| Tool | | What it does |
|------|---|--------------|
| `get_dashboard` | :material-eye-outline: | A dashboard's views and cards: a summary first, then one view in full |
| `manage_dashboard` | :material-pencil-outline: | Save a dashboard's configuration, create or delete dashboards, manage custom cards |
| `manage_addon` | :material-swap-horizontal: | Add-on state and logs. Writes: `start`, `stop`, `restart`, `update` |
| `manage_updates` | :material-swap-horizontal: | Pending updates. Writes: `install`, `skip`, `clear_skipped` |
| `manage_hacs` | :material-swap-horizontal: | Marketplace (or HACS) repositories. Writes: `download`, `add_repository`, `remove_repository` |
| `get_camera_snapshot` | :material-eye-outline: | The current image of a camera |

More: [Dashboards, Add-ons & Updates](dashboards-platform.md).

## Resources and prompts

Besides tools, the server offers MCP resources (`hass://entities`,
`hass://entities/{entity_id}`, `hass://entities/{entity_id}/detailed`,
`hass://entities/domain/{domain}`, `hass://search/{query}/{limit}`) and seven guided
[prompts](prompts.md) for creating and debugging automations, troubleshooting an entity,
optimising routines, checking automation health, naming entities consistently and laying
out a dashboard.
