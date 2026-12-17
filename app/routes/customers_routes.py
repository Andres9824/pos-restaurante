from datetime import datetime
from fastapi import APIRouter, HTTPException, Query
from typing import Optional
from app.database import query_all, query_one, execute_query, get_db
from app.models.schemas import CustomerCreate
from app.services.customer_service import clean_identification, upsert_customer

router = APIRouter(prefix="/api/customers", tags=["customers"])

# Estadísticas de compra por cliente (solo ventas cobradas y no anuladas)
_STATS_SQL = """
    SELECT c.*,
           COUNT(o.id) as orders_count,
           COALESCE(SUM(o.total), 0) as total_spent,
           MAX(o.created_at) as last_order_at,
           SUM(CASE WHEN o.invoice_type = 'FACTURA' THEN 1 ELSE 0 END) as invoices_count
    FROM customers c
    LEFT JOIN orders o ON o.customer_id = c.id
         AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
"""


@router.get("")
def get_customers(
    search: Optional[str] = None,
    sort: str = Query("recent", pattern="^(recent|name|spent|orders)$"),
    limit: int = Query(500, ge=1, le=2000),
):
    where, params = "", []
    if search and search.strip():
        s = f"%{search.strip()}%"
        where = "WHERE c.identification LIKE ? OR c.name LIKE ? OR c.phone LIKE ? OR c.email LIKE ?"
        params = [s, s, s, s]
    order_by = {
        "recent": "COALESCE(MAX(o.created_at), c.created_at) DESC",
        "name": "c.name COLLATE NOCASE ASC",
        "spent": "total_spent DESC",
        "orders": "orders_count DESC",
    }[sort]
    rows = query_all(f"{_STATS_SQL} {where} GROUP BY c.id ORDER BY {order_by} LIMIT ?", (*params, limit))
    summary = query_one("""
        SELECT COUNT(*) as total,
               SUM(CASE WHEN identification IS NOT NULL AND identification != '' THEN 1 ELSE 0 END) as with_ident,
               SUM(CASE WHEN email IS NOT NULL AND email != '' THEN 1 ELSE 0 END) as with_email
        FROM customers
    """) or {}
    return {"customers": rows, "summary": summary}


@router.get("/search")
def search_customers(q: str = Query(..., min_length=1)):
    term = q.strip()
    param = f"%{term}%"
    ident = clean_identification(term)
    # Prioriza coincidencias exactas o por inicio de Cédula/RUC, luego los clientes más recientes
    results = query_all("""
        SELECT * FROM customers
        WHERE identification LIKE ? OR phone LIKE ? OR name LIKE ? OR email LIKE ? OR address LIKE ?
        ORDER BY CASE
                    WHEN identification = ? THEN 0
                    WHEN identification LIKE ? THEN 1
                    ELSE 2
                 END,
                 COALESCE(updated_at, created_at) DESC
        LIMIT 10
    """, (param, param, param, param, param, ident, f"{ident}%" if ident else "\x00"))
    return results


@router.get("/by-identification/{identification}")
def get_customer_by_identification(identification: str):
    ident = clean_identification(identification)
    if not ident:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    cust = query_one("SELECT * FROM customers WHERE identification = ?", (ident,))
    if not cust:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    return cust


@router.post("")
def save_customer(req: CustomerCreate):
    if not (req.name or "").strip():
        raise HTTPException(status_code=400, detail="El nombre del cliente es obligatorio.")
    with get_db() as conn:
        cursor = conn.cursor()
        ident = clean_identification(req.identification)
        existed = False
        if ident:
            cursor.execute("SELECT id FROM customers WHERE identification = ?", (ident,))
            existed = cursor.fetchone() is not None
        cust_id = upsert_customer(cursor, req.name, ident, req.email, req.phone, req.address, req.reference)
        if not cust_id:
            cursor.execute("INSERT INTO customers (name) VALUES (?)", (req.name.strip(),))
            cust_id = cursor.lastrowid
        if req.notes is not None:
            cursor.execute("UPDATE customers SET notes = ? WHERE id = ?", ((req.notes or "").strip(), cust_id))
    return {"status": "updated" if existed else "created",
            "customer": query_one("SELECT * FROM customers WHERE id = ?", (cust_id,))}


@router.put("/{customer_id}")
def update_customer(customer_id: int, req: CustomerCreate):
    """Edición directa desde el módulo de Clientes (sí permite vaciar campos)."""
    if not query_one("SELECT id FROM customers WHERE id = ?", (customer_id,)):
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="El nombre del cliente es obligatorio.")
    ident = clean_identification(req.identification)
    if ident:
        if not ident.isdigit() or len(ident) not in (10, 13):
            raise HTTPException(status_code=400, detail="La Cédula debe tener 10 dígitos y el RUC 13 dígitos.")
        dup = query_one("SELECT id, name FROM customers WHERE identification = ? AND id != ?", (ident, customer_id))
        if dup:
            raise HTTPException(status_code=400, detail=f"La identificación {ident} ya pertenece a: {dup['name']}")
    execute_query("""
        UPDATE customers
        SET name = ?, identification = ?, email = ?, phone = ?, address = ?, reference = ?, notes = ?, updated_at = ?
        WHERE id = ?
    """, (
        name, ident, (req.email or "").strip(), (req.phone or "").strip(), (req.address or "").strip(),
        (req.reference or "").strip(), (req.notes or "").strip(),
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"), customer_id,
    ))
    return {"status": "updated", "customer": query_one(f"{_STATS_SQL} WHERE c.id = ? GROUP BY c.id", (customer_id,))}


@router.delete("/{customer_id}")
def delete_customer(customer_id: int):
    """Elimina al cliente del directorio. Sus ventas y facturas se conservan intactas."""
    if not query_one("SELECT id FROM customers WHERE id = ?", (customer_id,)):
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE orders SET customer_id = NULL WHERE customer_id = ?", (customer_id,))
        cursor.execute("DELETE FROM customers WHERE id = ?", (customer_id,))
    return {"status": "deleted", "customer_id": customer_id}


@router.get("/{customer_id}/orders")
def get_customer_orders(customer_id: int):
    orders = query_all("""
        SELECT o.*, COUNT(oi.id) as total_items
        FROM orders o
        LEFT JOIN order_items oi ON o.id = oi.order_id
        WHERE o.customer_id = ? AND o.status != 'CANCELLED'
        GROUP BY o.id
        ORDER BY o.created_at DESC
        LIMIT 100
    """, (customer_id,))
    return orders
