# Changelog

## [11.1.1](https://github.com/workos/workos-python/compare/v11.1.0...v11.1.1) (2026-12-21)


### Bug Fixes

* **deps:crypto:** update dependency cryptography to v51 ([#805](https://github.com/workos/workos-python/issues/805)) ([6bb337c](https://github.com/workos/workos-python/commit/6bb337c94be8310a8b685f84caddd87a6a3660ac))

## [11.1.0](https://github.com/workos/workos-python/compare/v11.0.0...v11.1.0) (2026-12-19)

* [#801](https://github.com/workos/workos-python/pull/801) feat(generated)!: regenerate from spec (16 changes)

  **Features**
  * **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    * Added `authentik scim v2.0` to `DirectoryType`
  * **[multi_factor_auth](https://workos.com/docs/reference/authkit/mfa)**:
    * Added `last_verified_at` to MFA models
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Added `organization_id` to `OrganizationAuthorizedConnectApplicationListData`
    * Added enum `IssuerTrustsCreateRequestType`
    * Added `not_openai_issuer` to `ErrorBodyCode`
  * **[events](https://workos.com/docs/reference/events)**:
    * Added enum `IssuerTrustType`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added enum `ConnectedAccountStateReason`
    * Added enum `DataIntegrationsListResponseDataConnectedAccountStateReason`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Added `KeycloakOIDC` to `ConnectionType`
    * Added `KeycloakOIDC` to `ProfileConnectionType`
    * Added `KeycloakOIDC` to `ConnectionsConnectionType`
    * Added `AuthentikOIDC` to `ConnectionType`
    * Added `AuthentikOIDC` to `ProfileConnectionType`
    * Added `AuthentikOIDC` to `ConnectionsConnectionType`
    * Added `AuthentikSAML` to `ConnectionType`
    * Added `AuthentikSAML` to `ProfileConnectionType`
    * Added `AuthentikSAML` to `ConnectionsConnectionType`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added `organization_id` to `AuthorizedConnectApplicationListData`
    * Added parameter `UserManagementUsersAuthorizedApplications.list.organization_id`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `authentication_factor.created` to `CreateWebhookEndpointEvents`
    * Added `authentication_factor.deleted` to `CreateWebhookEndpointEvents`
    * Added `authentication_factor.verified` to `CreateWebhookEndpointEvents`
    * Added `authentication_factor.created` to `UpdateWebhookEndpointEvents`
    * Added `authentication_factor.deleted` to `UpdateWebhookEndpointEvents`
    * Added `authentication_factor.verified` to `UpdateWebhookEndpointEvents`

  **Fixes**
  * **[events](https://workos.com/docs/reference/events)**:
    * Updated model `EventSchema`
    * Changed the type of `IssuerTrust.type`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Changed the type of `IssuerTrustsCreateRequest.type`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Changed the type of `ConnectedAccount.state_reason`
    * Changed the type of `DataIntegrationsListResponseDataConnectedAccount.state_reason`
    * Updated endpoint `GET /organizations/{organization_id}/connected_accounts/{slug}`
    * Updated endpoint `POST /organizations/{organization_id}/connected_accounts/{slug}`
    * Updated endpoint `PUT /organizations/{organization_id}/connected_accounts/{slug}`
    * Updated endpoint `DELETE /organizations/{organization_id}/connected_accounts/{slug}`
    * Updated endpoint `GET /organizations/{organization_id}/data_providers`
  * **[vault](https://workos.com/docs/reference/vault)**:
    * Updated the documentation of endpoint `POST /vault/v1/keys/data-key`
    * Updated the documentation of endpoint `POST /vault/v1/keys/decrypt`
    * Updated the documentation of endpoint `POST /vault/v1/keys/rekey`

## [11.0.0](https://github.com/workos/workos-python/compare/v10.9.0...v11.0.0) (2026-12-10)

### ⚠ BREAKING CHANGES

* The [v11 migration guide](https://github.com/workos/workos-python/blob/main/docs/V11_MIGRATION_GUIDE.md) shows how to update your code for each breaking change in 11.0.0. `client.pipes_provider` is now `client.pipes`, and four Directory Sync methods have new names. Five classes and one enum have a new import path, and `PkceNotSupportedOAuthErrorBody` is now `PKCENotSupportedOAuthErrorBody`. A type checker reports most of the changes. Python gives no error for a call of `AuditLogEvent` with arguments by position until the SDK sends the event. ([#798](https://github.com/workos/workos-python/issues/798))
* **session:** The session verifier now accepts each public key algorithm that the JWKS key of the token can verify, and not only `RS256`. Some conditions that raised an error from `authenticate()` now give the `INVALID_JWT` reason. No public name, parameter or return type changes. Refer to section 8 of the [v11 migration guide](https://github.com/workos/workos-python/blob/main/docs/V11_MIGRATION_GUIDE.md). ([#790](https://github.com/workos/workos-python/issues/790))

### Features

* **session:** accept each JWT algorithm that the JWKS key can verify ([#790](https://github.com/workos/workos-python/issues/790)) ([7a0c60d](https://github.com/workos/workos-python/commit/7a0c60d5de72d5b7e71b64122fd983be968dd4d3))
* **workload-identity:** Add workload identity federation ([#782](https://github.com/workos/workos-python/issues/782)) ([b2a4236](https://github.com/workos/workos-python/commit/b2a4236a3cc848363f46c81812271ad8d4fe462c))


### Bug Fixes

* **feature-flags:** preserve async readiness errors with a zero timeout ([#787](https://github.com/workos/workos-python/issues/787)) ([ff2006e](https://github.com/workos/workos-python/commit/ff2006e4e73ef453868ccc0035fd0200a3dd0b95))
* **session:** accept ES256 access tokens and ignore unknown JWKS keys ([#788](https://github.com/workos/workos-python/issues/788)) ([9452810](https://github.com/workos/workos-python/commit/945281063d9a60c806eda76122a8295255131116))
* **session:** offload JWKS lookup from event loop in AsyncSession ([#781](https://github.com/workos/workos-python/issues/781)) ([8cfb1ca](https://github.com/workos/workos-python/commit/8cfb1ca9f9489aefa6acc84daf5c81b36bcfe9e8))
* **session:** Raise the JWKS request error from authenticate ([a2f2885](https://github.com/workos/workos-python/commit/a2f28853bc126fb999d5b2de6b85dfa9073c2ce3))
* **session:** reject an access token that has no exp claim ([#789](https://github.com/workos/workos-python/issues/789)) ([5c0c027](https://github.com/workos/workos-python/commit/5c0c027d51bda58774cf2590aba5595e846a9ff4))
* **session:** return INVALID_JWT when JWKS lookup fails in authenticate ([#785](https://github.com/workos/workos-python/issues/785)) ([d5462e7](https://github.com/workos/workos-python/commit/d5462e7304dc46e4542fe6f0dda29aa45af4cc79))


### Documentation

* Add the v11 migration guide and correct the 11.0.0 release notes ([#798](https://github.com/workos/workos-python/issues/798)) ([80f05f5](https://github.com/workos/workos-python/commit/80f05f5a7a5e73c781e1e0a2e5dcb6e60fc4ea30))

* [#783](https://github.com/workos/workos-python/pull/783) feat(generated)!: regenerate from spec (5 changes)

  **⚠️ Breaking**

  The [v11 migration guide](https://github.com/workos/workos-python/blob/main/docs/V11_MIGRATION_GUIDE.md) shows how to update your code for each change.

  * **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    * Renamed `DirectorySync.list_directory_groups` to `list_groups_for_directory`, and `list_directory_users` to `list_users_for_directory`
    * Renamed `DirectorySync.get_directory_group` to `get_group_for_directory`, and `get_directory_user` to `get_user_for_directory`
    * `AsyncDirectorySync` has the same four changes
  * **[audit_logs](https://workos.com/docs/reference/audit-logs)**:
    * Changed the type of `AuditLogEvent.occurred_at` from `datetime` to `datetime | None`, and moved the field after `context`
    * A call of `AuditLogEvent` with arguments by position gives no error until the SDK sends the event
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Changed the type of `AgentBlueprint.permissions` and `AgentBlueprintCreatedData.permissions` from `list[str]` to `list[str] | None`, and moved the field to the end
    * Added the required field `scoped_permissions` to `AgentBlueprint`
  * **imports**:
    * Removed module `workos.connect.models.create_application_secret`: import `CreateApplicationSecret` from `workos.connect`

  **Features**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Added model `AgentBlueprintScopedPermission`
    * Added model `AgentBlueprintsCreateRequestPermission`
    * Added model `AgentBlueprintsUpdateRequestPermission`
    * Added `scoped_permissions` to `AgentBlueprint`
    * Changed access for `AgentBlueprint.permissions`
    * Changed access for `AgentBlueprintsCreateRequest.permissions`
    * Changed access for `AgentBlueprintsUpdateRequest.permissions`
    * Added enum `AgentBlueprintScopedPermissionInstanceTypes`
    * Added enum `AgentBlueprintsCreateRequestPermissionInstanceTypes`
    * Added enum `AgentBlueprintsUpdateRequestPermissionInstanceTypes`
  * **[audit_logs](https://workos.com/docs/reference/audit-logs)**:
    * Made `AuditLogEvent.occurred_at` optional
  * **[authorization](https://workos.com/docs/reference/fga)**:
    * Added model `PatchRoleAssignmentEntry`
    * Added model `PatchRoleAssignments`
    * Added model `RoleAssignmentUpdateOverlapErrorBody`
    * Added endpoint `PATCH /authorization/organization_memberships/{organization_membership_id}/role_assignments`
  * **[organization_membership](https://workos.com/docs/reference/authkit/organization-membership)**:
    * Added model `EntityNotFoundErrorBodyWithIdsList`
    * Added model `EntityNotFoundErrorBodyWithEntityId`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Added model `IssuerTrustsCreateRequest`
    * Added model `IssuerTrustsUpdateRequest`
    * Added `invalid_issuer_metadata` to `ErrorBodyCode`
    * Added `invalid_issuer_url` to `ErrorBodyCode`
    * Added `issuer_already_trusted` to `ErrorBodyCode`
    * Added `not_claude_issuer` to `ErrorBodyCode`
    * Added `organization_already_has_trust` to `ErrorBodyCode`
    * Added `organization_has_idp_managed_ema` to `ErrorBodyCode`
    * Added `organization_without_verified_domain` to `ErrorBodyCode`
    * Added endpoint `POST /organizations/{organization_id}/issuer_trusts`
    * Added endpoint `PATCH /organizations/{organization_id}/issuer_trusts/{id}`
    * Added endpoint `DELETE /organizations/{organization_id}/issuer_trusts/{id}`
    * Added model `IssuerTrustList`
    * Added model `IssuerTrustListListMetadata`
    * Added service `OrganizationsIssuerTrusts`
  * **[events](https://workos.com/docs/reference/events)**:
    * Added model `IssuerTrust`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `radar_sms_challenge` to `ErrorBodyCode`
    * Added `entities_not_found` to `ErrorBodyCode`
    * Added `discovery_endpoint_tenant_not_allowed` to `ErrorBodyCode`
    * Added `cannot_remove_group_sourced_role` to `ErrorBodyCode`
    * Added `role_assignment_update_overlap` to `ErrorBodyCode`
  * **[radar](https://workos.com/docs/reference/radar)**:
    * Added model `RadarDetectionList`
    * Added model `RadarDetectionAllowedBy`
    * Added model `RadarDetectionEvidence`
    * Added model `RadarDetection`
    * Added model `RadarDetectionLocation`
    * Added enum `RadarDetectionListType`
    * Added enum `RadarDetectionListAction`
    * Added enum `RadarDetectionControl`
    * Added enum `RadarDetectionVerdict`
    * Added enum `RadarDetectionChallengeType`
    * Added enum `RadarDetectionAction`
    * Added enum `RadarDetectionAuthMethod`
    * Added endpoint `GET /radar/detections/{id}`
    * Added model `RadarSmsChallengeErrorBody`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added endpoint `DELETE /user_management/cors_origins/{id}`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `connection.saml_certificate_replaced` to `CreateWebhookEndpointEvents`
    * Added `connection.saml_certificate_replaced` to `UpdateWebhookEndpointEvents`
    * Added `issuer_trust.created` to `CreateWebhookEndpointEvents`
    * Added `issuer_trust.deleted` to `CreateWebhookEndpointEvents`
    * Added `issuer_trust.updated` to `CreateWebhookEndpointEvents`
    * Added `issuer_trust.created` to `UpdateWebhookEndpointEvents`
    * Added `issuer_trust.deleted` to `UpdateWebhookEndpointEvents`
    * Added `issuer_trust.updated` to `UpdateWebhookEndpointEvents`
    * Added endpoint `GET /webhook_endpoints/{id}`
    * Added `application.token_exchange_failed` to `CreateWebhookEndpointEvents`
    * Added `application.token_exchange_succeeded` to `CreateWebhookEndpointEvents`
    * Added `application.token_exchange_failed` to `UpdateWebhookEndpointEvents`
    * Added `application.token_exchange_succeeded` to `UpdateWebhookEndpointEvents`

  **Fixes**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Changed the type of `AgentBlueprintsCreateRequest.permissions`
    * Changed the type of `AgentBlueprintsUpdateRequest.permissions`
  * **[events](https://workos.com/docs/reference/events)**:
    * Updated model `EventSchema`
  * **[organization_membership](https://workos.com/docs/reference/authkit/organization-membership)**:
    * Changed errors for endpoint `POST /user_management/organization_memberships`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/authenticate`
    * Changed errors for endpoint `POST /user_management/users`

* [#786](https://github.com/workos/workos-python/pull/786) feat(generated): regenerate from spec (6 changes)

  **Features**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Added endpoint `GET /agents/registrations`
  * **[organization_membership](https://workos.com/docs/reference/authkit/organization-membership)**:
    * Added model `InvalidOrganizationMembershipErrorBody`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added `organization_id` to `UserManagementLoginRequest`
    * Added endpoint `GET /user_management/users/identities/{provider}/{idp_id}`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Added `invalid_organization_membership` to `ErrorBodyCode`
    * Added `radar_email_challenge` to `ErrorBodyCode`
  * **[radar](https://workos.com/docs/reference/radar)**:
    * Added model `RadarEmailChallengeErrorBody`

  **Fixes**
  * **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    * Changed errors for endpoint `POST /authkit/oauth2/complete`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/authenticate`

* [#791](https://github.com/workos/workos-python/pull/791) feat(generated)!: regenerate from spec (14 changes)

  **⚠️ Breaking**

  The [v11 migration guide](https://github.com/workos/workos-python/blob/main/docs/V11_MIGRATION_GUIDE.md) shows how to update your code for each change.

  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Removed the accessor `client.pipes_provider` and the classes `PipesProvider` and `AsyncPipesProvider`
    * Moved its two methods to `client.pipes`, with the same names and parameters
    * Moved `ConfigureDataIntegrationBody`, `DataIntegrationConfigurationListResponse`, `DataIntegrationConfigurationResponse` and `DataIntegrationCredentials` from `workos.pipes_provider` to `workos.organizations`
    * Removed `PipesProviderOwnership`, and moved `PipesOwnership` from `workos.pipes` to `workos.common`
  * **imports**:
    * Renamed class `PkceNotSupportedOAuthErrorBody` to `PKCENotSupportedOAuthErrorBody`
    * Moved `AuthkitOAuthResource` from `workos.user_management` to `workos.common`
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Changed the type of `ClaimViewResponse.user_code` from `str` to `str | None`
    * Added the required fields `permissions_enforcement` and `allowed_auth_methods` to `AgentBlueprint`

  **Features**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Added model `ClaimViewResponseAgentClient`
    * Added model `ClaimViewResponseResource`
    * Added model `ClaimViewResponseAgentProfile`
    * Added `agent_client` to `ClaimViewResponse`
    * Added `resource` to `ClaimViewResponse`
    * Added `organization` to `ClaimViewResponse`
    * Added `agent_profiles` to `ClaimViewResponse`
    * Added enum `ClaimViewResponseAgentProfilePermissionsEnforcement`
    * Added `allowed_auth_methods` to `AgentBlueprint`
    * Added `allowed_auth_methods` to `AgentBlueprintsCreateRequest`
    * Added `allowed_auth_methods` to `AgentBlueprintsUpdateRequest`
    * Added `revoke_existing_grants` to `AgentBlueprintsUpdateRequest`
    * Added enum `AgentBlueprintAllowedAuthMethods`
    * Added enum `AgentBlueprintsCreateRequestAllowedAuthMethods`
    * Added enum `AgentBlueprintsUpdateRequestAllowedAuthMethods`
    * Changed access for `AgentBlueprintsCreateRequestPermission.instance_types`
    * Changed access for `AgentBlueprintsCreateRequestInvocableAs.instance_types`
    * Changed access for `AgentBlueprintsUpdateRequestPermission.instance_types`
    * Changed access for `AgentBlueprintsUpdateRequestInvocableAs.instance_types`
    * Added `anonymous` to `AgentInstanceType`
    * Added `anonymous` to `AgentBlueprintScopedPermissionInstanceTypes`
    * Added `anonymous` to `AgentBlueprintInvocableAsInstanceTypes`
    * Added `anonymous` to `AgentBlueprintsCreateRequestPermissionInstanceTypes`
    * Added `anonymous` to `AgentBlueprintsCreateRequestInvocableAsInstanceTypes`
    * Added `anonymous` to `AgentBlueprintsUpdateRequestPermissionInstanceTypes`
    * Added `anonymous` to `AgentBlueprintsUpdateRequestInvocableAsInstanceTypes`
    * Added `permissions_enforcement` to `AgentBlueprint`
    * Added `permissions_enforcement` to `AgentBlueprintsCreateRequest`
    * Added `permissions_enforcement` to `AgentBlueprintsUpdateRequest`
    * Added enum `AgentBlueprintPermissionsEnforcement`
    * Added enum `AgentBlueprintsCreateRequestPermissionsEnforcement`
    * Added enum `AgentBlueprintsUpdateRequestPermissionsEnforcement`
    * Added `application_grant_id` to `AgentTokenValidation`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Added endpoint `GET /organizations/{organizationId}/data_integration_configurations`
    * Added endpoint `PUT /organizations/{organizationId}/data_integration_configurations/{slug}`
    * Added `auth_method_not_allowed` to `ErrorBodyCode`
    * Added `grant_revoked` to `ErrorBodyCode`
    * Added `protected_resource_in_use` to `ErrorBodyCode`
    * Added `duplicate_logout_uri` to `ErrorBodyCode`
    * Added `invalid_logout_uri` to `ErrorBodyCode`
    * Added `invalid_wildcard_logout_uri` to `ErrorBodyCode`
    * Added `default_redirect_uri_required` to `ErrorBodyCode`
    * Added `wildcard_default_redirect_uri_not_allowed` to `ErrorBodyCode`
  * **data_integrations**:
    * Added service `DataIntegrations`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `none` to `CustomProviderDefinitionAuthenticateVia`
    * Added `none` to `UpdateCustomProviderDefinitionAuthenticateVia`
    * Added `none` to `DataIntegrationCustomProviderAuthenticateVia`
  * **[protected_resources](https://workos.com/docs/reference/protected-resource)**:
    * Added endpoint `PUT /protected_resources/{id}/agent_blueprints/{agent_blueprint_id}`
    * Added endpoint `DELETE /protected_resources/{id}/agent_blueprints/{agent_blueprint_id}`
    * Added model `ProtectedResourcePermission`
    * Added model `ProtectedResourcePermissionList`
    * Added model `ProtectedResourcePermissionListListMetadata`
    * Added model `ProtectedResourcesCreateRequestPermission`
    * Added model `ProtectedResourcesLinkPermissionsRequest`
    * Added model `ProtectedResourcesLinkPermissionsRequestPermission`
    * Added model `ProtectedResourcesLinkPermissionRequest`
    * Added `permissions` to `ProtectedResourcesCreateRequest`
    * Added enum `ProtectedResourcePermissionKind`
    * Added enum `ProtectedResourcesCreateRequestPermissionKind`
    * Added enum `ProtectedResourcesLinkPermissionsRequestPermissionKind`
    * Added enum `ProtectedResourcesLinkPermissionRequestKind`
    * Added endpoint `GET /protected_resources/{id}/permissions`
    * Added endpoint `POST /protected_resources/{id}/permissions`
    * Added endpoint `PUT /protected_resources/{id}/permissions/{permission_slug}`
    * Added endpoint `DELETE /protected_resources/{id}/permissions/{permission_slug}`
    * Added model `ProtectedResourceList`
    * Added model `ProtectedResourceListListMetadata`
    * Added model `ProtectedResourcesCreateRequest`
    * Added model `ProtectedResourcesUpdateRequest`
    * Added enum `ProtectedResourcesCreateRequestKind`
    * Added service `ProtectedResources`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added model `InvalidLogoutUriErrorBody`
    * Added model `InvalidWildcardLogoutUriErrorBody`
    * Added model `LogoutUri`
    * Added model `LogoutUrisCreateRequest`
    * Added service `UserManagementLogoutUris`
    * Added model `DefaultRedirectUriRequiredErrorBody`
    * Added model `WildcardDefaultRedirectUriNotAllowedErrorBody`
    * Added model `UpdateRedirectUri`
    * Added endpoint `GET /user_management/redirect_uris/{id}`
    * Added endpoint `PATCH /user_management/redirect_uris/{id}`
  * **[vault](https://workos.com/docs/reference/vault)**:
    * Added model `DeleteVaultKeyResponse`
    * Added model `UpdateVaultKeyRequest`
    * Added model `UpdateVaultKeyResponse`
    * Added model `VaultKey`
    * Added model `VaultKeyListResponse`
    * Added model `VaultKeyMetadataRequest`
    * Added model `VaultKeyMetadataResponse`
    * Added model `VaultKeyRotation`
    * Added model `VaultKeySummary`
    * Added enum `VaultKeyProvider`
    * Added enum `VaultKeySummaryProvider`
    * Added endpoint `GET /vault/v1/keys`
    * Added endpoint `PUT /vault/v1/keys/metadata`
    * Added endpoint `GET /vault/v1/keys/{id}`
    * Added endpoint `PUT /vault/v1/keys/{id}`
    * Added endpoint `DELETE /vault/v1/keys/{id}`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `agent.identity.deleted` to `CreateWebhookEndpointEvents`
    * Added `agent.identity.merged` to `CreateWebhookEndpointEvents`
    * Added `agent.identity.deleted` to `UpdateWebhookEndpointEvents`
    * Added `agent.identity.merged` to `UpdateWebhookEndpointEvents`
    * Added `protected_resource.created` to `CreateWebhookEndpointEvents`
    * Added `protected_resource.deleted` to `CreateWebhookEndpointEvents`
    * Added `protected_resource.updated` to `CreateWebhookEndpointEvents`
    * Added `protected_resource.created` to `UpdateWebhookEndpointEvents`
    * Added `protected_resource.deleted` to `UpdateWebhookEndpointEvents`
    * Added `protected_resource.updated` to `UpdateWebhookEndpointEvents`

  **Fixes**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Changed the type of `ClaimViewResponse.user_code`
  * **[events](https://workos.com/docs/reference/events)**:
    * Updated model `EventSchema`
  * **[protected_resources](https://workos.com/docs/reference/protected-resource)**:
    * Changed errors for endpoint `DELETE /protected_resources/{id}`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Updated endpoint `GET /sso/authorize`
    * Updated endpoint `GET /sso/logout`
    * Updated endpoint `GET /sso/profile`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Updated model `AuthorizationCodeSessionAuthenticateRequest`
    * Updated model `RefreshTokenSessionAuthenticateRequest`
    * Updated model `DeviceCodeSessionAuthenticateRequest`
    * Updated endpoint `GET /sso/jwks/{clientId}`
    * Updated endpoint `GET /user_management/authorize`
    * Updated endpoint `POST /user_management/authorize/device`
    * Updated endpoint `GET /user_management/sessions/logout`

* [#792](https://github.com/workos/workos-python/pull/792) feat(generated)!: regenerate from spec (2 changes)

  **⚠️ Breaking**

  The [v11 migration guide](https://github.com/workos/workos-python/blob/main/docs/V11_MIGRATION_GUIDE.md) shows how to update your code for each change.

  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Changed the type of `WebhookEndpoint.secret` from `str` to `str | None`

  **Features**
  * **[authorization](https://workos.com/docs/reference/fga)**:
    * `Authorization.remove_organization_role_permission` now returns a `Role`
  * **[vault](https://workos.com/docs/reference/vault)**:
    * `Vault.delete_kv` now returns a `DeleteObjectResponse`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Added `insufficient_scope` to `ErrorBodyCode`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added model `InsufficientScopeErrorBodyWithRequiredScope`
    * Made `WebhookEndpoint.secret` optional
    * Changed errors for endpoint `POST /webhook_endpoints`
    * Changed errors for endpoint `PATCH /webhook_endpoints/{id}`

* [#797](https://github.com/workos/workos-python/pull/797) feat(generated): regenerate from spec (3 changes)

  **Features**
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Added `deprecated_events` to `ErrorBodyCode`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added model `DeprecatedEventsErrorBody`

  **Fixes**
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Changed errors for endpoint `POST /webhook_endpoints`
    * Changed errors for endpoint `PATCH /webhook_endpoints/{id}`

## [10.9.0](https://github.com/workos/workos-python/compare/v10.8.0...v10.9.0) (2026-11-13)

### Features

* **actions:** Add verify_action returning a typed action context ([#776](https://github.com/workos/workos-python/issues/776)) ([043aa34](https://github.com/workos/workos-python/commit/043aa3410d99949f5550af6446441f01997fb1f9))


### Bug Fixes

* **sdk:** webhooks-django × codex-baseline — The agent hand-rolled HMAC signature verification (parsing a… ([#736](https://github.com/workos/workos-python/issues/736)) ([6e6d782](https://github.com/workos/workos-python/commit/6e6d782b0efb41fd21033b121ca6480c23da1f68))

* [#777](https://github.com/workos/workos-python/pull/777) feat(generated): regenerate from spec (1 change)

  **⚠️ Breaking**
  * **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    * Added parameter `Directories.find.directoryId`
    * Added parameter `Directories.find.groupId`
    * Removed parameter `Directories.find.id`
    * Changed path for endpoint `GET /directories/{directoryId}/groups/{groupId}`
    * Changed server default for parameter `DirectoryGroups.list`
    * Changed server default for parameter `DirectoryGroups.find`
    * Changed server default for parameter `DirectoryUsers.list`
    * Changed server default for parameter `DirectoryUsers.find`

  **Features**
  * **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    * Added endpoint `GET /directories/{id}`
    * Added endpoint `GET /directories/{directoryId}/groups`
    * Added endpoint `GET /directories/{directoryId}/users`
    * Added endpoint `GET /directories/{directoryId}/users/{userId}`
  * **[multi_factor_auth](https://workos.com/docs/reference/authkit/mfa)**:
    * Added model `TooManyFailedVerificationAttemptsErrorBodyWithRetryAfter`
    * Changed errors for endpoint `POST /auth/challenges/{id}/verify`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `config` to `CreateOrganizationConnectedAccount`
    * Added `metadata` to `CreateOrganizationConnectedAccount`
    * Added `config` to `OrganizationConnectedAccount`
    * Added `config` to `CreateConnectedAccount`
    * Added `metadata` to `CreateConnectedAccount`
    * Added `config` to `ConnectedAccountInput`
    * Added `too_many_failed_verification_attempts` to `ErrorBodyCode`
    * Added `ip_address_required` to `ErrorBodyCode`
    * Added enum `PipesProviderOwnership`
    * Added parameter `PipesProvider.listForOrganization.ownership`
    * Changed errors for endpoint `GET /organizations/{organizationId}/data_integration_configurations`
    * Added parameter `PipesProvider.configure.ownership`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added `radar_detection_id` to `PolicyDeniedErrorBody`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `feature_flags.flag.created` to `CreateWebhookEndpointEvents`
    * Added `feature_flags.flag.updated` to `CreateWebhookEndpointEvents`
    * Added `feature_flags.flag.deleted` to `CreateWebhookEndpointEvents`
    * Added `feature_flags.flag_rule.created` to `CreateWebhookEndpointEvents`
    * Added `feature_flags.flag_rule.updated` to `CreateWebhookEndpointEvents`
    * Added `feature_flags.flag_target.created` to `CreateWebhookEndpointEvents`
    * Added `feature_flags.flag_rule.deleted` to `CreateWebhookEndpointEvents`
    * Added `feature_flags.flag_target.deleted` to `CreateWebhookEndpointEvents`
    * Added `feature_flags.flag.created` to `UpdateWebhookEndpointEvents`
    * Added `feature_flags.flag.updated` to `UpdateWebhookEndpointEvents`
    * Added `feature_flags.flag.deleted` to `UpdateWebhookEndpointEvents`
    * Added `feature_flags.flag_rule.created` to `UpdateWebhookEndpointEvents`
    * Added `feature_flags.flag_rule.updated` to `UpdateWebhookEndpointEvents`
    * Added `feature_flags.flag_target.created` to `UpdateWebhookEndpointEvents`
    * Added `feature_flags.flag_rule.deleted` to `UpdateWebhookEndpointEvents`
    * Added `feature_flags.flag_target.deleted` to `UpdateWebhookEndpointEvents`

  **Fixes**
  * **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    * Changed response of `Directories.find` from `Directory` to `DirectoryGroup`
    * Updated endpoint `GET /directory_groups`
    * Updated endpoint `GET /directory_groups/{id}`
    * Updated endpoint `GET /directory_users`
    * Updated endpoint `GET /directory_users/{id}`
  * **[events](https://workos.com/docs/reference/events)**:
    * Updated model `EventSchema`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Removed `policy_denied` from `ErrorBodyCode`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/users`
    * Changed errors for endpoint `POST /user_management/magic_auth`
    * Changed errors for endpoint `POST /user_management/authenticate`

* [#778](https://github.com/workos/workos-python/pull/778) feat(generated): regenerate from spec (1 change)

  **Features**
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Added enum `ConnectionsState`
    * Added parameter `Connections.list.state`

## [10.8.0](https://github.com/workos/workos-python/compare/v10.7.0...v10.8.0) (2026-11-05)


### Features

* **feature-flags:** Add an async feature flags runtime client ([#766](https://github.com/workos/workos-python/issues/766)) ([ed5c3a5](https://github.com/workos/workos-python/commit/ed5c3a53336419be2d5a1f6a2f447dd211c1aa70))
* **feature-flags:** Evaluate feature flags locally with a polling runtime client ([#765](https://github.com/workos/workos-python/issues/765)) ([e641a53](https://github.com/workos/workos-python/commit/e641a5364418c92bc3b376d154e461d9cac8ee8d))


### Bug Fixes

* **client:** Keep the public client's type in `with WorkOSClient() as workos` ([#771](https://github.com/workos/workos-python/issues/771)) ([623a29c](https://github.com/workos/workos-python/commit/623a29c8f8cf7cb562912bc04487935acfc31b60))
* **errors:** Print API errors with their HTTP status and only the fields that are set ([#761](https://github.com/workos/workos-python/issues/761)) ([1288dbe](https://github.com/workos/workos-python/commit/1288dbe7c12d85967291ade7ad6e2b9e287d9239))
* **feature-flags:** Poll in uWSGI workers forked without Python's fork hooks ([#772](https://github.com/workos/workos-python/issues/772)) ([4d4fb82](https://github.com/workos/workos-python/commit/4d4fb82d1b6316e5cc19426016e3e90c5f1f21a6))
* **session:** Reject non-user access tokens in session cookies ([#770](https://github.com/workos/workos-python/issues/770)) ([60cd09a](https://github.com/workos/workos-python/commit/60cd09a67ced94986ced8b1f1391d8f0536791e5))

## [10.7.0](https://github.com/workos/workos-python/compare/v10.6.0...v10.7.0) (2026-11-04)

### Bug Fixes

* Serialize datetime values as UTC with a Z suffix ([#754](https://github.com/workos/workos-python/issues/754)) ([b8349d7](https://github.com/workos/workos-python/commit/b8349d727a5c06b9d0bd0ea76050b85afcc2c8a7))


### Documentation

* fix Python SDK build status badge ([#756](https://github.com/workos/workos-python/issues/756)) ([75dee0a](https://github.com/workos/workos-python/commit/75dee0a57492fdaf82a2864490269ab93415e4ed))

* [#768](https://github.com/workos/workos-python/pull/768) feat(generated)!: regenerate from spec (6 changes)

  **⚠️ Breaking**
  * **[groups](https://workos.com/docs/reference/groups)**:
    * Removed model `ReplaceGroupMemberships`
    * Removed endpoint `PUT /organizations/{organizationId}/groups/{groupId}/organization-memberships`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Removed model `ConnectedAccountWriteResponse`
    * Removed model `ConnectedAccountWriteResponseWarning`
    * Removed enum `ConnectedAccountWriteResponseConnectionRole`
    * Removed enum `ConnectedAccountWriteResponseAuthMethod`
    * Removed enum `ConnectedAccountWriteResponseState`
    * Removed model `ReauthorizeDataIntegrationsUpsertApiKeyRequest`
    * Removed model `DataIntegrationsUpsertApiKeyRequest2`
    * Removed model `AddDataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Removed model `ReauthorizeDataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Removed model `ReauthorizeDataIntegrationsUpsertClientCredentialsRequest`
    * Removed model `DataIntegrationsUpsertClientCredentialsRequest2`
    * Removed enum `ReauthorizeDataIntegrationsUpsertApiKeyRequestConnectionOwner`
    * Removed enum `DataIntegrationsUpsertApiKeyRequest2ConnectionOwner`
    * Removed enum `AddDataIntegrationsGetDataIntegrationAuthorizeUrlRequestConnectionOwner`
    * Removed enum `ReauthorizeDataIntegrationsGetDataIntegrationAuthorizeUrlRequestConnectionOwner`
    * Removed enum `ReauthorizeDataIntegrationsUpsertClientCredentialsRequestConnectionOwner`
    * Removed enum `DataIntegrationsUpsertClientCredentialsRequest2ConnectionOwner`

  **Features**
  * **[admin_portal](https://workos.com/docs/reference/admin-portal)**:
    * Added `action_denied` to `ErrorBodyCode`
    * Added `group_membership_update_overlap` to `ErrorBodyCode`
  * **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    * Added `cors_origins` to Connect models
  * **[events](https://workos.com/docs/reference/events)**:
    * Changed parameter `Events.list.range_start`
    * Changed parameter `Events.list.range_end`
  * **[groups](https://workos.com/docs/reference/groups)**:
    * Added model `PatchGroupMemberships`
    * Added endpoint `PATCH /organizations/{organizationId}/groups/{groupId}/organization-memberships`
    * Added model `ReplaceGroupMemberships`
    * Added endpoint `PUT /organizations/{organizationId}/groups/{groupId}/organization-memberships`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Changed errors for endpoint `POST /organizations/{organization_id}/it_contacts/{contact_id}/invite`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added model `DataIntegrationFinishConnectionResponse`
    * Added model `DataIntegrationsFinishConnectionRequest`
    * Added model `DataIntegrationsFinishConnectionError400`
    * Added model `DataIntegrationsFinishConnectionError4002`
    * Added model `DataIntegrationsFinishConnectionError403`
    * Added model `DataIntegrationsGetDataIntegrationAuthorizeUrlError4002`
    * Added `completion` to `DataIntegrationAuthorizeUrlResponse`
    * Added `code_challenge` to `DataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added `code_challenge_method` to `DataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added `code` to `DataIntegrationsGetDataIntegrationAuthorizeUrlError400`
    * Added enum `DataIntegrationsFinishConnectionError400Code`
    * Added enum `DataIntegrationsGetDataIntegrationAuthorizeUrlError400Code`
    * Added endpoint `POST /data-integrations/finish`
    * Added model `ConnectedAccountWarning`
    * Added model `DataIntegrationsListResponseDataConnectedAccountWarning`
    * Added `warnings` to `ConnectedAccount`
    * Added `warnings` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added `connection_intent` to `DataIntegrationsUpsertApiKeyRequest`
    * Added `connected_account_id` to `DataIntegrationsUpsertApiKeyRequest`
    * Added `connection_intent` to `DataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added `connected_account_id` to `DataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added `connection_intent` to `DataIntegrationsUpsertClientCredentialsRequest`
    * Added `connected_account_id` to `DataIntegrationsUpsertClientCredentialsRequest`
    * Added enum `DataIntegrationsGetDataIntegrationAuthorizeUrlRequestConnectionIntent`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added model `SendVerificationEmail`
    * Added `locale` to `CreateMagicCodeAndReturn`
    * Added `locale` to `CreatePasswordResetToken`
    * Added `locale` to `SendEmailChange`
    * Added enum `CreateMagicCodeAndReturnLocale`
    * Added enum `SendVerificationEmailLocale`
    * Added enum `CreatePasswordResetTokenLocale`
    * Added enum `SendEmailChangeLocale`
  * **[widgets](https://workos.com/docs/reference/widgets)**:
    * Added `widgets:user-api-keys:manage-self` to `WidgetSessionTokenScopes`
    * Added `widgets:user-api-keys:manage-all` to `WidgetSessionTokenScopes`

  **Fixes**
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Changed errors for endpoint `POST /organizations/{organization_id}/it_contacts/{contact_id}/invite`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Changed the type of `DataIntegrationsGetDataIntegrationAuthorizeUrlError400.message`
    * Changed errors for endpoint `POST /data-integrations/{slug}/authorize`
    * Changed response of `Pipes.createApiKeyConnection` from `ConnectedAccountWriteResponse` to `ConnectedAccount`
    * Changed response of `Pipes.upsertApiKey` from `ConnectedAccountWriteResponse` to `ConnectedAccount`
    * Changed response of `Pipes.createClientCredentialsConnection` from `ConnectedAccountWriteResponse` to `ConnectedAccount`
    * Changed response of `Pipes.upsertClientCredentials` from `ConnectedAccountWriteResponse` to `ConnectedAccount`
    * Changed response of `OrganizationsDataProviders.createOrganizationDataInstallation` from `ConnectedAccountWriteResponse` to `ConnectedAccount`
    * Changed response of `OrganizationsDataProviders.updateOrganizationDataInstallation` from `ConnectedAccountWriteResponse` to `ConnectedAccount`
    * Changed response of `UserManagementDataProviders.createUserDataInstallation` from `ConnectedAccountWriteResponse` to `ConnectedAccount`
    * Changed response of `UserManagementDataProviders.updateUserDataInstallation` from `ConnectedAccountWriteResponse` to `ConnectedAccount`
    * Changed request body for `Pipes.upsertApiKey`
    * Changed request body for `Pipes.getDataIntegrationAuthorizeUrl`
    * Changed request body for `Pipes.upsertClientCredentials`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Changed errors for endpoint `POST /sso/logout/authorize`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/authenticate`
    * Changed request body for `UserManagementUsers.sendVerificationEmail`
    * Changed errors for endpoint `POST /user_management/users/{id}/email_verification/send`
    * Changed errors for endpoint `POST /user_management/invitations`
    * Changed errors for endpoint `POST /user_management/invitations/{id}/resend`
    * Changed errors for endpoint `POST /user_management/waitlist_entries/{id}/approve`

## [10.6.0](https://github.com/workos/workos-python/compare/v10.5.0...v10.6.0) (2026-10-19)

### ⚠ BREAKING CHANGES

* iterate only the current page when looping over a list response ([#744](https://github.com/workos/workos-python/issues/744))

### Features

* iterate only the current page when looping over a list response ([#744](https://github.com/workos/workos-python/issues/744)) ([40b902a](https://github.com/workos/workos-python/commit/40b902a1e65178353d8ec53f6d0e63fb701a0b99))


### Bug Fixes

* classify Radar email and SMS challenges correctly ([#750](https://github.com/workos/workos-python/issues/750)) ([c2589c1](https://github.com/workos/workos-python/commit/c2589c16d1fecdbbea65547765fd7475d5547f4e))
* clear before cursor when advancing pagination ([#741](https://github.com/workos/workos-python/issues/741)) ([f1dab71](https://github.com/workos/workos-python/commit/f1dab71bbb2f830868d6d6258acbff239b5a07e1))
* fall back from nonfinite Retry-After values ([#742](https://github.com/workos/workos-python/issues/742)) ([a65c626](https://github.com/workos/workos-python/commit/a65c626e6056b33253d84e0175900a16d6ba5fd7))


### Miscellaneous Chores

* release 10.6.0 ([5c1faa3](https://github.com/workos/workos-python/commit/5c1faa3c0e4281a066515176ea18c94c2d592ac4))

* [#747](https://github.com/workos/workos-python/pull/747) feat(generated)!: regenerate from spec (9 changes)

  **⚠️ Breaking**
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Removed model `AddDataIntegrationsUpsertApiKeyRequest`
    * Removed model `AddDataIntegrationsUpsertClientCredentialsRequest`
    * Removed enum `AddDataIntegrationsUpsertApiKeyRequestConnectionOwner`
    * Removed enum `AddDataIntegrationsUpsertClientCredentialsRequestConnectionOwner`

  **Features**
  * **[admin_portal](https://workos.com/docs/reference/admin-portal)**:
    * Added model `RevokeLink`
    * Added `external_user_id` to `GenerateLink`
    * Added endpoint `POST /portal/revoke_link`
    * Changed errors for endpoint `POST /portal/generate_link`
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Added model `AgentBlueprintInvocableAs`
    * Added model `AgentBlueprintsCreateRequestInvocableAs`
    * Added model `AgentBlueprintsUpdateRequestInvocableAs`
    * Added `invocable_as` to `AgentBlueprint`
    * Added `invocable_as` to `AgentBlueprintsCreateRequest`
    * Added `invocable_as` to `AgentBlueprintsUpdateRequest`
    * Added enum `AgentBlueprintInvocableAsInstanceTypes`
    * Added enum `AgentBlueprintsCreateRequestInvocableAsInstanceTypes`
    * Added enum `AgentBlueprintsUpdateRequestInvocableAsInstanceTypes`
  * **[audit_logs](https://workos.com/docs/reference/audit-logs)**:
    * Changed errors for endpoint `GET /audit_logs/actions`
    * Changed errors for endpoint `GET /audit_logs/actions/{actionName}/schemas`
    * Changed errors for endpoint `POST /audit_logs/actions/{actionName}/schemas`
    * Changed errors for endpoint `POST /audit_logs/events`
    * Changed errors for endpoint `POST /audit_logs/exports`
    * Changed errors for endpoint `GET /audit_logs/exports/{auditLogExportId}`
  * **[authorization](https://workos.com/docs/reference/fga)**:
    * Changed errors for endpoint `GET /authorization/organization_memberships/{organization_membership_id}/role_assignments`
    * Changed errors for endpoint `POST /authorization/groups/{group_id}/role_assignments`
    * Changed errors for endpoint `PUT /authorization/groups/{group_id}/role_assignments`
    * Changed errors for endpoint `GET /authorization/groups/{group_id}/role_assignments/{role_assignment_id}`
    * Changed errors for endpoint `POST /authorization/organization_memberships/{organization_membership_id}/check`
    * Changed errors for endpoint `GET /authorization/organization_memberships/{organization_membership_id}/resources`
    * Changed errors for endpoint `GET /authorization/organization_memberships/{organization_membership_id}/resources/{resource_id}/permissions`
    * Changed errors for endpoint `GET /authorization/organization_memberships/{organization_membership_id}/resources/{resource_type_slug}/{external_id}/permissions`
    * Changed errors for endpoint `POST /authorization/organization_memberships/{organization_membership_id}/role_assignments`
    * Changed errors for endpoint `GET /authorization/organizations/{organization_id}/resources/{resource_type_slug}/{external_id}`
    * Changed errors for endpoint `PATCH /authorization/organizations/{organization_id}/resources/{resource_type_slug}/{external_id}`
    * Changed errors for endpoint `GET /authorization/organizations/{organization_id}/resources/{resource_type_slug}/{external_id}/organization_memberships`
    * Changed errors for endpoint `GET /authorization/organizations/{organization_id}/resources/{resource_type_slug}/{external_id}/role_assignments`
    * Changed errors for endpoint `GET /authorization/resources`
    * Changed errors for endpoint `POST /authorization/resources`
    * Changed errors for endpoint `GET /authorization/resources/{resource_id}`
    * Changed errors for endpoint `PATCH /authorization/resources/{resource_id}`
    * Changed errors for endpoint `GET /authorization/resources/{resource_id}/organization_memberships`
    * Changed errors for endpoint `GET /authorization/resources/{resource_id}/role_assignments`
  * **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    * Added model `DirectorySyncResponse`
    * Added model `DirectorySyncRateLimitError`
    * Added endpoint `POST /directories/{id}/sync`
  * **[feature_flags](https://workos.com/docs/reference/feature-flags)**:
    * Changed errors for endpoint `PUT /feature-flags/{slug}/disable`
    * Changed errors for endpoint `PUT /feature-flags/{slug}/enable`
  * **[organization_membership](https://workos.com/docs/reference/authkit/organization-membership)**:
    * Changed errors for endpoint `DELETE /user_management/organization_memberships/{id}`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Changed errors for endpoint `GET /organizations/{id}/audit_logs_retention`
    * Changed errors for endpoint `PUT /organizations/{id}/audit_logs_retention`
    * Changed errors for endpoint `POST /organizations/{organization_id}/it_contacts/{contact_id}/invite`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `established_by_user_id` to `ConnectedAccountWriteResponse`
    * Added `state_reason` to `ConnectedAccountWriteResponse`
    * Added `established_by_user_id` to `ConnectedAccount`
    * Added `state_reason` to `ConnectedAccount`
    * Added `established_by_user_id` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added `state_reason` to `DataIntegrationsListResponseDataConnectedAccount`
    * Changed idempotency-key contract for endpoint `POST /data-integrations/{slug}/api-key`
    * Changed idempotency-key contract for endpoint `POST /data-integrations/{slug}/client-credentials`
    * Changed idempotency-key contract for endpoint `POST /organizations/{organization_id}/connected_accounts/{slug}`
    * Changed idempotency-key contract for endpoint `POST /user_management/users/{user_id}/connected_accounts/{slug}`
    * Added model `ConnectedAccountWriteResponse`
    * Added model `ConnectedAccountWriteResponseWarning`
    * Added `account_display_name` to `CreateOrganizationConnectedAccount`
    * Added `account_identifier` to `CreateOrganizationConnectedAccount`
    * Added `account_display_name` to `OrganizationConnectedAccount`
    * Added `account_identifier` to `OrganizationConnectedAccount`
    * Added `account_display_name` to `CreateConnectedAccount`
    * Added `account_identifier` to `CreateConnectedAccount`
    * Added `account_display_name` to `ConnectedAccountInput`
    * Added `account_identifier` to `ConnectedAccountInput`
    * Added `account_display_name` to `DataIntegrationsCreateApiKeyConnectionRequest`
    * Added `account_identifier` to `DataIntegrationsCreateApiKeyConnectionRequest`
    * Added `account_display_name` to `DataIntegrationsUpsertApiKeyRequest`
    * Added `account_identifier` to `DataIntegrationsUpsertApiKeyRequest`
    * Added `account_display_name` to `ReauthorizeDataIntegrationsUpsertApiKeyRequest`
    * Added `account_identifier` to `ReauthorizeDataIntegrationsUpsertApiKeyRequest`
    * Added `account_display_name` to `DataIntegrationsUpsertApiKeyRequest2`
    * Added `account_identifier` to `DataIntegrationsUpsertApiKeyRequest2`
    * Added `account_display_name` to `DataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added `account_display_name` to `AddDataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added `account_display_name` to `ReauthorizeDataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added `account_display_name` to `DataIntegrationsCreateClientCredentialsConnectionRequest`
    * Added `account_identifier` to `DataIntegrationsCreateClientCredentialsConnectionRequest`
    * Added `account_display_name` to `DataIntegrationsUpsertClientCredentialsRequest`
    * Added `account_identifier` to `DataIntegrationsUpsertClientCredentialsRequest`
    * Added `account_display_name` to `ReauthorizeDataIntegrationsUpsertClientCredentialsRequest`
    * Added `account_identifier` to `ReauthorizeDataIntegrationsUpsertClientCredentialsRequest`
    * Added `account_display_name` to `DataIntegrationsUpsertClientCredentialsRequest2`
    * Added `account_identifier` to `DataIntegrationsUpsertClientCredentialsRequest2`
    * Added enum `ConnectedAccountWriteResponseConnectionRole`
    * Added enum `ConnectedAccountWriteResponseAuthMethod`
    * Added enum `ConnectedAccountWriteResponseState`
    * Changed errors for endpoint `POST /data-integrations/{slug}/api-key`
    * Changed errors for endpoint `POST /data-integrations/{slug}/authorize`
    * Changed errors for endpoint `POST /data-integrations/{slug}/client-credentials`
    * Added model `AddDataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added model `ReauthorizeDataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added enum `AddDataIntegrationsGetDataIntegrationAuthorizeUrlRequestConnectionOwner`
    * Added enum `ReauthorizeDataIntegrationsGetDataIntegrationAuthorizeUrlRequestConnectionOwner`
    * Added model `DataIntegrationsCreateApiKeyConnectionRequest`
    * Added model `DataIntegrationsCreateClientCredentialsConnectionRequest`
    * Added enum `DataIntegrationsCreateApiKeyConnectionRequestConnectionOwner`
    * Added enum `DataIntegrationsCreateClientCredentialsConnectionRequestConnectionOwner`
    * Added endpoint `POST /data-integrations/{slug}/api-key`
    * Added endpoint `POST /data-integrations/{slug}/client-credentials`
    * Added `config` to `DataIntegrationVendedCredential`
    * Added model `DataIntegrationVendedCredential`
    * Added model `CreateOrganizationConnectedAccount`
    * Added model `CreateConnectedAccount`
    * Added model `AddDataIntegrationsUpsertApiKeyRequest`
    * Added model `ReauthorizeDataIntegrationsUpsertApiKeyRequest`
    * Added model `DataIntegrationsUpsertApiKeyRequest2`
    * Added model `AddDataIntegrationsUpsertClientCredentialsRequest`
    * Added model `ReauthorizeDataIntegrationsUpsertClientCredentialsRequest`
    * Added model `DataIntegrationsUpsertClientCredentialsRequest2`
    * Added enum `CreateOrganizationConnectedAccountState`
    * Added enum `CreateConnectedAccountState`
    * Added enum `AddDataIntegrationsUpsertApiKeyRequestConnectionOwner`
    * Added enum `ReauthorizeDataIntegrationsUpsertApiKeyRequestConnectionOwner`
    * Added enum `DataIntegrationsUpsertApiKeyRequest2ConnectionOwner`
    * Added enum `AddDataIntegrationsUpsertClientCredentialsRequestConnectionOwner`
    * Added enum `ReauthorizeDataIntegrationsUpsertClientCredentialsRequestConnectionOwner`
    * Added enum `DataIntegrationsUpsertClientCredentialsRequest2ConnectionOwner`
    * Added parameter `OrganizationsDataProviders.updateOrganizationDataInstallation.connection_intent`
    * Added parameter `UserManagementDataProviders.updateUserDataInstallation.connection_intent`
    * Added model `OrganizationConnectedAccount`
    * Added enum `OrganizationConnectedAccountState`
  * **[radar](https://workos.com/docs/reference/radar)**:
    * Changed errors for endpoint `POST /radar/attempts`
    * Changed errors for endpoint `PUT /radar/attempts/{id}`
    * Changed errors for endpoint `POST /radar/lists/{type}/{action}`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Added `code_verifier` to `TokenQuery`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/invitations`
    * Changed errors for endpoint `POST /user_management/invitations/{id}/resend`
    * Changed errors for endpoint `POST /user_management/waitlist_entries/{id}/approve`
    * Changed errors for endpoint `PUT /user_management/users/{id}`

  **Fixes**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Changed errors for endpoint `POST /agents/blueprints/{agent_blueprint_id}/tokens`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Changed response of `Pipes.createApiKeyConnection` from `ConnectedAccount` to `ConnectedAccountWriteResponse`
    * Changed response of `Pipes.upsertApiKey` from `ConnectedAccount` to `ConnectedAccountWriteResponse`
    * Changed response of `Pipes.createClientCredentialsConnection` from `ConnectedAccount` to `ConnectedAccountWriteResponse`
    * Changed response of `Pipes.upsertClientCredentials` from `ConnectedAccount` to `ConnectedAccountWriteResponse`
    * Changed response of `OrganizationsDataProviders.createOrganizationDataInstallation` from `ConnectedAccount` to `ConnectedAccountWriteResponse`
    * Changed response of `OrganizationsDataProviders.updateOrganizationDataInstallation` from `ConnectedAccount` to `ConnectedAccountWriteResponse`
    * Changed response of `UserManagementDataProviders.createUserDataInstallation` from `ConnectedAccount` to `ConnectedAccountWriteResponse`
    * Changed response of `UserManagementDataProviders.updateUserDataInstallation` from `ConnectedAccount` to `ConnectedAccountWriteResponse`
    * Changed errors for endpoint `POST /organizations/{organization_id}/connected_accounts/{slug}`
    * Changed errors for endpoint `POST /user_management/users/{user_id}/connected_accounts/{slug}`
    * Changed errors for endpoint `PUT /data-integrations/{slug}/api-key`
    * Changed request body for `Pipes.getDataIntegrationAuthorizeUrl`
    * Changed errors for endpoint `POST /data-integrations/{slug}/authorize`
    * Changed errors for endpoint `PUT /data-integrations/{slug}/client-credentials`
    * Changed request body for `Pipes.upsertApiKey`
    * Changed request body for `Pipes.upsertClientCredentials`
    * Changed the type of `DataIntegrationCredentialsResponse.credential`
    * Removed `connected_account_id` from `DataIntegrationsUpsertApiKeyRequest`
    * Removed `connected_account_id` from `DataIntegrationsUpsertClientCredentialsRequest`
    * Changed request body of `OrganizationsDataProviders.createOrganizationDataInstallation` from `OrganizationConnectedAccount` to `CreateOrganizationConnectedAccount`
    * Changed request body of `UserManagementDataProviders.createUserDataInstallation` from `ConnectedAccountInput` to `CreateConnectedAccount`
    * Changed request body of `OrganizationsDataProviders.createOrganizationDataInstallation` from `ConnectedAccountInput` to `OrganizationConnectedAccount`
    * Changed request body of `OrganizationsDataProviders.updateOrganizationDataInstallation` from `ConnectedAccountInput` to `OrganizationConnectedAccount`
    * Changed errors for endpoint `PUT /organizations/{organization_id}/connected_accounts/{slug}`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Changed errors for endpoint `POST /connections`
    * Changed errors for endpoint `POST /connections/{connectionId}/saml_sp_signing_cert`

* [#749](https://github.com/workos/workos-python/pull/749) feat(generated)!: regenerate from spec (3 changes)

  **Features**
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/users`
    * Changed errors for endpoint `POST /user_management/magic_auth`

  **Fixes**
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/authenticate`

* [#752](https://github.com/workos/workos-python/pull/752) fix(generated): regenerate from spec

  **Features**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Added `revoked_at` to `AgentRegistration`
    * Added endpoint `POST /agents/registrations/{id}/revoke`

## [10.5.0](https://github.com/workos/workos-python/compare/v10.4.0...v10.5.0) (2026-09-24)

* [#734](https://github.com/workos/workos-python/pull/734) feat(generated): regenerate from spec

  **Features**
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added model `UserRoleAssignmentSourceGroup`
    * Added `group` to `UserRoleAssignmentSource`

## [10.4.0](https://github.com/workos/workos-python/compare/v10.3.0...v10.4.0) (2026-09-18)

### Features

* Add optional jwt_issuer option for session token validation ([#725](https://github.com/workos/workos-python/issues/725)) ([70987c7](https://github.com/workos/workos-python/commit/70987c71f56f2d2d6a3e94fe2605aba3f0f1c8e8))
* switch default HTTP client to httpx2 and accept a custom http_client ([#731](https://github.com/workos/workos-python/issues/731)) ([ce01fae](https://github.com/workos/workos-python/commit/ce01fae75c87d7ff86b25580d2bf02f99613a332))


### Bug Fixes

* reject empty and dot path segments before building request URLs ([#728](https://github.com/workos/workos-python/issues/728)) ([21735d2](https://github.com/workos/workos-python/commit/21735d2185dfd37e5873b079d92ad8f16a54719f))

* [#723](https://github.com/workos/workos-python/pull/723) fix(generated): regenerate from spec

  **Features**
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `connected_account_id` to `DataIntegrationsVendCredentialsRequest`
    * Added `connected_account_id` to `DataIntegrationsGetUserTokenRequest`
    * Added parameter `UserManagementDataProviders.getUserDataInstallation.connected_account_id`
    * Changed errors for endpoint `GET /user_management/users/{user_id}/connected_accounts/{slug}`
    * Added parameter `UserManagementDataProviders.updateUserDataInstallation.connected_account_id`
    * Changed errors for endpoint `PUT /user_management/users/{user_id}/connected_accounts/{slug}`
    * Added parameter `UserManagementDataProviders.deleteUserDataInstallation.connected_account_id`
    * Changed errors for endpoint `DELETE /user_management/users/{user_id}/connected_accounts/{slug}`
    * Added `connected_accounts` to `DataIntegrationsListResponseData`
    * Changed errors for endpoint `PUT /data-integrations/{slug}`
    * Changed errors for endpoint `PUT /data-integrations/{slug}/api-key`
    * Changed errors for endpoint `PUT /data-integrations/{slug}/client-credentials`
    * Changed errors for endpoint `POST /data-integrations/{slug}/credentials`
    * Changed errors for endpoint `POST /data-integrations/{provider}/token`

* [#727](https://github.com/workos/workos-python/pull/727) feat(generated): regenerate from spec (4 changes)

  **Features**
  * **[admin_portal](https://workos.com/docs/reference/admin-portal)**:
    * Changed the format of `PortalLinkResponse.link`
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Added parameter `AgentsSessions.list.organization_id`
    * Changed the format of `ClaimViewResponse.user_code`
    * Changed the format of `AgentAdminValidateCredentialRequest.credential`
  * **[api_keys](https://workos.com/docs/reference/authkit/api-keys)**:
    * Changed the format of `ValidateApiKey.value`
    * Changed the format of `OrganizationApiKeyWithValue.value`
    * Changed the format of `UserApiKeyWithValue.value`
  * **[multi_factor_auth](https://workos.com/docs/reference/authkit/mfa)**:
    * Changed the format of `AuthenticationChallenge.code`
    * Changed the format of `AuthenticationFactorEnrolledTotp.secret`
    * Changed the format of `AuthenticationFactorEnrolledTotp.qr_code`
    * Changed the format of `AuthenticationFactorEnrolledTotp.uri`
    * Changed the format of `AuthenticationChallengesVerifyRequest.code`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `supports_multiple_connections` to `DataIntegrationsVendCredentialsRequest`
    * Added `supports_multiple_connections` to `DataIntegrationsGetUserTokenRequest`
    * Added parameter `UserManagementDataProviders.getUserDataInstallation.supports_multiple_connections`
    * Added parameter `UserManagementDataProviders.updateUserDataInstallation.supports_multiple_connections`
    * Added parameter `UserManagementDataProviders.deleteUserDataInstallation.supports_multiple_connections`
    * Added parameter `UserManagementDataProviders.getUserDataIntegrations.supports_multiple_connections`
    * Added enum `PipesOwnership`
    * Added `user` to `CreateDataIntegrationOwnership`
    * Added `user` to `DataIntegrationOwnership`
    * Added endpoint `GET /data-integrations/{slug}/organization`
    * Added endpoint `PUT /data-integrations/{slug}/organization`
    * Added endpoint `DELETE /data-integrations/{slug}/organization`
    * Added parameter `Pipes.listDataIntegrations.ownership`
    * Changed errors for endpoint `GET /data-integrations`
    * Changed errors for endpoint `PUT /user_management/users/{user_id}/connected_accounts/{slug}`
    * Changed errors for endpoint `DELETE /user_management/users/{user_id}/connected_accounts/{slug}`
    * Changed the format of `DataIntegrationCredentialsResponseCredential.value`
    * Added `connection_owner` to `DataIntegrationsUpsertApiKeyRequest`
    * Added `connection_owner` to `DataIntegrationsUpsertClientCredentialsRequest`
    * Added enum `DataIntegrationsUpsertApiKeyRequestConnectionOwner`
    * Added enum `DataIntegrationsUpsertClientCredentialsRequestConnectionOwner`
    * Added model `AccountSelectionRequiredError`
    * Added `connected_account_id` to `DataIntegrationsUpsertApiKeyRequest`
    * Added `connected_account_id` to `DataIntegrationsUpsertClientCredentialsRequest`
    * Added `ownership` to `CreateDataIntegration`
    * Added `ownership` to `DataIntegration`
    * Added `connection_owner` to `DataIntegrationsVendCredentialsRequest`
    * Added `connection_owner` to `DataIntegrationsGetUserTokenRequest`
    * Added enum `CreateDataIntegrationOwnership`
    * Added enum `DataIntegrationOwnership`
    * Added enum `DataIntegrationsVendCredentialsRequestConnectionOwner`
    * Added enum `DataIntegrationsGetUserTokenRequestConnectionOwner`
    * Changed errors for endpoint `POST /data-integrations/{slug}/credentials`
    * Changed errors for endpoint `POST /data-integrations/{provider}/token`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Changed the format of `CreateConnectionKeyPair.key`
    * Changed the format of `TokenQuery.code`
    * Changed the format of `SSOLogoutAuthorizeResponse.logout_url`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added model `CreateAuthkitOAuthResource`
    * Added model `AuthkitOAuthResource`
    * Added service `UserManagementAuthkitOAuthResources`
    * Changed the format of `DeviceAuthorizationResponse.verification_uri_complete`
    * Changed the format of `VerifyEmailAddress.code`
    * Changed the format of `ConfirmEmailChange.code`
    * Changed the format of `MagicAuth.code`
    * Changed the format of `UserInvite.accept_invitation_url`
    * Changed the format of `EmailVerification.code`
    * Changed the format of `PasswordReset.password_reset_url`
    * Changed the format of `AuthenticateResponse.authkit_authorization_code`
    * Changed the format of `DeviceAuthorizationResponse.device_code`
    * Changed the format of `DeviceAuthorizationResponse.user_code`
    * Changed the format of `AuthorizationCodeSessionAuthenticateRequest.code`
    * Changed the format of `AuthorizationCodeSessionAuthenticateRequest.code_verifier`
    * Changed the format of `MagicAuthCodeSessionAuthenticateRequest.code`
    * Changed the format of `EmailVerificationCodeSessionAuthenticateRequest.code`
    * Changed the format of `MfaTotpSessionAuthenticateRequest.code`
    * Changed the format of `RadarEmailChallengeCodeSessionAuthenticateRequest.code`
    * Changed the format of `RadarSmsChallengeCodeSessionAuthenticateRequest.code`
    * Changed the format of `DeviceCodeSessionAuthenticateRequest.device_code`
    * Changed the format of `Invitation.accept_invitation_url`
    * Changed the format of `MagicAuthSendMagicAuthCodeAndReturnResponse.code`
  * **[radar](https://workos.com/docs/reference/radar)**:
    * Changed the format of `RadarChallenge.code`
  * **[vault](https://workos.com/docs/reference/vault)**:
    * Changed the format of `CreateObjectRequest.value`
    * Changed the format of `VaultObject.value`
    * Changed the format of `UpdateObjectRequest.value`

  **Fixes**
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Removed `userland_user` from `CreateDataIntegrationOwnership`
    * Removed `userland_user` from `DataIntegrationOwnership`
    * Changed errors for endpoint `POST /user_management/users/{user_id}/connected_accounts/{slug}`
    * Changed errors for endpoint `PUT /data-integrations/{slug}/api-key`
    * Changed errors for endpoint `PUT /data-integrations/{slug}/client-credentials`
    * Changed errors for endpoint `POST /data-integrations/{slug}/credentials`
    * Changed errors for endpoint `POST /data-integrations/{provider}/token`
    * Changed errors for endpoint `GET /user_management/users/{user_id}/connected_accounts/{slug}`
    * Changed errors for endpoint `PUT /user_management/users/{user_id}/connected_accounts/{slug}`
    * Changed errors for endpoint `DELETE /user_management/users/{user_id}/connected_accounts/{slug}`
    * Changed the type of `DataIntegrationInstallation.user_id`

* [#732](https://github.com/workos/workos-python/pull/732) fix(generated): regenerate from spec (1 change)

  **Features**
  * **[multi_factor_auth](https://workos.com/docs/reference/authkit/mfa)**:
    * Changed errors for endpoint `POST /auth/factors/{id}/challenge`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `connection_owner` to `DataIntegrationsListResponseData`
    * Added enum `DataIntegrationsListResponseDataConnectionOwner`
    * Added `connection_role` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added `account_identifier` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added `account_display_name` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added enum `DataIntegrationsListResponseDataConnectedAccountConnectionRole`
    * Added `connection_role` to `DataIntegrationInstallation`
    * Added `account_identifier` to `DataIntegrationInstallation`
    * Added `account_display_name` to `DataIntegrationInstallation`
    * Added enum `DataIntegrationInstallationConnectionRole`
    * Added `connection_owner` to `DataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added enum `DataIntegrationsGetDataIntegrationAuthorizeUrlRequestConnectionOwner`
    * Added the organization connected-account operations on `Pipes`: `client.pipes.get_organization_connected_account`, `create_organization_connected_account`, `update_organization_connected_account`, `delete_organization_connected_account`, `list_organization_data_providers`
  * **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    * Added `connection_role` to `ConnectedAccount`
    * Added `account_identifier` to `ConnectedAccount`
    * Added `account_display_name` to `ConnectedAccount`
    * Added enum `ConnectedAccountConnectionRole`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `pipes.account_connection.add_failed` to `CreateWebhookEndpointEvents`
    * Added `pipes.account_connection.connected` to `CreateWebhookEndpointEvents`
    * Added `pipes.account_connection.connection_failed` to `CreateWebhookEndpointEvents`
    * Added `pipes.account_connection.disconnected` to `CreateWebhookEndpointEvents`
    * Added `pipes.account_connection.reauthorization_needed` to `CreateWebhookEndpointEvents`
    * Added `pipes.account_connection.add_failed` to `UpdateWebhookEndpointEvents`
    * Added `pipes.account_connection.connected` to `UpdateWebhookEndpointEvents`
    * Added `pipes.account_connection.connection_failed` to `UpdateWebhookEndpointEvents`
    * Added `pipes.account_connection.disconnected` to `UpdateWebhookEndpointEvents`
    * Added `pipes.account_connection.reauthorization_needed` to `UpdateWebhookEndpointEvents`

  **Fixes**
  * **[multi_factor_auth](https://workos.com/docs/reference/authkit/mfa)**:
    * Changed errors for endpoint `POST /auth/factors/{id}/challenge`

* [#733](https://github.com/workos/workos-python/pull/733) fix(generated): regenerate from spec (1 change)

  **Fixes**
  * **[multi_factor_auth](https://workos.com/docs/reference/authkit/mfa)**:
    * Changed errors for endpoint `POST /auth/factors/{id}/challenge`

## [10.3.0](https://github.com/workos/workos-python/compare/v10.2.0...v10.3.0) (2026-09-01)

* [#719](https://github.com/workos/workos-python/pull/719) feat(generated)!: regenerate from spec (6 changes)

  **⚠️ Breaking**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Removed service `Agents`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Removed model `TokenBody`
    * Removed enum `TokenBodyGrantType`
    * Removed model `TokenQuery`
    * Changed parameter `SSO.token.grant_type`

  **Features**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Added model `AgentBlueprint`
    * Added model `AgentInstance`
    * Added model `AgentToken`
    * Added model `AgentInstanceSession`
    * Added model `AgentBlueprintInvocableBy`
    * Added model `AgentBlueprintSessionSetting`
    * Added model `AgentBlueprintsCreateRequest`
    * Added model `AgentBlueprintsCreateRequestInvocableBy`
    * Added model `AgentBlueprintsCreateRequestSessionSetting`
    * Added model `AgentBlueprintsUpdateRequest`
    * Added model `AgentBlueprintsUpdateRequestInvocableBy`
    * Added model `AgentBlueprintsUpdateRequestSessionSetting`
    * Added model `AgentBlueprintsTokenMintTokenRequest`
    * Added enum `AgentInstanceType`
    * Added enum `AgentInstanceSessionStatus`
    * Added enum `AgentBlueprintsTokenMintTokenRequestType`
  * **agents_blueprints**:
    * Added service `AgentsBlueprints`
  * **agents_blueprints_tokens**:
    * Added service `AgentsBlueprintsTokens`
  * **agents_instances**:
    * Added service `AgentsInstances`
  * **agents_registrations**:
    * Added service `AgentsRegistrations`
  * **agents_sessions**:
    * Added service `AgentsSessions`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Added `retention_period` to `UpdateAuditLogsRetention`
    * Made `UpdateAuditLogsRetention.retention_period_in_days` optional
    * Added enum `UpdateAuditLogsRetentionRetentionPeriod`
    * Added model `CreateItContact`
    * Added model `InviteItContact`
    * Added model `ItContact`
    * Added model `ItContactList`
    * Added model `ItContactListListMetadata`
    * Added enum `InviteItContactIntents`
    * Added service `OrganizationsItContacts`
  * **platform_teams**:
    * Added model `CreateTeam`
    * Added model `Team`
    * Added enum `TeamProductionState`
    * Added service `PlatformTeams`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Added model `TokenQuery`
    * Added enum `TokenQueryGrantType`
    * Added model `CreateConnectionKeyPair`
    * Added model `CreateConnectionSAMLOptions`
    * Added model `CreateConnectionOidcOptions`
    * Added model `CreateConnectionStandardAttributes`
    * Added model `CreateConnectionAttributeMaps`
    * Added model `CreateConnection`
    * Added model `PatchConnectionSAMLOptions`
    * Added model `PatchConnectionOidcOptions`
    * Added model `PatchConnectionStandardAttributes`
    * Added model `PatchConnectionAttributeMaps`
    * Added model `PatchConnection`
    * Added model `CreateSAMLIdpSigningCertificate`
    * Added model `SAMLIdpSigningCertificate`
    * Added model `SAMLIdpSigningCertificateList`
    * Added model `SAMLSpEncryptionCertificate`
    * Added model `SAMLSpEncryptionCertificateList`
    * Added model `SAMLSpSigningCertificate`
    * Added enum `CreateConnectionOidcOptionsIdTokenSignatureAlgorithm`
    * Added enum `PatchConnectionOidcOptionsIdTokenSignatureAlgorithm`
    * Added endpoint `POST /connections`
    * Added endpoint `GET /connections/{connectionId}/saml_idp_signing_certs`
    * Added endpoint `POST /connections/{connectionId}/saml_idp_signing_certs`
    * Added endpoint `DELETE /connections/{connectionId}/saml_idp_signing_certs/{certificateId}`
    * Added endpoint `GET /connections/{connectionId}/saml_sp_encryption_certs`
    * Added endpoint `POST /connections/{connectionId}/saml_sp_encryption_certs`
    * Added endpoint `DELETE /connections/{connectionId}/saml_sp_encryption_certs/{certificateId}`
    * Added endpoint `GET /connections/{connectionId}/saml_sp_signing_cert`
    * Added endpoint `POST /connections/{connectionId}/saml_sp_signing_cert`
    * Added endpoint `DELETE /connections/{connectionId}/saml_sp_signing_cert/{certificateId}`
    * Added endpoint `PATCH /connections/{id}`
    * Added model `TokenBody`
    * Added enum `TokenBodyGrantType`
    * Added enum `SSOGrantType`
    * Changed required status for parameter `SSO.token.code`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added enum `CreateConnectionOidcOptionsTokenAuthenticationMethod`
    * Added enum `PatchConnectionOidcOptionsTokenAuthenticationMethod`
    * Added model `EmailCompletionSessionAuthenticateRequest`
    * Added model `CreateWaitlistEntry`
    * Added model `Waitlist`
    * Added model `WaitlistEntry`
    * Added enum `WaitlistEntryState`
    * Added enum `UserManagementWaitlistsState`
    * Added service `UserManagementWaitlists`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `agent.instance.created` to `CreateWebhookEndpointEvents`
    * Added `agent.instance.deleted` to `CreateWebhookEndpointEvents`
    * Added `agent.instance.session.created` to `CreateWebhookEndpointEvents`
    * Added `agent.instance.session.revoked` to `CreateWebhookEndpointEvents`
    * Added `agent.instance.created` to `UpdateWebhookEndpointEvents`
    * Added `agent.instance.deleted` to `UpdateWebhookEndpointEvents`
    * Added `agent.instance.session.created` to `UpdateWebhookEndpointEvents`
    * Added `agent.instance.session.revoked` to `UpdateWebhookEndpointEvents`
    * Added `agent.blueprint.created` to `CreateWebhookEndpointEvents`
    * Added `agent.blueprint.deleted` to `CreateWebhookEndpointEvents`
    * Added `agent.blueprint.updated` to `CreateWebhookEndpointEvents`
    * Added `agent.blueprint.created` to `UpdateWebhookEndpointEvents`
    * Added `agent.blueprint.deleted` to `UpdateWebhookEndpointEvents`
    * Added `agent.blueprint.updated` to `UpdateWebhookEndpointEvents`

  **Fixes**
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Changed request body of `SSO.token` from `TokenBody` to `TokenQuery`
    * Removed `DiscordOAuth` from `ConnectionType`
    * Removed `GrokOAuth` from `ConnectionType`
    * Removed `XOAuth` from `ConnectionType`
    * Removed `DiscordOAuth` from `ProfileConnectionType`
    * Removed `GrokOAuth` from `ProfileConnectionType`
    * Removed `XOAuth` from `ProfileConnectionType`
    * Removed `DiscordOAuth` from `ConnectionsConnectionType`
    * Removed `GrokOAuth` from `ConnectionsConnectionType`
    * Removed `XOAuth` from `ConnectionsConnectionType`
    * Changed request body of `SSO.token` from `TokenQuery` to `TokenBody`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed request body for `UserManagementAuthentication.authenticate`
    * Changed errors for endpoint `POST /user_management/authenticate`
    * Removed `DiscordOAuth` from `AuthenticateResponseAuthenticationMethod`
    * Removed `GrokOAuth` from `AuthenticateResponseAuthenticationMethod`
    * Removed `XOAuth` from `AuthenticateResponseAuthenticationMethod`
    * Removed `DiscordOAuth` from `UserIdentitiesGetItemProvider`
    * Removed `GrokOAuth` from `UserIdentitiesGetItemProvider`
    * Removed `XOAuth` from `UserIdentitiesGetItemProvider`
    * Changed errors for endpoint `DELETE /user_management/users/{id}`

* [#722](https://github.com/workos/workos-python/pull/722) fix(generated): regenerate from spec

  **Features**
  * **[agents](https://workos.com/docs/reference/agents)**:
    * Made `AgentBlueprintsCreateRequest.session_settings` optional
    * Added model `AgentTokenValidation`
    * Added model `AgentBlueprintsTokenValidateTokenRequest`
  * **agents_blueprints_tokens**:
    * Added endpoint `POST /agents/blueprints/{agent_blueprint_id}/tokens/validate`

## [10.2.0](https://github.com/workos/workos-python/compare/v10.1.1...v10.2.0) (2026-08-11)

* [#710](https://github.com/workos/workos-python/pull/710) feat(generated)!: regenerate from spec (3 changes)

  **⚠️ Breaking**
  * **[events](https://workos.com/docs/reference/events)**:
    * Changed required status for parameter `Events.list.events`

  **Features**
  * **[groups](https://workos.com/docs/reference/groups)**:
    * Added parameter `Groups.list.search`
  * **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    * Added `client_id` to `ConnectedAccount`
    * Added `client_secret_last_4` to `ConnectedAccount`
    * Added `config` to `ConnectedAccount`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `client_id` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added `client_secret_last_4` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added `config` to `DataIntegrationsListResponseDataConnectedAccount`
    * Changed errors for endpoint `POST /data-integrations/{slug}/credentials`
    * Made `CustomProviderDefinition.authorization_url` optional
    * Made `CustomProviderDefinition.token_url` optional
    * Added model `DataIntegrationsUpsertClientCredentialsRequest`
    * Added `client_credentials` to `CreateDataIntegrationAuthMethods`
    * Added endpoint `PUT /data-integrations/{slug}/client-credentials`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Added `XOAuth` to `ConnectionType`
    * Added `XOAuth` to `ProfileConnectionType`
    * Added `XOAuth` to `ConnectionsConnectionType`
    * Added `GrokOAuth` to `ConnectionType`
    * Added `GrokOAuth` to `ProfileConnectionType`
    * Added `GrokOAuth` to `ConnectionsConnectionType`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `DELETE /user_management/users/{id}`
    * Added `password_salt_position` to `CreateUser`
    * Added `password_salt_position` to `UpdateUser`
    * Made `RadarSmsChallengeCodeSessionAuthenticateRequest.verification_id` optional
    * Made `RadarSmsChallengeCodeSessionAuthenticateRequest.phone_number` optional
    * Added enum `CreateUserPasswordSaltPosition`
    * Added enum `UpdateUserPasswordSaltPosition`
    * Added `XOAuth` to `AuthenticateResponseAuthenticationMethod`
    * Added `XOAuth` to `UserIdentitiesGetItemProvider`
    * Added `GrokOAuth` to `AuthenticateResponseAuthenticationMethod`
    * Added `GrokOAuth` to `UserIdentitiesGetItemProvider`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `agent.registration.refreshed` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.refreshed` to `UpdateWebhookEndpointEvents`

  **Fixes**
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Changed the type of `DataIntegration.credentials`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/authenticate`
    * Changed errors for endpoint `POST /user_management/users`
    * Changed errors for endpoint `PUT /user_management/users/{id}`

## [10.1.1](https://github.com/workos/workos-python/compare/v10.1.0...v10.1.1) (2026-08-04)


### Bug Fixes

* bump cryptography to ~=50.0 for CVE-2026-69247 ([#707](https://github.com/workos/workos-python/issues/707)) ([d82226c](https://github.com/workos/workos-python/commit/d82226cca2cc5a5286a773c68a8c86ac415938c4))

## [10.1.0](https://github.com/workos/workos-python/compare/v10.0.1...v10.1.0) (2026-07-28)

### Miscellaneous Chores

* release 10.1.0 ([1889026](https://github.com/workos/workos-python/commit/1889026b2ed71a75f4036a54ac20dcc69ee77bfd))

* [#702](https://github.com/workos/workos-python/pull/702) feat(generated)!: regenerate from spec (2 changes)

  **Features**
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added `config` to `DataIntegrationsGetDataIntegrationAuthorizeUrlRequest`
    * Added `client_credentials` to `DataIntegrationAuthMethods`
    * Added `client_credentials` to `DataIntegrationsListResponseDataAuthMethods`
    * Added `client_credentials` to `DataIntegrationsListResponseDataConnectedAccountAuthMethod`
    * Added `config` to Pipes models
  * **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    * Added `client_credentials` to `ConnectedAccountAuthMethod`

  **Fixes**
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed errors for endpoint `POST /user_management/invitations`
    * Changed errors for endpoint `POST /user_management/invitations/{id}/resend`
    * Changed errors for endpoint `POST /user_management/magic_auth`
    * Changed errors for endpoint `POST /user_management/authenticate`

* [#704](https://github.com/workos/workos-python/pull/704) feat(generated)!: regenerate from spec (1 change)

  **Fixes**
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Removed `callback_endpoint` from `Connection`

## [10.0.1](https://github.com/workos/workos-python/compare/v10.0.0...v10.0.1) (2026-07-27)


### Bug Fixes

* **user_management:** honor client_id in PKCE authorization URL ([#701](https://github.com/workos/workos-python/issues/701)) ([93c4fa4](https://github.com/workos/workos-python/commit/93c4fa4f732a6be29a68aa16a02ddd1cc3bf74ea))


### Documentation

* add agent context for oagen-generated code ([d94f9f8](https://github.com/workos/workos-python/commit/d94f9f87cecbaa4cfe2da6c55ff569d40d5c19e4))

## [10.0.0](https://github.com/workos/workos-python/compare/v9.1.0...v10.0.0) (2026-07-22)

### Features

* Add NOT_GIVEN sentinel for nullable optional params ([#694](https://github.com/workos/workos-python/issues/694)) ([3b9a2cb](https://github.com/workos/workos-python/commit/3b9a2cb03299231c7fccc1ca392d0eb53d29355e))


### Documentation

* clarify Idempotency-Key is only honored on audit log event creation ([#692](https://github.com/workos/workos-python/issues/692)) ([15003c0](https://github.com/workos/workos-python/commit/15003c028ef72f87ff931b007c71477c8939a6e2))

* [#690](https://github.com/workos/workos-python/pull/690) fix(generated): regenerate from spec

  **Features**
  * **[audit_logs](https://workos.com/docs/reference/audit-logs)**:
    * Added `expired` to `AuditLogExportState`

* [#695](https://github.com/workos/workos-python/pull/695) feat(generated)!: regenerate from spec (9 changes)

  **Features**
  * **agents**:
    * Added model `ClaimViewResponse`
    * Added model `ClaimViewResponseOrganization`
    * Added model `AgentAdminLinkClaimAttemptToExternalUserRequest`
    * Added model `AgentAdminLinkClaimAttemptToExternalUserRequestUser`
    * Added enum `ClaimViewResponseStatus`
    * Added endpoint `PATCH /agents/claims/attempts`
    * Added model `AgentRegistration`
    * Added model `AgentCredentialValidation`
    * Added model `AgentRegistrationAgentIdentity`
    * Added model `AgentRegistrationClaim`
    * Added model `AgentAdminValidateCredentialRequest`
    * Added model `AgentRegistrationClaimClaimCompletion`
    * Added enum `AgentRegistrationStatus`
    * Added enum `AgentRegistrationKind`
    * Added enum `AgentAdminValidateCredentialRequestType`
    * Added service `Agents`
  * **[api_keys](https://workos.com/docs/reference/authkit/api-keys)**:
    * Added `agent_registration_id` to `ApiKeyValidationResponse`
  * **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    * Added enum `ApplicationsRegistrationTypes`
    * Added parameter `Applications.list.registration_types`
  * **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    * Added parameter `DirectoryUsers.list.idp_id`
    * Added parameter `DirectoryUsers.list.email`
  * **[organizations](https://workos.com/docs/reference/organization)**:
    * Added model `OrganizationAuthorizedConnectApplicationList`
    * Added model `OrganizationAuthorizedConnectApplicationListData`
    * Added model `OrganizationAuthorizedConnectApplicationListListMetadata`
    * Added service `OrganizationsAuthorizedApplications`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added model `DataIntegrationInstallation`
    * Added `auth_methods` to `CreateDataIntegration`
    * Added `api_key` to `CreateDataIntegration`
    * Added `api_key` to `UpdateDataIntegration`
    * Added `auth_methods` to `DataIntegration`
    * Added `installation` to `DataIntegration`
    * Added enum `CreateDataIntegrationAuthMethods`
    * Added enum `DataIntegrationAuthMethods`
    * Added model `DataIntegrationCredentialsResponse`
    * Added model `DataIntegrationCredentialsResponseCredential`
    * Added model `DataIntegrationsUpsertApiKeyRequest`
    * Added model `DataIntegrationsVendCredentialsRequest`
    * Added enum `DataIntegrationCredentialsResponseError`
    * Added endpoint `PUT /data-integrations/{slug}/api-key`
    * Added endpoint `POST /data-integrations/{slug}/credentials`
  * **[sso](https://workos.com/docs/reference/sso)**:
    * Added parameter `SSO.authorize.prompt`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added `ssha256` to `CreateUserPasswordHashType`
    * Added `ssha256` to `UpdateUserPasswordHashType`
    * Added endpoint `GET /user_management/radar_challenges/{id}`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `agent.registration.revoked` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.revoked` to `UpdateWebhookEndpointEvents`
    * Added `agent.registration.deleted` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.deleted` to `UpdateWebhookEndpointEvents`
    * Added `radar.challenge_created` to `CreateWebhookEndpointEvents`
    * Added `radar.challenge_created` to `UpdateWebhookEndpointEvents`
    * Added `agent.registration.expired` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.expired` to `UpdateWebhookEndpointEvents`
  * **[widgets](https://workos.com/docs/reference/widgets)**:
    * Made `WidgetSessionToken.organization_id` optional

* [#698](https://github.com/workos/workos-python/pull/698) feat(generated)!: regenerate from spec (5 changes)

  **⚠️ Breaking**
  * **[admin_portal](https://workos.com/docs/reference/admin-portal)**:
    * SDK surface change: Symbol "IntentOptions" was removed
  * **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    * SDK surface change: Symbol "ConnectedAccountDto" was removed
  * **[organization_domains](https://workos.com/docs/reference/domain-verification)**:
    * SDK surface change: Symbol "DomainVerificationIntentOptions" was removed
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * SDK surface change: Symbol "DataIntegrationCredentialsDto" was removed
  * **[sso](https://workos.com/docs/reference/sso)**:
    * SDK surface change: Symbol "SSOIntentOptions" was removed

## [9.1.0](https://github.com/workos/workos-python/compare/v9.0.0...v9.1.0) (2026-07-06)

* [#687](https://github.com/workos/workos-python/pull/687) fix(generated): regenerate from spec

  **Features**
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added model `UserRoleAssignmentSource`
    * Added `source` to `UserRoleAssignment`
    * Added enum `UserRoleAssignmentSourceType`
    * Added parameter `UserManagementAuthentication.authorize.max_age`
    * Added endpoint `GET /user_management/cors_origins`
    * Added endpoint `GET /user_management/redirect_uris`

  **Fixes**
  * Restore mistakenly removed CreateMagicAuth logic from previous release

## [9.0.0](https://github.com/workos/workos-python/compare/v8.3.0...v9.0.0) (2026-07-02)

* [#681](https://github.com/workos/workos-python/pull/681) fix(generated): regenerate from spec

  **Features**
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added model `DataIntegrationCredentialsResponse`
    * Added model `DataIntegrationCredentialsResponseCredential`
    * Added model `DataIntegrationsUpsertApiKeyRequest`
    * Added model `DataIntegrationsVendCredentialsRequest`
    * Added enum `DataIntegrationCredentialsResponseError`
    * Added endpoint `PUT /data-integrations/{slug}/api-key`
    * Added endpoint `POST /data-integrations/{slug}/credentials`

* [#683](https://github.com/workos/workos-python/pull/683) fix(generated): regenerate from spec

  **⚠️ Breaking**
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Removed model `SessionReauthenticated`
    * Removed model `SessionReauthenticatedData`
    * Removed model `SessionReauthenticatedDataImpersonator`
    * Removed enum `SessionReauthenticatedDataAuthMethod`
    * Removed enum `SessionReauthenticatedDataStatus`

  **Features**
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `agent.registration.created` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.claim.attempt.created` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.claim.completed` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.credential.issued` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.organization.switched` to `CreateWebhookEndpointEvents`
    * Added `authentication.reauthentication_succeeded` to `CreateWebhookEndpointEvents`
    * Added `agent.registration.created` to `UpdateWebhookEndpointEvents`
    * Added `agent.registration.claim.attempt.created` to `UpdateWebhookEndpointEvents`
    * Added `agent.registration.claim.completed` to `UpdateWebhookEndpointEvents`
    * Added `agent.registration.credential.issued` to `UpdateWebhookEndpointEvents`
    * Added `agent.registration.organization.switched` to `UpdateWebhookEndpointEvents`
    * Added `authentication.reauthentication_succeeded` to `UpdateWebhookEndpointEvents`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `session.reauthenticated` to `CreateWebhookEndpointEvents`
    * Added `session.reauthenticated` to `UpdateWebhookEndpointEvents`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Added `pipes.connected_account.connection_failed` to `CreateWebhookEndpointEvents`
    * Added `pipes.connected_account.connection_failed` to `UpdateWebhookEndpointEvents`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added model `UserRoleAssignmentSource`
    * Added `source` to `UserRoleAssignment`
    * Added enum `UserRoleAssignmentSourceType`
    * Added parameter `UserManagementAuthentication.authorize.max_age`
    * Added endpoint `GET /user_management/cors_origins`
    * Added endpoint `GET /user_management/redirect_uris`
  * **[audit_logs](https://workos.com/docs/reference/audit-logs)**:
    * Changed the format of `AuditLogExportCreation.range_start`
    * Changed the format of `AuditLogExportCreation.range_end`
  * **[audit_logs](https://workos.com/docs/reference/audit-logs)**:
    * Added `expired` to `AuditLogExportState`

  **Fixes**
  * **[admin_portal](https://workos.com/docs/reference/admin-portal)**:
    * Removed `intent_options` from `GenerateLink`
  * **[webhooks](https://workos.com/docs/reference/webhooks)**:
    * Removed `session.reauthenticated` from `CreateWebhookEndpointEvents`
    * Removed `session.reauthenticated` from `UpdateWebhookEndpointEvents`

* [#685](https://github.com/workos/workos-python/pull/685) feat(generated): regenerate from spec (1 change)

  **Features**
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added model `DataIntegrationCredentialsDto`
    * Added model `CustomProviderDefinition`
    * Added model `CreateDataIntegration`
    * Added model `UpdateCustomProviderDefinition`
    * Added model `UpdateDataIntegration`
    * Added model `DataIntegration`
    * Added model `DataIntegrationList`
    * Added model `DataIntegrationListListMetadata`
    * Added model `DataIntegrationCredential`
    * Added model `DataIntegrationCustomProvider`
    * Added enum `DataIntegrationCredentialsType`
    * Added enum `CustomProviderDefinitionAuthenticateVia`
    * Added enum `UpdateCustomProviderDefinitionAuthenticateVia`
    * Added enum `DataIntegrationState`
    * Added enum `DataIntegrationCredentialType`
    * Added enum `DataIntegrationCustomProviderAuthenticateVia`
    * Added endpoint `GET /data-integrations`
    * Added endpoint `POST /data-integrations`
    * Added endpoint `GET /data-integrations/{slug}`
    * Added endpoint `PUT /data-integrations/{slug}`
    * Added endpoint `DELETE /data-integrations/{slug}`
    * Added endpoint `POST /user_management/users/{user_id}/connected_accounts/{slug}`
    * Added endpoint `PUT /user_management/users/{user_id}/connected_accounts/{slug}`

* [#686](https://github.com/workos/workos-python/pull/686) feat(generated)!: regenerate from spec (3 changes)

  **Features**
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added model `SendRadarSmsChallenge`
    * Added model `SendRadarSmsChallengeResponse`
    * Added model `UrnWorkosOAuthGrantTypeRadarEmailChallengeCodeSessionAuthenticateRequest`
    * Added model `UrnWorkosOAuthGrantTypeRadarSmsChallengeCodeSessionAuthenticateRequest`
    * Added model `MagicAuthSendMagicAuthCodeAndReturnResponse`
    * Added model `UserCreateResponse`
    * Added `ip_address` to `CreateMagicCodeAndReturn`
    * Added `user_agent` to `CreateMagicCodeAndReturn`
    * Added `radar_auth_attempt_id` to `CreateMagicCodeAndReturn`
    * Added `signals_id` to `CreateMagicCodeAndReturn`
    * Added `ip_address` to `CreateUser`
    * Added `user_agent` to `CreateUser`
    * Added `signals_id` to `CreateUser`
    * Added `signals_id` to `AuthorizationCodeSessionAuthenticateRequest`
    * Added `signals_id` to `PasswordSessionAuthenticateRequest`
    * Added `radar_auth_attempt_id` to `PasswordSessionAuthenticateRequest`
    * Added `radar_auth_attempt_id` to `UrnWorkosOAuthGrantTypeMagicAuthCodeSessionAuthenticateRequest`
    * Added endpoint `POST /user_management/radar_challenges`
  * **[radar](https://workos.com/docs/reference/radar)**:
    * Added `signals_id` to `RadarStandaloneAssessRequest`

  **Fixes**
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed request body for `UserManagementAuthentication.authenticate`
    * Changed response of `UserManagementUsers.create` from `User` to `UserCreateResponse`
    * Changed response of `UserManagementMagicAuth.sendMagicAuthCodeAndReturn` from `MagicAuth` to `MagicAuthSendMagicAuthCodeAndReturnResponse`

## [8.3.0](https://github.com/workos/workos-python/compare/v8.2.0...v8.3.0) (2026-06-30)

* [#676](https://github.com/workos/workos-python/pull/676) fix(generated): regenerate from spec

  **Fixes**
  * **[organization_membership](https://workos.com/docs/reference/authkit/organization-membership)**:
    * Added `roles` to organization membership models

## [8.2.0](https://github.com/workos/workos-python/compare/v8.1.0...v8.2.0) (2026-06-18)

### Bug Fixes

* Fix Session.refresh() KeyError by sealing session client-side ([#673](https://github.com/workos/workos-python/issues/673)) ([6c7ccfd](https://github.com/workos/workos-python/commit/6c7ccfd46d6c58c479f317d3cb508b07edab007b))

* [#670](https://github.com/workos/workos-python/pull/670) feat(generated)!: regenerate from spec (12 changes)

  **⚠️ Breaking**
  * **[organization_membership](https://workos.com/docs/reference/authkit/organization-membership)**:
    * Changed response for `UserManagementOrganizationMembership.list`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * SDK surface change: Symbol "AsyncPipes.create_data_integration_token" was removed
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Changed response for `UserManagementInvitations.list`
  * **[widgets](https://workos.com/docs/reference/widgets)**:
    * SDK surface change: Symbol "WidgetSessionTokenResponse" was removed

  **Features**
  * **[authorization](https://workos.com/docs/reference/fga)**:
    * Added model `ReplaceGroupRoleAssignmentEntry`
    * Added model `ReplaceGroupRoleAssignments`
    * Added model `DeleteGroupRoleAssignmentsByCriteria`
    * Added endpoint `POST /authorization/groups/{group_id}/role_assignments`
    * Added endpoint `PUT /authorization/groups/{group_id}/role_assignments`
    * Added endpoint `DELETE /authorization/groups/{group_id}/role_assignments`
    * Added endpoint `GET /authorization/groups/{group_id}/role_assignments/{role_assignment_id}`
    * Added endpoint `DELETE /authorization/groups/{group_id}/role_assignments/{role_assignment_id}`
  * **[client](https://workos.com/docs/reference)**:
    * Added model `ClientApiToken`
    * Added model `ClientApiTokenResponse`
    * Added service `Client`
  * **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    * Added `auth_method` to `ConnectedAccount`
    * Added `api_key_last_4` to `ConnectedAccount`
    * Added enum `ConnectedAccountAuthMethod`
  * **[groups](https://workos.com/docs/reference/groups)**:
    * Added model `CreateGroupRoleAssignment`
    * Added model `GroupRoleAssignment`
    * Added model `GroupRoleAssignmentList`
    * Added model `GroupRoleAssignmentResource`
  * **[organization_membership](https://workos.com/docs/reference/authkit/organization-membership)**:
    * Added model `UserOrganizationMembershipList`
    * Added model `UserOrganizationMembershipListListMetadata`
  * **[pipes](https://workos.com/docs/reference/pipes)**:
    * Added model `DataIntegrationCredentials`
    * Added model `DataIntegrationConfigurationResponse`
    * Added model `DataIntegrationConfigurationListResponse`
    * Added model `ConfigureDataIntegrationBody`
    * Added `auth_methods` to `DataIntegrationsListResponseData`
    * Added `auth_method` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added `api_key_last_4` to `DataIntegrationsListResponseDataConnectedAccount`
    * Added enum `DataIntegrationCredentialsCredentialsType`
    * Added enum `DataIntegrationsListResponseDataAuthMethods`
    * Added enum `DataIntegrationsListResponseDataConnectedAccountAuthMethod`
    * Added service `PipesProvider`
  * **[user_management](https://workos.com/docs/reference/authkit/user)**:
    * Added model `UserInviteList`
    * Added model `UserInviteListListMetadata`
    * Made `AuthorizationCodeSessionAuthenticateRequest.client_secret` optional
    * Made `RefreshTokenSessionAuthenticateRequest.client_secret` optional
  * **[widgets](https://workos.com/docs/reference/widgets)**:
    * Added `widgets:pipes:manage` to `WidgetSessionTokenScopes`

## [8.1.0](https://github.com/workos/workos-python/compare/v8.0.0...v8.1.0) (2026-06-17)

### Bug Fixes

* **renovate:** explicitly enable minor and patch updates ([#663](https://github.com/workos/workos-python/issues/663)) ([ff8ad1b](https://github.com/workos/workos-python/commit/ff8ad1ba5ef2d2222802dfc2f8de337551740ad4))

- [#665](https://github.com/workos/workos-python/pull/665) feat(generated)!: regenerate from spec (9 changes)

  **⚠️ Breaking**
  - **[api_keys](https://workos.com/docs/reference/authkit/api-keys)**:
    - Made `expires_at` required in API key models
  - **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    - Removed model `DsyncDeactivated`
    - Removed model `DsyncDeactivatedData`
    - Removed model `DsyncDeactivatedDataDomain`
    - Removed enum `DsyncDeactivatedDataType`
    - Removed enum `DsyncDeactivatedDataState`
  - **[radar](https://workos.com/docs/reference/radar)**:
    - Removed `domain_sign_up_rate_limit` from `RadarStandaloneResponseControl`
  - **[user_management](https://workos.com/docs/reference/authkit/user)**:
    - Removed `return_to` from `RevokeSession`

  **Features**
  - **[api_keys](https://workos.com/docs/reference/authkit/api-keys)**:
    - Added model `ExpireApiKey`
    - Added model `ApiKeyUpdated`
    - Added model `ApiKeyUpdatedData`
    - Added model `ApiKeyUpdatedDataOwner`
    - Added model `UserApiKeyUpdatedDataOwner`
    - Added model `ApiKeyUpdatedDataPreviousAttribute`
    - Added endpoint `POST /api_keys/{id}/expire`
  - **[audit_logs](https://workos.com/docs/reference/audit-logs)**:
    - Added `Snowflake` to `AuditLogConfigurationLogStreamType`
  - **[connect](https://workos.com/docs/reference/workos-connect/standalone)**:
    - Added `name` to `UserObject`
  - **[directory_sync](https://workos.com/docs/reference/directory-sync)**:
    - Added model `DsyncTokenCreated`
    - Added model `DsyncTokenCreatedData`
    - Added model `DsyncTokenRevoked`
    - Added model `DsyncTokenRevokedData`
  - **[user_management](https://workos.com/docs/reference/authkit/user)**:
    - Added `name` to user management models
  - **[webhooks](https://workos.com/docs/reference/webhooks)**:
    - Added `api_key.updated` to `CreateWebhookEndpointEvents`
    - Added `api_key.updated` to `UpdateWebhookEndpointEvents`

## [8.0.0](https://github.com/workos/workos-python/compare/v7.0.1...v8.0.0) (2026-05-26)

### Bug Fixes

* **deps:** update dependency cryptography to v48 ([#659](https://github.com/workos/workos-python/issues/659)) ([1ccc411](https://github.com/workos/workos-python/commit/1ccc4119ab6aa862b8af740b17667fb5a8a88928))

* [#662](https://github.com/workos/workos-python/pull/662) feat(generated)!: regenerate from spec (10 changes)

  **⚠️ Breaking**
  * **user_management:** Remove organization membership methods, move to new service
    * Removed `list_organization_memberships`, `create_organization_membership`, `get_organization_membership`, `update_organization_membership`, `delete_organization_membership`, `deactivate_organization_membership`, and `reactivate_organization_membership` methods from UserManagement.
    * Removed `RoleSingle` and `RoleMultiple` dataclasses from UserManagement.
    * Organization membership management is now handled by the new `OrganizationMembershipService`.
    * Client accessor renamed from `client.user_management_organization_membership_groups` to `client.organization_membership`.
  * **organization_membership:** Add new OrganizationMembershipService with membership and group operations
    * Created new `OrganizationMembershipService` with `list_organization_memberships`, `create_organization_membership`, `get_organization_membership`, `update_organization_membership`, `delete_organization_membership`, `deactivate_organization_membership`, `reactivate_organization_membership`, and `list_organization_membership_groups` methods.
    * Added `RoleSingle` and `RoleMultiple` dataclasses to support role assignment.
    * Added `AsyncOrganizationMembershipService` for async operations.
  * **vault:** Replace hand-maintained Vault module with generated Vault service
    * The old `workos.vault` module (`vault.py`) has been replaced by a generated `vault/_resource.py` service. Method renames:
      * `read_object` → `get_kv`
      * `read_object_by_name` → `get_name`
      * `get_object_metadata` → removed (no direct equivalent)
      * `list_objects` → `list_kv`
      * `list_object_versions` → `list_kv_versions`
      * `create_object` → `create_kv`
      * `update_object` → `update_kv`
      * `delete_object` → `delete_kv`
      * `create_data_key(key_context=...)` → `create_data_key(context=...)`
      * `decrypt_data_key` → `create_decrypt`
    * Removed types: `DataKey`, `DataKeyPair`, `ObjectDigest`, `ObjectUpdateBy`. Replaced by new generated models (`CreateDataKeyResponse`, `DecryptResponse`, `ObjectMetadata`, `ObjectSummary`, `ObjectWithoutValue`, `VaultObject`, etc.).
    * Added new methods: `create_rekey`, `list_kv_metadata`.
    * Added `AsyncVault` for async operations.
    * Client-side `encrypt`/`decrypt` (AES-GCM) methods are preserved with the same signatures.
  * **connect:** `ConnectApplication` is now a discriminated union
    * `ConnectApplication` was a single dataclass; it is now a discriminated union dispatcher based on `application_type`.
    * All Connect methods (`list_applications`, `create_application`, `get_application`, `update_application`) now return `ConnectApplicationVariant` (a union of `ConnectApplicationM2M`, `ConnectApplicationOAuth`, or `ConnectApplicationUnknown`).
    * Code using `isinstance(x, ConnectApplication)` or accessing type-specific fields without checking the variant will need updating.
  * **radar:** Remove device_fingerprint and bot_score parameters from assess request
    * Removed `device_fingerprint` and `bot_score` optional parameters from `Radar.create_attempt` and `AsyncRadar.create_attempt` methods.
    * Removed these fields from `RadarStandaloneAssessRequest` model.
  * **radar:** Rename radar list/action enums and remove enum values
    * Renamed `RadarAction` to `RadarListAction` and `RadarType` to `RadarListType` (affects `add_list_entry` and `remove_list_entry` method signatures).
    * `RadarStandaloneResponseBlocklistType` is now a lazy re-export alias of `RadarListType`.
    * Removed `credential_stuffing` and `ip_sign_up_rate_limit` values from `RadarStandaloneResponseControl` enum.
    * Removed `login`, `signup`, `sign_up`, and `sign_in` values from `RadarStandaloneAssessRequestAction` enum; only `sign-up` and `sign-in` remain.
  * **authorization:** Remove search parameter and add resource/role filtering
    * Removed `search` parameter from `Authorization.list_resources` and `AsyncAuthorization.list_resources`.
    * Added `resource_id`, `resource_external_id`, `resource_type_slug` parameters to `list_role_assignments` method.
    * Added `role_slug` parameter to `list_role_assignments_for_resource_by_external_id` and `list_role_assignments_for_resource` methods.
  * **api_keys:** Add expires_at field to API key models
    * Added `expires_at` optional field to `CreateOrganizationApiKey` model.
    * Added `expires_at` optional field to `CreateUserApiKey` model.
    * Added `expires_at` to organizational and user API key models (OrganizationApiKey, OrganizationApiKeyWithValue, UserApiKey, UserApiKeyWithValue).
    * Added `expires_at` parameter to `create_organization_api_key` and `create_user_api_key` methods.
  * **audit_logs:** Rename audit log models and update service references
    * Renamed `AuditLogActionJson` to `AuditLogAction`.
    * Renamed `AuditLogExportJson` to `AuditLogExport`.
    * Renamed `AuditLogSchemaJson` to `AuditLogSchema`.
    * Renamed `AuditLogSchemaJsonActor` to `AuditLogSchemaActorInput` and `AuditLogSchemaJsonTarget` to `AuditLogSchemaTargetInput`.
    * Added new `AuditLogSchemaInput` model (used for schema creation payloads).
    * Renamed `AuditLogsRetentionJson` to `AuditLogsRetention`.
    * Updated all service methods to use new model names.
  * **webhooks:** Rename WebhookEndpointJson to WebhookEndpoint
    * Renamed `WebhookEndpointJson` model to `WebhookEndpoint`.
    * Updated all service methods to use the new model name.
    * Updated webhook endpoint status references.

  **Features**
  * **common:** Add new models for pipes events and enhancements
    * Added `Actor` model representing the user or API key that performed an action.
    * Added `Error` model for error response bodies.
    * Added `PipeConnectedAccount` model with state enumeration.
    * Added pipe event models: `PipesConnectedAccountConnected`, `PipesConnectedAccountDisconnected`, `PipesConnectedAccountReauthorizationNeeded`.
    * Added webhook event enum values for pipes connected account events.
    * Renamed `AuditLogExportJsonState` to `AuditLogExportState`.
    * Renamed `WebhookEndpointJsonStatus` to `WebhookEndpointStatus`.
    * Updated `UserManagementAuthenticationScreenHint` to use `RadarStandaloneAssessRequestAction` type alias.

## [7.0.1](https://github.com/workos/workos-python/compare/v7.0.0...v7.0.1) (2026-05-11)


### Bug Fixes

* Harden webhook, vault, session, and base client paths ([#654](https://github.com/workos/workos-python/issues/654)) ([d21f3b4](https://github.com/workos/workos-python/commit/d21f3b422b4cf14f8f4a58768bdadff1c3fd49d5))

## [7.0.0](https://github.com/workos/workos-python/compare/v6.2.0...v7.0.0) (2026-05-07)


### ⚠ BREAKING CHANGES

* **api_keys:** Restructure API key models for dual ownership
* **common:** Add user API key event models and refactor BYOK key provider
* **authorization:** Refactor role assignment models and add list endpoints

### Features

* **api_keys:** Restructure API key models for dual ownership ([8b5e91d](https://github.com/workos/workos-python/commit/8b5e91d7038485ee012ea6f784a1ed27c5fc25cd))
* **authorization:** Refactor role assignment models and add list endpoints ([8b5e91d](https://github.com/workos/workos-python/commit/8b5e91d7038485ee012ea6f784a1ed27c5fc25cd))
* **common:** Add user API key event models and refactor BYOK key provider ([8b5e91d](https://github.com/workos/workos-python/commit/8b5e91d7038485ee012ea6f784a1ed27c5fc25cd))
* **docs:** Publish pdoc-generated API reference to GitHub Pages ([#651](https://github.com/workos/workos-python/issues/651)) ([05831ea](https://github.com/workos/workos-python/commit/05831ea7ce339448cb9f1986b41e5e34bf8442e7))
* **user_management:** Add user API key management endpoints ([8b5e91d](https://github.com/workos/workos-python/commit/8b5e91d7038485ee012ea6f784a1ed27c5fc25cd))


### Bug Fixes

* **generated:** Remove service-specific pagination order enums across SDK ([8b5e91d](https://github.com/workos/workos-python/commit/8b5e91d7038485ee012ea6f784a1ed27c5fc25cd))

## [6.2.0](https://github.com/workos/workos-python/compare/v6.1.0...v6.2.0) (2026-05-01)


### Features

* add `get_jwks_url` helper to UserManagement ([#644](https://github.com/workos/workos-python/issues/644)) ([53134d3](https://github.com/workos/workos-python/commit/53134d32f168dd0da606672125e8cdd221832761))
* **generated:** use explicit re-export form in service __init__.py ([#645](https://github.com/workos/workos-python/issues/645)) ([7ecb2e9](https://github.com/workos/workos-python/commit/7ecb2e9fafa030afdf27061b2b45f9d59fe2e900))


### Bug Fixes

* set canonical User-Agent header format ([#643](https://github.com/workos/workos-python/issues/643)) ([f9cf9a1](https://github.com/workos/workos-python/commit/f9cf9a1240556c31a0d028e74a255704d2e88380))

## [6.1.0](https://github.com/workos/workos-python/compare/v6.0.8...v6.1.0) (2026-04-28)


### Features

* **generated:** Add Groups API and Waitlist User events support ([#640](https://github.com/workos/workos-python/issues/640)) ([a10d02b](https://github.com/workos/workos-python/commit/a10d02b1bc88c20cab2b83c006aceae968b86bca))


### Bug Fixes

* Install ruff globally in setup script for code generation ([b12b1d3](https://github.com/workos/workos-python/commit/b12b1d3351bb209c6770c27d28677288c4458d38))

## [6.0.8](https://github.com/workos/workos-python/compare/v6.0.7...v6.0.8) (2026-04-24)


### Bug Fixes

* list Slack as an auth provider for the authorization URL ([#633](https://github.com/workos/workos-python/issues/633)) ([87fc5ab](https://github.com/workos/workos-python/commit/87fc5abf661514a5c54866bec41521b1909ccb38))

## [6.0.7](https://github.com/workos/workos-python/compare/v6.0.6...v6.0.7) (2026-04-23)


### Bug Fixes

* export missing types and update event tests ([#631](https://github.com/workos/workos-python/issues/631)) ([0bd6cf8](https://github.com/workos/workos-python/commit/0bd6cf87b69bc95d4a3fd1fabba4cf94f59baf15))

## [6.0.6](https://github.com/workos/workos-python/compare/v6.0.5...v6.0.6) (2026-04-22)


### Bug Fixes

* restore typed `EventSchema` discriminated union dispatcher ([#629](https://github.com/workos/workos-python/issues/629)) ([af95901](https://github.com/workos/workos-python/commit/af95901ed8e607622795a19b15c4a7bf88eca4f7))

## [6.0.5](https://github.com/workos/workos-python/compare/v6.0.4...v6.0.5) (2026-04-20)


### Bug Fixes

* do not JSON parse arbitrary bodies ([#627](https://github.com/workos/workos-python/issues/627)) ([1a8ef00](https://github.com/workos/workos-python/commit/1a8ef00c3b56ecd155853f107a4307ada7caab52))
* restore typing to events ([bbff53f](https://github.com/workos/workos-python/commit/bbff53f3be5af897d6ae917e7a1a8e256d5643e4))

## [6.0.4](https://github.com/workos/workos-python/compare/v6.0.3...v6.0.4) (2026-04-16)


### Bug Fixes

* add documentation on sealing sessions ([#625](https://github.com/workos/workos-python/issues/625)) ([5ae90d0](https://github.com/workos/workos-python/commit/5ae90d024a0a5532c8bb54a21a4190a3de564bea))
* Remove extractVersion from matchUpdateTypes rules ([#623](https://github.com/workos/workos-python/issues/623)) ([09a2e5d](https://github.com/workos/workos-python/commit/09a2e5d1e7666eb6b435c49ed3ba1e63d8ae274e))

## [6.0.3](https://github.com/workos/workos-python/compare/v6.0.2...v6.0.3) (2026-04-15)


### Bug Fixes

* forward Radar context from authenticate_with_code_pkce ([#620](https://github.com/workos/workos-python/issues/620)) ([32aea77](https://github.com/workos/workos-python/commit/32aea77883b80da00829e9c200586eaeb371daf3))

## [6.0.2](https://github.com/workos/workos-python/compare/v6.0.1...v6.0.2) (2026-04-14)


### Bug Fixes

* slight rename ([2b2e9e2](https://github.com/workos/workos-python/commit/2b2e9e26ec6615a3dd8bc4a6c2fc86dadbb4cbb0))

## [6.0.1](https://github.com/workos/workos-python/compare/v6.0.0...v6.0.1) (2026-04-13)


### Bug Fixes

* one more regen ([187f83f](https://github.com/workos/workos-python/commit/187f83fa9efce38b8665e9e25d7c214787dba204))
* regenerate methods to include missing params ([#610](https://github.com/workos/workos-python/issues/610)) ([6792792](https://github.com/workos/workos-python/commit/6792792cc5ad51df50fadd0248b797ffe74ab095))

## [6.0.0](https://github.com/workos/workos-python/compare/v5.46.0...v6.0.0) (2026-04-13)


### Top-level notices

- v6 is a breaking release and now requires Python 3.10 or newer.
- The SDK now uses generated sync and async clients with top-level imports from `workos`.
- `client.portal` has been renamed to `client.admin_portal`, and `client.fga` is not available in v6.

### What's changed

- Rebuilt the Python SDK around a generated client/runtime with updated request handling, pagination, typed models, and error surfaces.
- Reorganized package exports and service modules to support the new v6 client shape across the SDK.
- Added release validation coverage, including package smoke tests and the runtime dependency updates needed for packaged installs.

See the [V6 migration guide]([docs/V6_MIGRATION_GUIDE.md](https://github.com/workos/workos-python/blob/main/docs/V6_MIGRATION_GUIDE.md)) before upgrading from v5.

## [5.46.0](https://github.com/workos/workos-python/compare/v5.45.0...v5.46.0) (2026-03-16)


### Features

* make vault events available in SDK ([#588](https://github.com/workos/workos-python/issues/588)) ([75322fb](https://github.com/workos/workos-python/commit/75322fb2863ad28b333184348c88fae11031ffdf))


### Bug Fixes

* Allow organization_name to be empty on organization membership events ([#595](https://github.com/workos/workos-python/issues/595)) ([865aeb5](https://github.com/workos/workos-python/commit/865aeb514daf701c7d899963e0d247d48b565b4e))
* **deps:** update dependency pyjwt to v2.12.0 [security] ([#589](https://github.com/workos/workos-python/issues/589)) ([0d50534](https://github.com/workos/workos-python/commit/0d5053403ea2c56203793becaab43fc50d66db43))

## [5.45.0](https://github.com/workos/workos-python/compare/v5.44.0...v5.45.0) (2026-03-09)


### Features

* return organization_name on OrganizationMembership ([#574](https://github.com/workos/workos-python/issues/574)) ([dae4dab](https://github.com/workos/workos-python/commit/dae4daba638660be13b6fd8bcaff03ce63ed6f00))


### Bug Fixes

* list_client_secrets returns raw list, not paginated response ([#586](https://github.com/workos/workos-python/issues/586)) ([ccc8cd5](https://github.com/workos/workos-python/commit/ccc8cd5f82802cdd275d8fab06390747b33544cd))

## [5.44.0](https://github.com/workos/workos-python/compare/v5.43.0...v5.44.0) (2026-03-06)


### Features

* Add Connect Applications and Client Secrets module ([#585](https://github.com/workos/workos-python/issues/585)) ([1ad1623](https://github.com/workos/workos-python/commit/1ad16239d88f46bb76e7b1bce9afc1eb01791958))
* add cross app auth method ([#577](https://github.com/workos/workos-python/issues/577)) ([c67972f](https://github.com/workos/workos-python/commit/c67972f662666b08e350d2314912d746043c2ad2))
* add resource_type_slug to permissions, environment and organization roles ([#576](https://github.com/workos/workos-python/issues/576)) ([1004bd7](https://github.com/workos/workos-python/commit/1004bd7b5591169f8165b3cc59240396992ae325))
* **user-management:** add directory_managed to OrganizationMembership ([#583](https://github.com/workos/workos-python/issues/583)) ([f0e716e](https://github.com/workos/workos-python/commit/f0e716ebf5af235c3556e746b77171bf280489e3))

## [5.43.0](https://github.com/workos/workos-python/compare/v5.42.1...v5.43.0) (2026-03-05)


### Features

* update authorization module for fga ([#581](https://github.com/workos/workos-python/issues/581)) ([aa5f1d8](https://github.com/workos/workos-python/commit/aa5f1d8adf610a565f90ddb9b1fc346c83c4ae29))


### Bug Fixes

* Remove Coana workflow files ([#580](https://github.com/workos/workos-python/issues/580)) ([bb8d2f1](https://github.com/workos/workos-python/commit/bb8d2f1ba3a904383793426114d9ff93297d1658))
* update renovate rules ([#572](https://github.com/workos/workos-python/issues/572)) ([401976b](https://github.com/workos/workos-python/commit/401976b79b0fe130c49435b72eb27de641635795))
