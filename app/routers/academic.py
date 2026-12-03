from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import assert_group_access, get_current_user, get_group_or_404, require_roles
from ..models import Group, Period, Role, Subject, User, group_students
from ..schemas import (GroupCreate, GroupOut, GroupUpdate, PeriodCreate, PeriodOut,
                       PeriodUpdate, StudentIds, SubjectCreate, SubjectOut, SubjectUpdate,
                       UserOut)

subjects = APIRouter(prefix="/subjects", tags=["asignaturas"])
periods = APIRouter(prefix="/periods", tags=["periodos"])
groups = APIRouter(prefix="/groups", tags=["grupos"])

Admin = Depends(require_roles(Role.admin))
Staff = Depends(require_roles(Role.admin, Role.docente))


def _or_404(obj, name):
    if obj is None:
        raise HTTPException(404, f"{name} no encontrada" if name.endswith("a") else f"{name} no encontrado")
    return obj


# ---------------- asignaturas ----------------
@subjects.post("", response_model=SubjectOut, status_code=201)
def create_subject(data: SubjectCreate, db: Session = Depends(get_db), _: User = Admin):
    if db.scalar(select(Subject.id).where(Subject.code == data.code)):
        raise HTTPException(409, "Ya existe una asignatura con ese código")
    s = Subject(code=data.code, name=data.name.strip())
    db.add(s)
    db.commit()
    return s


@subjects.get("", response_model=list[SubjectOut])
def list_subjects(active: Optional[bool] = True, db: Session = Depends(get_db), _: User = Staff):
    stmt = select(Subject).order_by(Subject.id)
    if active is not None:
        stmt = stmt.where(Subject.is_active == active)
    return db.scalars(stmt).all()


@subjects.patch("/{subject_id}", response_model=SubjectOut)
def update_subject(subject_id: int, data: SubjectUpdate, db: Session = Depends(get_db), _: User = Admin):
    s = _or_404(db.get(Subject, subject_id), "Asignatura")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    db.commit()
    return s


@subjects.delete("/{subject_id}", status_code=204)
def delete_subject(subject_id: int, db: Session = Depends(get_db), _: User = Admin):
    s = _or_404(db.get(Subject, subject_id), "Asignatura")
    s.is_active = False
    db.commit()
    return Response(status_code=204)


# ---------------- periodos ----------------
@periods.post("", response_model=PeriodOut, status_code=201)
def create_period(data: PeriodCreate, db: Session = Depends(get_db), _: User = Admin):
    if db.scalar(select(Period.id).where(Period.name == data.name)):
        raise HTTPException(409, "Ya existe un periodo con ese nombre")
    p = Period(**data.model_dump())
    db.add(p)
    db.commit()
    return p


@periods.get("", response_model=list[PeriodOut])
def list_periods(active: Optional[bool] = True, db: Session = Depends(get_db), _: User = Staff):
    stmt = select(Period).order_by(Period.start_date.desc())
    if active is not None:
        stmt = stmt.where(Period.is_active == active)
    return db.scalars(stmt).all()


@periods.patch("/{period_id}", response_model=PeriodOut)
def update_period(period_id: int, data: PeriodUpdate, db: Session = Depends(get_db), _: User = Admin):
    p = _or_404(db.get(Period, period_id), "Periodo")
    changes = data.model_dump(exclude_unset=True)
    start = changes.get("start_date", p.start_date)
    end = changes.get("end_date", p.end_date)
    if end < start:
        raise HTTPException(422, "end_date debe ser posterior a start_date")
    for k, v in changes.items():
        setattr(p, k, v)
    db.commit()
    return p


@periods.delete("/{period_id}", status_code=204)
def delete_period(period_id: int, db: Session = Depends(get_db), _: User = Admin):
    p = _or_404(db.get(Period, period_id), "Periodo")
    p.is_active = False
    db.commit()
    return Response(status_code=204)


# ---------------- grupos ----------------
def _check_teacher(db: Session, teacher_id: int) -> User:
    t = db.get(User, teacher_id)
    if t is None or t.role != Role.docente or not t.is_active:
        raise HTTPException(422, "teacher_id debe corresponder a un docente activo")
    return t


@groups.post("", response_model=GroupOut, status_code=201)
def create_group(data: GroupCreate, db: Session = Depends(get_db), _: User = Admin):
    _or_404(db.get(Subject, data.subject_id), "Asignatura")
    _or_404(db.get(Period, data.period_id), "Periodo")
    _check_teacher(db, data.teacher_id)
    if db.scalar(select(Group.id).where(Group.name == data.name, Group.subject_id == data.subject_id,
                                        Group.period_id == data.period_id)):
        raise HTTPException(409, "Ya existe ese grupo para la asignatura y periodo")
    g = Group(**data.model_dump())
    db.add(g)
    db.commit()
    return g


@groups.get("", response_model=list[GroupOut])
def list_groups(active: Optional[bool] = True, period_id: Optional[int] = None,
                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(Group).order_by(Group.id)
    if user.role == Role.docente:
        stmt = stmt.where(Group.teacher_id == user.id)
    elif user.role == Role.estudiante:
        stmt = stmt.join(group_students, group_students.c.group_id == Group.id).where(
            group_students.c.student_id == user.id)
    if active is not None:
        stmt = stmt.where(Group.is_active == active)
    if period_id:
        stmt = stmt.where(Group.period_id == period_id)
    return db.scalars(stmt).all()


@groups.get("/{group_id}", response_model=GroupOut)
def get_group(group_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    g = get_group_or_404(db, group_id)
    assert_group_access(db, user, g, allow_student=True)
    return g


@groups.patch("/{group_id}", response_model=GroupOut)
def update_group(group_id: int, data: GroupUpdate, db: Session = Depends(get_db), _: User = Admin):
    g = get_group_or_404(db, group_id)
    changes = data.model_dump(exclude_unset=True)
    if "teacher_id" in changes:
        _check_teacher(db, changes["teacher_id"])
    for k, v in changes.items():
        setattr(g, k, v)
    db.commit()
    return g


@groups.delete("/{group_id}", status_code=204)
def delete_group(group_id: int, db: Session = Depends(get_db), _: User = Admin):
    g = get_group_or_404(db, group_id)
    g.is_active = False
    db.commit()
    return Response(status_code=204)


@groups.get("/{group_id}/students", response_model=list[UserOut])
def group_students_list(group_id: int, db: Session = Depends(get_db), user: User = Staff):
    g = get_group_or_404(db, group_id)
    assert_group_access(db, user, g)
    return sorted(g.students, key=lambda s: s.full_name)


@groups.post("/{group_id}/students", response_model=list[UserOut])
def add_students(group_id: int, data: StudentIds, db: Session = Depends(get_db), _: User = Admin):
    g = get_group_or_404(db, group_id)
    ids = set(data.student_ids)
    found = db.scalars(select(User).where(User.id.in_(ids), User.role == Role.estudiante,
                                          User.is_active == True)).all()  # noqa: E712
    missing = ids - {u.id for u in found}
    if missing:
        raise HTTPException(422, f"No son estudiantes activos válidos: {sorted(missing)}")
    current = {s.id for s in g.students}
    for u in found:
        if u.id not in current:
            g.students.append(u)
    db.commit()
    return sorted(g.students, key=lambda s: s.full_name)


@groups.delete("/{group_id}/students/{student_id}", status_code=204)
def remove_student(group_id: int, student_id: int, db: Session = Depends(get_db), _: User = Admin):
    get_group_or_404(db, group_id)
    db.execute(delete(group_students).where(group_students.c.group_id == group_id,
                                            group_students.c.student_id == student_id))
    db.commit()
    return Response(status_code=204)
