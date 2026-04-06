from datetime import datetime
from pathlib import Path
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, String, create_engine
from sqlalchemy.orm import Mapped, declarative_base, mapped_column, relationship, sessionmaker

from config import DATABASE_URL, SQLALCHEMY_ECHO

BASE_DIR = Path(__file__).parent
DB_DIR = BASE_DIR / "server" / "data"
DB_DIR.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=SQLALCHEMY_ECHO,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()


def format_ip_for_display(ip: str) -> str:
    if ip.startswith("http://"):
        return ip[7:]
    if ip.startswith("https://"):
        return ip[8:]
    return ip


def format_ip_for_storage(ip: str) -> str:
    ip = ip.strip()
    if not ip.startswith(("http://", "https://")):
        return f"http://{ip}"
    return ip


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    ip: Mapped[str] = mapped_column(String(100))
    login: Mapped[str] = mapped_column(String(100))
    password: Mapped[str] = mapped_column(String(100))
    last_sync: Mapped[datetime] = mapped_column(DateTime())


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    middle_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean(), default=True)

    cards: Mapped[List["Card"]] = relationship(
        "Card",
        back_populates="employee",
        cascade="all, delete-orphan",
        lazy="select",
    )

    attendance_records: Mapped[List["AttendanceRecord"]] = relationship(
        "AttendanceRecord",
        back_populates="employee",
        cascade="all, delete-orphan",
        lazy="select",
        order_by="AttendanceRecord.time_in.desc()",
    )


class Card(Base):
    __tablename__ = "cards"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    card_number: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    is_active: Mapped[bool] = mapped_column(Boolean(), default=True)

    employee: Mapped["Employee"] = relationship(
        "Employee",
        back_populates="cards",
    )


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    device_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    time_in: Mapped[datetime] = mapped_column(DateTime(), nullable=False)
    time_out: Mapped[Optional[datetime]] = mapped_column(DateTime(), nullable=True)

    employee: Mapped["Employee"] = relationship(
        "Employee",
        back_populates="attendance_records",
    )
    device: Mapped[Optional["Device"]] = relationship("Device")
