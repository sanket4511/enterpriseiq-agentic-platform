
import pytest
from pydantic import ValidationError

from app.schemas.role import RoleCreate


def test_role_name_normalization():
    role = RoleCreate(name="  Analyst  ")
    assert role.name == "analyst"


def test_role_name_too_short():
    with pytest.raises(ValidationError):
        RoleCreate(name=" A ")


def test_role_name_max_length():
    with pytest.raises(ValidationError):
        RoleCreate(name="A" * 81)


def test_description_max_length():
    with pytest.raises(ValidationError):
        RoleCreate(
            name="analyst",
            description="A" * 251,
        )


def test_blank_description_becomes_none():
    role = RoleCreate(
        name="analyst",
        description="   ",
    )
    assert role.description is None


def test_duplicate_permissions_rejected():
    with pytest.raises(ValidationError):
        RoleCreate(
            name="analyst",
            permissions=[
                "documents:read",
                "documents:read",
            ],
        )


def test_empty_permission_rejected():
    with pytest.raises(ValidationError):
        RoleCreate(
            name="analyst",
            permissions=[""],
        )


def test_extra_fields_rejected():
    with pytest.raises(ValidationError):
        RoleCreate(
            name="analyst",
            tenant_id="some-tenant",
        )
