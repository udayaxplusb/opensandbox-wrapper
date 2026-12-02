"""Local OpenSandbox backend (Docker runtime with Host bind mounts)."""

from __future__ import annotations

import os
from typing import Any

from opensandbox.models.sandboxes import Host, Volume
from opensandbox.sync.sandbox import SandboxSync

from opensandbox_wrapper.backends.base import BaseOpenSandboxBackend
from opensandbox_wrapper.models import BackendEndpointConfig, RepoSpec


class LocalOpenSandboxBackend(BaseOpenSandboxBackend):
    """Routes repositories to a local OpenSandbox server (Docker backend)."""

    target = "local"

    def __init__(
        self,
        endpoint: BackendEndpointConfig | None = None,
        *,
        sandbox_cls: type[Any] = SandboxSync,
    ) -> None:
        resolved = endpoint or BackendEndpointConfig(
            domain=os.environ.get("OPENSANDBOX_LOCAL_DOMAIN", "localhost:8090"),
            protocol="http",
            api_key=os.environ.get("OPENSANDBOX_LOCAL_API_KEY"),
        )
        super().__init__(resolved, sandbox_cls=sandbox_cls)

    def build_volumes(self, repo: RepoSpec, sandbox_path: str) -> list[Volume]:
        """Mount the local repository directory into the Docker sandbox."""
        return [
            Volume(
                name=self.sanitize_volume_name(repo.name),
                host=Host(path=repo.host_path),
                mount_path=sandbox_path,
                read_only=(repo.mount_mode == "ro"),
            )
        ]
