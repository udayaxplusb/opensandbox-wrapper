"""Cloud OpenSandbox backend (remote Kubernetes / MicroVM endpoint)."""

from __future__ import annotations

import os
from typing import Any

from opensandbox.models.sandboxes import PVC, Volume
from opensandbox.sync.sandbox import SandboxSync

from opensandbox_wrapper.backends.base import BaseOpenSandboxBackend
from opensandbox_wrapper.models import BackendEndpointConfig, RepoSpec


class CloudOpenSandboxBackend(BaseOpenSandboxBackend):
    """Routes repositories to a remote cloud OpenSandbox server."""

    target = "cloud"

    def __init__(
        self,
        endpoint: BackendEndpointConfig | None = None,
        *,
        pvc_claim_prefix: str = "bahulam-repo",
        sandbox_cls: type[Any] = SandboxSync,
    ) -> None:
        resolved = endpoint or BackendEndpointConfig(
            domain=os.environ.get("OPENSANDBOX_CLOUD_DOMAIN", "api.opensandbox.io"),
            protocol="https",
            api_key=os.environ.get("OPENSANDBOX_CLOUD_API_KEY"),
        )
        self.pvc_claim_prefix = pvc_claim_prefix
        super().__init__(resolved, sandbox_cls=sandbox_cls)

    def build_volumes(self, repo: RepoSpec, sandbox_path: str) -> list[Volume]:
        """Mount a cloud PVC volume for the repository."""
        claim_name = repo.pvc_claim_name or f"{self.pvc_claim_prefix}-{repo.name}"
        return [
            Volume(
                name=self.sanitize_volume_name(repo.name),
                pvc=PVC(claim_name=claim_name),
                mount_path=sandbox_path,
                read_only=(repo.mount_mode == "ro"),
            )
        ]
