import asyncio

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app.core.auth import SESSION_COOKIE, issue_token, password_matches, token_valid
from app.core.config import get_settings
from app.core.errors import UnauthorizedError

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class AuthStatus(BaseModel):
    auth_required: bool
    authenticated: bool


@router.get("/status", response_model=AuthStatus)
async def auth_status(request: Request) -> AuthStatus:
    s = get_settings()
    if not s.auth_enabled:
        return AuthStatus(auth_required=False, authenticated=True)
    return AuthStatus(auth_required=True, authenticated=token_valid(s, request.cookies.get(SESSION_COOKIE)))


@router.post("/login", response_model=AuthStatus)
async def login(body: LoginRequest, response: Response) -> AuthStatus:
    s = get_settings()
    if not s.auth_enabled:
        return AuthStatus(auth_required=False, authenticated=True)
    if not password_matches(s, body.password):
        await asyncio.sleep(0.5)  # slow down guessing; nginx also rate-limits this route
        raise UnauthorizedError("Wrong password")
    token, max_age = issue_token(s)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=s.environment == "production",
        samesite="lax",
        path="/",
    )
    return AuthStatus(auth_required=True, authenticated=True)


@router.post("/logout", status_code=204, response_class=Response)
async def logout() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response
