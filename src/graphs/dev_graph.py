from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from config import get_checkpointer
from src.nodes.dev_nodes import (
    EXECUTOR_TOOLS,
    DevState,
    architect_node,
    reconcile_node,
    executor_node,
    validator_node,
)

MAX_ATTEMPTS = 3


def _route_executor(state: DevState) -> str:
    last_message = state["messages"][-1]
    if getattr(last_message, "tool_calls", None):
        return "tools"
    return "validator"


def _route_validator(state: DevState) -> str:
    if state["approved"] or state["attempts"] >= MAX_ATTEMPTS:
        return END
    return "executor"


def create_dev_graph():
    builder = StateGraph(DevState)

    builder.add_node("architect", architect_node)
    builder.add_node("reconcile", reconcile_node)
    builder.add_node("executor", executor_node)
    builder.add_node("tools", ToolNode(EXECUTOR_TOOLS))
    builder.add_node("validator", validator_node)

    builder.add_edge(START, "architect")
    builder.add_edge("architect", "reconcile")   # snapshot before executor starts
    builder.add_edge("reconcile", "executor")
    builder.add_conditional_edges(
        "executor",
        _route_executor,
        {"tools": "tools", "validator": "validator"},
    )
    builder.add_edge("tools", "executor")
    builder.add_conditional_edges(
        "validator",
        _route_validator,
        {END: END, "executor": "executor"},
    )

    return builder.compile(checkpointer=get_checkpointer())
