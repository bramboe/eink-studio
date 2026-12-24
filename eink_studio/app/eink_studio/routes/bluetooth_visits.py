from __future__ import annotations

import base64

from fastapi import APIRouter, Body, HTTPException

from eink_studio.bluetooth_visits import VisitRefused, Visits


def build_router(visits: Visits):
    """What the integration passes on between a frame and the app. It cannot read any of it."""
    router = APIRouter()

    def data(value) -> bytes:
        try:
            return base64.b64decode(value, validate=True)
        except (TypeError, ValueError) as err:
            raise HTTPException(422, "Not a packet") from err

    @router.post("/api/bluetooth-visits")
    async def visit(payload: dict = Body(...)) -> dict:
        rssi = payload.get("rssi")
        rssi = rssi if type(rssi) is int and -127 <= rssi <= 0 else None
        try:
            if "hello" in payload:
                back = visits.begin(data(payload["hello"]))
            elif "report" in payload:
                back = await visits.report(payload.get("visit"), data(payload["report"]), rssi)
            else:
                back = visits.done(payload.get("visit"))
        except VisitRefused as err:
            return {"refused": str(err)}
        return {"visit": back["visit"], "data": base64.b64encode(back["data"]).decode()}

    return router
