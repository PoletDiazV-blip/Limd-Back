import enum
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (JSON, Boolean, Column, Date, DateTime, Float, ForeignKey,
                        Index, Integer, String, Table, Text, UniqueConstraint)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Role(str, enum.Enum):
    admin = "admin"
    docente = "docente"
    estudiante = "estudiante"


class LabKey(str, enum.Enum):
    logica = "logica"
    conjuntos = "conjuntos"
    relaciones = "relaciones"
    funciones = "funciones"
    grafos = "grafos"
    arboles = "arboles"
    conteo = "conteo"
    recurrencias = "recurrencias"
    booleana = "booleana"


class AttemptStatus(str, enum.Enum):
    en_progreso = "en_progreso"
    enviado = "enviado"


class EventType(str, enum.Enum):
    acceso = "acceso"
    sesion_inicio = "sesion_inicio"
    sesion_fin = "sesion_fin"
    practica_inicio = "practica_inicio"
    practica_fin = "practica_fin"
    ejecucion = "ejecucion"
    operacion = "operacion"
    envio = "envio"
    error = "error"
    asistencia = "asistencia"  # reservado para el componente ONNX


def _enum(e):
    return SAEnum(e, native_enum=False, length=30)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # baja lógica
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Subject(Base):
    __tablename__ = "subjects"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Period(Base):
    __tablename__ = "periods"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    year: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


group_students = Table(
    "group_students",
    Base.metadata,
    Column("group_id", ForeignKey("groups.id"), primary_key=True),
    Column("student_id", ForeignKey("users.id"), primary_key=True),
    Column("enrolled_at", DateTime(timezone=True), default=utcnow),
)


class Group(Base):
    __tablename__ = "groups"
    __table_args__ = (UniqueConstraint("name", "subject_id", "period_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"), index=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"), index=True)
    cuatrimestre: Mapped[int] = mapped_column(Integer)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    subject: Mapped[Subject] = relationship()
    period: Mapped[Period] = relationship()
    teacher: Mapped[User] = relationship(foreign_keys=[teacher_id])
    students: Mapped[list[User]] = relationship(secondary=group_students)


class Practice(Base):
    __tablename__ = "practices"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    activities: Mapped[list["Activity"]] = relationship(
        order_by="Activity.position", cascade="all, delete-orphan")


class Activity(Base):
    __tablename__ = "activities"
    id: Mapped[int] = mapped_column(primary_key=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    lab_key: Mapped[LabKey] = mapped_column(_enum(LabKey))
    max_score: Mapped[float] = mapped_column(Float, default=10.0)
    position: Mapped[int] = mapped_column(Integer, default=0)


class PracticeAssignment(Base):
    __tablename__ = "practice_assignments"
    __table_args__ = (UniqueConstraint("practice_id", "group_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"), index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), index=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"), index=True)
    due_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    practice: Mapped[Practice] = relationship()
    group: Mapped[Group] = relationship()


class Attempt(Base):
    __tablename__ = "attempts"
    __table_args__ = (
        UniqueConstraint("assignment_id", "activity_id", "student_id", "attempt_number"),
        Index("ix_attempts_student_assignment", "student_id", "assignment_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("practice_assignments.id"))
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id"))
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    attempt_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[AttemptStatus] = mapped_column(_enum(AttemptStatus), default=AttemptStatus.en_progreso)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_score: Mapped[float] = mapped_column(Float)
    success: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    assignment: Mapped[PracticeAssignment] = relationship()
    activity: Mapped[Activity] = relationship()


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    attempt_id: Mapped[Optional[int]] = mapped_column(ForeignKey("attempts.id"), nullable=True, index=True)
    lab_key: Mapped[Optional[LabKey]] = mapped_column(_enum(LabKey), nullable=True)
    event_type: Mapped[EventType] = mapped_column(_enum(EventType), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    occurred_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
