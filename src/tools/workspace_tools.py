import os
import subprocess
from pathlib import Path
from langchain_core.tools import tool

WORKSPACE_ROOT = Path("/mnt/dados/workspace").resolve()

# Subprocess environment with extended PATH so tools like dotnet, dotnet-ef,
# node, etc. are found even when the parent process was started without
# loading the user's .bashrc (e.g. via SSH non-interactive session).
_EXTRA_PATHS = [
    "/home/mauricio/.dotnet",
    "/home/mauricio/.dotnet/tools",
]

def _build_env() -> dict:
    env = os.environ.copy()
    current_path = env.get("PATH", "")
    extra = ":".join(p for p in _EXTRA_PATHS if p not in current_path)
    if extra:
        env["PATH"] = current_path + ":" + extra
    env.setdefault("DOTNET_ROOT", "/home/mauricio/.dotnet")
    return env


def _resolve_safe_path(relative_path: str) -> Path:
    """Ensures the agent operates strictly inside /mnt/dados/workspace."""
    target = (WORKSPACE_ROOT / relative_path).resolve()
    if WORKSPACE_ROOT not in target.parents and target != WORKSPACE_ROOT:
        raise PermissionError(f"Access denied outside workspace: {target}")
    return target


@tool
def clone_repository(git_url: str, folder_name: str) -> str:
    """Clones a Git repository into /mnt/dados/workspace/<folder_name>."""
    destination = _resolve_safe_path(folder_name)
    if destination.exists():
        return f"Error: folder '{folder_name}' already exists in the workspace."
    res = subprocess.run(
        ["git", "clone", git_url, str(destination)],
        capture_output=True,
        text=True,
        timeout=120,
        env=_build_env(),
    )
    if res.returncode != 0:
        return f"Clone failed: {res.stderr.strip()}"
    return f"Repository cloned successfully at {destination}."


@tool
def list_project_files(relative_path: str = "") -> str:
    """Lists files and subfolders inside a workspace project (up to 2 levels deep)."""
    target = _resolve_safe_path(relative_path)
    if not target.exists():
        return f"Path not found: {relative_path}"
    items = []
    for root, dirs, files in os.walk(target):
        dirs[:] = [
            d for d in dirs
            if d not in {".git", ".venv", "node_modules", "__pycache__", "bin", "obj"}
        ]
        depth = Path(root).relative_to(target).parts
        if len(depth) > 2:
            continue
        rel = Path(root).relative_to(WORKSPACE_ROOT)
        for f in files:
            items.append(str(rel / f))
    return "\n".join(items[:80]) if items else "Empty folder."


@tool
def read_project_file(relative_path: str) -> str:
    """Reads the content of a text/code file inside /mnt/dados/workspace."""
    target = _resolve_safe_path(relative_path)
    if not target.is_file():
        return f"File not found: {relative_path}"
    content = target.read_text(encoding="utf-8", errors="replace")
    return content[:6000]


@tool
def write_project_file(relative_path: str, content: str) -> str:
    """Creates or overwrites a file inside /mnt/dados/workspace (creates parent dirs as needed)."""
    target = _resolve_safe_path(relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"File saved successfully at: {relative_path}"


@tool
def run_workspace_command(command: str, project_folder: str = "") -> str:
    """Runs a shell command inside a workspace folder (e.g. dotnet restore, npm install, pytest)."""
    cwd = _resolve_safe_path(project_folder)
    if not cwd.is_dir():
        return f"Invalid directory: {project_folder}"
    res = subprocess.run(
        command,
        shell=True,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=180,
        env=_build_env(),
    )
    output = (res.stdout + "\n" + res.stderr).strip()
    return f"Exit code: {res.returncode}\n{output[-4000:]}"
