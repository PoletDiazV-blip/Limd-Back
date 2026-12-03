import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .models import Group, Role, User, group_students
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def _unauth(detail="No autenticado"):
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise _unauth()
    try:
        payload = decode_token(creds.credentials)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise _unauth("Token inválido o expirado")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauth("Usuario inactivo o inexistente")
    return user


def require_roles(*roles: Role):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "No tienes permiso para esta operación")
        return user

    return checker


def is_member(db: Session, group_id: int, student_id: int) -> bool:
    return db.scalar(
        select(group_students.c.student_id).where(
            group_students.c.group_id == group_id,
            group_students.c.student_id == student_id,
        )
    ) is not None


def get_group_or_404(db: Session, group_id: int) -> Group:
    group = db.get(Group, group_id)
    if group is None:
        raise HTTPException(404, "Grupo no encontrado")
    return group


def assert_group_access(db: Session, user: User, group: Group, allow_student: bool = False):
    """Admin: todo. Docente: solo sus grupos. Estudiante: solo lectura si pertenece."""
    if user.role == Role.admin:
        return
    if user.role == Role.docente and group.teacher_id == user.id:
        return
    if allow_student and user.role == Role.estudiante and is_member(db, group.id, user.id):
        return
    raise HTTPException(403, "No tienes acceso a este grupo")


def teacher_student_ids(db: Session, teacher_id: int) -> list[int]:
    rows = db.scalars(
        select(group_students.c.student_id)
        .join(Group, Group.id == group_students.c.group_id)
        .where(Group.teacher_id == teacher_id)
        .distinct()
    ).all()
    return list(rows)
