# OpenSandbox Wrapper (POC)

A lightweight, modular Python wrapper around the **OpenSandbox Python SDK** (`SandboxSync`) that implements a sandbox-bound **factory session** workflow:

1. **Special Factory Session (`FactorySession.init`)** — distinct from a normal session (`mode="factory"`).
2. **Automatic Repository Discovery** — scans a workspace for `.git` repositories (single-repo or multi-repo).
3. **Local vs. Cloud Routing** — assigns each repository to a `local` (Docker) or `cloud` (Kubernetes/MicroVM) sandbox via a pluggable `routing_rule` and idempotent `RoutingRegistry`.
4. **Volume Mounting** — mounts each repository into `/workspace/<repo_name>` (`rw` or `ro`), with DNS-safe volume name sanitization.
5. **Fail-Closed Command Execution (`session.exec`)** — routes all commands inside the assigned sandbox (never falls back to host `subprocess`) and returns a structured `ExecResult`.
6. **Atomic Rollback & Idempotent Cleanup** — rolls back partial init failures and guarantees cleanup on exit (`with FactorySession.init(...) as session:`).

---

## Architecture Flow

```text
FactorySession.init(workspace_path)
  ├── discover_repos()            -> scans .git folders -> list[RepoSpec]
  ├── assign_sandbox(repo)        -> routing_rule ("local" | "cloud")
  │     ├── LocalOpenSandboxBackend   (Docker + Host bind mount)
  │     └── CloudOpenSandboxBackend   (Remote HTTPS + PVC mount)
  ├── RoutingRegistry             -> repo_name -> SandboxAssignment
  ├── session.exec(repo, cmd)     -> runs inside sandbox -> ExecResult
  └── session.cleanup()           -> idempotent destroy() on all sandboxes
```

---

## Project Structure

```text
opensandbox-wrapper/
├── pyproject.toml
├── README.md
├── .gitignore
├── src/opensandbox_wrapper/
│   ├── __init__.py          # Public API exports
│   ├── exceptions.py        # Fail-closed error hierarchy (WrapperError, ...)
│   ├── models.py            # RepoSpec, SandboxConfig, BackendEndpointConfig, SandboxAssignment, ExecResult
│   ├── discovery.py         # discover_repos()
│   ├── registry.py          # RoutingRegistry
│   ├── session.py           # FactorySession
│   └── backends/
│       ├── __init__.py
│       ├── base.py          # SandboxBackend + shared BaseOpenSandboxBackend
│       ├── local.py         # LocalOpenSandboxBackend (Docker / Host mounts)
│       └── cloud.py         # CloudOpenSandboxBackend (Remote / PVC mounts)
├── examples/
│   ├── poc_demo.py          # Single-repo live Docker demo
│   └── multi_repo_demo.py   # Multi-repo read-only live Docker demo
└── tests/
    └── test_wrapper.py      # 13 unit tests (mocked SandboxSync)
```

---

## Quick Start

### 1. Install
```bash
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
```
*(If using a local checkout of the OpenSandbox Python SDK instead of PyPI, install it first with `uv pip install --python .venv/bin/python -e <path-to-OpenSandbox>/sdks/sandbox/python`.)*

### 2. Run Unit Tests
```bash
.venv/bin/python -m pytest -v
```

### 3. Run Live Demo (Local OpenSandbox Server)
Start a local OpenSandbox server (Docker backend):
```bash
uvx opensandbox-server init-config ~/.sandbox.toml --example docker
# Set allowed_host_paths in ~/.sandbox.toml if mounting host directories, then:
uvx opensandbox-server
```

Run the single-repo demo:
```bash
OPENSANDBOX_LOCAL_DOMAIN="localhost:8095" .venv/bin/python examples/poc_demo.py
```

Run the multi-repo read-only demo against any workspace with `.git` repos:
```bash
OPENSANDBOX_LOCAL_DOMAIN="localhost:8095" .venv/bin/python examples/multi_repo_demo.py /path/to/repos
```

---

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `OPENSANDBOX_LOCAL_DOMAIN` | `localhost:8090` | Local OpenSandbox server `host:port` |
| `OPENSANDBOX_LOCAL_API_KEY` | `None` | Optional API key for local server (`OPEN-SANDBOX-API-KEY`) |
| `OPENSANDBOX_CLOUD_DOMAIN` | `api.opensandbox.io` | Remote cloud OpenSandbox domain |
| `OPENSANDBOX_CLOUD_API_KEY` | `None` | API key for cloud OpenSandbox server |

---

## Verification Status

- **Unit Tests:** 13/13 passing (`pytest -v` with mocked `SandboxSync`), covering discovery, local/cloud routing, volume name sanitization, fail-closed `exec`, idempotency, rollback on partial init failure, and cleanup.
- **Live Local Integration:** Verified end-to-end against local Docker `opensandbox-server` for both single-repo (`poc_demo.py`) and 7-repo read-only workspace (`multi_repo_demo.py`), with zero orphan containers left behind.
- **Cloud Backend:** Routing and `PVC` volume construction are verified in unit tests; live cloud execution requires a remote `OPENSANDBOX_CLOUD_DOMAIN` and `OPENSANDBOX_CLOUD_API_KEY`.
