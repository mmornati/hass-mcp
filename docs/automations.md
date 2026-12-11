# Automations

List, read, create, change, enable, trigger and debug Home Assistant automations.

Automations are handled by the three unified tools, plus three tools of their own.

| To do this | Call |
|------------|------|
| List automations | `list_items(item_type="automation")` |
| Read one automation's configuration | `get_item(item_type="automation", item_id="morning_routine")` |
| Create | `manage_item(action="create", item_type="automation", config={...})` |
| Update | `manage_item(action="update", item_type="automation", item_id="...", config={...})` |
| Delete | `manage_item(action="delete", item_type="automation", item_id="...")` |
| Enable or disable | `manage_item(action="enable", ...)`, `manage_item(action="disable", ...)` |
| Run it now | `manage_item(action="trigger", item_type="automation", item_id="...")` |
| Check a configuration before saving it | `validate_automation_config_tool(config={...})` |
| See when it ran | `get_automation_execution_log_tool(automation_id="...", hours=24)` |
| See why it ran, stopped or failed | `get_traces(item_id="automation....")` |

`item_id` is the automation ID without the `automation.` prefix.

!!! note "Read-only mode"
    `manage_item` is hidden when the server runs with `HASS_MCP_READ_ONLY=true`. Listing,
    reading, validating and tracing still work. See [Read-Only Mode](read-only.md).

## Listing and reading

`list_items` accepts `search_query` to filter by name and `limit` (default 100).

```
User: "Show me the configuration of the Morning Routine automation"
Claude: [Uses get_item with item_type="automation", item_id="morning_routine"]
Morning Routine
  Trigger: time, 07:00
  Condition: workday
  Actions: turn on the lights, set the thermostat
```

## Creating and changing

`config` is a Home Assistant automation configuration: `alias`, `trigger`, optional
`condition`, `action`, `mode`.

```
User: "Create an automation that turns on the hallway light when motion is detected at night"
Claude: [Uses validate_automation_config_tool, then manage_item with action="create"]
Automation "Hallway motion light" created
```

Validating first is worth the extra call: `validate_automation_config_tool` reports the
missing or malformed keys without changing anything.

## Execution history

`get_automation_execution_log_tool` reads the logbook for one automation.

- `automation_id` (required): the automation ID
- `hours` (optional): how far back to look, default 24

## Traces: why did it (not) run?

`get_traces` reads the step-by-step record Home Assistant keeps for the last runs of an
automation or a script.

- `get_traces("automation.morning_lights")` lists the recent runs with their outcome
  (`finished`, `failed_conditions`, `error`, `aborted`...), trigger and error.
- `get_traces("automation.morning_lights", run_id="...")` returns one run's steps: each
  trigger, condition and action with its result and any error.
- `get_traces("script.good_night", domain="script")` does the same for a script.

Home Assistant keeps the last 5 runs by default, and none for automations defined in YAML
without an `id`.

## Things to ask

```
"List the automations that are disabled"
"Why did the Night Mode automation not run yesterday evening?"
"Validate this automation, then create it"
"Which automations could conflict with each other?"
```

The last one uses `diagnose(type="automation_conflicts")`, described in
[Statistics & Diagnostics](statistics-diagnostics.md). The guided prompts
`create_automation` and `debug_automation` are described in [Prompts](prompts.md).
