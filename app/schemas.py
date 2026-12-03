import json
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from .models import AttemptStatus, EventType, LabKey, Role


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _check_password(v: str) -> str:
    if len(v.encode()) > 72:
        raise ValueError("La contraseña no puede exceder 72 bytes")
    return v


def _limit_json(v):
    if v is not None and len(json.dumps(v)) > 10_000:
        raise ValueError("El contenido JSON excede 10 KB")
    return v


# ---------- auth / usuarios ----------
class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=72)
    role: Role

    _pw = field_validator("password")(_check_password)


class UserUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    password: Optional[str] = Field(default=None, min_length=8, max_length=72)
    role: Optional[Role] = None
    is_active: Optional[bool] = None

    @field_validator("password")
    @classmethod
    def _pw(cls, v):
        return _check_password(v) if v is not None else v


class UserOut(ORM):
    id: int
    email: EmailStr
    full_name: str
    role: Role
    is_active: bool
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- estructura académica ----------
class SubjectCreate(BaseModel):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=2, max_length=200)


class SubjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    is_active: Optional[bool] = None


class SubjectOut(ORM):
    id: int
    code: str
    name: str
    is_active: bool


class PeriodCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    year: int = Field(ge=2000, le=2100)
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _dates(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date debe ser posterior a start_date")
        return self


class PeriodUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    is_active: Optional[bool] = None


class PeriodOut(ORM):
    id: int
    name: str
    year: int
    start_date: date
    end_date: date
    is_active: bool


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    subject_id: int
    period_id: int
    cuatrimestre: int = Field(ge=1, le=12)
    teacher_id: int


class GroupUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    cuatrimestre: Optional[int] = Field(default=None, ge=1, le=12)
    teacher_id: Optional[int] = None
    is_active: Optional[bool] = None


class GroupOut(ORM):
    id: int
    name: str
    subject_id: int
    period_id: int
    cuatrimestre: int
    teacher_id: int
    is_active: bool


class StudentIds(BaseModel):
    student_ids: list[int] = Field(min_length=1, max_length=500)


# ---------- prácticas ----------
class ActivityIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    lab_key: LabKey
    max_score: float = Field(default=10.0, gt=0, le=1000)


class ActivityOut(ORM):
    id: int
    title: str
    lab_key: LabKey
    max_score: float
    position: int


class PracticeCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: Optional[str] = Field(default=None, max_length=5000)
    activities: list[ActivityIn] = Field(min_length=1, max_length=50)


class PracticeUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    description: Optional[str] = Field(default=None, max_length=5000)
    is_active: Optional[bool] = None


class PracticeOut(ORM):
    id: int
    title: str
    description: Optional[str]
    created_by: int
    is_active: bool
    created_at: datetime
    activities: list[ActivityOut]


class AssignmentCreate(BaseModel):
    group_id: int
    due_date: Optional[datetime] = None
    max_attempts: int = Field(default=3, ge=1, le=20)


class AssignmentOut(ORM):
    id: int
    practice_id: int
    group_id: int
    period_id: int
    due_date: Optional[datetime]
    max_attempts: int
    practice: PracticeOut


# ---------- intentos ----------
class AttemptStart(BaseModel):
    assignment_id: int
    activity_id: int


class AttemptSubmit(BaseModel):
    score: float = Field(ge=0)
    errors: int = Field(default=0, ge=0)
    result: Optional[dict] = None

    _r = field_validator("result")(_limit_json)


class AttemptOut(ORM):
    id: int
    assignment_id: int
    activity_id: int
    student_id: int
    attempt_number: int
    status: AttemptStatus
    started_at: datetime
    finished_at: Optional[datetime]
    score: Optional[float]
    max_score: float
    success: Optional[bool]
    errors: int
    duration_seconds: Optional[int]
    result: Optional[dict]


# ---------- eventos ----------
class EventIn(BaseModel):
    event_type: EventType
    lab_key: Optional[LabKey] = None
    attempt_id: Optional[int] = None
    payload: dict = Field(default_factory=dict)
    occurred_at: Optional[datetime] = None

    _p = field_validator("payload")(_limit_json)


class EventBatchIn(BaseModel):
    events: list[EventIn] = Field(min_length=1, max_length=500)


class EventOut(ORM):
    id: int
    user_id: int
    attempt_id: Optional[int]
    lab_key: Optional[LabKey]
    event_type: EventType
    payload: dict
    occurred_at: Optional[datetime]
    created_at: datetime


# ---------- métricas ----------
class AttemptStats(BaseModel):
    attempts_total: int
    submitted: int
    in_progress: int
    avg_score_pct: Optional[float]
    success_rate_pct: Optional[float]
    total_errors: int
    total_time_seconds: int
    avg_time_seconds: Optional[float]


class LabStats(BaseModel):
    lab_key: LabKey
    attempts: int
    submitted: int
    avg_score_pct: Optional[float]


class StudentMetrics(BaseModel):
    student_id: int
    full_name: str
    stats: AttemptStats
    progress_pct: Optional[float]
    activities_completed: int
    activities_expected: int
    accesos: int
    last_activity_at: Optional[datetime]
    events_by_type: dict[str, int]
    by_lab: list[LabStats]


class StudentRow(BaseModel):
    student_id: int
    full_name: str
    stats: AttemptStats
    progress_pct: Optional[float]


class AssignmentRow(BaseModel):
    assignment_id: int
    practice_title: str
    due_date: Optional[datetime]
    completion_pct: Optional[float]
    avg_score_pct: Optional[float]


class GroupMetrics(BaseModel):
    group_id: int
    group_name: str
    students_count: int
    stats: AttemptStats
    avg_attempts_per_student: Optional[float]
    progress_pct: Optional[float]
    students: list[StudentRow]
    by_lab: list[LabStats]
    by_assignment: list[AssignmentRow]
