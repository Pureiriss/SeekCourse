from pwdlib import PasswordHash
from fastapi import Depends, Header
from jwt import decode, encode, InvalidTokenError
from .config import get_settings
from .errors import AppError

password_hash = PasswordHash.recommended()

def hash_password(value: str) -> str:
    return password_hash.hash(value)

def verify_password(value: str, hashed: str) -> bool:
    return password_hash.verify(value, hashed)

def issue_access_token(user_id: int) -> str:
    settings = get_settings()
    return encode({"sub": str(user_id), "iss": "seekcourse", "aud": "seekcourse-web"}, settings.jwt_secret, algorithm="HS256")

def get_current_user(authorization: str | None = Header(default=None)) -> int:
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError(401, "UNAUTHENTICATED", "需要登录。")
    try:
        payload = decode(authorization[7:], get_settings().jwt_secret, algorithms=["HS256"], issuer="seekcourse", audience="seekcourse-web")
        return int(payload["sub"])
    except (InvalidTokenError, KeyError, ValueError) as exc:
        raise AppError(401, "UNAUTHENTICATED", "登录状态无效。") from exc

CurrentUser = Depends(get_current_user)
