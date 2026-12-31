# hgraph_position_tools

A placeholder for a trader's position tool: the whole book, and its profit and loss.

It is separate from the order management system (`hgraph_platform_tools` and `hgraph_oms_ui`), which follows an
order from the client's request to execution and then hands it off.

## What is here

Code moved from the order management system because it belongs here. **It does not run on its own yet.**

| Folder | What | Needs from the order management system |
|---|---|---|
| `backend/` | Profit and loss by product and delivery month, and its tests | `hgraph_oms.model`, `hgraph_oms.positions`, `hgraph_oms.products` |
| `screens/` | The profit and loss grid, prices by delivery month, and their browser tests | Its API client and shared components |
| `history/` | The two pull requests the code came from, whole: API endpoints, settings and access rules too | |

## What stays in the order management system

- The net position of the trades made on that platform, to see that they are hedged and flat
- Limits, and the feeds of the firm's position and limits, because the check on each order uses them

## To decide before building

- Where positions come from: the ETRM, or trades as they are executed
- Where prices come from
