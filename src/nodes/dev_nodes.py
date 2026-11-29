import os
import subprocess
from typing import Annotated, TypedDict
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph.message import add_messages

from config import get_llm
from src.tools.workspace_tools import (
    _resolve_safe_path,
    _build_env,
    clone_repository,
    write_project_file,
    run_workspace_command,
    read_project_file,
    list_project_files,
)

EXECUTOR_TOOLS = [
    clone_repository,
    list_project_files,
    read_project_file,
    write_project_file,
    run_workspace_command,
]


class DevState(TypedDict):
    objective: str
    project_folder: str
    validation_command: str
    plan: str
    existing_files: str          # injected by reconcile_node
    messages: Annotated[list, add_messages]
    last_error: str
    attempts: int
    approved: bool


def architect_node(state: DevState) -> dict:
    llm = get_llm(temperature=0.0)
    current_files = list_project_files.invoke(
        {"relative_path": state["project_folder"]}
    )

    prompt = [
        SystemMessage(
            content=(
                "You are a senior Software Architect. "
                "Create an ultra-short numbered plan (max 4 lines) listing only the files "
                "to create/edit and non-interactive commands. "
                "NEVER suggest interactive editors such as nano, vim or touch — "
                "files will be created directly by the write_project_file tool."
            )
        ),
        HumanMessage(
            content=(
                f"Project folder: {state['project_folder']}\n"
                f"Current files:\n{current_files}\n\n"
                f"Objective: {state['objective']}"
            )
        ),
    ]
    response = llm.invoke(prompt)
    print(f"\n[ARCHITECT] Generated plan:\n{response.content}\n", flush=True)
    return {
        "plan": response.content,
        "attempts": 0,
        "approved": False,
        "last_error": "",
        "existing_files": "",
    }


def reconcile_node(state: DevState) -> dict:
    """
    Runs between architect and executor.
    Snapshots the current workspace files so the executor knows exactly
    what already exists before it starts acting.
    This prevents the executor from recreating files from scratch on a retry
    or resuming a partially completed task.
    """
    current_files = list_project_files.invoke(
        {"relative_path": state["project_folder"]}
    )

    print(f"\n[RECONCILE] Existing files snapshot:\n{current_files}\n", flush=True)
    return {"existing_files": current_files}


def executor_node(state: DevState) -> dict:
    print("[EXECUTOR] Thinking...", flush=True)
    llm = get_llm(temperature=0.0).bind_tools(EXECUTOR_TOOLS)

    system = SystemMessage(
        content=(
            "You are an executing Software Engineer. "
            "ALWAYS use the 'write_project_file' tool to create or edit files "
            "(NEVER use nano, vim or touch). "
            "Relative paths must include the project folder "
            "(e.g. 'cogniar-api/Cogniar.Api/Program.cs'). "
            "NEVER edit .csproj files directly — to add packages use "
            "'dotnet add package <name>' via run_workspace_command. "
            "NEVER write TargetFramework manually — always use 'dotnet new' to scaffold. "
            "net10.0 is the correct target framework identifier for .NET 10 (NOT net1.0). "
            "When you finish all required actions, reply only 'COMPLETED' "
            "with a short summary."
        )
    )

    messages = list(state.get("messages", []))

    if not messages:
        # First execution of this task — include the existing files snapshot
        # so the executor knows what is already on disk and avoids recreating it.
        existing = state.get("existing_files", "").strip()
        existing_section = (
            f"\n\nExisting files already on disk (DO NOT recreate these from scratch — "
            f"only add or modify what the objective requires):\n{existing}"
            if existing and existing != "Empty folder."
            else ""
        )
        messages.append(
            HumanMessage(
                content=(
                    f"Project folder: {state['project_folder']}\n"
                    f"Objective: {state['objective']}\n\n"
                    f"Follow this plan:\n{state['plan']}"
                    f"{existing_section}"
                )
            )
        )
    elif state.get("last_error"):
        # Retry after validation failure — re-snapshot current files so the
        # executor knows what partial work was already done.
        current_files = list_project_files.invoke(
            {"relative_path": state["project_folder"]}
        )
        messages.append(
            HumanMessage(
                content=(
                    f"Validation failed with the error below. "
                    f"Fix the problem — do not recreate files that already exist correctly.\n\n"
                    f"Current files on disk:\n{current_files}\n\n"
                    f"Error:\n{state['last_error']}"
                )
            )
        )

    response = llm.invoke([system] + messages)
    if getattr(response, "tool_calls", None):
        names = [tc["name"] for tc in response.tool_calls]
        print(f"[EXECUTOR] Calling tools: {names}", flush=True)
    else:
        print(f"[EXECUTOR] Response: {response.content}", flush=True)

    return {"messages": [response], "last_error": ""}


def validator_node(state: DevState) -> dict:
    cmd = state.get("validation_command", "").strip()
    attempts = state.get("attempts", 0) + 1

    if not cmd:
        print("\n[VALIDATOR] No validation command set. Approved.", flush=True)
        return {"approved": True, "attempts": attempts}

    cwd = _resolve_safe_path(state["project_folder"])
    if not cwd.exists():
        error = f"Project folder '{state['project_folder']}' was not created."
        print(f"\n[VALIDATOR] Failure ({attempts}): {error}", flush=True)
        return {"approved": False, "last_error": error, "attempts": attempts}

    res = subprocess.run(
        cmd, shell=True, cwd=str(cwd), capture_output=True, text=True,
        timeout=120, env=_build_env()
    )
    if res.returncode == 0:
        print(f"\n[VALIDATOR] Success (exit 0) on attempt {attempts}!", flush=True)
        return {"approved": True, "last_error": "", "attempts": attempts}

    error = f"Exit code {res.returncode}:\n{(res.stdout + res.stderr)[-1500:]}"
    print(f"\n[VALIDATOR] Failure on attempt {attempts}:\n{error}", flush=True)
    return {"approved": False, "last_error": error, "attempts": attempts}
