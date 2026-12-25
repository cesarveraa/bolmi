from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from app.core.security import Principal, get_current_principal, require_roles
from fastapi import UploadFile, File
from pydantic import ValidationError
import csv
import io

from app.core.db import get_db
from app.core.passwords import get_password_hash
from app.models.models import Persona, Rol, Sindicato, Usuario, UsuarioSindicato
from app.schemas.users import (
    ChangePasswordRequest,
    ConductorCreateRequest,
    StaffCreateRequest,
    UserOut,
    UserUpdate,
)

router = APIRouter(prefix="/users", tags=["users"])

READ_ROLES = ["CONDUCTOR", "ADMIN_SINDICATO", "PRESIDENTE"]
ADMIN_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]
PRESIDENTE_ONLY = ["PRESIDENTE"]
WRITE_ROLES = ["ADMIN_SINDICATO", "PRESIDENTE"]


@router.get("/health")
def health():
    return {"status": "ok"}


def _membership_out(db: Session, us: UsuarioSindicato) -> dict:
    rol = db.query(Rol).filter(Rol.id == us.rol_id).first()
    sind = db.query(Sindicato).filter(Sindicato.id == us.sindicato_id).first()
    return {
        "id": us.id,
        "tipo": us.tipo,
        "rol_id": us.rol_id,
        "rol": rol.rol if rol else None,
        "sindicato_id": us.sindicato_id,
        "sindicato_nombre": sind.nombre if sind else None,
        "usuario_id": us.usuario_id,
    }


def _get_user_scoped(db: Session, principal: Principal, user_id: int) -> Usuario:
    """Admin can access any user linked to their sindicato. Conductores only self."""
    if principal.role not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    q = (
        db.query(Usuario)
        .options(joinedload(Usuario.persona))
        .filter(Usuario.id == user_id)
    )
    u = q.first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if principal.role in ADMIN_ROLES:
        # must be linked to principal sindicato
        link = (
            db.query(UsuarioSindicato)
            .filter(UsuarioSindicato.usuario_id == user_id, UsuarioSindicato.sindicato_id == principal.sindicato_id)
            .first()
        )
        if not link:
            raise HTTPException(status_code=403, detail="Usuario fuera de tu sindicato")
    else:
        if user_id != principal.user_id:
            raise HTTPException(status_code=403, detail="Forbidden")

    return u


@router.get("/me", response_model=UserOut)
def get_me(
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    if principal.role not in READ_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    u = (
        db.query(Usuario)
        .options(joinedload(Usuario.persona))
        .filter(Usuario.id == principal.user_id)
        .first()
    )
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    memberships = db.query(UsuarioSindicato).filter(UsuarioSindicato.usuario_id == u.id).all()
    out = UserOut.model_validate(u)
    out.memberships = [_membership_out(db, m) for m in memberships]
    return out


@router.get("", response_model=List[UserOut])
def list_users(
    q: Optional[str] = None,
    estado: Optional[str] = "ACTIVO",
    rol: Optional[str] = None,
    tipo: Optional[str] = None,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    if principal.role not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    # Users linked to my sindicato
    base = (
        db.query(Usuario)
        .join(UsuarioSindicato, UsuarioSindicato.usuario_id == Usuario.id)
        .options(joinedload(Usuario.persona))
        .filter(UsuarioSindicato.sindicato_id == principal.sindicato_id)
    )

    if estado:
        base = base.filter(Usuario.estado == estado)

    if q:
        qn = f"%{q.strip().lower()}%"
        base = base.filter(
            func.lower(Usuario.username).like(qn)
            | func.lower(Usuario.email).like(qn)
            | func.lower(Persona.ci).like(qn)
            | func.lower(Persona.nombre).like(qn)
            | func.lower(Persona.apellido).like(qn)
        )

    if tipo:
        base = base.filter(UsuarioSindicato.tipo == tipo)

    if rol:
        base = base.join(Rol, Rol.id == UsuarioSindicato.rol_id).filter(Rol.rol == rol)

    users = base.order_by(Usuario.id.asc()).distinct().all()

    out_list: List[UserOut] = []
    for u in users:
        memberships = (
            db.query(UsuarioSindicato)
            .filter(UsuarioSindicato.usuario_id == u.id, UsuarioSindicato.sindicato_id == principal.sindicato_id)
            .all()
        )
        out = UserOut.model_validate(u)
        out.memberships = [_membership_out(db, m) for m in memberships]
        out_list.append(out)

    return out_list


@router.get("/{user_id}", response_model=UserOut)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    u = _get_user_scoped(db, principal, user_id)
    memberships = db.query(UsuarioSindicato).filter(UsuarioSindicato.usuario_id == u.id).all()
    out = UserOut.model_validate(u)
    out.memberships = [_membership_out(db, m) for m in memberships]
    return out


@router.post(
    "/conductores",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(WRITE_ROLES))],
)
def create_conductor(
    payload: ConductorCreateRequest,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    # 1) sindicato_id: default desde el token
    sindicato_id = payload.sindicato_id or principal.sindicato_id

    # (si quieres bloquear que un admin cree para otro sindicato, fuerza esto SIEMPRE)
    # sindicato_id = principal.sindicato_id

    sindicato = db.query(Sindicato).filter(Sindicato.id == sindicato_id).first()
    if not sindicato:
        raise HTTPException(status_code=400, detail="Sindicato no encontrado")

    # 2) rol_id: default al rol CONDUCTOR
    rol_id = payload.rol_id
    if rol_id is None:
        rol_conductor = db.query(Rol).filter(Rol.rol == "CONDUCTOR", Rol.estado == "ACTIVO").first()
        if not rol_conductor:
            raise HTTPException(status_code=500, detail="Rol CONDUCTOR no existe o está inactivo")
        rol_id = int(rol_conductor.id)
    else:
        rol = db.query(Rol).filter(Rol.id == rol_id, Rol.estado == "ACTIVO").first()
        if not rol:
            raise HTTPException(status_code=400, detail="Rol no encontrado o inactivo")
        if rol.rol != "CONDUCTOR":
            raise HTTPException(status_code=400, detail="Este endpoint solo permite crear CONDUCTOR")

    # 3) Unicidad
    email_norm = payload.email.strip().lower()
    username_norm = payload.username.strip()

    if db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first():
        raise HTTPException(status_code=409, detail="El email ya está en uso")
    if db.query(Usuario).filter(Usuario.username == username_norm).first():
        raise HTTPException(status_code=409, detail="El username ya está en uso")

    ci_norm = payload.persona.ci.strip()
    if db.query(Persona).filter(Persona.ci == ci_norm).first():
        raise HTTPException(status_code=409, detail="El CI ya está registrado")

    if payload.persona.telefono:
        telefono_norm = payload.persona.telefono.strip()
        if db.query(Persona).filter(Persona.telefono == telefono_norm).first():
            raise HTTPException(status_code=409, detail="El número de celular ya está registrado")

    # 4) Crear Persona
    persona = Persona(
        ci=ci_norm,
        nombre=payload.persona.nombre,
        apellido=payload.persona.apellido,
        zona=payload.persona.zona,
        telefono=payload.persona.telefono,
        direccion=payload.persona.direccion,
        sexo=payload.persona.sexo,
        departamento=payload.persona.departamento,
        nacionalidad=payload.persona.nacionalidad,
        fecha_nacimiento=payload.persona.fecha_nacimiento,
        estado="ACTIVO",
    )
    db.add(persona)
    db.flush()

    # 5) Crear Usuario
    user = Usuario(
        username=username_norm,
        email=email_norm,
        password_hash=get_password_hash(payload.password),
        estado="ACTIVO",
        persona_id=persona.id,
    )
    db.add(user)
    db.flush()

    # 6) Vincular a sindicato como CONDUCTOR
    us = UsuarioSindicato(
        tipo="CONDUCTOR",
        rol_id=rol_id,
        sindicato_id=sindicato_id,
        usuario_id=user.id,
    )
    db.add(us)

    db.commit()
    db.refresh(user)
    return user


@router.post("/staff", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_staff(
    payload: StaffCreateRequest,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    # Solo PRESIDENTE puede crear staff por seguridad
    if principal.role not in PRESIDENTE_ONLY:
        raise HTTPException(status_code=403, detail="Insufficient role")

    target_sindicato_id = payload.sindicato_id or principal.sindicato_id
    if target_sindicato_id != principal.sindicato_id:
        raise HTTPException(status_code=400, detail="No puedes crear usuarios en otro sindicato")

    rol_row = db.query(Rol).filter(Rol.id == payload.rol_id, Rol.estado == "ACTIVO").first()
    if not rol_row or rol_row.rol not in {"ADMIN_SINDICATO", "PRESIDENTE"}:
        raise HTTPException(status_code=400, detail="rol_id inválido (debe ser ADMIN_SINDICATO o PRESIDENTE)")

    email_norm = payload.email.strip().lower()
    username_norm = payload.username.strip()

    if db.query(Usuario).filter(func.lower(Usuario.email) == email_norm).first():
        raise HTTPException(status_code=409, detail="El email ya está en uso")
    if db.query(Usuario).filter(Usuario.username == username_norm).first():
        raise HTTPException(status_code=409, detail="El username ya está en uso")

    ci_norm = payload.persona.ci.strip() if payload.persona.ci else None
    if ci_norm and db.query(Persona).filter(Persona.ci == ci_norm).first():
        raise HTTPException(status_code=409, detail="El CI ya está registrado")

    if payload.persona.telefono:
        telefono_norm = payload.persona.telefono.strip()
        if db.query(Persona).filter(Persona.telefono == telefono_norm).first():
            raise HTTPException(status_code=409, detail="El número de celular ya está registrado")

    persona = Persona(
        ci=ci_norm,
        nombre=payload.persona.nombre,
        apellido=payload.persona.apellido,
        zona=payload.persona.zona,
        telefono=payload.persona.telefono,
        direccion=payload.persona.direccion,
        sexo=payload.persona.sexo,
        departamento=payload.persona.departamento,
        nacionalidad=payload.persona.nacionalidad,
        fecha_nacimiento=payload.persona.fecha_nacimiento,
        estado=payload.persona.estado or "ACTIVO",
    )
    db.add(persona)
    db.flush()

    user = Usuario(
        username=username_norm,
        email=email_norm,
        password_hash=get_password_hash(payload.password),
        estado=payload.estado or "ACTIVO",
        persona_id=persona.id,
    )
    db.add(user)
    db.flush()

    link = UsuarioSindicato(
        tipo=payload.tipo or "ADMIN",
        rol_id=rol_row.id,
        sindicato_id=target_sindicato_id,
        usuario_id=user.id,
    )
    db.add(link)

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicto al crear staff") from e

    u = db.query(Usuario).options(joinedload(Usuario.persona)).filter(Usuario.id == user.id).first()
    memberships = db.query(UsuarioSindicato).filter(UsuarioSindicato.usuario_id == user.id).all()
    out = UserOut.model_validate(u)
    out.memberships = [_membership_out(db, m) for m in memberships]
    return out


@router.put("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    u = _get_user_scoped(db, principal, user_id)

    # conductor can only edit persona fields
    if principal.role not in ADMIN_ROLES and principal.user_id == user_id:
        if payload.username is not None or payload.email is not None or payload.estado is not None:
            raise HTTPException(status_code=403, detail="Solo puedes actualizar datos personales")

    if payload.username is not None:
        u.username = payload.username.strip()
    if payload.email is not None:
        u.email = payload.email.strip().lower()
    if payload.estado is not None:
        u.estado = payload.estado

    if payload.persona is not None:
        p = u.persona
        if payload.persona.ci is not None:
            p.ci = payload.persona.ci.strip()
        if payload.persona.nombre is not None:
            p.nombre = payload.persona.nombre
        if payload.persona.apellido is not None:
            p.apellido = payload.persona.apellido
        if payload.persona.zona is not None:
            p.zona = payload.persona.zona
        if payload.persona.telefono is not None:
            p.telefono = payload.persona.telefono
        if payload.persona.direccion is not None:
            p.direccion = payload.persona.direccion
        if payload.persona.sexo is not None:
            p.sexo = payload.persona.sexo
        if payload.persona.departamento is not None:
            p.departamento = payload.persona.departamento
        if payload.persona.nacionalidad is not None:
            p.nacionalidad = payload.persona.nacionalidad
        if payload.persona.fecha_nacimiento is not None:
            p.fecha_nacimiento = payload.persona.fecha_nacimiento
        if payload.persona.estado is not None:
            p.estado = payload.persona.estado

    # Update Rol ID if requested and caller is ADMIN
    if payload.rol_id is not None:
        if principal.role not in ADMIN_ROLES:
             raise HTTPException(status_code=403, detail="No tienes permisos para cambiar roles")
        
        target_sindicato = principal.sindicato_id
        target_us = db.query(UsuarioSindicato).filter(
            UsuarioSindicato.usuario_id == u.id,
            UsuarioSindicato.sindicato_id == target_sindicato
        ).first()

        if not target_us:
            raise HTTPException(status_code=400, detail="Usuario no pertenece a tu sindicato")
        
        rol = db.query(Rol).filter(Rol.id == payload.rol_id, Rol.estado == "ACTIVO").first()
        if not rol:
            raise HTTPException(status_code=400, detail="Rol no encontrado o inactivo")
        
        target_us.rol_id = rol.id

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail="Conflicto al actualizar usuario") from e

    u = db.query(Usuario).options(joinedload(Usuario.persona)).filter(Usuario.id == u.id).first()
    memberships = db.query(UsuarioSindicato).filter(UsuarioSindicato.usuario_id == u.id).all()
    out = UserOut.model_validate(u)
    out.memberships = [_membership_out(db, m) for m in memberships]
    return out


@router.put("/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    user_id: int,
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    u = _get_user_scoped(db, principal, user_id)

    # self or admins; already scoped
    u.password_hash = get_password_hash(payload.new_password)
    db.commit()
    return None


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    hard: bool = False,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    if principal.role not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient role")

    u = _get_user_scoped(db, principal, user_id)

    if hard:
        # remove links first
        db.query(UsuarioSindicato).filter(UsuarioSindicato.usuario_id == u.id).delete()
        db.delete(u)
    else:
        u.estado = "INACTIVO"

    db.commit()
    return None

@router.post(
    "/conductores/bulk",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(WRITE_ROLES))],
)
def create_conductores_bulk(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
):
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="El archivo debe ser un CSV")
    
    contents = file.file.read()
    try:
        decoded_content = contents.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="El archivo no está en formato UTF-8 válido")

    reader = csv.DictReader(io.StringIO(decoded_content))
    expected_headers = {
        "username",
        "email",
        "password",
        "ci",
        "nombre",
        "apellido",
        "telefono",
        "direccion",
        "zona",
        "sexo",
        "departamento",
        "nacionalidad",
    }
    if not expected_headers.issubset(set(reader.fieldnames or [])):
        raise HTTPException(status_code=400, detail=f"Faltan columnas requeridas. Mínimo: {', '.join(expected_headers)}")

    rol_conductor = db.query(Rol).filter(Rol.rol == "CONDUCTOR", Rol.estado == "ACTIVO").first()
    if not rol_conductor:
        raise HTTPException(status_code=500, detail="Rol CONDUCTOR no existe")
    default_rol_id = int(rol_conductor.id)

    line_number = 1
    created_count = 0
    errors = []

    for row in reader:
        line_number += 1
        try:
            payload = ConductorCreateRequest(
                username=row.get("username", "").strip(),
                email=row.get("email", "").strip().lower(),
                password=row.get("password", "").strip(),
                rol_id=int(row["rol_id"]) if row.get("rol_id", "").strip() else None,
                sindicato_id=int(row["sindicato_id"]) if row.get("sindicato_id", "").strip() else None,
                persona={
                    "ci": row.get("ci", "").strip(),
                    "nombre": row.get("nombre", "").strip(),
                    "apellido": row.get("apellido", "").strip(),
                    "telefono": row.get("telefono", "").strip(),
                    "direccion": row.get("direccion", "").strip(),
                    "zona": row.get("zona", "").strip(),
                    "sexo": row.get("sexo", "").strip(),
                    "departamento": row.get("departamento", "").strip(),
                    "nacionalidad": row.get("nacionalidad", "").strip(),
                    "fecha_nacimiento": row.get("fecha_nacimiento", "").strip() or None,
                },
            )
        except (ValueError, ValidationError) as exc:
            if isinstance(exc, ValidationError):
                detail = "; ".join(
                    f"{'.'.join(map(str, err.get('loc', [])))}: {err.get('msg')}"
                    for err in exc.errors()
                )
            else:
                detail = str(exc)
            errors.append(f"Línea {line_number}: {detail}")
            continue

        username = payload.username.strip()
        email = payload.email.strip().lower()
        password = payload.password
        ci = payload.persona.ci
        telefono = payload.persona.telefono
        target_sindicato_id = payload.sindicato_id or principal.sindicato_id

        # Validations
        if db.query(Usuario).filter(func.lower(Usuario.email) == email).first():
            errors.append(f"Línea {line_number}: Email {email} ya en uso")
            continue
        if db.query(Usuario).filter(Usuario.username == username).first():
            errors.append(f"Línea {line_number}: Username {username} ya en uso")
            continue
        if db.query(Persona).filter(Persona.ci == ci).first():
            errors.append(f"Línea {line_number}: CI {ci} ya registrado")
            continue
        if telefono and db.query(Persona).filter(Persona.telefono == telefono).first():
            errors.append(f"Línea {line_number}: Número de celular {telefono} ya registrado")
            continue

        try:
            persona = Persona(
                ci=ci,
                nombre=payload.persona.nombre,
                apellido=payload.persona.apellido,
                telefono=telefono if telefono else None,
                zona=payload.persona.zona,
                direccion=payload.persona.direccion,
                sexo=payload.persona.sexo,
                departamento=payload.persona.departamento,
                nacionalidad=payload.persona.nacionalidad,
                fecha_nacimiento=payload.persona.fecha_nacimiento,
                estado="ACTIVO",
            )
            db.add(persona)
            db.flush()

            user = Usuario(
                username=username,
                email=email,
                password_hash=get_password_hash(password),
                estado="ACTIVO",
                persona_id=persona.id,
            )
            db.add(user)
            db.flush()

            rol_id = payload.rol_id or default_rol_id

            us = UsuarioSindicato(
                tipo="CONDUCTOR",
                rol_id=rol_id,
                sindicato_id=target_sindicato_id,
                usuario_id=user.id,
            )
            db.add(us)
            
            # Flush after every row so queries above see the created items during iteration
            db.flush()
            created_count += 1
        except Exception as e:
            db.rollback()
            errors.append(f"Línea {line_number}: Error interno guardando registro ({str(e)})")

    if errors and created_count == 0:
        db.rollback()
        return {"success": False, "created": 0, "errors": errors}
    elif errors:
        # Partial success (some saved, some failed). We commit the good ones.
        db.commit()
        return {"success": True, "created": created_count, "errors": errors, "message": "Proceso completado parcialmente."}
    else:
        db.commit()
        return {"success": True, "created": created_count, "errors": [], "message": "Todos los conductores insertados correctamente."}
