import os
import shutil
import sqlite3
from datetime import datetime
from typing import List, Dict, Any, Optional

from app.database import DB_PATH, BASE_DIR

BACKUPS_DIR = os.path.join(BASE_DIR, "data", "backups")
os.makedirs(BACKUPS_DIR, exist_ok=True)


def create_backup(reason: str = "manual") -> Dict[str, Any]:
    """
    Crea una copia de seguridad en caliente (Online Backup) de pizzeria.db.
    Garantiza integridad transaccional mediante la API de respaldo de SQLite.
    """
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    clean_reason = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in reason)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    filename = f"backup_pizzeria_{timestamp}_{clean_reason}.db"
    dest_path = os.path.join(BACKUPS_DIR, filename)

    # Respaldo en caliente (Hot Backup)
    src_conn = sqlite3.connect(DB_PATH)
    try:
        dest_conn = sqlite3.connect(dest_path)
        try:
            with dest_conn:
                src_conn.backup(dest_conn, pages=20, sleep=0.01)
        finally:
            dest_conn.close()
    finally:
        src_conn.close()

    size_bytes = os.path.getsize(dest_path) if os.path.exists(dest_path) else 0
    size_kb = round(size_bytes / 1024, 2)

    # Rotación automática
    rotate_backups(max_keep=30)

    return {
        "success": True,
        "filename": filename,
        "file_path": dest_path,
        "size_kb": size_kb,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "reason": clean_reason
    }


def list_backups() -> List[Dict[str, Any]]:
    """Lista todas las copias de seguridad disponibles ordenadas de la más reciente a la más antigua."""
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    backups = []
    
    for f in os.listdir(BACKUPS_DIR):
        if f.endswith(".db"):
            fp = os.path.join(BACKUPS_DIR, f)
            try:
                st = os.stat(fp)
                size_kb = round(st.st_size / 1024, 2)
                dt = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                
                # Extraer motivo del nombre
                parts = f.replace("backup_pizzeria_", "").replace(".db", "").split("_", 2)
                reason = parts[2] if len(parts) >= 3 else "manual"
                
                backups.append({
                    "filename": f,
                    "file_path": fp,
                    "size_kb": size_kb,
                    "created_at": dt,
                    "reason": reason
                })
            except Exception as e:
                print(f"Aviso al leer respaldo {f}: {e}")
                
    backups.sort(key=lambda x: x["created_at"], reverse=True)
    return backups


def rotate_backups(max_keep: int = 30):
    """Mantiene solo los últimos `max_keep` respaldos en disco."""
    all_backups = list_backups()
    if len(all_backups) > max_keep:
        to_delete = all_backups[max_keep:]
        for b in to_delete:
            try:
                if os.path.exists(b["file_path"]):
                    os.remove(b["file_path"])
            except Exception as e:
                print(f"Aviso al eliminar respaldo antiguo {b['filename']}: {e}")


def restore_backup(backup_filename: str) -> bool:
    """
    Restaura la base de datos a partir de un archivo de respaldo específico.
    Genera un snapshot previo de seguridad antes de sobreescribir.
    """
    src_path = os.path.join(BACKUPS_DIR, backup_filename)
    if not os.path.exists(src_path):
        raise FileNotFoundError("El archivo de respaldo no existe")

    # 1. Validar integridad del archivo de respaldo
    test_conn = sqlite3.connect(src_path)
    try:
        cursor = test_conn.cursor()
        cursor.execute("PRAGMA integrity_check")
        row = cursor.fetchone()
        if not row or row[0] != "ok":
            raise ValueError("El archivo de respaldo está dañado o corrupto")
    finally:
        test_conn.close()

    # 2. Respaldo de seguridad previo
    create_backup(reason="pre_restauracion_seguridad")

    # 3. Restaurar en caliente
    src_conn = sqlite3.connect(src_path)
    try:
        dest_conn = sqlite3.connect(DB_PATH)
        try:
            with dest_conn:
                src_conn.backup(dest_conn, pages=20, sleep=0.01)
        finally:
            dest_conn.close()
    finally:
        src_conn.close()

    return True
