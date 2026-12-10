# V11 Migration Guide

This guide lists the breaking changes between `workos` 10.9.0 and 11.0.0. For each change, it shows how to update your code.

## At a Glance

- Version 11.0.0 removes `client.pipes_provider`. Its two methods are now on `client.pipes`.
- Four Directory Sync methods have new names.
- Some classes have a new import path, and one class has a new letter case.
- The fields of `AuditLogEvent` have a different sequence.
- Five fields can now be `None`.
- The SDK now requires PyJWT 2.15 or later, and the session verifier has new rules.

The JSON that the SDK sends and reads does not change. JSON property names and the values of enum members stay the same.

## How to Upgrade

1. Install the new version:

   ```bash
   pip install "workos>=11,<12"
   ```

2. Run your type checker, for example Pyright or mypy. The SDK has type information, thus the type checker finds most of these changes.
3. Search your code for each text in the first table below. Correct each result.
4. Find each call of `AuditLogEvent(` that has arguments by position. Python gives no error when it makes such an object. Refer to section 4.
5. Run your tests.

| Search for | Section |
| --- | --- |
| `pipes_provider`, `PipesProvider`, `PipesOwnership` | 1 |
| `list_directory_groups`, `list_directory_users`, `get_directory_group`, `get_directory_user` | 2 |
| `PkceNotSupportedOAuthErrorBody`, `AuthkitOAuthResource` | 3 |
| `AuditLogEvent(` | 4 |
| `.secret`, `.user_code`, `.occurred_at`, `.permissions` | 5 |
| `AgentBlueprint(`, `AgentBlueprint.from_dict(` | 6 |

The second table shows the messages that Python gives for code of 10.9.0.

| Python message | Section |
| --- | --- |
| `AttributeError: 'WorkOSClient' object has no attribute 'pipes_provider'` | 1 |
| `ImportError: cannot import name 'PipesProvider' from 'workos.pipes_provider'` | 1 |
| `ImportError: cannot import name 'PipesOwnership' from 'workos.pipes'` | 1 |
| `AttributeError: 'DirectorySync' object has no attribute 'list_directory_groups'` | 2 |
| `ImportError: cannot import name 'PkceNotSupportedOAuthErrorBody' from 'workos.common'` | 3 |
| `ImportError: cannot import name 'AuthkitOAuthResource' from 'workos.user_management'` | 3 |
| `AttributeError: 'datetime.datetime' object has no attribute 'to_dict'` | 4 |
| `TypeError: AgentBlueprint.__init__() missing 3 required positional arguments` | 6 |

## 1. Pipes Provider

Version 10.9.0 has the accessor `client.pipes_provider` and the classes `PipesProvider` and `AsyncPipesProvider`. Version 11.0.0 removes them. The two methods of the classes are now on `client.pipes`. The method names and the parameters do not change.

| Call in 10.9.0 | Call in 11.0.0 |
| --- | --- |
| `client.pipes_provider.list_organization_data_integration_configurations()` | `client.pipes.list_organization_data_integration_configurations()` |
| `client.pipes_provider.update_organization_data_integration_configuration()` | `client.pipes.update_organization_data_integration_configuration()` |

The async client has the same change.

### Before

```python
configurations = client.pipes_provider.list_organization_data_integration_configurations(
    "org_01EHZNVPK3SFK441A1RGBFSHRT",
)
```

### After

```python
configurations = client.pipes.list_organization_data_integration_configurations(
    "org_01EHZNVPK3SFK441A1RGBFSHRT",
)
```

### Imports

The package `workos.pipes_provider` now has no names, and version 11.0.0 removes the module `workos.types.pipes_provider`. Change each import.

| Import in 10.9.0 | Import in 11.0.0 |
| --- | --- |
| `from workos.pipes_provider import PipesProvider` | `from workos.pipes import Pipes` |
| `from workos.pipes_provider import AsyncPipesProvider` | `from workos.pipes import AsyncPipes` |
| `from workos.pipes_provider import ConfigureDataIntegrationBody` | `from workos.organizations import ConfigureDataIntegrationBody` |
| `from workos.pipes_provider import DataIntegrationConfigurationListResponse` | `from workos.organizations import DataIntegrationConfigurationListResponse` |
| `from workos.pipes_provider import DataIntegrationConfigurationResponse` | `from workos.organizations import DataIntegrationConfigurationResponse` |
| `from workos.pipes_provider import DataIntegrationCredentials` | `from workos.organizations import DataIntegrationCredentials` |
| `from workos.pipes_provider import PipesProviderOwnership` | `from workos.common import PipesOwnership` |
| `from workos.pipes import PipesOwnership` | `from workos.common import PipesOwnership` |

In the two versions, `PipesOwnership` is a different name for the enum `CreateDataIntegrationOwnership`. The members `USER` and `ORGANIZATION` do not change. The import `from workos.common import CreateDataIntegrationOwnership` is correct in 10.9.0 and in 11.0.0.

## 2. Directory Sync

Four methods of `client.directory_sync` have new names. The parameters and the return types do not change. The async client has the same change.

| Method in 10.9.0 | Method in 11.0.0 |
| --- | --- |
| `list_directory_groups` | `list_groups_for_directory` |
| `list_directory_users` | `list_users_for_directory` |
| `get_directory_group` | `get_group_for_directory` |
| `get_directory_user` | `get_user_for_directory` |

The methods `list_groups`, `list_users`, `get_group` and `get_user` do not change.

### Before

```python
groups = client.directory_sync.list_directory_groups("directory_01ECAZ4NV9QMV47GW873HDCX74")
group = client.directory_sync.get_directory_group(
    "directory_01ECAZ4NV9QMV47GW873HDCX74",
    "directory_group_01E1JJS84MFPPQ3G655FHTKX6Z",
)
```

### After

```python
groups = client.directory_sync.list_groups_for_directory("directory_01ECAZ4NV9QMV47GW873HDCX74")
group = client.directory_sync.get_group_for_directory(
    "directory_01ECAZ4NV9QMV47GW873HDCX74",
    "directory_group_01E1JJS84MFPPQ3G655FHTKX6Z",
)
```

## 3. Names With a New Spelling or a New Import Path

### `PkceNotSupportedOAuthErrorBody`

The class `PkceNotSupportedOAuthErrorBody` is now `PKCENotSupportedOAuthErrorBody`. Its fields and its module, `workos.common`, do not change.

Before:

```python
from workos.common import PkceNotSupportedOAuthErrorBody
```

After:

```python
from workos.common import PKCENotSupportedOAuthErrorBody
```

### `AuthkitOAuthResource`

The class `AuthkitOAuthResource` is now in `workos.common`. In 10.9.0, it is in `workos.user_management`. Its fields do not change.

Before:

```python
from workos.user_management import AuthkitOAuthResource
```

After:

```python
from workos.common import AuthkitOAuthResource
```

### Module paths

Version 11.0.0 removes nine modules. This has an effect only if your code imports from the full path of the module. An import from the package, for example `from workos.connect import CreateApplicationSecret`, needs no change for the first module of the table.

| Module in 10.9.0 | Import in 11.0.0 |
| --- | --- |
| `workos.connect.models.create_application_secret` | `from workos.connect import CreateApplicationSecret` |
| `workos.user_management.models.authkit_oauth_resource` | `from workos.common import AuthkitOAuthResource` |
| `workos.pipes.models.pipes_ownership` | `from workos.common import PipesOwnership` |
| `workos.pipes_provider.models.pipes_provider_ownership` | `from workos.common import PipesOwnership` |
| `workos.pipes_provider.models.configure_data_integration_body` | `from workos.organizations import ConfigureDataIntegrationBody` |
| `workos.pipes_provider.models.data_integration_configuration_list_response` | `from workos.organizations import DataIntegrationConfigurationListResponse` |
| `workos.pipes_provider.models.data_integration_configuration_response` | `from workos.organizations import DataIntegrationConfigurationResponse` |
| `workos.pipes_provider.models.data_integration_credentials` | `from workos.organizations import DataIntegrationCredentials` |
| `workos.types.pipes_provider` | `workos.types.organizations` |

## 4. Audit Log Events

The `occurred_at` field of `AuditLogEvent` is now optional. It is now the fifth field, after `context`. In 10.9.0, it is the second field.

| Version | Fields of `AuditLogEvent` |
| --- | --- |
| 10.9.0 | `action`, `occurred_at`, `actor`, `targets`, `context`, `metadata`, `version` |
| 11.0.0 | `action`, `actor`, `targets`, `context`, `occurred_at`, `metadata`, `version` |

A call with keyword arguments needs no change. A call with arguments by position puts each value in the incorrect field, and Python gives no error for that call. The error comes later, when the SDK sends the event: `AttributeError: 'datetime.datetime' object has no attribute 'to_dict'`.

If you give no `occurred_at`, WorkOS uses the time at which it receives the event.

### Before

```python
from datetime import datetime, timezone

from workos.audit_logs import AuditLogEvent

event = AuditLogEvent(
    "user.signed_in",
    datetime.now(timezone.utc),
    actor,
    [target],
    context,
)
```

### After

```python
from datetime import datetime, timezone

from workos.audit_logs import AuditLogEvent

event = AuditLogEvent(
    action="user.signed_in",
    occurred_at=datetime.now(timezone.utc),
    actor=actor,
    targets=[target],
    context=context,
)
```

## 5. Fields That Can Be `None`

| Field | Type in 10.9.0 | Type in 11.0.0 |
| --- | --- | --- |
| `WebhookEndpoint.secret` | `str` | `str \| None` |
| `ClaimViewResponse.user_code` | `str` | `str \| None` |
| `AuditLogEvent.occurred_at` | `datetime` | `datetime \| None` |
| `AgentBlueprint.permissions` | `list[str]` | `list[str] \| None` |
| `AgentBlueprintCreatedData.permissions` | `list[str]` | `list[str] \| None` |

Add a check for `None` before you use the value. A type checker reports each use that has no check.

For a request with a scoped API key, the API gives the secret of a webhook endpoint only in the response that creates the endpoint. In other responses, `WebhookEndpoint.secret` is `None`.

### Before

```python
length = len(endpoint.secret)
```

### After

```python
length = len(endpoint.secret) if endpoint.secret is not None else 0
```

## 6. Constructors of Other Models

The changes of this section have an effect only if your code makes one of these objects, for example in a test. Code that only reads objects from the SDK needs no change.

### New required fields of `AgentBlueprint`

`AgentBlueprint` has three new required fields: `permissions_enforcement`, `allowed_auth_methods` and `scoped_permissions`. Add them to each call of `AgentBlueprint(...)` and to each dictionary that you give to `AgentBlueprint.from_dict()`. Keyword arguments do not prevent this change.

- A call of `AgentBlueprint(...)` without the three fields gives `TypeError: AgentBlueprint.__init__() missing 3 required positional arguments`.
- A call of `AgentBlueprint.from_dict()` without the three keys gives `WorkOSError: Unexpected API response while parsing AgentBlueprint: 'permissions_enforcement'`.

Before:

```python
from workos.agents import AgentBlueprint

blueprint = AgentBlueprint.from_dict(fixture)
```

After:

```python
from workos.agents import AgentBlueprint

blueprint = AgentBlueprint.from_dict(
    {
        **fixture,
        "permissions_enforcement": "rbac",
        "allowed_auth_methods": ["api_key"],
        "scoped_permissions": [{"slug": "crm:read", "instance_types": ["delegated"]}],
    }
)
```

### Field sequence

The fields of four models have a different sequence. This has an effect only if your code gives the arguments by position.

| Class | Change |
| --- | --- |
| `AgentBlueprint` | The three new fields come after `description`. `permissions` is now the last field. |
| `AgentBlueprintCreatedData` | `permissions` is now the last field. |
| `AgentBlueprintsCreateRequest` | Two new optional fields come before `permissions`. |
| `AgentBlueprintsUpdateRequest` | Three new optional fields come before `permissions`. |

Use keyword arguments for these classes. Then a new field position has no effect on your code.

## 7. Dependencies

The requirement for PyJWT changes from `pyjwt~=2.12` to `pyjwt~=2.15`. If your application holds PyJWT below 2.15, change that requirement first.

From PyJWT 2.14, the JWKS request of the session verifier does not follow a redirect. This has an effect only if you set a `base_url` whose JWKS path gives a redirect.

The Python requirement (`>=3.10`) and the requirements for `cryptography` and `httpx2` do not change.

## 8. Session Verification

The public names, parameters and return types of `workos.session` do not change. The failure reasons of `authenticate()` do not change.

The rules for the access token of a session are different. Version 10.9.0 accepts only the `RS256` algorithm. Version 11.0.0 accepts each public key algorithm that the JWKS key of the token can verify, for example `ES256`.

In these conditions, 10.9.0 gives a valid session and 11.0.0 gives the `INVALID_JWT` reason:

- The token has no `exp` claim.
- The `exp` claim of the token is not a JSON number, for example a string of digits.
- The JWKS key of the token has an `alg` member that is different from the `alg` of the token.

In these conditions, `authenticate()` raises an error in 10.9.0 and gives the `INVALID_JWT` reason in 11.0.0:

- No JWKS key has the `kid` of the token. In 10.9.0, the error is `jwt.exceptions.PyJWKClientError`.
- The JWKS key of the token has a `use` member that is not `sig`.

A JWKS key that PyJWT cannot read now has no effect on the other keys. In 10.9.0, such a key causes an error for each token.

A failed JWKS request gives the same result as before: `authenticate()` raises `jwt.exceptions.PyJWKClientConnectionError`.

If your tests replace `session.jwks`, the replacement must return a `jwt.PyJWK` object from `get_signing_key_from_jwt()`. An object that has only a `key` attribute now gives the `INVALID_JWT` reason.

## 9. Items That Do Not Change

- **JSON.** The JSON property names and the values of enum members do not change.
- **Names that are now a different name for a second class.** `RadarListType`, `ErrorBodyWithCode` and `ItContactListListMetadata` continue to import from the same packages. Each one is now the same class as `RadarDetectionListType`, `ApplicationTokenExchangeFailedDataError` and `IssuerTrustListListMetadata`. The members and the fields do not change.
- **Return values.** `client.authorization.remove_organization_role_permission()` now returns a `Role`. `client.vault.delete_kv()` now returns a `DeleteObjectResponse`. In 10.9.0, the two methods return `None`. A call needs no change.
- **Agent blueprint permissions.** The `permissions` parameter of `client.agents.create_blueprint()` and `update_blueprint()` continues to accept a list of strings.
- **Literal types.** Some `Literal` types, for example `ErrorBodyCodeLiteral`, have more values. No value is gone.
- **Other Directory Sync methods.** `list_directories`, `get_directory`, `delete_directory`, `list_groups`, `list_users`, `get_group` and `get_user` do not change.
