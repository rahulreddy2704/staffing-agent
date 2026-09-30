"""Signing in with an extension token (the Chrome extension's /extension/* requests).

The token isn't a session: it's looked up by its SHA-256 through lookup_extension_token(), a
SECURITY DEFINER function that returns only the agency, user and token ids of a live token.
The request then runs in that agency's tenant session like any other. Session tokens are not
accepted here, and extension tokens are not accepted anywhere else.
"""

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.errors import AuthenticationError
from app.core.tenancy import TenantContext, cross_tenant_lookup, tenant_session
from app.modules.extension import service

_bearer = HTTPBearer(auto_error=False, description="Chrome extension token (spx_...)")
_DISCONNECTED = "The extension was disconnected. Connect it again from StaffPilot."


def get_extension_tenant(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Iterator[TenantContext]:
    from app.modules.auth.models import User

    raw = credentials.credentials if credentials else ""
    if not raw.startswith(service.TOKEN_PREFIX) or len(raw) > 200:
        raise AuthenticationError(_DISCONNECTED)
    found = cross_tenant_lookup("lookup_extension_token", service.hash_token(raw))
    if found is None:
        raise AuthenticationError(_DISCONNECTED)
    agency_id, user_id, token_id = (uuid.UUID(str(value)) for value in found)
    with tenant_session(agency_id) as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            raise AuthenticationError(_DISCONNECTED)
        tenant = TenantContext(db=db, agency_id=agency_id, user_id=user.id, role=user.role)
        service.touch(tenant, token_id)
        yield tenant


ExtensionTenant = Annotated[TenantContext, Depends(get_extension_tenant)]
