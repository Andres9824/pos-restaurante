from fastapi import APIRouter, HTTPException
from typing import List
from datetime import datetime
from app.database import query_all, query_one, execute_query
from app.models.schemas import OrderStatusUpdate

router = APIRouter(prefix="/api/kitchen", tags=["kitchen"])

@router.get("/orders")
def get_kitchen_orders():
    # Obtener pedidos activos para cocina (PENDING, KITCHEN, READY)
    orders = query_all("""
        SELECT o.id, o.order_number, o.order_type, o.table_number, o.status,
               o.notes, o.created_at, o.updated_at,
               c.name as customer_name, c.phone as customer_phone,
               CAST((strftime('%s', 'now') - strftime('%s', o.created_at)) / 60 AS INTEGER) as elapsed_minutes
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        WHERE o.status IN ('PENDING', 'KITCHEN', 'READY')
        ORDER BY 
            CASE o.status 
                WHEN 'KITCHEN' THEN 1 
                WHEN 'PENDING' THEN 2 
                WHEN 'READY' THEN 3 
                ELSE 4 
            END,
            o.id ASC
    """)

    order_ids = [o["id"] for o in orders]
    if not order_ids:
        return []

    placeholders = ",".join("?" for _ in order_ids)
    items = query_all(f"""
        SELECT oi.*, 
               p1.name as product_name, 
               pv1.size_name as variant_name
        FROM order_items oi
        JOIN products p1 ON oi.product_id = p1.id
        LEFT JOIN product_variants pv1 ON oi.variant_id = pv1.id
        WHERE oi.order_id IN ({placeholders})
        ORDER BY oi.id ASC
    """, order_ids)

    item_ids = [it["id"] for it in items]
    modifiers_by_item = {}
    if item_ids:
        mod_placeholders = ",".join("?" for _ in item_ids)
        mods = query_all(f"""
            SELECT * FROM order_item_modifiers 
            WHERE order_item_id IN ({mod_placeholders})
        """, item_ids)
        for m in mods:
            item_id = m["order_item_id"]
            if item_id not in modifiers_by_item:
                modifiers_by_item[item_id] = []
            modifiers_by_item[item_id].append(m)

    for it in items:
        it["modifiers"] = modifiers_by_item.get(it["id"], [])

    items_by_order = {}
    for it in items:
        oid = it["order_id"]
        if oid not in items_by_order:
            items_by_order[oid] = []
        items_by_order[oid].append(it)

    for o in orders:
        o["items"] = items_by_order.get(o["id"], [])

    return orders

@router.post("/orders/{order_id}/status")
def update_order_status(order_id: int, req: OrderStatusUpdate):
    valid_statuses = ['PENDING', 'KITCHEN', 'READY', 'DELIVERED', 'CANCELLED']
    if req.status not in valid_statuses:
        raise HTTPException(status_code=400, detail="Estado de pedido inválido.")

    execute_query("""
        UPDATE orders 
        SET status = ?, updated_at = CURRENT_TIMESTAMP 
        WHERE id = ?
    """, (req.status, order_id))

    return {"status": "ok", "order_id": order_id, "new_status": req.status}
