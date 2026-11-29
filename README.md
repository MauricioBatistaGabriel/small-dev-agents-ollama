# Small Dev Agents — Ollama

A LangGraph-based agent system designed to run on low-resource hardware using local LLMs via Ollama. The agents write, edit, and validate code autonomously inside an isolated workspace.

**Hardware target:** 4th-gen Intel i3, 8 GB RAM, Linux server  
**Default model:** `qwen2.5:3b` running locally via Ollama

---

## Table of Contents

- [Requirements](#requirements)
- [Installation](#installation)
- [Project Structure](#project-structure)
- [How It Works](#how-it-works)
- [Running the Agent](#running-the-agent)
  - [Single task via CLI](#single-task-via-cli)
  - [Multiple tasks via file](#multiple-tasks-via-file)
  - [Resuming an interrupted run](#resuming-an-interrupted-run)
- [Task File Format](#task-file-format)
- [Use Cases](#use-cases)
  - [Start a project from scratch](#start-a-project-from-scratch)
  - [Add a feature to an existing project](#add-a-feature-to-an-existing-project)
  - [Develop a single function](#develop-a-single-function)
- [When to Use a Task File vs a Single Command](#when-to-use-a-task-file-vs-a-single-command)
- [Stopping and Resuming](#stopping-and-resuming)
- [Telemetry](#telemetry)

---

## Requirements

- Python 3.11+
- [Ollama](https://ollama.com) running locally on port `11434`
- The `qwen2.5:3b` model pulled in Ollama
- A mounted data volume at `/mnt/dados` with the following structure:
  ```
  /mnt/dados/
  ├── workspace/      ← where agents write project files
  └── historico/      ← SQLite databases for checkpoints and telemetry
  ```
- .NET 10 SDK (if working with C# projects) — see [Installation](#installation)

---

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/MauricioBatistaGabriel/small-dev-agents-ollama.git
cd small-dev-agents-ollama

# 2. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Pull the default model in Ollama
ollama pull qwen2.5:3b

# 5. (Optional) Install .NET 10 SDK for C# projects
curl -fsSL https://dot.net/v1/dotnet-install.sh | bash -s -- --channel 10.0 --install-dir ~/.dotnet
echo 'export DOTNET_ROOT="$HOME/.dotnet"' >> ~/.bashrc
echo 'export PATH="$PATH:$HOME/.dotnet"' >> ~/.bashrc
source ~/.bashrc

# 6. Ensure the workspace and history directories exist
mkdir -p /mnt/dados/workspace /mnt/dados/historico
```

---

## Project Structure

```
small-dev-agents-ollama/
├── main.py                        # Entry point — CLI for single tasks and task files
├── config.py                      # LLM factory, token audit callback, SQLite checkpointer
├── example_tasks.txt              # Example task file showing the expected format
└── src/
    ├── graphs/
    │   └── dev_graph.py           # LangGraph StateGraph: architect → executor → validator
    ├── nodes/
    │   └── dev_nodes.py           # Node functions and DevState schema
    ├── orchestrator/
    │   ├── runner.py              # Orchestrator: runs tasks sequentially, handles resume
    │   └── task_parser.py         # Parses .txt task files into Task objects
    └── tools/
        └── workspace_tools.py     # File and shell tools available to agents
```

---

## How It Works

Each run goes through three nodes:

1. **Architect** — reads the objective and current workspace files, generates a short step-by-step plan
2. **Executor** — follows the plan using tools: creates/edits files, runs commands
3. **Validator** — runs the validation command; if it fails, sends the error back to the executor for a fix (up to `MAX_ATTEMPTS` retries)

All agent-managed files live under `/mnt/dados/workspace/<project-folder>`. The agents never touch files outside that directory.

---

## Running the Agent

### Single task via CLI

Use this for a quick, focused instruction — one objective, one folder.

```bash
# Basic — no validation
python3 main.py "Create a C# console app that prints Hello World" \
  --folder hello-world

# With validation
python3 main.py "Create app.py with an add(a, b) function" \
  --folder demo-add \
  --validate "python3 test_app.py"

# C# project with dotnet build validation
python3 main.py "Create a .NET 10 Web API with a /health endpoint" \
  --folder my-api \
  --validate "dotnet build"
```

### Multiple tasks via file

Use this for anything with more than one step. See [Task File Format](#task-file-format).

```bash
python3 main.py --file tasks.txt
```

### Resuming an interrupted run

```bash
python3 main.py --file tasks.txt --resume
```

Tasks already marked as approved in the database are skipped. Only failed or unstarted tasks run again.

---

## Task File Format

Create a `.txt` file with the following structure:

```
# Lines starting with # are comments and are ignored

project_folder: my-project-name

[task]
objective: Create the project structure with Program.cs and a .csproj file
validate: dotnet build

[task]
objective: Add a /health endpoint that returns {"status": "ok"} with HTTP 200
validate: dotnet test

[task]
objective: Write unit tests for the /health endpoint using xUnit
validate: dotnet test
```

**Rules:**
- `project_folder` is required and must appear before the first `[task]`
- Each `[task]` block requires an `objective`
- `validate` is optional — omitting it means the task is accepted without running any check
- Tasks run in order; files written by earlier tasks are visible to later ones

---

## Use Cases

### Start a project from scratch

**Single command** — for a simple, well-scoped project:

```bash
python3 main.py "Create a .NET 10 Console app that reads a CSV file and prints each row" \
  --folder csv-reader \
  --validate "dotnet build"
```

**Task file** — for a project with multiple features:

```
project_folder: csv-reader

[task]
objective: Create the .NET 10 Console project structure with CsvReader.csproj and Program.cs
validate: dotnet build

[task]
objective: Implement a CsvParser class that reads a file path from args and prints each row to console
validate: dotnet build

[task]
objective: Add error handling for missing file, empty file, and malformed rows
validate: dotnet build

[task]
objective: Write xUnit tests for CsvParser covering the happy path and all error cases
validate: dotnet test
```

```bash
python3 main.py --file tasks.txt
```

---

### Add a feature to an existing project

The agent can read the files already in the workspace and build on top of them. Point it to the existing folder:

```bash
python3 main.py "Add a /metrics endpoint that returns request count since startup" \
  --folder my-api \
  --validate "dotnet build"
```

For multiple related changes, use a task file and set `project_folder` to the existing folder name. The agent will list and read the existing files before making changes.

---

### Develop a single function

```bash
python3 main.py "Add a CalculateDiscount(decimal price, int quantity) method to PricingService.cs that applies 10% off for quantities above 100" \
  --folder my-api \
  --validate "dotnet test"
```

---

## When to Use a Task File vs a Single Command

| Situation | Recommendation |
|---|---|
| Quick fix or single function | Single command |
| New feature with 2–3 files | Single command with a detailed objective |
| New project from scratch | Task file — one task per logical layer |
| Feature with tests, migrations, and config | Task file — separate tasks keep context small |
| Long session you might need to pause | Task file + `--resume` |
| Exploring whether something works | Single command first, task file once direction is clear |

**The key rule:** the default model has a small context window (4096 tokens). The more you pack into a single objective, the worse the output gets. When in doubt, split.

---

## Stopping and Resuming

You can stop the agent at any time with `Ctrl+C`. The current task step will be lost, but all previously **approved** tasks are saved.

To continue from where you left off:

```bash
python3 main.py --file tasks.txt --resume
```

The orchestrator checks the database, skips approved tasks, and picks up from the first incomplete one.

> **Before shutting down the machine:** hit `Ctrl+C` and wait for the current task to finish printing its result. That way the last completed task is recorded and resume works cleanly.

---

## Telemetry

Every LLM call is logged to `/mnt/dados/historico/telemetria.db` in the `token_usage` table. You can query it to track usage:

```bash
sqlite3 /mnt/dados/historico/telemetria.db \
  "SELECT model, SUM(input_tokens), SUM(output_tokens), ROUND(SUM(cost_budget_usd),4) FROM token_usage GROUP BY model;"
```

Orchestration runs (which tasks ran, results, attempts) are stored separately in `/mnt/dados/historico/orquestrador.db`:

```bash
sqlite3 /mnt/dados/historico/orquestrador.db \
  "SELECT project_folder, objective, approved, attempts, timestamp FROM task_runs ORDER BY timestamp DESC LIMIT 20;"
```
