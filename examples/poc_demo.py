"""Live POC demo against local OpenSandbox server (default localhost:8090)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from opensandbox_wrapper import FactorySession, SandboxConfig


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="osb-poc-ws-") as tmp:
        ws = Path(tmp)
        repo1 = ws / "demo-service"
        (repo1 / ".git").mkdir(parents=True)
        (repo1 / "app.py").write_text("print('Hello from mounted OpenSandbox repo!')\n", encoding="utf-8")

        cfg = SandboxConfig(image="python:3.11-slim", timeout_seconds=120)
        with FactorySession.init(ws, sandbox_config=cfg) as session:
            print(f"Session started: {session.session_id} (mode={session.mode})")
            for a in session.list_assignments():
                print(f"  Assigned {a.repo_name} -> {a.target} ({a.sandbox_id}) mounted at {a.sandbox_path}")

            for cmd in ["pwd", "ls -la", "python app.py"]:
                res = session.exec("demo-service", cmd)
                print(f"\n$ {cmd} -> exit={res.exit_code} status={res.status} ({res.duration_ms}ms)")
                if res.stdout:
                    print(res.stdout.rstrip())
                if res.stderr:
                    print("STDERR:", res.stderr.rstrip())

        print("\nSession cleaned up cleanly.")


if __name__ == "__main__":
    main()
