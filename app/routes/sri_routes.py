import os
import shutil
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from typing import Optional, Dict, Any

from app.database import query_one, query_all, execute_query
from app.services.sri_service import (
    SIGNATURES_DIR, XML_DIR,
    verify_p12_certificate,
    process_order_electronic_invoice,
    query_sri_authorization,
    get_sri_settings
)

sri_router = APIRouter(prefix="/api/sri", tags=["sri"])


class SRIConfigRequest(BaseModel):
    sri_enabled: Optional[str] = "0"
    sri_environment: Optional[str] = "1" # 1 = Pruebas, 2 = Producción
    sri_establishment: Optional[str] = "001"
    sri_emission_point: Optional[str] = "001"
    sri_sequential: Optional[str] = "100"
    sri_regime: Optional[str] = "GENERAL"
    sri_obligado_contabilidad: Optional[str] = "NO"
    sri_auto_emit: Optional[str] = "0"
    sri_signature_password: Optional[str] = ""


class SRIVerifyPasswordRequest(BaseModel):
    password: str


@sri_router.get("/config")
def get_config():
    settings = get_sri_settings()
    sig_filename = settings.get("sri_signature_filename", "")
    sig_path = os.path.join(SIGNATURES_DIR, sig_filename) if sig_filename else ""
    has_file = os.path.exists(sig_path) if sig_path else False

    return {
        "sri_enabled": settings.get("sri_enabled", "0"),
        "sri_environment": settings.get("sri_environment", "1"),
        "sri_establishment": settings.get("sri_establishment", "001"),
        "sri_emission_point": settings.get("sri_emission_point", "001"),
        "sri_sequential": settings.get("sri_sequential", "1"),
        "sri_regime": settings.get("sri_regime", "GENERAL"),
        "sri_obligado_contabilidad": settings.get("sri_obligado_contabilidad", "NO"),
        "sri_auto_emit": settings.get("sri_auto_emit", "0"),
        "sri_signature_filename": sig_filename,
        "has_signature_file": has_file,
        "has_signature_password": bool(settings.get("sri_signature_password", ""))
    }


@sri_router.post("/config")
def save_config(req: SRIConfigRequest):
    keys = {
        "sri_enabled": req.sri_enabled or "0",
        "sri_environment": req.sri_environment or "1",
        "sri_establishment": req.sri_establishment or "001",
        "sri_emission_point": req.sri_emission_point or "001",
        "sri_sequential": req.sri_sequential or "1",
        "sri_regime": req.sri_regime if req.sri_regime is not None else "GENERAL",
        "sri_obligado_contabilidad": req.sri_obligado_contabilidad or "NO",
        "sri_auto_emit": req.sri_auto_emit or "0"
    }
    if req.sri_signature_password is not None and req.sri_signature_password != "":
        from app.services.crypto_service import encrypt_value
        keys["sri_signature_password"] = encrypt_value(req.sri_signature_password.strip())

    keys["sri_sequential_series"] = str(keys["sri_establishment"]).zfill(3) + str(keys["sri_emission_point"]).zfill(3)

    for k, v in keys.items():
        execute_query("""
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (k, str(v)))

    return {"success": True, "message": "Configuración del SRI guardada exitosamente"}


@sri_router.post("/upload-signature")
async def upload_signature(file: UploadFile = File(...)):
    if not (file.filename.endswith(".p12") or file.filename.endswith(".pfx")):
        raise HTTPException(status_code=400, detail="Solo se permiten archivos de firma digital con extensión .p12 o .pfx")

    # Guardar archivo con nombre sanitizado
    safe_name = f"firma_sri_{int(os.times().system * 1000) % 100000}_{file.filename}"
    file_path = os.path.join(SIGNATURES_DIR, safe_name)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # Actualizar settings
    execute_query("""
        INSERT INTO settings (key, value) VALUES ('sri_signature_filename', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (safe_name,))

    return {
        "success": True,
        "filename": file.filename,
        "stored_name": safe_name,
        "message": "Archivo de firma cargado correctamente"
    }


@sri_router.post("/verify-signature")
def verify_signature(req: SRIVerifyPasswordRequest):
    settings = get_sri_settings()
    sig_filename = settings.get("sri_signature_filename", "")
    if not sig_filename:
        raise HTTPException(status_code=400, detail="Aún no se ha cargado ningún archivo .p12")

    sig_path = os.path.join(SIGNATURES_DIR, sig_filename)
    password = req.password.strip() or settings.get("sri_signature_password", "")

    result = verify_p12_certificate(sig_path, password)
    if result["valid"]:
        # Guardar contraseña comprobada cifrada
        from app.services.crypto_service import encrypt_value
        execute_query("""
            INSERT INTO settings (key, value) VALUES ('sri_signature_password', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (encrypt_value(password),))

    return result


@sri_router.post("/orders/{order_id}/emit")
def emit_invoice(order_id: int):
    order = query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    res = process_order_electronic_invoice(order_id)
    return res


@sri_router.get("/orders/{order_id}/status")
def check_order_sri_status(order_id: int):
    order = query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    access_key = order.get("sri_access_key")
    if not access_key:
        return {
            "order_id": order_id,
            "status": "NO_EMITIDO",
            "message": "Esta orden aún no ha generado comprobante electrónico SRI"
        }

    # Si aún no está autorizado, consultar en vivo al SRI (y completar XML, RIDE y correo si ya se autorizó)
    if order.get("sri_status") != "AUTORIZADO":
        try:
            from app.services.sri_service import check_existing_authorization
            if check_existing_authorization(order_id):
                order = query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
        except Exception as e:
            print(f"Aviso consultando autorización SRI de la orden {order_id}: {e}")

    return {
        "order_id": order_id,
        "invoice_type": order.get("invoice_type"),
        "sri_status": order.get("sri_status"),
        "sri_access_key": order.get("sri_access_key"),
        "sri_authorization_number": order.get("sri_authorization_number"),
        "sri_authorization_date": order.get("sri_authorization_date"),
        "sri_error_message": order.get("sri_error_message")
    }


@sri_router.get("/audit/duplicates")
def audit_duplicates(date_from: Optional[str] = None, date_to: Optional[str] = None, check_sri: bool = False):
    """Lista claves de acceso emitidas que no pertenecen a ninguna venta vigente (posibles facturas duplicadas)."""
    from app.services.sri_service import audit_duplicate_emissions
    return audit_duplicate_emissions(date_from, date_to, check_sri)


@sri_router.get("/orders/{order_id}/xml")
def download_order_xml(order_id: int):
    order = query_one("SELECT id, sri_xml_path, sri_access_key FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    xml_path = order.get("sri_xml_path") or ""
    filename = os.path.basename(xml_path) if xml_path else f"Factura_{order.get('sri_access_key') or order_id}.xml"
    if xml_path and os.path.exists(xml_path):
        return FileResponse(xml_path, media_type="application/xml", filename=filename)

    # Copia del XML autorizado guardada en la base de datos
    row = query_one("SELECT content FROM order_documents WHERE order_id = ? AND doc_type = 'XML_SRI'", (order_id,))
    if row and row.get("content"):
        return Response(content=bytes(row["content"]), media_type="application/xml",
                        headers={"Content-Disposition": f"attachment; filename={filename}"})
    raise HTTPException(status_code=404, detail="El archivo XML no existe para esta orden")
