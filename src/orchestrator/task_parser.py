"""
Parses a .txt task file into a list of Task objects.

Expected format:

    project_folder: my-project

    [task]
    objective: Create the project structure with main.py and requirements.txt
    validate: python3 -c "import main"

    [task]
    objective: Add a /health endpoint to main.py using Flask
    validate: python3 -m pytest test_health.py

Rules:
- `project_folder` is required and must appear before the first [task].
- Each [task] block requires at least `objective`.
- `validate` is optional; omitting it means no validation command.
- Lines starting with # are treated as comments and ignored.
"""

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Task:
    objective: str
    validate: str = ""


@dataclass
class TaskFile:
    project_folder: str
    tasks: list[Task] = field(default_factory=list)


def parse_task_file(path: str | Path) -> TaskFile:
    """Read and parse a task .txt file, returning a TaskFile instance."""
    text = Path(path).read_text(encoding="utf-8")
    return _parse(text)


def _parse(text: str) -> TaskFile:
    project_folder: str | None = None
    tasks: list[Task] = []
    current: dict[str, str] | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()

        # skip comments and blank lines
        if not line or line.startswith("#"):
            continue

        # new task block
        if line.lower() == "[task]":
            if current is not None:
                tasks.append(_build_task(current))
            current = {}
            continue

        # key: value pairs
        if ":" in line:
            key, _, value = line.partition(":")
            key = key.strip().lower()
            value = value.strip()

            if current is None:
                # header section (before any [task])
                if key == "project_folder":
                    project_folder = value
            else:
                current[key] = value

    # flush last task
    if current is not None:
        tasks.append(_build_task(current))

    if not project_folder:
        raise ValueError("Task file is missing required 'project_folder' field.")
    if not tasks:
        raise ValueError("Task file contains no [task] blocks.")

    return TaskFile(project_folder=project_folder, tasks=tasks)


def _build_task(data: dict[str, str]) -> Task:
    if "objective" not in data:
        raise ValueError(f"A [task] block is missing the required 'objective' field: {data}")
    return Task(
        objective=data["objective"],
        validate=data.get("validate", ""),
    )
