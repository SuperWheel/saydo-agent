"""Authenticated local fixture catalog. Mount catalog.router once on the application."""
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from ..db import get_db
from ..routes import current_user_id, require_entry
from ..scenes.common import connection, require_module
from . import catalog
from .spec import InvalidArguments

router = APIRouter(prefix="/api/mcp/catalog", dependencies=[Depends(require_entry)])
DB = Annotated[Session, Depends(get_db)]
UID = Annotated[int, Depends(current_user_id)]
Service = Literal["calendar", "map", "travel", "food", "shop", "utility"]


class Invocation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    arguments: dict[str, Any]


def _describe(name):
    try:
        return catalog.describe(name)
    except catalog.UnknownTool:
        raise HTTPException(404, {"code": "UNKNOWN_TOOL", "message": "工具不存在"}) from None


@router.get("")
def list_tools(db: DB, uid: UID, service: Service | None = None, q: str = Query("", max_length=200),
               offset: int = Query(0, ge=0, le=2**63 - 1), limit: int = Query(100, ge=1, le=600),
               case_id: str | None = Query(None, pattern=r"^A(?:0[1-9]|1[0-9]|20)$")):
    page = catalog.listing(service, q, offset, limit, case_id=case_id)
    connected = {s: connection(db, uid, s).connected for s in catalog.SERVICES}
    for item in page["items"]:
        item["connected"] = connected[item["service"]]
    db.commit()
    return {**page, "connections": connected}


@router.get("/{name}")
def schema(name: str, db: DB, uid: UID):
    detail = _describe(name)
    detail["connected"] = connection(db, uid, detail["service"]).connected
    db.commit()
    return detail


@router.post("/{name}/call")
def call_tool(name: str, body: Invocation, db: DB, uid: UID):
    detail = _describe(name)
    require_module(db, uid, detail["service"])
    arguments = dict(body.arguments)
    if name == "travel.compare_modes" and not connection(db, uid, "map").connected:
        arguments["map_connected"] = False
    try:
        response = catalog.call(name, arguments)
    except InvalidArguments as exc:
        raise HTTPException(422, {"code": "INVALID_TOOL_ARGUMENTS", "message": str(exc),
                                  "fallback": detail["fallback"]}) from exc
    db.commit()
    return response
