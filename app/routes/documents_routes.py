import os
from datetime import datetime
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, Response
from typing import Optional
from app.database import query_one, query_all
from app.services.pdf_generator import generate_order_documents, generate_sales_receipt_pdf, generate_kitchen_ticket_pdf, generate_ride_pdf

documents_router = APIRouter(prefix="/api/documents", tags=["documents"])


def _valid_date(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    try:
        return datetime.strptime(value.strip()[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Fecha inválida: {value}")


@documents_router.get("")
def list_documents(
    doc_type: Optional[str] = None,
    order_id: Optional[int] = None,
    search: Optional[str] = None,
    sri_pending: bool = False,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = Query(50, ge=1, le=1000)
):
    # El contenido binario (BLOB) no se lista: solo metadatos
    query = """
        SELECT d.id, d.order_id, d.doc_type, d.filename, d.file_path, d.file_size, d.created_at,
               o.order_number, o.order_type, o.table_number, o.total, o.payment_method,
               o.invoice_type, o.customer_name, o.customer_identification, o.customer_email,
               o.sri_status, o.sri_access_key, o.sri_authorization_number, o.sri_authorization_date,
               o.sri_error_message, o.created_at as order_created_at,
               (SELECT r.id FROM order_documents r WHERE r.order_id = o.id AND r.doc_type = 'RIDE') as ride_doc_id
        FROM order_documents d
        JOIN orders o ON d.order_id = o.id
        WHERE 1=1
    """
    params = []

    if doc_type:
        query += " AND d.doc_type = ?"
        params.append(doc_type.upper())
    else:
        query += " AND d.doc_type IN ('VENTA', 'COMANDA')"

    if order_id:
        query += " AND d.order_id = ?"
        params.append(order_id)

    if sri_pending:
        # Comprobantes de venta que el SRI aún no autoriza (para revisarlos y reenviarlos)
        query += " AND d.doc_type = 'VENTA' AND COALESCE(o.sri_status, 'NO_ENVIADO') != 'AUTORIZADO'"

    start, end = _valid_date(date_from), _valid_date(date_to)
    if start and end and start > end:
        start, end = end, start
    if start:
        query += " AND date(o.created_at) >= ?"
        params.append(start)
    if end:
        query += " AND date(o.created_at) <= ?"
        params.append(end)

    if search:
        s = f"%{search.strip()}%"
        query += """ AND (
            d.filename LIKE ? OR
            CAST(o.order_number AS TEXT) LIKE ? OR
            o.table_number LIKE ? OR
            o.customer_name LIKE ? OR
            o.customer_identification LIKE ?
        )"""
        params.extend([s, s, s, s, s])

    query += " ORDER BY d.id DESC LIMIT ?"
    params.append(limit)

    docs = query_all(query, tuple(params))
    return docs


def _regenerate(doc_type: str, order_id: int):
    if doc_type == "VENTA":
        return generate_sales_receipt_pdf(order_id)
    if doc_type == "RIDE":
        return generate_ride_pdf(order_id)
    if doc_type == "COMANDA":
        return generate_kitchen_ticket_pdf(order_id)
    return None


def _serve_document(doc: dict, inline: bool):
    """Sirve el documento desde disco; si el archivo se borró, usa la copia guardada en la base de datos o lo regenera."""
    media_type = "application/xml" if doc["doc_type"] == "XML_SRI" else "application/pdf"
    disposition = f"{'inline' if inline else 'attachment'}; filename={doc['filename']}"
    file_path = doc["file_path"]
    if file_path and os.path.exists(file_path):
        return FileResponse(file_path, media_type=media_type, headers={"Content-Disposition": disposition})

    content_row = query_one("SELECT content FROM order_documents WHERE id = ?", (doc["id"],))
    if content_row and content_row.get("content"):
        return Response(content=bytes(content_row["content"]), media_type=media_type, headers={"Content-Disposition": disposition})

    res = _regenerate(doc["doc_type"], doc["order_id"])
    if res and os.path.exists(res["file_path"]):
        return FileResponse(res["file_path"], media_type=media_type, headers={"Content-Disposition": disposition})
    raise HTTPException(status_code=404, detail="El archivo no existe en el almacenamiento")


@documents_router.get("/{doc_id}/view")
def view_document(doc_id: int):
    doc = query_one("SELECT id, order_id, doc_type, filename, file_path FROM order_documents WHERE id = ?", (doc_id,))
    if not doc:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return _serve_document(doc, inline=True)


@documents_router.get("/{doc_id}/download")
def download_document(doc_id: int):
    doc = query_one("SELECT id, order_id, doc_type, filename, file_path FROM order_documents WHERE id = ?", (doc_id,))
    if not doc:
        raise HTTPException(status_code=404, detail="Documento no encontrado")
    return _serve_document(doc, inline=False)


@documents_router.get("/orders/{order_id}/ride")
def view_order_ride(order_id: int, download: bool = False):
    """RIDE (factura A4) de una venta autorizada por el SRI. Se genera y guarda si aún no existe."""
    order = query_one("SELECT id, sri_status FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")
    if order.get("sri_status") != "AUTORIZADO":
        raise HTTPException(status_code=400, detail="El RIDE solo está disponible para comprobantes autorizados por el SRI.")
    doc = query_one("SELECT id, order_id, doc_type, filename, file_path FROM order_documents WHERE order_id = ? AND doc_type = 'RIDE'", (order_id,))
    if not doc:
        res = generate_ride_pdf(order_id)
        if not res:
            raise HTTPException(status_code=500, detail="No se pudo generar el RIDE")
        doc = query_one("SELECT id, order_id, doc_type, filename, file_path FROM order_documents WHERE id = ?", (res["id"],))
    return _serve_document(doc, inline=not download)


@documents_router.post("/orders/{order_id}/generate")
def regenerate_order_documents(order_id: int):
    order = query_one("SELECT id FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    res = generate_order_documents(order_id)
    return {
        "success": True,
        "message": "Comprobante y comanda generados en PDF",
        "documents": res
    }
