"""Data models for factory sessions, repo specs, sandbox assignments, and exec results."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

SandboxTarget = Literal["local", "cloud"]
MountMode = Literal["rw", "ro"]
SessionMode = Literal["normal", "factory"]
ExecStatus = Literal["passed", "failed", "error"]


@dataclass(frozen=True)
class RepoSpec:
    """Describes a repository to be mapped into a sandbox."""

    name: str
    host_path: str
    target: SandboxTarget | None = None
    mount_mode: MountMode = "rw"
    pvc_claim_name: str | None = None

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("RepoSpec.name cannot be empty")
        if not self.host_path or not self.host_path.strip():
            raise ValueError("RepoSpec.host_path cannot be empty")
        if not Path(self.host_path).is_absolute():
            raise ValueError(f"RepoSpec.host_path must be absolute: {self.host_path!r}")
        if self.target is not None and self.target not in ("local", "cloud"):
            raise ValueError(f"Invalid sandbox target: {self.target!r}")
        if self.mount_mode not in ("rw", "ro"):
            raise ValueError(f"Invalid mount_mode: {self.mount_mode!r}")


@dataclass(frozen=True)
class SandboxConfig:
    """Runtime configuration applied when creating sandboxes."""

    image: str = "python:3.11-slim"
    timeout_seconds: int | None = 600
    ready_timeout_seconds: int = 30
    resource: dict[str, str] = field(default_factory=lambda: {"cpu": "1", "memory": "512Mi"})
    env: dict[str, str] = field(default_factory=dict)
    mount_root: str = "/workspace"
    deny_egress_by_default: bool = False


@dataclass(frozen=True)
class BackendEndpointConfig:
    """Connection settings for an OpenSandbox server endpoint."""

    domain: str
    protocol: Literal["http", "https"] = "http"
    api_key: str | None = None
    request_timeout_seconds: int = 30
    use_server_proxy: bool = False


@dataclass
class SandboxAssignment:
    """Tracks the active mapping between a repository and its assigned sandbox."""

    session_id: str
    repo_name: str
    target: SandboxTarget
    sandbox_id: str
    host_path: str
    sandbox_path: str
    mount_mode: MountMode
    handle: Any


@dataclass(frozen=True)
class ExecResult:
    """Structured execution output returned by FactorySession.exec()."""

    repo: str
    sandbox_id: str
    target: SandboxTarget
    command: str
    exit_code: int
    status: ExecStatus
    stdout: str
    stderr: str
    duration_ms: int
    error_message: str | None = None
