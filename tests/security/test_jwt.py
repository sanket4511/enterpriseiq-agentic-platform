
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from jwt.exceptions import InvalidTokenError

from app.core.config import settings
from app.core.security import (
    create_access_token,
    decode_access_token,
)


def test_valid_access_token():

    user_id = uuid4()
    tenant_id = uuid4()

    token = create_access_token(
        user_id=user_id,
        tenant_id=tenant_id,
    )

    claims = decode_access_token(token)

    assert claims.sub == user_id
    assert claims.tenant_id == tenant_id
    assert claims.exp > claims.iat


def test_expired_access_token():

    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(uuid4()),
        "tenant_id": str(uuid4()),
        "iat": now - timedelta(minutes=5),
        "exp": now - timedelta(minutes=1),
    }

    token = jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_tampered_access_token():

    token = create_access_token(
        user_id=uuid4(),
        tenant_id=uuid4(),
    )

    # Sign the same token using a different secret.
    tampered_token = jwt.encode(
        jwt.decode(
            token,
            options={
                "verify_signature": False,
                "verify_exp": False,
            },
            algorithms=[settings.JWT_ALGORITHM],
        ),
        settings.JWT_SECRET_KEY + "-wrong",
        algorithm=settings.JWT_ALGORITHM,
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered_token)


def test_malformed_access_token():

    with pytest.raises(InvalidTokenError):
        decode_access_token("this-is-not-a-valid-jwt")


def test_missing_required_claims():

    payload = {
        "sub": str(uuid4()),
        "tenant_id": str(uuid4()),
        "iat": datetime.now(timezone.utc),
        # exp intentionally missing
    }

    token = jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(token)
