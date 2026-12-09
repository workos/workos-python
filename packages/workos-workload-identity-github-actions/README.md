# workos-workload-identity-github-actions

GitHub Actions identity token provider for [WorkOS](https://workos.com) workload identity federation. It lets a workflow call the WorkOS API without a stored API key: the job's OIDC token is exchanged for a short-lived WorkOS access token.

This package has no dependencies and does not depend on `workos`.

## Install

```bash
pip install workos workos-workload-identity-github-actions
# or: pip install "workos[github-actions]"
```

## Use

The job needs `permissions: id-token: write`.

```python
from workos import WorkOSClient, WorkloadIdentityCredentials
from workos_workload_identity_github_actions import github_actions

client = WorkOSClient(
    credentials=WorkloadIdentityCredentials(
        client_id="client_...",
        environment_id="environment_...",
        identity_token_provider=github_actions(),
    )
)
```

`github_actions()` returns a callable that takes an audience and requests a token for it from `ACTIONS_ID_TOKEN_REQUEST_URL` on every call. `workos.WorkloadIdentityCredentials` calls it with the audience of its client, `urn:workos:client:<client_id>`, so you do not write the audience.
