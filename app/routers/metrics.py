from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..deps import assert_group_access, get_current_user, get_group_or_404, require_roles, teacher_student_ids
from ..models import (Attempt, AttemptStatus, Event, EventType, Group, Practice, PracticeAssignment,
                      Role, User, group_students)
from ..schemas import (AssignmentRow, AttemptStats, GroupMetrics, LabStats, StudentMetrics, StudentRow)

router = APIRouter(prefix="/metrics", tags=["metricas"])


def _avg(values, nd=1):
    return round(sum(values) / len(values), nd) if values else None


def _pct(num, den):
    return round(num / den * 100, 1) if den else None


def _stats(attempts: list[Attempt]) -> AttemptStats:
    sub = [a for a in attempts if a.status == AttemptStatus.enviado]
    pcts = [a.score / a.max_score * 100 for a in sub if a.score is not None and a.max_score]
    times = [a.duration_seconds for a in sub if a.duration_seconds is not None]
    return AttemptStats(
        attempts_total=len(attempts), submitted=len(sub), in_progress=len(attempts) - len(sub),
        avg_score_pct=_avg(pcts), success_rate_pct=_pct(sum(1 for a in sub if a.success), len(sub)),
        total_errors=sum(a.errors for a in sub), total_time_seconds=sum(times), avg_time_seconds=_avg(times))


def _by_lab(attempts: list[Attempt], lab_of: dict) -> list[LabStats]:
    buckets = defaultdict(list)
    for a in attempts:
        buckets[lab_of[a.activity_id]].append(a)
    rows = []
    for lab, items in buckets.items():
        st = _stats(items)
        rows.append(LabStats(lab_key=lab, attempts=st.attempts_total, submitted=st.submitted,
                             avg_score_pct=st.avg_score_pct))
    return sorted(rows, key=lambda r: r.lab_key.value)


def _done(attempts):
    return {(a.student_id, a.assignment_id, a.activity_id) for a in attempts if a.status == AttemptStatus.enviado}


def _load_assignments(db: Session, stmt):
    return db.scalars(stmt.options(
        selectinload(PracticeAssignment.practice).selectinload(Practice.activities))).all()


@router.get("/students/{student_id}", response_model=StudentMetrics)
def student_metrics(student_id: int, group_id: Optional[int] = None, period_id: Optional[int] = None,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    student = db.get(User, student_id)
    if student is None or student.role != Role.estudiante:
        raise HTTPException(404, "Estudiante no encontrado")
    if user.role == Role.estudiante and user.id != student_id:
        raise HTTPException(403, "Solo puedes consultar tus propias métricas")
    if user.role == Role.docente and student_id not in teacher_student_ids(db, user.id):
        raise HTTPException(403, "El estudiante no pertenece a tus grupos")

    stmt = (select(PracticeAssignment)
            .join(group_students, group_students.c.group_id == PracticeAssignment.group_id)
            .where(group_students.c.student_id == student_id))
    if user.role == Role.docente:  # el docente solo ve lo ocurrido en sus grupos
        stmt = stmt.join(Group, Group.id == PracticeAssignment.group_id).where(Group.teacher_id == user.id)
    if group_id:
        stmt = stmt.where(PracticeAssignment.group_id == group_id)
    if period_id:
        stmt = stmt.where(PracticeAssignment.period_id == period_id)
    assignments = _load_assignments(db, stmt)
    ids = [a.id for a in assignments]

    attempts = db.scalars(select(Attempt).where(Attempt.student_id == student_id,
                                                Attempt.assignment_id.in_(ids))).all()
    lab_of = {act.id: act.lab_key for a in assignments for act in a.practice.activities}
    expected = {(student_id, a.id, act.id) for a in assignments for act in a.practice.activities}
    done = _done(attempts) & expected

    attempt_ids = [a.id for a in attempts]
    by_type = dict(db.execute(select(Event.event_type, func.count()).where(
        Event.attempt_id.in_(attempt_ids)).group_by(Event.event_type)).all())
    accesos = db.scalar(select(func.count()).select_from(Event).where(
        Event.user_id == student_id, Event.event_type == EventType.acceso)) or 0
    last = db.scalar(select(func.max(Event.created_at)).where(Event.user_id == student_id))

    return StudentMetrics(
        student_id=student.id, full_name=student.full_name, stats=_stats(attempts),
        progress_pct=_pct(len(done), len(expected)), activities_completed=len(done),
        activities_expected=len(expected), accesos=accesos, last_activity_at=last,
        events_by_type={k.value: v for k, v in by_type.items()}, by_lab=_by_lab(attempts, lab_of))


@router.get("/groups/{group_id}", response_model=GroupMetrics)
def group_metrics(group_id: int, db: Session = Depends(get_db),
                  user: User = Depends(require_roles(Role.admin, Role.docente))):
    group = get_group_or_404(db, group_id)
    assert_group_access(db, user, group)

    students = sorted((s for s in group.students if s.is_active), key=lambda s: s.full_name)
    sids = [s.id for s in students]
    assignments = _load_assignments(db, select(PracticeAssignment).where(PracticeAssignment.group_id == group.id))
    aids = [a.id for a in assignments]
    attempts = db.scalars(select(Attempt).where(Attempt.assignment_id.in_(aids),
                                                Attempt.student_id.in_(sids))).all()

    lab_of = {act.id: act.lab_key for a in assignments for act in a.practice.activities}
    acts_per_asg = {a.id: [act.id for act in a.practice.activities] for a in assignments}
    done = _done(attempts)

    def expected_for(student_ids, asg_ids):
        return {(s, aid, act) for s in student_ids for aid in asg_ids for act in acts_per_asg[aid]}

    rows = []
    for s in students:
        mine = [a for a in attempts if a.student_id == s.id]
        exp = expected_for([s.id], aids)
        rows.append(StudentRow(student_id=s.id, full_name=s.full_name, stats=_stats(mine),
                               progress_pct=_pct(len(done & exp), len(exp))))

    by_asg = []
    for a in assignments:
        mine = [x for x in attempts if x.assignment_id == a.id]
        exp = expected_for(sids, [a.id])
        by_asg.append(AssignmentRow(assignment_id=a.id, practice_title=a.practice.title, due_date=a.due_date,
                                    completion_pct=_pct(len(done & exp), len(exp)),
                                    avg_score_pct=_stats(mine).avg_score_pct))

    exp_all = expected_for(sids, aids)
    return GroupMetrics(
        group_id=group.id, group_name=group.name, students_count=len(students), stats=_stats(attempts),
        avg_attempts_per_student=round(len(attempts) / len(students), 2) if students else None,
        progress_pct=_pct(len(done & exp_all), len(exp_all)), students=rows,
        by_lab=_by_lab(attempts, lab_of), by_assignment=by_asg)
