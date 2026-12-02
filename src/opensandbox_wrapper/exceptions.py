"""Custom exceptions for the OpenSandbox POC wrapper."""


class WrapperError(Exception):
    """Base exception for all opensandbox-wrapper errors."""


class SessionNotInitializedError(WrapperError):
    """Raised when an operation requires an active, initialized factory session."""


class RepoNotRegisteredError(WrapperError):
    """Raised when a command targets a repository not registered in the session."""


class SandboxBackendError(WrapperError):
    """Raised when creating, connecting to, or destroying a sandbox fails."""


class SandboxExecutionError(WrapperError):
    """Raised when executing a command inside a sandbox fails unexpectedly."""
