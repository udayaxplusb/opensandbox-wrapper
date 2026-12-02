"""Unit tests for opensandbox-wrapper (using mocked SandboxSync handles)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from opensandbox_wrapper import (
    CloudOpenSandboxBackend,
    FactorySession,
    LocalOpenSandboxBackend,
    RepoNotRegisteredError,
    RepoSpec,
    SandboxBackendError,
    SandboxConfig,
    SessionNotInitializedError,
    discover_repos,
)


@dataclass
class FakeLogLine:
    text: str


@dataclass
class FakeLogs:
    stdout: list[FakeLogLine] = field(default_factory=list)
    stderr: list[FakeLogLine] = field(default_factory=list)


@dataclass
class FakeExecution:
    exit_code: int = 0
    logs: FakeLogs = field(default_factory=FakeLogs)
    error: Any = None


class FakeCommands:
    def __init__(self, handler: Any = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self._handler = handler

    def run(self, command: str, *, opts: Any = None, handlers: Any = None) -> FakeExecution:
        self.calls.append((command, opts))
        if self._handler is not None:
            return self._handler(command, opts)
        return FakeExecution(
            exit_code=0,
            logs=FakeLogs(stdout=[FakeLogLine(text=f"ran: {command}\n")]),
        )


class FakeSandbox:
    created_calls: list[dict[str, Any]] = []
    next_id: int = 1
    fail_on_repo: str | None = None
    destroy_error: Exception | None = None

    def __init__(self, sandbox_id: str, command_handler: Any = None) -> None:
        self.id = sandbox_id
        self.commands = FakeCommands(command_handler)
        self.destroyed = False

    @classmethod
    def reset(cls) -> None:
        cls.created_calls = []
        cls.next_id = 1
        cls.fail_on_repo = None
        cls.destroy_error = None

    @classmethod
    def create(cls, image: str, **kwargs: Any) -> FakeSandbox:
        repo = (kwargs.get("metadata") or {}).get("repo")
        if cls.fail_on_repo and repo == cls.fail_on_repo:
            raise RuntimeError(f"Simulated create failure for {repo}")
        sb_id = f"sb-{cls.next_id}"
        cls.next_id += 1
        cls.created_calls.append({"id": sb_id, "image": image, **kwargs})
        return cls(sb_id)

    def destroy(self) -> None:
        if self.__class__.destroy_error is not None:
            raise self.__class__.destroy_error
        self.destroyed = True


@pytest.fixture(autouse=True)
def reset_fake_sandbox() -> None:
    FakeSandbox.reset()


def test_discover_repos_scans_only_git_dirs(tmp_path: Path) -> None:
    (tmp_path / "repo-alpha" / ".git").mkdir(parents=True)
    (tmp_path / "repo-beta" / ".git").mkdir(parents=True)
    (tmp_path / "not-a-repo").mkdir()
    (tmp_path / ".hidden" / ".git").mkdir(parents=True)

    repos = discover_repos(tmp_path)
    assert [r.name for r in repos] == ["repo-alpha", "repo-beta"]
    assert all(r.mount_mode == "rw" for r in repos)


def test_discover_repos_single_repo_root(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    repos = discover_repos(tmp_path, default_target="cloud", default_mount_mode="ro")
    assert len(repos) == 1
    assert repos[0].name == tmp_path.name
    assert repos[0].target == "cloud"
    assert repos[0].mount_mode == "ro"


def test_routing_local_and_cloud_volumes_and_egress(tmp_path: Path) -> None:
    (tmp_path / "local-app" / ".git").mkdir(parents=True)
    (tmp_path / "cloud-svc" / ".git").mkdir(parents=True)

    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)
    cloud_backend = CloudOpenSandboxBackend(sandbox_cls=FakeSandbox)

    repos = [
        RepoSpec(name="local-app", host_path=str(tmp_path / "local-app"), target="local", mount_mode="ro"),
        RepoSpec(name="cloud-svc", host_path=str(tmp_path / "cloud-svc"), target="cloud", pvc_claim_name="pvc-cloud"),
    ]
    cfg = SandboxConfig(image="python:3.11-slim", deny_egress_by_default=True)

    with FactorySession.init(
        repos=repos,
        local_backend=local_backend,
        cloud_backend=cloud_backend,
        sandbox_config=cfg,
    ) as session:
        assert session.mode == "factory"
        assert session.is_active is True
        assert len(FakeSandbox.created_calls) == 2

        local_call, cloud_call = FakeSandbox.created_calls
        assert local_call["volumes"][0].host.path == str(tmp_path / "local-app")
        assert local_call["volumes"][0].mount_path == "/workspace/local-app"
        assert local_call["volumes"][0].read_only is True
        assert local_call["network_policy"].default_action == "deny"

        assert cloud_call["volumes"][0].pvc.claim_name == "pvc-cloud"
        assert cloud_call["volumes"][0].mount_path == "/workspace/cloud-svc"
        assert cloud_call["volumes"][0].read_only is False

    assert session.is_active is False


def test_exec_fail_closed_and_structured_result(tmp_path: Path) -> None:
    (tmp_path / "billing" / ".git").mkdir(parents=True)
    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)

    with FactorySession.init(tmp_path, local_backend=local_backend) as session:
        with pytest.raises(RepoNotRegisteredError):
            session.exec("missing-repo", "ls")

        res = session.exec("billing", "pytest")
        assert res.repo == "billing"
        assert res.target == "local"
        assert res.sandbox_id == "sb-1"
        assert res.exit_code == 0
        assert res.status == "passed"
        assert "ran: pytest" in res.stdout
        assert res.duration_ms >= 0

        assignment = session.registry.get("billing")
        _, opts = assignment.handle.commands.calls[0]
        assert opts.working_directory == "/workspace/billing"


def test_exec_failed_status_on_nonzero_exit(tmp_path: Path) -> None:
    (tmp_path / "api" / ".git").mkdir(parents=True)

    class FailingSandbox(FakeSandbox):
        @classmethod
        def create(cls, image: str, **kwargs: Any) -> FailingSandbox:
            sb = FailingSandbox("sb-fail", lambda cmd, opts: FakeExecution(
                exit_code=1,
                logs=FakeLogs(stderr=[FakeLogLine(text="AssertionError\n")]),
            ))
            return sb

    local_backend = LocalOpenSandboxBackend(sandbox_cls=FailingSandbox)
    with FactorySession.init(tmp_path, local_backend=local_backend) as session:
        res = session.exec("api", "pytest")
        assert res.exit_code == 1
        assert res.status == "failed"
        assert "AssertionError" in res.stderr


def test_assign_sandbox_is_idempotent(tmp_path: Path) -> None:
    (tmp_path / "svc" / ".git").mkdir(parents=True)
    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)

    with FactorySession.init(tmp_path, local_backend=local_backend) as session:
        repo = RepoSpec(name="svc", host_path=str(tmp_path / "svc"))
        a1 = session.assign_sandbox(repo)
        a2 = session.assign_sandbox(repo)
        assert a1.sandbox_id == a2.sandbox_id
        assert len(FakeSandbox.created_calls) == 1


def test_cleanup_is_idempotent_and_blocks_further_exec(tmp_path: Path) -> None:
    (tmp_path / "svc" / ".git").mkdir(parents=True)
    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)

    session = FactorySession.init(tmp_path, local_backend=local_backend)
    handle = session.registry.get("svc").handle
    session.cleanup()
    assert handle.destroyed is True
    assert len(session.registry) == 0

    # Second cleanup must not fail
    session.cleanup()

    with pytest.raises(SessionNotInitializedError):
        session.exec("svc", "ls")


def test_cleanup_ignores_404_not_found(tmp_path: Path) -> None:
    (tmp_path / "svc" / ".git").mkdir(parents=True)
    FakeSandbox.destroy_error = RuntimeError("404 Sandbox not found")
    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)

    session = FactorySession.init(tmp_path, local_backend=local_backend)
    session.cleanup()
    assert session.is_active is False


def test_partial_init_failure_rolls_back_created_sandboxes(tmp_path: Path) -> None:
    (tmp_path / "a-ok" / ".git").mkdir(parents=True)
    (tmp_path / "b-boom" / ".git").mkdir(parents=True)
    FakeSandbox.fail_on_repo = "b-boom"

    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)
    with pytest.raises(SandboxBackendError):
        FactorySession.init(tmp_path, local_backend=local_backend)

    # Only a-ok was created before b-boom failed, and rollback cleaned it up
    assert len(FakeSandbox.created_calls) == 1


def test_exec_validates_empty_command_and_timeout(tmp_path: Path) -> None:
    (tmp_path / "svc" / ".git").mkdir(parents=True)
    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)

    with FactorySession.init(tmp_path, local_backend=local_backend) as session:
        with pytest.raises(ValueError, match="Command cannot be empty"):
            session.exec("svc", "   ")
        with pytest.raises(ValueError, match="timeout_seconds must be positive"):
            session.exec("svc", "ls", timeout_seconds=0)


def test_cloud_exec_routes_to_cloud_backend(tmp_path: Path) -> None:
    (tmp_path / "cloud-app" / ".git").mkdir(parents=True)
    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)
    cloud_backend = CloudOpenSandboxBackend(sandbox_cls=FakeSandbox)
    repos = [RepoSpec(name="cloud-app", host_path=str(tmp_path / "cloud-app"), target="cloud")]

    with FactorySession.init(
        repos=repos,
        local_backend=local_backend,
        cloud_backend=cloud_backend,
    ) as session:
        res = session.exec("cloud-app", "pytest")
        assert res.target == "cloud"
        assert res.status == "passed"


def test_cleanup_destroys_all_even_if_one_fails(tmp_path: Path) -> None:
    (tmp_path / "r1" / ".git").mkdir(parents=True)
    (tmp_path / "r2" / ".git").mkdir(parents=True)
    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)
    session = FactorySession.init(tmp_path, local_backend=local_backend)

    h1 = session.registry.get("r1").handle
    h2 = session.registry.get("r2").handle

    def fail_destroy() -> None:
        raise RuntimeError("500 internal error")

    h1.destroy = fail_destroy
    with pytest.raises(SandboxBackendError, match="500 internal error"):
        session.cleanup()

    assert h2.destroyed is True
    assert session.is_active is False
    assert len(session.registry) == 0


def test_volume_name_sanitized_for_uppercase_and_special_chars(tmp_path: Path) -> None:
    (tmp_path / "AutoAI_Agents.v2" / ".git").mkdir(parents=True)
    local_backend = LocalOpenSandboxBackend(sandbox_cls=FakeSandbox)

    with FactorySession.init(tmp_path, local_backend=local_backend):
        vol = FakeSandbox.created_calls[0]["volumes"][0]
        assert vol.name == "repo-autoai-agents-v2"
        assert vol.mount_path == "/workspace/AutoAI_Agents.v2"
