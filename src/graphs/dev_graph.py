from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from config import get_checkpointer
from src.nodes.dev_nodes import (
    TOOLS_EXECUTOR,
    DevState,
    arquiteto_node,
    executor_node,
    validador_node,
)

MAX_TENTATIVAS = 3

def _rotear_executor(state: DevState) -> str:
    ultima_msg = state["messages"][-1]
    if getattr(ultima_msg, "tool_calls", None):
        return "ferramentas"
    return "validador"

def _rotear_validador(state: DevState) -> str:
    if state["aprovado"] or state["tentativas"] >= MAX_TENTATIVAS:
        return END
    return "executor"

def criar_grafo_dev():
    builder = StateGraph(DevState)

    builder.add_node("arquiteto", arquiteto_node)
    builder.add_node("executor", executor_node)
    builder.add_node("ferramentas", ToolNode(TOOLS_EXECUTOR))
    builder.add_node("validador", validador_node)

    builder.add_edge(START, "arquiteto")
    builder.add_edge("arquiteto", "executor")
    builder.add_conditional_edges("executor", _rotear_executor, {"ferramentas": "ferramentas", "validador": "validador"})
    builder.add_edge("ferramentas", "executor")
    builder.add_conditional_edges("validador", _rotear_validador, {END: END, "executor": "executor"})

    return builder.compile(checkpointer=get_checkpointer())
