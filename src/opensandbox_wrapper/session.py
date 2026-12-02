"""Special FactorySession lifecycle: init, repo routing, sandboxed exec, and cleanup."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from opensandbox_wrapper.backends.base import SandboxBackend
from opensandbox_wrapper.backends.cloud import CloudOpenSandboxBackend
from opensandbox_wrapper.backends.local import LocalOpenSandboxBackend
from opensandbox_wrapper.discovery import discover_repos
from opensandbox_wrapper.exceptions import (
    SandboxBackendError,
    SessionNotInitializedError,
)
from opensandbox_wrapper.models import (
    ExecResult,
    RepoSpec,
    SandboxAssignment,
    SandboxConfig,
    SandboxTarget,
    SessionMode,
)
from opensandbox_wrapper.registry import RoutingRegistry

RoutingRule = Callable[[RepoSpec], SandboxTarget]


def default_routing_rule(repo: RepoSpec) -> SandboxTarget:
    """Default routing: honor explicit repo.target if set, otherwise route to local."""
    return repo.target or "local"


class FactorySession:
    """Sandbox-bound factory session started by `factory init`.

    Unlike a normal session, every repository in scope is mapped to an isolated
    local or cloud OpenSandbox instance with volumes mounted, and all commands
    must execute through `exec()` inside the assigned sandbox.
    """

    def __init__(
        self,
        *,
        session_id: str | None = None,
        local_backend: SandboxBackend | None = None,
        cloud_backend: SandboxBackend | None = None,
        routing_rule: RoutingRule | None = None,
        sandbox_config: SandboxConfig | None = None,
    ) -> None:
        self.session_id = session_id or f"factory-{uuid.uuid4().hex[:12]}"
        self.mode: SessionMode = "factory"
        self.registry = RoutingRegistry()
        self.sandbox_config = sandbox_config or SandboxConfig()
        self._routing_rule = routing_rule or default_routing_rule
        self._backends: dict[SandboxTarget, SandboxBackend] = {
            "local": local_backend or LocalOpenSandboxBackend(),
            "cloud": cloud_backend or CloudOpenSandboxBackend(),
        }
        self._active = False

    @classmethod
    def init(
        cls,
        workspace_path: str | Path | None = None,
        *,
        repos: list[RepoSpec] | None = None,
        routing_rule: RoutingRule | None = None,
        local_backend: SandboxBackend | None = None,
        cloud_backend: SandboxBackend | None = None,
        sandbox_config: SandboxConfig | None = None,
        session_id: str | None = None,
    ) -> FactorySession:
        """Initialize a special factory session, discover repos, and assign sandboxes."""
        if repos is None:
            if workspace_path is None:
                raise ValueError("Either workspace_path or repos must be provided")
            repos = discover_repos(workspace_path)

        session = cls(
            session_id=session_id,
            local_backend=local_backend,
            cloud_backend=cloud_backend,
            routing_rule=routing_rule,
            sandbox_config=sandbox_config,
        )
        session._active = True

        try:
            for repo in repos:
                session.assign_sandbox(repo)
        except Exception:
            session.cleanup()
            raise

        return session

    @property
    def is_active(self) -> bool:
        """Return True when the factory session is initialized and not yet cleaned up."""
        return self._active

    def assign_sandbox(self, repo: RepoSpec) -> SandboxAssignment:
        """Assign and mount a sandbox for `repo` (idempotent per repo in this session)."""
        self._ensure_active()
        if self.registry.has(repo.name):
            return self.registry.get(repo.name)

        target = self._routing_rule(repo)
        if target not in self._backends:
            raise ValueError(f"Unsupported sandbox target {target!r} for repo {repo.name!r}")

        backend = self._backends[target]
        assignment = backend.create_and_mount(self.session_id, repo, self.sandbox_config)
        self.registry.register(assignment)
        return assignment

    def exec(
        self,
        repo_name: str,
        command: str,
        *,
        timeout_seconds: int = 60,
        env: dict[str, str] | None = None,
    ) -> ExecResult:
        """Execute `command` inside the sandbox assigned to `repo_name` (fail-closed)."""
        self._ensure_active()
        assignment = self.registry.get(repo_name)
        backend = self._backends[assignment.target]
        return backend.exec(
            assignment,
            command,
            timeout_seconds=timeout_seconds,
            env=env,
        )

    def list_assignments(self) -> list[SandboxAssignment]:
        """Return all active repo-to-sandbox assignments."""
        return self.registry.all()

    def cleanup(self) -> None:
        """Idempotently destroy all sandboxes in this session and close the session."""
        errors: list[str] = []
        for assignment in self.registry.all():
            backend = self._backends[assignment.target]
            try:
                backend.destroy(assignment)
            except Exception as exc:
                errors.append(f"{assignment.repo_name} ({assignment.sandbox_id}): {exc}")

        self.registry.clear()
        self._active = False

        if errors:
            raise SandboxBackendError(
                "Errors occurred during factory session cleanup: " + "; ".join(errors)
            )

    def _ensure_active(self) -> None:
        if not self._active:
            raise SessionNotInitializedError(
                "FactorySession is not active (either not initialized or already cleaned up)."
            )

    def __enter__(self) -> FactorySession:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.cleanup()
