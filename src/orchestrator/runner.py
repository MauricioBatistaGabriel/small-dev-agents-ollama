"""
Orchestrator: runs a sequence of Tasks, each with its own thread_id.

Each task gets a fresh context (messages list starts empty), so the LLM
context window is never polluted by previous tasks. Files written by one
task persist on disk and are readable by later tasks via workspace tools.

Orchestration state (which tasks ran, results, attempts) is kept in a
separate SQLite DB, independent of the LangGraph checkpointer.
"""

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from src.graphs.dev_graph import create_dev_graph
from src.orchestrator.task_parser import Task, TaskFile

ORCHESTRATOR_DB = "/mnt/dados/historico/orquestrador.db"


class Orchestrator:
    def __init__(self, db_path: str = ORCHESTRATOR_DB):
        self.db_path = db_path
        self._init_db()
        self._graph = None  # lazy init; avoids loading before needed

    def _init_db(self):
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS task_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT,
                    thread_id TEXT,
                    project_folder TEXT,
                    objective TEXT,
                    validation_command TEXT,
                    approved INTEGER,
                    attempts INTEGER,
                    timestamp TEXT
                )
            """)

    def _get_graph(self):
        if self._graph is None:
            self._graph = create_dev_graph()
        return self._graph

    def _run_task(self, run_id: str, task: Task, project_folder: str) -> dict:
        thread_id = f"task-{uuid.uuid4()}"
        config = {"configurable": {"thread_id": thread_id}}

        input_data = {
            "objective": task.objective,
            "project_folder": project_folder,
            "validation_command": task.validate,
            "messages": [],
        }

        print(f"\n{'=' * 60}")
        print(f"[ORCHESTRATOR] Starting task (thread: {thread_id})")
        print(f"[ORCHESTRATOR] Objective: {task.objective}")
        print(f"{'=' * 60}\n", flush=True)

        result = self._get_graph().invoke(input_data, config=config)

        approved = result.get("approved", False)
        attempts = result.get("attempts", 0)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT INTO task_runs
                   (run_id, thread_id, project_folder, objective, validation_command,
                    approved, attempts, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    thread_id,
                    project_folder,
                    task.objective,
                    task.validate,
                    int(approved),
                    attempts,
                    datetime.now().isoformat(),
                ),
            )

        return result

    def run_task_file(self, task_file: TaskFile) -> list[dict]:
        """Runs all tasks from a parsed TaskFile, each with a fresh context."""
        run_id = str(uuid.uuid4())
        results = []

        total = len(task_file.tasks)
        for index, task in enumerate(task_file.tasks, start=1):
            print(f"\n[ORCHESTRATOR] Task {index}/{total}", flush=True)
            result = self._run_task(run_id, task, task_file.project_folder)
            results.append(result)

            status = "APPROVED" if result.get("approved") else "FAILED"
            print(f"\n[ORCHESTRATOR] Task {index}/{total} finished: {status}", flush=True)

        self._print_summary(results)
        return results

    def _print_summary(self, results: list[dict]):
        approved_count = sum(1 for r in results if r.get("approved"))
        print(f"\n{'=' * 60}")
        print(f"[ORCHESTRATOR] Session summary: {approved_count}/{len(results)} tasks approved")
        for index, result in enumerate(results, start=1):
            status = "approved" if result.get("approved") else "FAILED"
            attempts = result.get("attempts", 0)
            print(f"  Task {index}: {status} (attempts: {attempts})")
        print(f"{'=' * 60}\n", flush=True)
