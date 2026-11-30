import uuid 
from datetime import datetime

from sqlalchemy import String,Boolean,DateTime,Uuid,func
from sqlalchemy.orm import Mapped,mapped_column,relationship
from app.db.session import Base
# from app.models import user


class Tenant(Base):
    __tablename__ = "tenants"

    id:Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default= uuid.uuid4,

    )

    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
    )
    is_active:Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at:Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default= func.now(),
        onupdate=func.now(),
        nullable= False,
    )

    users:Mapped[list["User"]] = relationship(
        back_populates="tenant",
    )

    