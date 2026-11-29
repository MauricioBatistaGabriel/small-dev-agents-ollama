"""
Entry point for the dev agent system.

Two modes:

  Single task (direct CLI):
    python3 main.py "Create app.py with add(a,b)" --folder demo-add --validate "python3 test_app.py"

  Orchestrated run (task file):
    python3 main.py --file tasks.txt
"""

import argparse
import uuid

from src.graphs.dev_graph import create_dev_graph


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the dev agent — single task or orchestrated task file."
    )

    # --- orchestrated mode ---
    parser.add_argument(
        "--file",
        metavar="TASKS.TXT",
        default=None,
        help="Path to a task file. Runs all tasks sequentially with fresh context each.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        default=False,
        help="Skip tasks already recorded as approved in the DB (use after an interruption).",
    )
    parser.add_argument(
        "--github-token",
        default=None,
        metavar="TOKEN",
        help="GitHub PAT for opening PRs. Falls back to GITHUB_TOKEN env var if not set.",
    )

    # --- single-task mode ---
    parser.add_argument(
        "objective",
        nargs="?",
        default=None,
        help="What the agent should build (single-task mode).",
    )
    parser.add_argument(
        "--folder",
        default=None,
        help="Project folder inside /mnt/dados/workspace (required for single-task mode).",
    )
    parser.add_argument(
        "--validate",
        default="",
        metavar="CMD",
        help="Shell command to validate the result (optional, single-task mode).",
    )
    parser.add_argument(
        "--thread-id",
        default=None,
        metavar="ID",
        help="Checkpoint thread ID to resume a previous run (optional, single-task mode).",
    )

    return parser.parse_args()


def run_single(args: argparse.Namespace):
    if not args.objective:
        raise SystemExit("error: 'objective' is required in single-task mode.")
    if not args.folder:
        raise SystemExit("error: '--folder' is required in single-task mode.")

    thread_id = args.thread_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    input_data = {
        "objective": args.objective,
        "project_folder": args.folder,
        "validation_command": args.validate,
        "messages": [],
    }

    print(f"Thread ID : {thread_id}")
    print(f"Folder    : {args.folder}")
    print(f"Validate  : {args.validate or '(none)'}\n")

    graph = create_dev_graph()
    result = graph.invoke(input_data, config=config)

    print("\n=== FINAL RESULT ===")
    print("Approved:", result["approved"])
    print("Attempts:", result["attempts"])


def run_file(file_path: str, resume: bool = False, github_token: str | None = None):
    from src.orchestrator.task_parser import parse_task_file
    from src.orchestrator.runner import Orchestrator

    task_file = parse_task_file(file_path)
    print(f"[ORCHESTRATOR] Project folder : {task_file.project_folder}")
    print(f"[ORCHESTRATOR] Tasks loaded   : {len(task_file.tasks)}")
    if resume:
        print("[ORCHESTRATOR] Resume mode    : ON (approved tasks will be skipped)")

    Orchestrator(github_token=github_token).run_task_file(task_file, resume=resume)


def main():
    args = parse_args()

    if args.file:
        run_file(args.file, resume=args.resume, github_token=args.github_token)
    else:
        run_single(args)


if __name__ == "__main__":
    main()
