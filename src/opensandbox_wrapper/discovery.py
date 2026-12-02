"""Repository discovery helpers for factory initialization."""

from __future__ import annotations

from pathlib import Path

from opensandbox_wrapper.models import MountMode, RepoSpec, SandboxTarget


def discover_repos(
    workspace_path: str | Path,
    *,
    default_target: SandboxTarget | None = None,
    default_mount_mode: MountMode = "rw",
) -> list[RepoSpec]:
    """Scan a workspace directory for Git repositories (.git directories).

    If ``workspace_path`` itself contains a ``.git`` directory, it is returned
    as a single-repo list. Otherwise, immediate subdirectories containing
    ``.git`` are returned sorted by repository name.
    """
    root = Path(workspace_path).expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"Workspace path does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Workspace path is not a directory: {root}")

    if (root / ".git").exists():
        return [
            RepoSpec(
                name=root.name,
                host_path=str(root),
                target=default_target,
                mount_mode=default_mount_mode,
            )
        ]

    repos: list[RepoSpec] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if entry.is_dir() and not entry.name.startswith(".") and (entry / ".git").exists():
            repos.append(
                RepoSpec(
                    name=entry.name,
                    host_path=str(entry),
                    target=default_target,
                    mount_mode=default_mount_mode,
                )
            )
    return repos
