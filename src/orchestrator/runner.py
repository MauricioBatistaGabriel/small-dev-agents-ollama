"""
Orchestrator: runs a sequence of Tasks, each with its own thread_id.

Each task gets a fresh context (messages list starts empty), so the LLM
context window is never polluted by previous tasks. Files written by one
task persist on disk and are readable by later tasks via workspace tools.

Orchestration state (which tasks ran, results, attempts) is kept in a
separate SQLite DB, independent of the LangGraph checkpointer.

Resume behaviour (--resume flag in main.py):
  On resume, any task whose task_key is already recorded as approved=1
  in the DB is skipped. Failed or missing tasks are re-executed.
  This means you can safely Ctrl+C at any time and resume later —
  only incomplete work will run again.

Git behaviour:
  If the task file's project_folder is a git repo, the orchestrator
  creates/reuses an agent branch, commits after each approved task,
  pushes after each commit, and opens a PR at the end of the session.
  Requires GITHUB_TOKEN env var or --github-token CLI arg for PR opening.

Validator behaviour:
  Validation failures never crash the orchestrator. The agent retries up
  to MAX_ATTEMPTS times; if still failing the task is recorded as failed
  and the orchestrator continues with the next task.
"""

import os
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from src.graphs.dev_graph import create_dev_graph
from src.orchestrator.git_manager import GitManager
from src.orchestrator.task_parser import Task, TaskFile

ORCHESTRATOR_DB = "/mnt/dados/historico/orquestrador.db"
WORKSPACE_ROOT = Path("/mnt/dados/workspace")


class Orchestrator:
    def __init__(self, db_path: str = ORCHESTRATOR_DB, github_token: str | None = None):
        self.db_path = db_path
        self.github_token = github_token or os.environ.get("GITHUB_TOKEN")
        self._init_db()
        self._graph = None

    # ------------------------------------------------------------------
    # DB setup
    # ------------------------------------------------------------------

    def _init_db(self):
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS task_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT,
                    task_key TEXT,
                    thread_id TEXT,
                    project_folder TEXT,
                    objective TEXT,
                    validation_command TEXT,
                    approved INTEGER,
                    attempts INTEGER,
                    timestamp TEXT
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_task_key_approved
                ON task_runs (task_key, approved)
            """)

    # ------------------------------------------------------------------
    # Resume helpers
    # ------------------------------------------------------------------

    def _already_approved(self, task_key: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT id FROM task_runs WHERE task_key = ? AND approved = 1 LIMIT 1",
                (task_key,),
            ).fetchone()
        return row is not None

    # ------------------------------------------------------------------
    # Git helpers
    # ------------------------------------------------------------------

    def _make_git_manager(self, project_folder: str) -> GitManager | None:
        """Returns a GitManager if the project folder is a git repo, else None."""
        project_path = WORKSPACE_ROOT / project_folder
        if not (project_path / ".git").exists():
            print(
                f"[GIT] '{project_folder}' is not a git repo — skipping git integration.",
                flush=True,
            )
            return None
        return GitManager(
            project_path=str(project_path),
            project_name=project_folder,
            github_token=self.github_token,
        )

    # ------------------------------------------------------------------
    # Graph
    # ------------------------------------------------------------------

    def _get_graph(self):
        if self._graph is None:
            self._graph = create_dev_graph()
        return self._graph

    # ------------------------------------------------------------------
    # Task execution
    # ------------------------------------------------------------------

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
        print(f"[ORCHESTRATOR] Starting task {task.index + 1} (thread: {thread_id})")
        print(f"[ORCHESTRATOR] Objective: {task.objective}")
        print(f"{'=' * 60}\n", flush=True)

        try:
            result = self._get_graph().invoke(input_data, config=config)
        except Exception as exc:
            print(f"[ORCHESTRATOR] Unexpected error in task {task.index + 1}: {exc}", flush=True)
            result = {"approved": False, "attempts": 0}

        approved = result.get("approved", False)
        attempts = result.get("attempts", 0)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """INSERT INTO task_runs
                   (run_id, task_key, thread_id, project_folder, objective,
                    validation_command, approved, attempts, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    task.task_key,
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

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run_task_file(self, task_file: TaskFile, resume: bool = False) -> list[dict]:
        """
        Runs all tasks from a parsed TaskFile, each with a fresh context.
        Commits after each approved task and opens a PR at the end of the session.
        """
        run_id = str(uuid.uuid4())
        results = []
        total = len(task_file.tasks)

        # git setup
        git = self._make_git_manager(task_file.project_folder)
        if git:
            git.setup_branch(resume=resume)

        for task in task_file.tasks:
            position = f"{task.index + 1}/{total}"

            if resume and self._already_approved(task.task_key):
                print(f"\n[ORCHESTRATOR] Task {position} already approved — skipping.", flush=True)
                results.append({"approved": True, "attempts": 0, "skipped": True})
                continue

            print(f"\n[ORCHESTRATOR] Task {position}", flush=True)
            result = self._run_task(run_id, task, task_file.project_folder)
            results.append(result)

            status = "APPROVED" if result.get("approved") else "FAILED"
            print(f"\n[ORCHESTRATOR] Task {position} finished: {status}", flush=True)

            # commit regardless of approval — approved = feat commit, failed = wip commit
            # so partial work is never lost
            if git:
                git.commit_task(task.index, task.objective, result.get("approved", False))

        # open PR at end of session
        if git:
            approved_count = sum(1 for r in results if r.get("approved") and not r.get("skipped"))
            failed_count = sum(1 for r in results if not r.get("approved"))
            git.open_pr(
                completed=approved_count,
                total=total,
                failed=failed_count,
            )

        self._print_summary(results)
        return results

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    def _print_summary(self, results: list[dict]):
        approved_count = sum(1 for r in results if r.get("approved"))
        skipped_count = sum(1 for r in results if r.get("skipped"))
        print(f"\n{'=' * 60}")
        print(
            f"[ORCHESTRATOR] Session summary: "
            f"{approved_count}/{len(results)} approved "
            f"({skipped_count} skipped)"
        )
        for index, result in enumerate(results, start=1):
            if result.get("skipped"):
                label = "skipped (already approved)"
            elif result.get("approved"):
                label = f"approved (attempts: {result.get('attempts', 0)})"
            else:
                label = f"FAILED (attempts: {result.get('attempts', 0)})"
            print(f"  Task {index}: {label}")
        print(f"{'=' * 60}\n", flush=True)
