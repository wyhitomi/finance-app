"""Role-based access control for entity-scoped routes (first layer; RLS is the second).

Usage:
    @router.post("/entities/{entity_id}/accounts")
    async def create(ctx: Annotated[EntityContext, Depends(require_role(MemberRole.approver))]):
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import text

from app.api.deps import CurrentPrincipal, DbSession, Principal
from app.api.errors import ApiError
from app.db.models import MemberRole

RANK = {MemberRole.viewer: 1, MemberRole.editor: 2, MemberRole.approver: 3, MemberRole.owner: 4}

# Service-account scopes. Service accounts never exceed `editor` (see RLS) and need a scope.
SCOPE_READ = "read"
SCOPE_PROPOSE = "propose"
KNOWN_SCOPES = frozenset({SCOPE_READ, SCOPE_PROPOSE})


@dataclass(frozen=True)
class EntityContext:
    entity_id: uuid.UUID
    role: MemberRole
    principal: Principal


def require_role(
    minimum: MemberRole, scope: str = SCOPE_READ
) -> Callable[[uuid.UUID, DbSession, CurrentPrincipal], Awaitable[EntityContext]]:
    async def dependency(
        entity_id: uuid.UUID, db: DbSession, principal: CurrentPrincipal
    ) -> EntityContext:
        role_name = (
            await db.execute(text("SELECT app.actor_role(:e)"), {"e": entity_id})
        ).scalar_one_or_none()
        if role_name is None:
            # Not a member: answer as if the entity did not exist.
            raise ApiError(404, "errors.not_found")
        role = MemberRole(role_name)
        if principal.is_service_account and scope not in principal.scopes:
            raise ApiError(403, "errors.forbidden")
        if RANK[role] < RANK[minimum]:
            raise ApiError(403, "errors.forbidden")
        return EntityContext(entity_id=entity_id, role=role, principal=principal)

    return dependency
