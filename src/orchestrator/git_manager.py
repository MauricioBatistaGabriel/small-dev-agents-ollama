"""
GitManager: handles branch creation, per-task commits, and PR opening
for a workspace project repository.

Behaviour:
- On first run: creates a branch named agent/<project>-<date> and pushes it.
- Per approved task: stages all changes in the project folder and commits
  with a message describing the task.
- On session end: opens a PR from the branch to main via the GitHub API.
- On resume: reuses the existing branch if it already exists on the remote,
  so commits from a resumed session continue on the same branch.

Token resolution order (no manual input required):
  1. GITHUB_TOKEN environment variable
  2. ~/.git-credentials (git credential store)
"""

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse


def _run(cmd: list[str], cwd: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=check)


def _slug(text: str) -> str:
    """Converts arbitrary text to a lowercase git-safe slug (max 40 chars)."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    return text[:40]


def _token_from_credentials(host: str = "github.com") -> str | None:
    """
    Reads the GitHub token from ~/.git-credentials.
    Format per line: https://<user>:<token>@github.com
    """
    creds_path = Path.home() / ".git-credentials"
    if not creds_path.exists():
        return None
    for line in creds_path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = urlparse(line)
            if host in (parsed.hostname or ""):
                return parsed.password or None
        except Exception:
            continue
    return None


def _resolve_token(explicit: str | None = None) -> str | None:
    """Returns a GitHub token from the first available source."""
    if explicit:
        return explicit
    env_token = os.environ.get("GITHUB_TOKEN")
    if env_token:
        return env_token
    return _token_from_credentials()


class GitManager:
    def __init__(self, project_path: str, project_name: str, github_token: str | None = None):
        self.project_path = Path(project_path)
        self.project_name = project_name
        self.github_token = _resolve_token(github_token)
        self.branch: str | None = None
        self._remote_url: str | None = None

        if self.github_token:
            print("[GIT] GitHub token resolved — PR creation enabled.", flush=True)
        else:
            print("[GIT] No GitHub token found — PR creation will be skipped.", flush=True)

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    def setup_branch(self, resume: bool = False) -> str:
        """Creates or reuses an agent branch. Returns the branch name."""
        date_str = datetime.now().strftime("%Y%m%d")
        branch_name = f"agent/{_slug(self.project_name)}-{date_str}"

        result_remote = _run(
            ["git", "ls-remote", "--heads", "origin", branch_name],
            cwd=str(self.project_path),
            check=False,
        )
        branch_exists_remote = branch_name in result_remote.stdout

        result_local = _run(
            ["git", "branch", "--list", branch_name],
            cwd=str(self.project_path),
            check=False,
        )
        branch_exists_local = branch_name in result_local.stdout

        if branch_exists_remote or branch_exists_local:
            _run(["git", "checkout", branch_name], cwd=str(self.project_path), check=False)
            _run(["git", "pull", "origin", branch_name], cwd=str(self.project_path), check=False)
            print(f"[GIT] Reusing branch: {branch_name}", flush=True)
        else:
            _run(["git", "checkout", "main"], cwd=str(self.project_path), check=False)
            _run(["git", "pull", "origin", "main"], cwd=str(self.project_path), check=False)
            _run(["git", "checkout", "-b", branch_name], cwd=str(self.project_path))
            print(f"[GIT] Created branch: {branch_name}", flush=True)

        self.branch = branch_name
        self._remote_url = self._get_remote_url()
        return branch_name

    def _get_remote_url(self) -> str | None:
        result = _run(
            ["git", "remote", "get-url", "origin"],
            cwd=str(self.project_path),
            check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else None

    # ------------------------------------------------------------------
    # Per-task commit
    # ------------------------------------------------------------------

    def commit_task(self, task_index: int, objective: str, approved: bool) -> bool:
        """Stages all changes and commits. Returns True if a commit was made."""
        if not self.branch:
            print("[GIT] No branch set — skipping commit.", flush=True)
            return False

        _run(["git", "add", "-A"], cwd=str(self.project_path), check=False)

        status = _run(["git", "status", "--porcelain"], cwd=str(self.project_path), check=False)
        if not status.stdout.strip():
            print(f"[GIT] Task {task_index + 1}: nothing to commit.", flush=True)
            return False

        prefix = "feat" if approved else "wip"
        short_obj = objective[:72].replace("\n", " ")
        message = f"{prefix}(task-{task_index + 1}): {short_obj}"

        result = _run(
            ["git", "commit", "-m", message],
            cwd=str(self.project_path),
            check=False,
        )

        if result.returncode == 0:
            push = _run(
                ["git", "push", "-u", "origin", self.branch],
                cwd=str(self.project_path),
                check=False,
            )
            pushed = "pushed" if push.returncode == 0 else "push failed"
            print(f"[GIT] Task {task_index + 1}: committed and {pushed}.", flush=True)
            return True
        else:
            print(f"[GIT] Commit failed: {result.stderr.strip()}", flush=True)
            return False

    # ------------------------------------------------------------------
    # PR opening
    # ------------------------------------------------------------------

    def open_pr(self, completed: int, total: int, failed: int) -> str | None:
        """Opens a GitHub PR via the API. Returns the PR URL or None."""
        if not self.github_token:
            print("[GIT] No token — skipping PR creation.", flush=True)
            return None

        repo = self._parse_github_repo(self._remote_url or "")
        if not repo:
            print(f"[GIT] Could not parse GitHub repo from: {self._remote_url}", flush=True)
            return None

        date_str = datetime.now().strftime("%Y-%m-%d")
        title = f"agent({self.project_name}): session {date_str} — {completed}/{total} tasks"
        body = (
            f"## Agent session — {date_str}\n\n"
            f"Automated development session on `{self.project_name}`.\n\n"
            f"| | |\n"
            f"|---|---|\n"
            f"| Tasks completed | {completed}/{total} |\n"
            f"| Tasks failed | {failed} |\n"
            f"| Branch | `{self.branch}` |\n\n"
            f"Each commit corresponds to one task. "
            f"`feat` = approved, `wip` = failed (partial work preserved).\n\n"
            f"> To resume failed tasks: "
            f"`python3 main.py --file <tasks.txt> --resume`"
        )

        payload = json.dumps({
            "title": title,
            "body": body,
            "head": self.branch,
            "base": "main",
        })

        result = _run([
            "curl", "-s", "-X", "POST",
            "-H", "Accept: application/vnd.github+json",
            "-H", f"Authorization: Bearer {self.github_token}",
            "-H", "X-GitHub-Api-Version: 2022-11-28",
            f"https://api.github.com/repos/{repo}/pulls",
            "-d", payload,
        ], check=False)

        try:
            data = json.loads(result.stdout)
            pr_url = data.get("html_url")
            if pr_url:
                print(f"[GIT] PR opened: {pr_url}", flush=True)
                return pr_url
            # PR may already exist
            errors = data.get("errors", [])
            if any("already exists" in str(e) for e in errors):
                print("[GIT] PR already exists for this branch.", flush=True)
            else:
                print(f"[GIT] PR creation response: {result.stdout[:300]}", flush=True)
            return None
        except Exception as e:
            print(f"[GIT] Failed to parse PR response: {e}", flush=True)
            return None

    @staticmethod
    def _parse_github_repo(remote_url: str) -> str | None:
        """Extracts 'owner/repo' from https or ssh remote URLs."""
        match = re.search(r"github\.com[:/](.+?/.+?)(?:\.git)?$", remote_url)
        return match.group(1) if match else None
