from __future__ import annotations

from fastapi import APIRouter

from ..core.security import CurrentActor
from ..services import auth as auth_service
from ..services import users as user_service
from .deps import LoginRateLimit
from .schemas import LoginIn, ProfilePatch, RegisterIn, Token, User

router = APIRouter(tags=["auth"])


@router.post("/auth/register", response_model=User, status_code=201)
def register(data: RegisterIn) -> User:
    return auth_service.register(data)


@router.post("/auth/login", response_model=Token)
def login(data: LoginIn, _: LoginRateLimit) -> Token:
    return auth_service.login(data)


@router.get("/users/me", response_model=User)
def get_me(actor: CurrentActor) -> User:
    return user_service.get_profile(actor)


@router.patch("/users/me", response_model=User)
def update_me(actor: CurrentActor, data: ProfilePatch) -> User:
    return user_service.update_profile(actor, data)
