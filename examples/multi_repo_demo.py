"""Live multi-repo POC demo against /home/uday/work/axplusb/task/workspace/repo (read-only)."""

from __future__ import annotations

import sys
from pathlib import Path

from opensandbox_wrapper import FactorySession, SandboxConfig, discover_repos

DEFAULT_WORKSPACE = "/home/uday/work/axplusb/task/workspace/repo"


def main() -> None:
    workspace = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(DEFAULT_WORKSPACE)
    repos = discover_repos(workspace, default_mount_mode="ro")

    print(f"Workspace: {workspace}")
    print(f"Discovered {len(repos)} repos: {[r.name for r in repos]}")

    cfg = SandboxConfig(image="python:3.11-slim", timeout_seconds=120)
    with FactorySession.init(repos=repos, sandbox_config=cfg) as session:
        print(f"\nSession started: {session.session_id} (mode={session.mode})")
        for a in session.list_assignments():
            print(
                f"  Assigned {a.repo_name} -> {a.target} ({a.sandbox_id}) "
                f"mounted at {a.sandbox_path} [{a.mount_mode}]"
            )

        for a in session.list_assignments():
            res = session.exec(a.repo_name, "pwd && ls | head -n 5")
            print(f"\n[{a.repo_name}] exit={res.exit_code} status={res.status} ({res.duration_ms}ms)")
            if res.stdout:
                print(res.stdout.rstrip())
            if res.stderr:
                print("STDERR:", res.stderr.rstrip())

    print("\nAll sandboxes cleaned up cleanly.")


if __name__ == "__main__":
    main()
