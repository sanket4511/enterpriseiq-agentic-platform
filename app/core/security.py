
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from jwt.exceptions import InvalidTokenError
from pydantic import BaseModel, ValidationError

from app.core.config import settings


class TokenClaims(BaseModel):
    """Validated identity claims extracted from a JWT."""

    sub: UUID
    tenant_id: UUID
    exp: int
    iat: int


def create_access_token(
    *,
    user_id: UUID,
    tenant_id: UUID,
    expires_delta: timedelta | None = None,
) -> str:
    """
    Create a signed JWT access token.

    The subject and tenant are supplied by trusted backend
    authentication logic, never directly from an untrusted request.
    """

    now = datetime.now(timezone.utc)

    expires_at = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )

    if expires_at <= now:
        raise ValueError("Token expiration must be in the future")

    payload = {
        "sub": str(user_id),
        "tenant_id": str(tenant_id),
        "iat": now,
        "exp": expires_at,
    }

    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> TokenClaims:
    """
    Verify JWT signature, algorithm, expiry and identity claims.

    Raises InvalidTokenError when the token is invalid.
    """

    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        options={
            "require": ["sub", "tenant_id", "iat", "exp"],
        },
    )

    try:
        return TokenClaims.model_validate(payload)
    except ValidationError as exc:
        raise InvalidTokenError("Invalid token claims") from exc
