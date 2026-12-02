"""In-session routing registry mapping repository names to sandbox assignments."""

from __future__ import annotations

from opensandbox_wrapper.exceptions import RepoNotRegisteredError
from opensandbox_wrapper.models import SandboxAssignment


class RoutingRegistry:
    """Stores active repo -> SandboxAssignment mappings for a single session."""

    def __init__(self) -> None:
        self._assignments: dict[str, SandboxAssignment] = {}

    def has(self, repo_name: str) -> bool:
        """Return True if repo_name is registered."""
        return repo_name in self._assignments

    def register(self, assignment: SandboxAssignment) -> None:
        """Store or update an assignment for assignment.repo_name."""
        self._assignments[assignment.repo_name] = assignment

    def get(self, repo_name: str) -> SandboxAssignment:
        """Return the SandboxAssignment for repo_name or fail closed."""
        if repo_name not in self._assignments:
            known = ", ".join(sorted(self._assignments)) or "<none>"
            raise RepoNotRegisteredError(
                f"Repository {repo_name!r} is not registered in this factory session "
                f"(registered: {known}). Refusing host fallback."
            )
        return self._assignments[repo_name]

    def remove(self, repo_name: str) -> SandboxAssignment | None:
        """Remove and return an assignment if present."""
        return self._assignments.pop(repo_name, None)

    def all(self) -> list[SandboxAssignment]:
        """Return all registered assignments in insertion order."""
        return list(self._assignments.values())

    def clear(self) -> None:
        """Clear all registered assignments."""
        self._assignments.clear()

    def __len__(self) -> int:
        return len(self._assignments)
