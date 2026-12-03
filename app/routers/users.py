from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_roles
from ..models import Role, User
from ..schemas import UserCreate, UserOut, UserUpdate
from ..security import hash_password

router = APIRouter(prefix="/users", tags=["usuarios"])
AdminOnly = Depends(require_roles(Role.admin))


@router.post("", response_model=UserOut, status_code=201)
def create_user(data: UserCreate, db: Session = Depends(get_db), _: User = AdminOnly):
    email = data.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "Ya existe un usuario con ese correo")
    user = User(email=email, full_name=data.full_name.strip(),
                password_hash=hash_password(data.password), role=data.role)
    db.add(user)
    db.commit()
    return user


@router.get("", response_model=list[UserOut])
def list_users(role: Optional[Role] = None, active: Optional[bool] = None,
               q: Optional[str] = None, limit: int = 100, offset: int = 0,
               db: Session = Depends(get_db), _: User = AdminOnly):
    stmt = select(User).order_by(User.id)
    if role:
        stmt = stmt.where(User.role == role)
    if active is not None:
        stmt = stmt.where(User.is_active == active)
    if q:
        like = f"%{q.lower()}%"
        from sqlalchemy import func
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(User.full_name).like(like)))
    return db.scalars(stmt.limit(min(limit, 500)).offset(offset)).all()


def _get(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Usuario no encontrado")
    return user


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: Session = Depends(get_db), _: User = AdminOnly):
    return _get(db, user_id)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, data: UserUpdate, db: Session = Depends(get_db),
                admin: User = AdminOnly):
    user = _get(db, user_id)
    if user.id == admin.id and (data.is_active is False or (data.role and data.role != Role.admin)):
        raise HTTPException(409, "No puedes desactivarte ni quitarte el rol de administrador")
    if data.full_name is not None:
        user.full_name = data.full_name.strip()
    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
    if data.password is not None:
        user.password_hash = hash_password(data.password)
    db.commit()
    return user


@router.delete("/{user_id}", status_code=204)
def deactivate_user(user_id: int, db: Session = Depends(get_db), admin: User = AdminOnly):
    """Baja lógica: el usuario conserva su historial pero ya no puede iniciar sesión."""
    user = _get(db, user_id)
    if user.id == admin.id:
        raise HTTPException(409, "No puedes darte de baja a ti mismo")
    user.is_active = False
    db.commit()
    return Response(status_code=204)
