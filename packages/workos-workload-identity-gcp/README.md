# workos-workload-identity-gcp

GCP identity token provider for [WorkOS](https://workos.com) workload identity federation. It lets a workload on GCP (Compute Engine, GKE, Cloud Run, Cloud Functions) call the WorkOS API without a stored API key: the service account's identity token is exchanged for a short-lived WorkOS access token.

This package has no dependencies and does not depend on `workos`.

## Install

```bash
pip install workos workos-workload-identity-gcp
# or: pip install "workos[gcp]"
```

## Use

```python
from workos import WorkOSClient, WorkloadIdentityCredentials
from workos_workload_identity_gcp import gcp_metadata

client = WorkOSClient(
    credentials=WorkloadIdentityCredentials(
        client_id="client_...",
        environment_id="environment_...",
        identity_token_provider=gcp_metadata(),
    )
)
```

`gcp_metadata()` returns a callable that takes an audience and requests an identity token for it from the metadata server on every call. The token is for the default service account. `workos.WorkloadIdentityCredentials` calls it with the audience of its client, `urn:workos:client:<client_id>`, so you do not write the audience.
