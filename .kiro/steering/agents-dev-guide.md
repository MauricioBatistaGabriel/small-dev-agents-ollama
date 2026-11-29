# Agent Development Guide

## Context

This project builds LLM agents optimized for a low-resource machine (4th-gen i3, 8 GB RAM, Linux server, local Ollama). Every design decision must account for memory and CPU constraints.

## Stack

- **Runtime**: Python 3, LangChain, LangGraph
- **LLM backend**: Ollama running locally at `http://127.0.0.1:11434`
- **Default model**: `qwen2.5:3b` (small, fits in RAM)
- **Persistence**: SQLite (checkpoints at `CHECKPOINT_DB`, telemetry at `TELEMETRY_DB`)
- **Workspace**: agent-managed files live under `/mnt/dados/workspace`

## Project Layout

```
agentes/
├── config.py               # LLM factory, token audit callback, checkpointer
├── main.py                 # Entrypoint — wires a graph and fires an invocation
└── src/
    ├── graphs/             # LangGraph StateGraph definitions
    ├── nodes/              # Node functions + TypedDict state schemas
    └── tools/              # @tool-decorated workspace helpers
```

## Conventions

- **Language**: all code, variable names, comments, commits, branches, and PRs must be in English.
- **Branches**: always branch from `main`; never push directly to `main`.
- **State schemas**: define with `TypedDict` inside the relevant `nodes/` file.
- **Tool safety**: every file/command tool must call `_resolve_safe_path()` before touching the filesystem to prevent path traversal.
- **Model parameters**: keep `num_ctx` ≤ 8192 and `num_predict` ≤ 2048 to stay within RAM budget. Prefer `temperature=0.0` for deterministic agents.
- **Graphs**: one file per graph in `src/graphs/`; expose a single `create_<name>_graph()` factory function.
- **Nodes**: one file per agent role group in `src/nodes/`; each node function receives and returns a partial `DevState` dict.
- **No interactive editors**: agents must never call `nano`, `vim`, `touch`, or similar — always use `write_project_file`.

## Adding a New Agent Graph

1. Define a `TypedDict` state in `src/nodes/<name>_nodes.py`.
2. Implement node functions and collect tools in a `<NAME>_TOOLS` list.
3. Create `src/graphs/<name>_graph.py` with a `create_<name>_graph()` factory.
4. Add a minimal invocation in `main.py` or a dedicated entry script.
5. Keep graph routing functions (`_route_*`) private (prefix `_`) inside the graph file.

## Performance Tips for Low-Resource Hardware

- Prefer models ≤ 7 B parameters; `qwen2.5:3b` is the current default.
- Avoid parallel graph branches that load the model simultaneously — this causes OOM.
- Use `SqliteSaver` for checkpointing; avoid Redis or Postgres unless memory permits.
- Keep tool outputs short — truncate to 4000–6000 chars before returning to the LLM.
- Set `MAX_ATTEMPTS` ≤ 5 to bound runaway retry loops.

## Token Telemetry

`TokenAuditCallback` in `config.py` logs every LLM call to the `token_usage` table in `TELEMETRY_DB`. Query it to track cost estimates against budget and opus pricing tiers.
