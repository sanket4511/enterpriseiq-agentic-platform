
import pytest

from app.core.password import hash_password, verify_password


def test_password_hashing():
    password = "StrongPassword@123"

    hashed_password = hash_password(password)

    assert hashed_password != password
    assert hashed_password.startswith("$argon2")


def test_verify_correct_password():
    password = "StrongPassword@123"

    hashed_password = hash_password(password)

    assert verify_password(password, hashed_password) is True


def test_verify_incorrect_password():
    hashed_password = hash_password("StrongPassword@123")

    assert verify_password("WrongPassword@123", hashed_password) is False


def test_same_password_generates_different_hashes():
    password = "StrongPassword@123"

    hash1 = hash_password(password)
    hash2 = hash_password(password)

    assert hash1 != hash2


def test_empty_password_rejected():
    with pytest.raises(ValueError):
        hash_password("")


def test_empty_password_verification_fails():
    hashed_password = hash_password("StrongPassword@123")

    assert verify_password("", hashed_password) is False
