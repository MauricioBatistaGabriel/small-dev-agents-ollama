from src.graphs.dev_graph import create_dev_graph


def main():
    graph = create_dev_graph()
    config = {"configurable": {"thread_id": "test-python-api-01"}}

    input_data = {
        "objective": "Create a simple Python script 'app.py' with an add(a, b) function and a test file 'test_app.py' validating add(2, 3) == 5.",
        "project_folder": "demo-add",
        "validation_command": "python3 test_app.py",
        "messages": [],
    }

    result = graph.invoke(input_data, config=config)
    print("\n=== FINAL RESULT ===")
    print("Approved:", result["approved"])
    print("Attempts:", result["attempts"])


if __name__ == "__main__":
    main()
