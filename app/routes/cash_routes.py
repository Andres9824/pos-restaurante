import os
from fastapi import APIRouter, HTTPException, Header
from typing import Optional
from datetime import datetime
from app.database import query_all, query_one, execute_query, get_db
from app.models.schemas import CashOpenRequest, CashMovementRequest, CashCloseRequest
from app.services.payment_breakdown import sales_by_method as compute_sales_by_method

router = APIRouter(prefix="/api/cash", tags=["cash"])

@router.get("/current")
def get_current_cash_register():
    reg = query_one("SELECT * FROM cash_registers WHERE status = 'OPEN' ORDER BY id DESC LIMIT 1")
    if not reg:
        return {"is_open": False, "data": None}

    reg_id = reg["id"]

    # 1. Ventas asociadas a este turno de caja (los pagos mixtos se reparten en efectivo / tarjeta / transferencia)
    breakdown = compute_sales_by_method("o.cash_register_id = ?", (reg_id,))
    totals = breakdown["totals"]
    total_sales_count = breakdown["order_count"]
    total_sales_amount = totals["EFECTIVO"] + totals["TARJETA"] + totals["TRANSFERENCIA"]

    # 2. Movimientos de caja (ingresos / egresos)
    movements = query_all("""
        SELECT * FROM cash_movements
        WHERE cash_register_id = ?
        ORDER BY created_at DESC
    """, (reg_id,))

    total_ingresos = sum(m["amount"] for m in movements if m["type"] == "INGRESO")
    total_egresos = sum(m["amount"] for m in movements if m["type"] == "EGRESO")

    initial_amount = float(reg["initial_amount"])
    cash_sales = totals["EFECTIVO"]
    expected_cash = initial_amount + cash_sales + total_ingresos - total_egresos

    # 3. Lista completa de comandas / ventas del turno actual
    shift_orders = query_all("""
        SELECT o.*, 
               COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), NULLIF(c.name, 'CONSUMIDOR FINAL'), o.customer_name, c.name, 'CONSUMIDOR FINAL') as customer_name,
               COALESCE(NULLIF(o.customer_phone, ''), c.phone, '') as customer_phone,
               COALESCE(NULLIF(o.customer_address, ''), c.address, '') as customer_address,
               COALESCE(NULLIF(o.customer_reference, ''), c.reference, '') as customer_reference,
               (
                   SELECT GROUP_CONCAT(
                       p.name || ' (' || COALESCE(pv.size_name, 'Único') || ')' || 
                       CASE WHEN oi.flavor_details != '' THEN ' [' || oi.flavor_details || ']' ELSE '' END ||
                       ' x' || oi.quantity, 
                       ', '
                   )
                   FROM order_items oi
                   JOIN products p ON oi.product_id = p.id
                   LEFT JOIN product_variants pv ON oi.variant_id = pv.id
                   WHERE oi.order_id = o.id
               ) as items_summary,
               (SELECT COUNT(id) FROM order_items WHERE order_id = o.id) as items_count
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        WHERE o.cash_register_id = ? AND o.status != 'CANCELLED'
        ORDER BY o.id DESC
    """, (reg_id,))

    pending_row = query_one("""
        SELECT COUNT(id) as cnt, COALESCE(SUM(total), 0) as pending_total
        FROM orders
        WHERE payment_status = 'PENDING' AND status != 'CANCELLED'
    """) or {"cnt": 0, "pending_total": 0.0}

    return {
        "is_open": True,
        "data": {
            "register": reg,
            "totals_by_method": totals,
            "total_sales_count": total_sales_count,
            "total_sales_amount": round(total_sales_amount, 2),
            "total_ingresos": round(total_ingresos, 2),
            "total_egresos": round(total_egresos, 2),
            "expected_cash": round(expected_cash, 2),
            "pending_orders_count": int(pending_row["cnt"] or 0),
            "pending_orders_total": round(float(pending_row["pending_total"] or 0.0), 2),
            "movements": movements,
            "orders": shift_orders
        }
    }

@router.post("/open")
def open_cash_register(req: CashOpenRequest):
    existing = query_one("SELECT * FROM cash_registers WHERE status = 'OPEN' LIMIT 1")
    if existing:
        raise HTTPException(status_code=400, detail="Ya existe una caja abierta actualmente.")

    local_now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    reg_id = execute_query("""
        INSERT INTO cash_registers (opened_at, initial_amount, notes, status)
        VALUES (?, ?, ?, 'OPEN')
    """, (local_now_str, req.initial_amount, req.notes or ""))

    return {"status": "opened", "register_id": reg_id}

@router.post("/movement")
def add_cash_movement(req: CashMovementRequest):
    reg = query_one("SELECT * FROM cash_registers WHERE status = 'OPEN' LIMIT 1")
    if not reg:
        raise HTTPException(status_code=400, detail="No hay una caja abierta para registrar movimientos.")

    if req.type not in ["INGRESO", "EGRESO"]:
        raise HTTPException(status_code=400, detail="Tipo de movimiento inválido.")

    local_now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    mov_id = execute_query("""
        INSERT INTO cash_movements (cash_register_id, type, amount, reason, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (reg["id"], req.type, req.amount, req.reason, local_now_str))

    return {"status": "ok", "movement_id": mov_id}

@router.delete("/movements/{movement_id}")
def delete_cash_movement(movement_id: int):
    """Elimina un movimiento de caja (ingreso o egreso) registrado."""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM cash_movements WHERE id = ?", (movement_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="Movimiento no encontrado.")
        cursor.execute("DELETE FROM cash_movements WHERE id = ?", (movement_id,))
    return {"status": "deleted", "movement_id": movement_id}

@router.post("/close")
def close_cash_register(req: CashCloseRequest):
    current = get_current_cash_register()
    if not current["is_open"]:
        raise HTTPException(status_code=400, detail="No hay ninguna caja abierta para cerrar.")

    reg_info = current["data"]
    reg_id = reg_info["register"]["id"]
    expected_cash = reg_info["expected_cash"]
    diff = req.final_cash_amount - expected_cash

    local_now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    execute_query("""
        UPDATE cash_registers
        SET closed_at = ?,
            final_cash_amount = ?,
            expected_cash_amount = ?,
            difference = ?,
            notes = ?,
            status = 'CLOSED'
        WHERE id = ?
    """, (local_now_str, req.final_cash_amount, expected_cash, diff, req.notes or "", reg_id))

    # Generar respaldo automático de seguridad al cierre de caja
    try:
        from app.services.backup_service import create_backup
        create_backup(reason=f"cierre_caja_{reg_id}")
    except Exception as e:
        print(f"Aviso al generar respaldo de cierre de caja: {e}")

    closed_record = query_one("SELECT * FROM cash_registers WHERE id = ?", (reg_id,))
    return {
        "status": "closed",
        "summary": {
            "register": closed_record,
            "expected_cash": expected_cash,
            "final_cash_amount": req.final_cash_amount,
            "difference": round(diff, 2),
            "totals_by_method": reg_info["totals_by_method"],
            "total_sales_amount": reg_info["total_sales_amount"]
        }
    }

@router.get("/history")
def get_cash_history():
    history = query_all("""
        SELECT cr.*,
               COALESCE((SELECT SUM(total) FROM orders WHERE cash_register_id = cr.id AND status != 'CANCELLED' AND (payment_status IS NULL OR payment_status = 'PAID')), 0) as total_sales,
               COALESCE((SELECT COUNT(id) FROM orders WHERE cash_register_id = cr.id AND status != 'CANCELLED' AND (payment_status IS NULL OR payment_status = 'PAID')), 0) as total_orders
        FROM cash_registers cr
        WHERE cr.status = 'CLOSED'
        ORDER BY cr.id DESC
        LIMIT 50
    """)
    return history

@router.delete("/registers/{register_id}")
def delete_cash_register(register_id: int, x_admin_pin: Optional[str] = Header(default=None)):
    """Elimina un turno de caja / arqueo de prueba, sus movimientos y sus órdenes asociadas."""
    if x_admin_pin is not None:
        from app.services.crypto_service import decrypt_value
        row = query_one("SELECT value FROM settings WHERE key = 'admin_pin'")
        stored_pin = decrypt_value(row["value"]) if row and row["value"] else "1234"
        if x_admin_pin.strip() != stored_pin:
            raise HTTPException(status_code=401, detail="PIN de Administrador incorrecto")

    reg_exists = query_one("SELECT id FROM cash_registers WHERE id = ?", (register_id,))
    if not reg_exists:
        raise HTTPException(status_code=404, detail="Turno de caja no encontrado.")

    shift_orders = query_all("SELECT id, sri_xml_path FROM orders WHERE cash_register_id = ?", (register_id,))
    try:
        from app.services.pdf_generator import delete_order_documents
        for so in shift_orders:
            delete_order_documents(so["id"])
            if so.get("sri_xml_path") and os.path.exists(so["sri_xml_path"]):
                try:
                    os.remove(so["sri_xml_path"])
                except OSError:
                    pass
    except Exception as e:
        print(f"Aviso limpiando documentos de turno eliminado {register_id}: {e}")

    with get_db() as conn:
        cursor = conn.cursor()

        # 1. Eliminar modificadores de las órdenes asociadas
        cursor.execute("""
            DELETE FROM order_item_modifiers 
            WHERE order_item_id IN (
                SELECT oi.id FROM order_items oi
                JOIN orders o ON oi.order_id = o.id
                WHERE o.cash_register_id = ?
            )
        """, (register_id,))

        # 2. Eliminar items de las órdenes asociadas
        cursor.execute("""
            DELETE FROM order_items 
            WHERE order_id IN (SELECT id FROM orders WHERE cash_register_id = ?)
        """, (register_id,))

        # 3. Eliminar órdenes asociadas
        cursor.execute("DELETE FROM orders WHERE cash_register_id = ?", (register_id,))

        # 4. Eliminar movimientos de caja asociados
        cursor.execute("DELETE FROM cash_movements WHERE cash_register_id = ?", (register_id,))

        # 5. Eliminar el arqueo de caja
        cursor.execute("DELETE FROM cash_registers WHERE id = ?", (register_id,))

    return {"status": "deleted", "register_id": register_id}

@router.get("/registers/{register_id}/details")
def get_register_details(register_id: int):
    """Obtiene el detalle completo de un turno (activo o cerrado) con todas sus ventas y movimientos."""
    reg = query_one("SELECT * FROM cash_registers WHERE id = ?", (register_id,))
    if not reg:
        raise HTTPException(status_code=404, detail="Turno de caja no encontrado.")

    orders = query_all("""
        SELECT o.*, 
               COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), NULLIF(c.name, 'CONSUMIDOR FINAL'), o.customer_name, c.name, 'CONSUMIDOR FINAL') as customer_name,
               COALESCE(NULLIF(o.customer_phone, ''), c.phone, '') as customer_phone,
               COALESCE(NULLIF(o.customer_address, ''), c.address, '') as customer_address,
               COALESCE(NULLIF(o.customer_reference, ''), c.reference, '') as customer_reference,
               (
                   SELECT GROUP_CONCAT(
                       p.name || ' (' || COALESCE(pv.size_name, 'Único') || ')' ||
                       CASE WHEN oi.flavor_details != '' THEN ' [' || oi.flavor_details || ']' ELSE '' END ||
                       ' x' || oi.quantity,
                       ', '
                   )
                   FROM order_items oi
                   JOIN products p ON oi.product_id = p.id
                   LEFT JOIN product_variants pv ON oi.variant_id = pv.id
                   WHERE oi.order_id = o.id
               ) as items_summary,
               (SELECT COUNT(id) FROM order_items WHERE order_id = o.id) as items_count
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        WHERE o.cash_register_id = ?
        ORDER BY o.id DESC
    """, (register_id,))

    movements = query_all("""
        SELECT * FROM cash_movements 
        WHERE cash_register_id = ? 
        ORDER BY created_at DESC
    """, (register_id,))

    sales_by_method = compute_sales_by_method("o.cash_register_id = ?", (register_id,))["rows"]

    return {
        "register": reg,
        "orders": orders,
        "movements": movements,
        "sales_by_method": sales_by_method
    }
