"""Abstract backend interface and shared OpenSandbox SDK adapter logic."""

from __future__ import annotations

import re
import time
from abc import ABC, abstractmethod
from datetime import timedelta
from typing import Any

from opensandbox.config import ConnectionConfigSync
from opensandbox.models.execd import RunCommandOpts
from opensandbox.models.sandboxes import NetworkPolicy, Volume
from opensandbox.sync.sandbox import SandboxSync

from opensandbox_wrapper.exceptions import SandboxBackendError, SandboxExecutionError
from opensandbox_wrapper.models import (
    BackendEndpointConfig,
    ExecResult,
    ExecStatus,
    RepoSpec,
    SandboxAssignment,
    SandboxConfig,
    SandboxTarget,
)


class SandboxBackend(ABC):
    """Abstract interface implemented by local and cloud sandbox backends."""

    target: SandboxTarget

    @abstractmethod
    def create_and_mount(
        self,
        session_id: str,
        repo: RepoSpec,
        sandbox_config: SandboxConfig,
    ) -> SandboxAssignment:
        """Create a sandbox, mount the repository, and return its assignment."""

    @abstractmethod
    def exec(
        self,
        assignment: SandboxAssignment,
        command: str,
        *,
        timeout_seconds: int = 60,
        env: dict[str, str] | None = None,
    ) -> ExecResult:
        """Execute a command inside the assigned sandbox."""

    @abstractmethod
    def destroy(self, assignment: SandboxAssignment) -> None:
        """Terminate and clean up the assigned sandbox idempotently."""


class BaseOpenSandboxBackend(SandboxBackend):
    """Shared OpenSandbox SDK implementation parameterized by endpoint & volumes."""

    def __init__(
        self,
        endpoint: BackendEndpointConfig,
        *,
        sandbox_cls: type[Any] = SandboxSync,
    ) -> None:
        self.endpoint = endpoint
        self._sandbox_cls = sandbox_cls

    def build_connection_config(self) -> ConnectionConfigSync:
        """Build a ConnectionConfigSync from endpoint settings."""
        return ConnectionConfigSync(
            domain=self.endpoint.domain,
            protocol=self.endpoint.protocol,
            api_key=self.endpoint.api_key,
            request_timeout=timedelta(seconds=self.endpoint.request_timeout_seconds),
            use_server_proxy=self.endpoint.use_server_proxy,
        )

    @staticmethod
    def sanitize_volume_name(repo_name: str) -> str:
        """Convert repo_name into a valid OpenSandbox DNS-label volume name."""
        cleaned = re.sub(r"[^a-z0-9-]+", "-", f"repo-{repo_name}".lower()).strip("-")
        return cleaned[:63].strip("-") or "repo"

    @abstractmethod
    def build_volumes(self, repo: RepoSpec, sandbox_path: str) -> list[Volume]:
        """Build backend-specific Volume mounts for the repository."""

    def create_and_mount(
        self,
        session_id: str,
        repo: RepoSpec,
        sandbox_config: SandboxConfig,
    ) -> SandboxAssignment:
        """Create an OpenSandbox instance with repository volumes mounted."""
        mount_root = sandbox_config.mount_root.rstrip("/") or "/workspace"
        sandbox_path = f"{mount_root}/{repo.name}"
        volumes = self.build_volumes(repo, sandbox_path)
        timeout = (
            timedelta(seconds=sandbox_config.timeout_seconds)
            if sandbox_config.timeout_seconds is not None
            else None
        )
        network_policy = (
            NetworkPolicy(default_action="deny", egress=[])
            if sandbox_config.deny_egress_by_default
            else None
        )

        try:
            handle = self._sandbox_cls.create(
                sandbox_config.image,
                timeout=timeout,
                ready_timeout=timedelta(seconds=sandbox_config.ready_timeout_seconds),
                env=dict(sandbox_config.env),
                metadata={
                    "session_id": session_id,
                    "repo": repo.name,
                    "target": self.target,
                },
                resource=dict(sandbox_config.resource),
                network_policy=network_policy,
                volumes=volumes,
                connection_config=self.build_connection_config(),
            )
        except Exception as exc:
            raise SandboxBackendError(
                f"Failed to create {self.target} sandbox for repo {repo.name!r}: {exc}"
            ) from exc

        return SandboxAssignment(
            session_id=session_id,
            repo_name=repo.name,
            target=self.target,
            sandbox_id=str(handle.id),
            host_path=repo.host_path,
            sandbox_path=sandbox_path,
            mount_mode=repo.mount_mode,
            handle=handle,
        )

    def exec(
        self,
        assignment: SandboxAssignment,
        command: str,
        *,
        timeout_seconds: int = 60,
        env: dict[str, str] | None = None,
    ) -> ExecResult:
        """Run a shell command inside assignment.handle and return ExecResult."""
        if not command or not command.strip():
            raise ValueError("Command cannot be empty")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")

        opts = RunCommandOpts(
            working_directory=assignment.sandbox_path,
            timeout=timedelta(seconds=timeout_seconds),
            envs=env if env else None,
        )

        started = time.monotonic()
        try:
            execution = assignment.handle.commands.run(command, opts=opts)
        except Exception as exc:
            raise SandboxExecutionError(
                f"Command failed in {self.target} sandbox {assignment.sandbox_id} "
                f"for repo {assignment.repo_name!r}: {exc}"
            ) from exc
        duration_ms = int((time.monotonic() - started) * 1000)

        stdout_text, stderr_text = self._extract_logs(execution)
        exit_code, error_message = self._resolve_outcome(execution)
        status: ExecStatus = "passed" if exit_code == 0 and error_message is None else "failed"

        return ExecResult(
            repo=assignment.repo_name,
            sandbox_id=assignment.sandbox_id,
            target=self.target,
            command=command,
            exit_code=exit_code,
            status=status,
            stdout=stdout_text,
            stderr=stderr_text,
            duration_ms=duration_ms,
            error_message=error_message,
        )

    def destroy(self, assignment: SandboxAssignment) -> None:
        """Destroy the sandbox idempotently, ignoring already-removed sandboxes."""
        if assignment.handle is None:
            return
        try:
            assignment.handle.destroy()
        except Exception as exc:
            msg = str(exc).lower()
            if "not found" in msg or "404" in msg or "already" in msg:
                return
            raise SandboxBackendError(
                f"Failed to destroy {self.target} sandbox {assignment.sandbox_id}: {exc}"
            ) from exc

    @staticmethod
    def _extract_logs(execution: Any) -> tuple[str, str]:
        logs = getattr(execution, "logs", None)
        if logs is None:
            return "", ""
        stdout_lines = [getattr(item, "text", str(item)) for item in (getattr(logs, "stdout", None) or [])]
        stderr_lines = [getattr(item, "text", str(item)) for item in (getattr(logs, "stderr", None) or [])]
        return "".join(stdout_lines), "".join(stderr_lines)

    @staticmethod
    def _resolve_outcome(execution: Any) -> tuple[int, str | None]:
        error = getattr(execution, "error", None)
        exit_code = getattr(execution, "exit_code", None)
        if error is not None:
            err_msg = getattr(error, "value", None) or getattr(error, "name", None) or str(error)
            return (exit_code if exit_code is not None else 1), str(err_msg)
        return (exit_code if exit_code is not None else 0), None
