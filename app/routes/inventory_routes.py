from fastapi import APIRouter, HTTPException
from typing import List, Optional
from app.database import query_all, query_one, execute_query, get_db
from app.models.schemas import InventoryItemCreate, InventoryStockAdjust

router = APIRouter(prefix="/api/inventory", tags=["inventory"])

@router.get("")
def get_inventory():
    items = query_all("SELECT * FROM inventory_items WHERE is_active = 1 ORDER BY category ASC, name ASC")
    for item in items:
        item["is_low_stock"] = float(item["current_stock"]) <= float(item["min_stock"])
    return items

@router.post("")
def save_inventory_item(item: InventoryItemCreate):
    existing = query_one("SELECT id FROM inventory_items WHERE name = ?", (item.name.strip(),))
    if existing:
        execute_query("""
            UPDATE inventory_items
            SET category = ?, unit = ?, min_stock = ?, cost_price = ?
            WHERE id = ?
        """, (item.category, item.unit, item.min_stock, item.cost_price, existing["id"]))
        item_id = existing["id"]
    else:
        item_id = execute_query("""
            INSERT INTO inventory_items (name, category, unit, current_stock, min_stock, cost_price)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (item.name.strip(), item.category, item.unit, item.current_stock, item.min_stock, item.cost_price))

    return {"status": "ok", "item_id": item_id}

@router.post("/adjust")
def adjust_stock(req: InventoryStockAdjust):
    item = query_one("SELECT * FROM inventory_items WHERE id = ?", (req.inventory_item_id,))
    if not item:
        raise HTTPException(status_code=404, detail="Insumo no encontrado.")

    current = float(item["current_stock"])
    qty = float(req.quantity)

    if req.movement_type == "ENTRADA":
        new_stock = current + qty
    elif req.movement_type == "SALIDA":
        new_stock = max(0.0, current - qty)
    elif req.movement_type == "AJUSTE":
        new_stock = max(0.0, qty)
    else:
        raise HTTPException(status_code=400, detail="Tipo de movimiento inválido (debe ser ENTRADA, SALIDA o AJUSTE).")

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE inventory_items SET current_stock = ? WHERE id = ?", (new_stock, req.inventory_item_id))
        cursor.execute("""
            INSERT INTO inventory_movements (inventory_item_id, movement_type, quantity, reason)
            VALUES (?, ?, ?, ?)
        """, (req.inventory_item_id, req.movement_type, qty, req.reason or ""))

    return {"status": "ok", "new_stock": new_stock}

@router.get("/movements")
def get_movements():
    movements = query_all("""
        SELECT m.*, i.name as item_name, i.unit
        FROM inventory_movements m
        JOIN inventory_items i ON m.inventory_item_id = i.id
        ORDER BY m.created_at DESC
        LIMIT 50
    """)
    return movements
