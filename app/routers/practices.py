from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..deps import assert_group_access, get_current_user, get_group_or_404, is_member, require_roles
from ..models import (Activity, Group, Practice, PracticeAssignment, Role, User,
                      group_students)
from ..schemas import (AssignmentCreate, AssignmentOut, PracticeCreate, PracticeOut,
                       PracticeUpdate)

router = APIRouter(tags=["practicas"])
Staff = Depends(require_roles(Role.admin, Role.docente))


def _load_practice(db: Session, practice_id: int) -> Practice:
    p = db.get(Practice, practice_id)
    if p is None:
        raise HTTPException(404, "Práctica no encontrada")
    return p


def _assert_owner(user: User, p: Practice):
    if user.role != Role.admin and p.created_by != user.id:
        raise HTTPException(403, "Solo el autor de la práctica puede modificarla")


def _student_has_practice(db: Session, student_id: int, practice_id: int) -> bool:
    return db.scalar(
        select(PracticeAssignment.id)
        .join(group_students, group_students.c.group_id == PracticeAssignment.group_id)
        .where(PracticeAssignment.practice_id == practice_id, group_students.c.student_id == student_id)
    ) is not None


@router.post("/practices", response_model=PracticeOut, status_code=201)
def create_practice(data: PracticeCreate, db: Session = Depends(get_db), user: User = Staff):
    p = Practice(title=data.title.strip(), description=data.description, created_by=user.id)
    p.activities = [Activity(title=a.title.strip(), lab_key=a.lab_key, max_score=a.max_score, position=i)
                    for i, a in enumerate(data.activities)]
    db.add(p)
    db.commit()
    return p


@router.get("/practices", response_model=list[PracticeOut])
def list_practices(active: Optional[bool] = True, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    stmt = select(Practice).options(selectinload(Practice.activities)).order_by(Practice.id)
    if user.role == Role.docente:
        stmt = stmt.where(Practice.created_by == user.id)
    elif user.role == Role.estudiante:
        stmt = (stmt.join(PracticeAssignment, PracticeAssignment.practice_id == Practice.id)
                .join(group_students, group_students.c.group_id == PracticeAssignment.group_id)
                .where(group_students.c.student_id == user.id).distinct())
    if active is not None:
        stmt = stmt.where(Practice.is_active == active)
    return db.scalars(stmt).all()


@router.get("/practices/{practice_id}", response_model=PracticeOut)
def get_practice(practice_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = _load_practice(db, practice_id)
    if user.role == Role.estudiante:
        if not _student_has_practice(db, user.id, p.id):
            raise HTTPException(404, "Práctica no encontrada")
    elif user.role == Role.docente and p.created_by != user.id:
        raise HTTPException(403, "No tienes acceso a esta práctica")
    return p


@router.patch("/practices/{practice_id}", response_model=PracticeOut)
def update_practice(practice_id: int, data: PracticeUpdate, db: Session = Depends(get_db), user: User = Staff):
    p = _load_practice(db, practice_id)
    _assert_owner(user, p)
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(p, k, v.strip() if k == "title" and v else v)
    db.commit()
    return p


# ---------------- asignaciones ----------------
@router.post("/practices/{practice_id}/assignments", response_model=AssignmentOut, status_code=201)
def assign_practice(practice_id: int, data: AssignmentCreate, db: Session = Depends(get_db), user: User = Staff):
    p = _load_practice(db, practice_id)
    _assert_owner(user, p)
    if not p.is_active:
        raise HTTPException(409, "La práctica está inactiva")
    group = get_group_or_404(db, data.group_id)
    assert_group_access(db, user, group)
    if not group.is_active:
        raise HTTPException(409, "El grupo está inactivo")
    a = PracticeAssignment(practice_id=p.id, group_id=group.id, period_id=group.period_id,
                           due_date=data.due_date, max_attempts=data.max_attempts)
    db.add(a)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "La práctica ya está asignada a ese grupo")
    return a


@router.get("/assignments", response_model=list[AssignmentOut])
def list_assignments(group_id: Optional[int] = None, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    stmt = (select(PracticeAssignment)
            .options(selectinload(PracticeAssignment.practice).selectinload(Practice.activities))
            .order_by(PracticeAssignment.id))
    if user.role == Role.docente:
        stmt = stmt.join(Group, Group.id == PracticeAssignment.group_id).where(Group.teacher_id == user.id)
    elif user.role == Role.estudiante:
        stmt = stmt.join(group_students, group_students.c.group_id == PracticeAssignment.group_id).where(
            group_students.c.student_id == user.id)
    if group_id:
        stmt = stmt.where(PracticeAssignment.group_id == group_id)
    return db.scalars(stmt).all()


@router.get("/assignments/{assignment_id}", response_model=AssignmentOut)
def get_assignment(assignment_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    a = db.get(PracticeAssignment, assignment_id)
    if a is None:
        raise HTTPException(404, "Asignación no encontrada")
    if user.role == Role.estudiante and not is_member(db, a.group_id, user.id):
        raise HTTPException(404, "Asignación no encontrada")
    if user.role != Role.estudiante:
        assert_group_access(db, user, a.group)
    return a
