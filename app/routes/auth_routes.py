import hashlib
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from app.database import query_one, query_all, execute_query

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])

class LoginRequest(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    pin: Optional[str] = None

def hash_pwd(pwd: str) -> str:
    return hashlib.sha256(pwd.encode('utf-8')).hexdigest()

@auth_router.post("/login")
def login(req: LoginRequest):
    user = None
    
    # 1. Login por PIN rápido
    if req.pin:
        if req.username:
            user = query_one("""
                SELECT id, username, full_name, role, is_active
                FROM users
                WHERE pin = ? AND LOWER(username) = LOWER(?) AND is_active = 1
            """, (req.pin.strip(), req.username.strip()))
        else:
            user = query_one("""
                SELECT id, username, full_name, role, is_active
                FROM users
                WHERE pin = ? AND is_active = 1
            """, (req.pin.strip(),))
    
    # 2. Login por usuario y contraseña
    elif req.username and req.password:
        pwd_hash = hash_pwd(req.password.strip())
        user = query_one("""
            SELECT id, username, full_name, role, is_active
            FROM users
            WHERE (LOWER(username) = LOWER(?) OR pin = ?) AND (password_hash = ? OR pin = ?) AND is_active = 1
        """, (req.username.strip(), req.username.strip(), pwd_hash, req.password.strip()))

    if not user:
        raise HTTPException(status_code=401, detail="Credenciales o PIN incorrecto")

    return {
        "success": True,
        "message": f"Bienvenido, {user['full_name']}",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role": user["role"]
        }
    }

class VerifyAdminPinRequest(BaseModel):
    pin: str


class ChangeAdminPinRequest(BaseModel):
    current_pin: str
    new_pin: str


@auth_router.post("/verify-admin-pin")
def verify_admin_pin(req: VerifyAdminPinRequest):
    from app.services.crypto_service import decrypt_value
    row = query_one("SELECT value FROM settings WHERE key = 'admin_pin'")
    stored_pin = decrypt_value(row["value"]) if row and row["value"] else "1234"
    
    if req.pin.strip() != stored_pin:
        raise HTTPException(status_code=401, detail="PIN de Administrador incorrecto")
        
    return {"success": True, "message": "Acceso concedido"}


@auth_router.post("/change-admin-pin")
def change_admin_pin(req: ChangeAdminPinRequest):
    from app.services.crypto_service import encrypt_value, decrypt_value
    current = req.current_pin.strip()
    new_p = req.new_pin.strip()
    
    if len(new_p) < 4 or len(new_p) > 8:
        raise HTTPException(status_code=400, detail="El nuevo PIN debe tener entre 4 y 8 dígitos")

    row = query_one("SELECT value FROM settings WHERE key = 'admin_pin'")
    stored_pin = decrypt_value(row["value"]) if row and row["value"] else "1234"
    
    if current != stored_pin:
        raise HTTPException(status_code=401, detail="El PIN actual no es correcto")
        
    encrypted_new_pin = encrypt_value(new_p)
    execute_query("""
        INSERT INTO settings (key, value) VALUES ('admin_pin', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (encrypted_new_pin,))

    # Sincronizar tabla users para el login del sistema
    pwd_hash = hash_pwd(new_p)
    execute_query("""
        UPDATE users SET pin = ?, password_hash = ? WHERE username = 'admin'
    """, (new_p, pwd_hash))
    
    return {"success": True, "message": "PIN de Administrador actualizado exitosamente"}


class ChangeCashierPinRequest(BaseModel):
    new_pin: str
    admin_pin: Optional[str] = None


@auth_router.post("/change-cashier-pin")
def change_cashier_pin(req: ChangeCashierPinRequest):
    new_p = req.new_pin.strip()
    
    if len(new_p) < 4 or len(new_p) > 8 or not new_p.isdigit():
        raise HTTPException(status_code=400, detail="El PIN de cajero debe tener entre 4 y 8 dígitos numéricos")

    if req.admin_pin:
        from app.services.crypto_service import decrypt_value
        row = query_one("SELECT value FROM settings WHERE key = 'admin_pin'")
        stored_pin = decrypt_value(row["value"]) if row and row["value"] else "1234"
        if req.admin_pin.strip() != stored_pin:
            raise HTTPException(status_code=401, detail="PIN de Administrador incorrecto")

    pwd_hash = hash_pwd(new_p)
    execute_query("""
        UPDATE users SET pin = ?, password_hash = ? WHERE username = 'cajero'
    """, (new_p, pwd_hash))
    
    return {"success": True, "message": "PIN de Cajero actualizado exitosamente"}


@auth_router.get("/pin-status")
def get_pin_status():
    return {"is_protected": True}


@auth_router.get("/users")
def get_active_users():
    return query_all("""
        SELECT id, username, full_name, role
        FROM users
        WHERE is_active = 1
        ORDER BY id ASC
    """)
