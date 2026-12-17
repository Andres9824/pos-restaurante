import os
import threading
import time
from fastapi import APIRouter, HTTPException
from typing import Dict, Any
from app.database import query_all, execute_query, get_db

router = APIRouter(prefix="/api/settings", tags=["settings"])

SENSITIVE_SETTINGS_KEYS = {"admin_pin", "sri_signature_password", "smtp_password"}

@router.get("")
def get_settings():
    rows = query_all("SELECT key, value FROM settings")
    public_settings = {}
    for r in rows:
        k = r["key"]
        if k in SENSITIVE_SETTINGS_KEYS:
            continue
        public_settings[k] = r["value"]
    return public_settings

@router.post("")
def update_settings(settings: Dict[str, Any]):
    from app.services.crypto_service import encrypt_value
    with get_db() as conn:
        cursor = conn.cursor()
        for key, val in settings.items():
            if key == "admin_pin":
                # El PIN de administrador solo debe actualizarse mediante /api/auth/change-admin-pin
                continue
            str_val = str(val)
            if key in {"sri_signature_password", "smtp_password"} and str_val and not str_val.startswith("enc:"):
                str_val = encrypt_value(str_val)
            cursor.execute("""
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """, (key, str_val))
    return {"status": "ok"}

from fastapi.responses import FileResponse
from pydantic import BaseModel
from app.services.backup_service import create_backup, list_backups, restore_backup, BACKUPS_DIR


class RestoreBackupRequest(BaseModel):
    filename: str
    admin_pin: str


@router.get("/backups")
def get_backups_list():
    """Retorna la lista de respaldos disponibles."""
    return list_backups()


@router.post("/backups/create")
def create_manual_backup():
    """Genera un respaldo manual inmediato de la base de datos."""
    res = create_backup(reason="manual_usuario")
    return res


@router.get("/backups/download/{filename}")
def download_backup_file(filename: str):
    """Descarga un archivo de respaldo específico."""
    safe_name = os.path.basename(filename)
    file_path = os.path.join(BACKUPS_DIR, safe_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Archivo de respaldo no encontrado")

    return FileResponse(
        file_path,
        media_type="application/x-sqlite3",
        filename=safe_name
    )


@router.post("/backups/restore")
def restore_backup_endpoint(req: RestoreBackupRequest):
    """Restaura la base de datos a partir de un respaldo, validando el PIN de administrador."""
    from app.services.crypto_service import decrypt_value
    from app.database import query_one

    # 1. Validar PIN
    pin_row = query_one("SELECT value FROM settings WHERE key = 'admin_pin'")
    stored_pin = decrypt_value(pin_row["value"]) if pin_row and pin_row["value"] else "1234"
    if req.admin_pin.strip() != stored_pin:
        raise HTTPException(status_code=401, detail="PIN de Administrador incorrecto para restaurar datos")

    safe_name = os.path.basename(req.filename)
    try:
        restore_backup(safe_name)
        return {"success": True, "message": f"Base de datos restaurada exitosamente desde {safe_name}"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/shutdown")
def shutdown_system():
    """Apaga el servidor local de forma limpia generando un snapshot final."""
    try:
        create_backup(reason="apagado_sistema")
    except Exception:
        pass

    def kill():
        time.sleep(0.5)
        os._exit(0)

    threading.Thread(target=kill, daemon=True).start()
    return {"message": "Sistema apagado correctamente."}

