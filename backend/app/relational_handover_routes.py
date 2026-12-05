from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from psycopg_pool import ConnectionPool
from pydantic import Field, model_validator

from .relational_handovers import get_handover, request_handover, resolve_handover
from .relational_identity import NativeActor
from .relational_identity_routes import Input, Reason, native_actor, native_pool
from .relational_work import rows, secured


class HandoverCreate(Input):
    project_id: UUID | None = None
    unit_id: UUID | None = None
    incoming_id: UUID
    reason: Reason

    @model_validator(mode="after")
    def validate_scope(self):
        if (self.project_id is None) == (self.unit_id is None):
            raise ValueError("Provide one project or department scope")
        return self


class HandoverResolve(Input):
    version: Annotated[int, Field(ge=1)]


def native_handover_router() -> APIRouter:
    router = APIRouter(prefix="/api/v2/handovers", tags=["Relational handovers"])

    @router.get("")
    def list_handovers(
        actor: NativeActor = Depends(native_actor),
        pool: ConnectionPool = Depends(native_pool),
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        actor.require("project.manage")
        with pool.connection() as conn:
            return rows(
                conn,
                """SELECT h.* FROM people.handovers h
                   WHERE ((h.project_id IS NOT NULL AND EXISTS (
                             SELECT 1 FROM people.projects p WHERE p.id=h.project_id
                               AND p.organisation_id=%s))
                       OR (h.unit_id IS NOT NULL AND EXISTS (
                             SELECT 1 FROM people.org_units u WHERE u.id=h.unit_id
                               AND u.organisation_id=%s)))
                     AND (%s OR %s IN (incoming_id, outgoing_id, requested_by))
                   ORDER BY created_at DESC,id LIMIT %s OFFSET %s""",
                (
                    actor.organisation_id,
                    actor.organisation_id,
                    "ADMIN" in actor.roles,
                    actor.user_id,
                    limit,
                    offset,
                ),
            )

    @router.get("/{handover_id}")
    def detail(
        handover_id: UUID,
        actor: NativeActor = Depends(native_actor),
        pool: ConnectionPool = Depends(native_pool),
    ):
        with pool.connection() as conn:
            return get_handover(conn, actor, handover_id)

    @router.post("", status_code=201)
    def create(payload: HandoverCreate, request: Request):
        return secured(
            request,
            "project.manage",
            lambda conn, actor: request_handover(
                conn, actor, **payload.model_dump(), emergency=False
            ),
            people=True,
        )

    @router.post("/emergency", status_code=201)
    def emergency(payload: HandoverCreate, request: Request):
        return secured(
            request,
            "handover.emergency",
            lambda conn, actor: request_handover(
                conn, actor, **payload.model_dump(), emergency=True
            ),
            role="ADMIN",
            people=True,
        )

    @router.post("/{handover_id}/accept")
    def accept(handover_id: UUID, payload: HandoverResolve, request: Request):
        return secured(
            request,
            "project.manage",
            lambda conn, actor: resolve_handover(
                conn, actor, handover_id, payload.version, accept=True
            ),
            role="MANAGER",
            people=True,
        )

    @router.post("/{handover_id}/cancel")
    def cancel(handover_id: UUID, payload: HandoverResolve, request: Request):
        return secured(
            request,
            "project.manage",
            lambda conn, actor: resolve_handover(
                conn, actor, handover_id, payload.version, accept=False
            ),
            people=True,
        )

    return router
