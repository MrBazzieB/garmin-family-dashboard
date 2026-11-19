"""Domain errors -> HTTP, in one place. Routes let lifecycle errors propagate;
the body shape matches HTTPException's, so clients see no difference."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from garmin_dashboard.goals import InvalidTransition, NotFound


def install(app: FastAPI) -> None:
    @app.exception_handler(NotFound)
    def not_found(request: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(InvalidTransition)
    def conflict(request: Request, exc: InvalidTransition) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})
