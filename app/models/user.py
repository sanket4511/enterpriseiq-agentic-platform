import uuid 
from datetime import datetime

from sqlalchemy import (
    String,
    Boolean,
    DateTime,
    Uuid,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped,mapped_column,relationship
from app.db.session import Base

class User(Base):
    __tablename__ ="users"
    __table_args__ = (
    UniqueConstraint(
        "tenant_id",
        "email",
        name="uq_users_tenant_email",
    ),
    UniqueConstraint(
        "tenant_id",
        "id",
        name="uq_users_tenant_id_id",
    ),
)

    id:Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,

    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey('tenants.id',ondelete="RESTRICT"),
        nullable=False,
        index= True,

    )
    email: Mapped[str] = mapped_column(
        String(320),
        nullable=False,
    )
    full_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    hashed_password: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # relation ship with tenant 


    tenant : Mapped["Tenant"] = relationship(
        back_populates="users",
    )