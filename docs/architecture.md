# How It Works

What happens between a question to your assistant and Home Assistant, and what each part
of the server is responsible for.

## A tool call, step by step

![Animated diagram: a tool call goes from the MCP client through the tools, the API layer and the request guards to Home Assistant, and comes back through redaction](assets/flows/request.svg){ .flow }

The figure plays six scenes in a loop.
[Open it as a player](assets/flows/request.html){ target=_blank } to go through them one
at a time and read each message. The home, the entities and the values are an illustration.

| Scene | What it shows |
|---|---|
| A question becomes a tool call | The assistant calls a tool. The tool hands over to the API module for that domain, which knows whether Home Assistant answers over REST or over the WebSocket. |
| Checked before it leaves | Every HTTP request and WebSocket command passes the request guards. In [read-only mode](read-only.md), only known reads get through. |
| Credentials removed on the way back | Whatever a tool returns is [redacted](security.md) before the model reads it. |
| A read asked twice | Data that changes rarely is answered from the [cache](caching/architecture.md), without a request. |
| Read-only mode: a write is asked | Write tools are not listed. A tool that reads and writes refuses its write actions. |
| A crafted identifier | An ID written to reach another endpoint is refused, in every mode. |

## The parts

```mermaid
flowchart TD
    client(["MCP client<br/>Claude, Cursor, ..."])
    subgraph server["Hass-MCP"]
        tools["Tools<br/><code>app/tools</code><br/>thin wrappers, each registered as a read or a write"]
        api["API layer<br/><code>app/api</code><br/>one module per Home Assistant domain"]
        cache[("Cache<br/>memory, Redis or file")]
        graph[("Home graph<br/>floor, area, device, entity")]
        guards["Request guards<br/>endpoint allowlist, read-only allowlist"]
        redact["Redaction<br/>credentials removed from every result"]
    end
    subgraph ha["Home Assistant"]
        rest["REST API<br/>states, services, configuration"]
        ws["WebSocket API<br/>registries, traces, dashboards, statistics"]
    end
    client -- "MCP over stdio" --> tools
    tools --> api
    api <--> cache
    api <--> graph
    api --> guards
    guards -- "HTTP" --> rest
    guards -- "WebSocket" --> ws
    api -. result .-> redact
    redact -. clean result .-> client
```

| Part | Role | More |
|---|---|---|
| Tools | What the assistant sees: 52 tools, each declared as reading, writing or both | [Tool Reference](tools.md) |
| API layer | The logic: which endpoint or WebSocket command to use, and how to shape the answer for a model | |
| Cache | Keeps answers that change rarely, and clears them when a tool changes the data | [Caching](caching/architecture.md) |
| Home graph | Joins the registries so that every entity has an area, a floor and a device | [Home Graph and Entity Search](home-search.md) |
| Request guards | Refuse a request that is not one this server sends, and any write in read-only mode | [Protecting Secrets](security.md), [Read-Only Mode](read-only.md) |
| Redaction | Replaces credentials with `<redacted>` in results and in the server's logs | [Protecting Secrets](security.md) |

## REST or WebSocket

Home Assistant exposes states, services and a few configuration endpoints over REST.
Registries (areas, devices, entities, floors, labels), traces, dashboards, long-term
statistics and repairs exist only as WebSocket commands. The API layer uses whichever
holds the data; both paths pass the same guards.

## Where the diagrams come from

The animated figures are written as text in `docs/assets/flows/*.dav` and exported with
[DynamicArchitectViewer](https://github.com/Osg-Junue/DynamicArchitectViewer):

```bash
make diagrams
```

`make diagrams-check` fails when an exported file no longer matches its source.
