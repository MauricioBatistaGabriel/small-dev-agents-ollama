import argparse
import uuid

from src.graphs.dev_graph import create_dev_graph


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the dev agent graph with a given objective."
    )
    parser.add_argument(
        "objective",
        help="What the agent should build (e.g. 'Create a Flask API with a /health endpoint').",
    )
    parser.add_argument(
        "--folder",
        required=True,
        help="Project folder name inside /mnt/dados/workspace (e.g. 'my-project').",
    )
    parser.add_argument(
        "--validate",
        default="",
        metavar="CMD",
        help="Shell command to validate the result (e.g. 'python3 test_app.py'). Optional.",
    )
    parser.add_argument(
        "--thread-id",
        default=None,
        metavar="ID",
        help="Checkpoint thread ID for resuming a previous run. Defaults to a new random ID.",
    )
    return parser.parse_args()


def main():
    args = parse_args()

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


if __name__ == "__main__":
    main()
