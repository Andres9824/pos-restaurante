from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel, EmailStr
from typing import Optional, Dict, Any

from app.database import query_one, query_all, execute_query
from app.services.email_service import (
    get_email_settings,
    test_smtp_connection,
    send_invoice_email
)

email_router = APIRouter(prefix="/api/email", tags=["email"])


class EmailConfigRequest(BaseModel):
    smtp_enabled: Optional[str] = "1"
    smtp_host: Optional[str] = "smtp.gmail.com"
    smtp_port: Optional[str] = "587"
    smtp_user: Optional[str] = ""
    smtp_password: Optional[str] = None
    smtp_from_name: Optional[str] = "Mi Restaurante"
    smtp_auto_send: Optional[str] = "1"


class EmailTestRequest(BaseModel):
    to_email: str
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_host: Optional[str] = "smtp.gmail.com"
    smtp_port: Optional[str] = "587"
    smtp_from_name: Optional[str] = None


class OrderEmailSendRequest(BaseModel):
    to_email: Optional[str] = None


@email_router.get("/config")
def get_config():
    settings = get_email_settings()
    has_pwd = bool(settings.get("smtp_password", "").strip())
    
    return {
        "smtp_enabled": settings.get("smtp_enabled", "1"),
        "smtp_host": settings.get("smtp_host", "smtp.gmail.com"),
        "smtp_port": settings.get("smtp_port", "587"),
        "smtp_user": settings.get("smtp_user", ""),
        "smtp_from_name": settings.get("smtp_from_name", "Mi Restaurante"),
        "smtp_auto_send": settings.get("smtp_auto_send", "1"),
        "has_password": has_pwd
    }


@email_router.post("/config")
def save_config(req: EmailConfigRequest):
    keys = {
        "smtp_enabled": req.smtp_enabled or "1",
        "smtp_host": req.smtp_host or "smtp.gmail.com",
        "smtp_port": req.smtp_port or "587",
        "smtp_user": (req.smtp_user or "").strip(),
        "smtp_from_name": req.smtp_from_name or "Mi Restaurante",
        "smtp_auto_send": req.smtp_auto_send or "1"
    }
    
    if req.smtp_password is not None and req.smtp_password.strip() != "":
        from app.services.crypto_service import encrypt_value
        keys["smtp_password"] = encrypt_value(req.smtp_password.strip())

    for k, v in keys.items():
        execute_query("""
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (k, str(v)))

    return {"success": True, "message": "Configuración de correo electrónico guardada exitosamente"}


@email_router.post("/test")
def send_test_email(req: EmailTestRequest):
    custom_settings = None
    if req.smtp_user and req.smtp_password:
        custom_settings = {
            "smtp_host": req.smtp_host or "smtp.gmail.com",
            "smtp_port": req.smtp_port or "587",
            "smtp_user": req.smtp_user.strip(),
            "smtp_password": req.smtp_password.strip(),
            "smtp_from_name": req.smtp_from_name or "Mi Restaurante"
        }
    
    res = test_smtp_connection(to_email=req.to_email.strip(), custom_settings=custom_settings)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Error al enviar correo de prueba"))
        
    # Guardar automáticamente credenciales válidas en la base de datos (cifrando la contraseña)
    if req.smtp_user and req.smtp_password:
        from app.services.crypto_service import encrypt_value
        execute_query("""
            INSERT INTO settings (key, value) VALUES ('smtp_password', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (encrypt_value(req.smtp_password.strip()),))
        execute_query("""
            INSERT INTO settings (key, value) VALUES ('smtp_user', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (req.smtp_user.strip(),))
        if req.smtp_from_name:
            execute_query("""
                INSERT INTO settings (key, value) VALUES ('smtp_from_name', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """, (req.smtp_from_name.strip(),))
            
    return res


@email_router.post("/orders/{order_id}/send")
def send_order_email(order_id: int, req: Optional[OrderEmailSendRequest] = None):
    to_email = req.to_email if req else None
    res = send_invoice_email(order_id=order_id, recipient_email=to_email)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error", "Error al enviar factura por correo"))
        
    return res
