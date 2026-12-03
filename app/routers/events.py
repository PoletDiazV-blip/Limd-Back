from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, teacher_student_ids
from ..models import Attempt, Event, EventType, LabKey, Role, User
from ..schemas import EventBatchIn, EventIn, EventOut

router = APIRouter(prefix="/events", tags=["eventos"])


def _build(db: Session, user: User, ev: EventIn, owned_attempts: dict[int, bool]) -> Event:
    if ev.attempt_id is not None:
        if ev.attempt_id not in owned_attempts:
            attempt = db.get(Attempt, ev.attempt_id)
            owned_attempts[ev.attempt_id] = attempt is not None and attempt.student_id == user.id
        if not owned_attempts[ev.attempt_id]:
            raise HTTPException(403, f"El intento {ev.attempt_id} no existe o no es tuyo")
    return Event(user_id=user.id, attempt_id=ev.attempt_id, lab_key=ev.lab_key,
                 event_type=ev.event_type, payload=ev.payload, occurred_at=ev.occurred_at)


@router.post("", response_model=EventOut, status_code=201)
def create_event(data: EventIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    e = _build(db, user, data, {})
    db.add(e)
    db.commit()
    return e


@router.post("/batch", response_model=list[EventOut], status_code=201)
def create_events(data: EventBatchIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cache: dict[int, bool] = {}
    events = [_build(db, user, ev, cache) for ev in data.events]
    db.add_all(events)
    db.commit()
    return events


@router.get("", response_model=list[EventOut])
def list_events(student_id: Optional[int] = None, attempt_id: Optional[int] = None,
                event_type: Optional[EventType] = None, lab_key: Optional[LabKey] = None,
                since: Optional[datetime] = None, until: Optional[datetime] = None,
                limit: int = 100, offset: int = 0, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    stmt = select(Event).order_by(Event.id.desc())
    if user.role == Role.estudiante:
        stmt = stmt.where(Event.user_id == user.id)
    elif user.role == Role.docente:
        stmt = stmt.where(Event.user_id.in_(teacher_student_ids(db, user.id)))
    if student_id:
        stmt = stmt.where(Event.user_id == student_id)
    if attempt_id:
        stmt = stmt.where(Event.attempt_id == attempt_id)
    if event_type:
        stmt = stmt.where(Event.event_type == event_type)
    if lab_key:
        stmt = stmt.where(Event.lab_key == lab_key)
    if since:
        stmt = stmt.where(Event.created_at >= since)
    if until:
        stmt = stmt.where(Event.created_at <= until)
    return db.scalars(stmt.limit(min(limit, 500)).offset(offset)).all()
