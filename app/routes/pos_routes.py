import os
import json
import threading
from fastapi import APIRouter, HTTPException, Header
from typing import List, Optional
from datetime import datetime, date
from app.database import query_all, query_one, execute_query, get_db
from app.models.schemas import OrderCreate, OrderPayRequest, OrderAddItemsRequest, OrderSplitPayRequest
from app.services.customer_service import upsert_customer

router = APIRouter(prefix="/api/pos", tags=["pos"])


def resolve_mixed_breakdown(req, total: float):
    """Devuelve (efectivo, tarjeta, transferencia) del pago mixto, validando que sumen el total.
    Para cualquier otro método de pago devuelve ceros."""
    if (req.payment_method or "").upper() != "MIXTO":
        return (0.0, 0.0, 0.0)
    parts = [round(max(0.0, float(v or 0.0)), 2) for v in (req.mix_cash, req.mix_card, req.mix_transfer)]
    if abs(sum(parts) - round(float(total or 0.0), 2)) > 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"El pago mixto debe sumar exactamente ${float(total):.2f} (ingresado: ${sum(parts):.2f})."
        )
    if sum(1 for v in parts if v > 0) < 2:
        raise HTTPException(status_code=400, detail="El pago mixto requiere al menos dos formas de pago con monto.")
    return tuple(parts)


def _verify_optional_admin_pin(x_admin_pin: Optional[str]):
    if x_admin_pin is not None:
        from app.services.crypto_service import decrypt_value
        row = query_one("SELECT value FROM settings WHERE key = 'admin_pin'")
        stored_pin = decrypt_value(row["value"]) if row and row["value"] else "1234"
        if x_admin_pin.strip() != stored_pin:
            raise HTTPException(status_code=401, detail="PIN de Administrador incorrecto")


def _async_process_order_documents_and_sri(order_id: int, invoice_type: str):
    """Procesa la facturación electrónica y generación de PDFs en segundo plano para no congelar el POS."""
    try:
        from app.services.sri_service import process_order_electronic_invoice
        process_order_electronic_invoice(order_id)
    except Exception as e:
        print(f"Aviso: Error procesando comprobante SRI para orden {order_id}: {e}")

    try:
        from app.services.pdf_generator import generate_order_documents
        generate_order_documents(order_id)
    except Exception as e:
        print(f"Aviso: Error generando PDFs para orden {order_id}: {e}")

@router.post("/orders")
def create_order(req: OrderCreate):
    with get_db() as conn:
        cursor = conn.cursor()
        # Exclusivo: dos ventas cobradas al mismo tiempo no reciben el mismo número de orden
        cursor.execute("BEGIN IMMEDIATE")

        # 1. Obtener o crear caja activa
        cursor.execute("SELECT id FROM cash_registers WHERE status = 'OPEN' ORDER BY id DESC LIMIT 1")
        open_reg = cursor.fetchone()
        cash_register_id = open_reg["id"] if open_reg else None
        
        # Si no hay caja abierta, abrir una por defecto
        if not cash_register_id:
            cursor.execute("INSERT INTO cash_registers (initial_amount, notes, status) VALUES (0.0, 'Apertura automática del sistema', 'OPEN')")
            cash_register_id = cursor.lastrowid

        # 2. Manejo inteligente y automático de clientes en la base de datos
        customer_id = req.customer_id
        c_name = req.customer_name.strip() if req.customer_name else "CONSUMIDOR FINAL"
        c_ident = req.customer_identification.strip() if req.customer_identification else "9999999999999"
        c_email = req.customer_email.strip() if req.customer_email else ""
        c_phone = req.customer_phone.strip() if req.customer_phone else ""
        c_addr = req.customer_address.strip() if req.customer_address else ""
        c_ref = req.customer_reference.strip() if req.customer_reference else ""
        inv_type = req.invoice_type.upper() if req.invoice_type else "CONSUMIDOR_FINAL"

        # Validación obligatoria para Delivery: teléfono, nombre y dirección requeridos
        if req.order_type == "DELIVERY":
            if not c_phone or not c_name or c_name.strip().upper() == "CONSUMIDOR FINAL" or not c_addr:
                raise HTTPException(
                    status_code=400,
                    detail="Para pedidos de Delivery es obligatorio ingresar nombre, teléfono y dirección de entrega."
                )

        # Guardar / actualizar al cliente en el directorio (por Cédula/RUC o teléfono)
        saved_customer_id = upsert_customer(cursor, c_name, c_ident, c_email, c_phone, c_addr, c_ref)
        if saved_customer_id:
            customer_id = saved_customer_id

        # 3. Número de comanda consecutivo del día
        cursor.execute("""
            SELECT COALESCE(MAX(order_number), 0) + 1 as next_num
            FROM orders
            WHERE date(created_at) = date('now', 'localtime')
        """)
        next_num_row = cursor.fetchone()
        order_number = next_num_row["next_num"] if next_num_row else 1

        # 4. Insertar pedido (precios con IVA incluido) con hora local de Ecuador
        local_now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        pay_status = (req.payment_status or "PAID").upper()
        pay_mode = (req.payment_mode or "INMEDIATO").upper()
        paid_at = local_now_str if pay_status == "PAID" else None
        pay_method = req.payment_method if pay_status == "PAID" else (req.payment_method or "PENDIENTE")

        # Evitar doble cuenta abierta solapada en la misma mesa
        if pay_status == "PENDING" and req.order_type == "LOCAL" and req.table_number:
            cursor.execute("""
                SELECT id, order_number FROM orders
                WHERE order_type = 'LOCAL' AND TRIM(CAST(table_number AS TEXT)) = ?
                  AND payment_status = 'PENDING' AND status != 'CANCELLED'
                LIMIT 1
            """, (str(req.table_number).strip(),))
            existing_tbl = cursor.fetchone()
            if existing_tbl:
                raise HTTPException(
                    status_code=400,
                    detail=f"La Mesa {req.table_number} ya tiene la cuenta abierta #{existing_tbl['order_number']}. Usa 'Agregar a Comanda' para adicionar productos."
                )

        cursor.execute("""
            INSERT INTO orders (
                order_number, order_type, table_number, customer_id, cash_register_id,
                invoice_type, customer_name, customer_identification, customer_email,
                customer_phone, customer_address, customer_reference,
                status, payment_status, payment_mode, paid_at, payment_method,
                subtotal, tax_amount, discount, delivery_fee,
                total, cash_received, change_returned, notes, created_at,
                mix_cash, mix_card, mix_transfer
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'KITCHEN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            order_number, req.order_type, req.table_number, customer_id, cash_register_id,
            inv_type, c_name, c_ident, c_email, c_phone, c_addr, c_ref,
            pay_status, pay_mode, paid_at, pay_method,
            req.subtotal, req.tax_amount, req.discount, req.delivery_fee,
            req.total, req.cash_received, req.change_returned, req.notes or "", local_now_str,
            *(resolve_mixed_breakdown(req, req.total) if pay_status == "PAID" else (0.0, 0.0, 0.0))
        ))
        order_id = cursor.lastrowid

        # 5. Insertar items y modificadores (con soporte de combinación de hasta 4 sabores)
        for item in req.items:
            # Validar variant_id de forma segura
            v_id = item.variant_id
            if v_id:
                cursor.execute("SELECT id FROM product_variants WHERE id = ?", (v_id,))
                if not cursor.fetchone():
                    v_id = None

            cursor.execute("""
                INSERT INTO order_items (
                    order_id, product_id, variant_id, flavor_details, is_custom_combo,
                    quantity, unit_price, total_price, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                order_id, item.product_id, v_id, item.flavor_details or "",
                1 if (item.is_custom_combo or item.flavor_details) else 0,
                item.quantity, item.unit_price, item.total_price, item.notes or ""
            ))
            order_item_id = cursor.lastrowid

            for mod in item.modifiers:
                mod_id = mod.modifier_id
                if mod_id:
                    cursor.execute("SELECT id FROM modifiers WHERE id = ?", (mod_id,))
                    if not cursor.fetchone():
                        mod_id = None
                
                # Si no existe por ID, resolver por nombre o crear registro de respaldo
                if not mod_id:
                    cursor.execute("SELECT id FROM modifiers WHERE name = ?", (mod.name,))
                    found_m = cursor.fetchone()
                    if found_m:
                        mod_id = found_m["id"]
                    else:
                        cursor.execute("INSERT INTO modifiers (name, category, price, is_active) VALUES (?, 'TOPPING', ?, 1)", (mod.name, mod.price))
                        mod_id = cursor.lastrowid

                cursor.execute("""
                    INSERT INTO order_item_modifiers (order_item_id, modifier_id, name, price)
                    VALUES (?, ?, ?, ?)
                """, (order_item_id, mod_id, mod.name, mod.price))

    # 6. Procesar Facturación Electrónica SRI ANTES de generar PDFs para que el PDF térmico nazca con secuencial y Clave de Acceso definitivos
    if pay_status == "PENDING":
        try:
            from app.services.pdf_generator import generate_kitchen_ticket_pdf
            generate_kitchen_ticket_pdf(order_id)
        except Exception as e:
            print(f"Aviso: Error generando comanda de cocina para orden {order_id}: {e}")
    else:
        if pay_status == "PAID":
            try:
                from app.services.sri_service import process_order_electronic_invoice
                process_order_electronic_invoice(order_id)
            except Exception as e:
                print(f"Aviso: Error procesando comprobante SRI para orden {order_id}: {e}")

        try:
            from app.services.pdf_generator import generate_order_documents
            generate_order_documents(order_id)
        except Exception as e:
            print(f"Aviso: Error generando PDFs para orden {order_id}: {e}")

    return get_order_details(order_id)

@router.get("/orders/today")
def get_today_orders():
    orders = query_all("""
        SELECT o.*, 
               COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), NULLIF(c.name, 'CONSUMIDOR FINAL'), o.customer_name, c.name, 'CONSUMIDOR FINAL') as customer_name, 
               COALESCE(NULLIF(o.customer_phone, ''), c.phone, '') as customer_phone,
               COALESCE(NULLIF(o.customer_address, ''), c.address, '') as customer_address,
               COALESCE(NULLIF(o.customer_reference, ''), c.reference, '') as customer_reference,
               COUNT(oi.id) as items_count
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        LEFT JOIN order_items oi ON o.id = oi.order_id
        WHERE date(o.created_at, 'localtime') = date('now', 'localtime')
        GROUP BY o.id
        ORDER BY o.id DESC
    """)
    return orders

@router.get("/orders/pending")
def get_pending_orders():
    """Retorna todas las órdenes pendientes de cobro (cuentas abiertas)."""
    orders = query_all("""
        SELECT o.*, 
               COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), NULLIF(c.name, 'CONSUMIDOR FINAL'), o.customer_name, c.name, 'CONSUMIDOR FINAL') as customer_name, 
               COALESCE(NULLIF(o.customer_phone, ''), c.phone, '') as customer_phone,
               COALESCE(NULLIF(o.customer_address, ''), c.address, '') as customer_address,
               COALESCE(NULLIF(o.customer_reference, ''), c.reference, '') as customer_reference,
               COUNT(oi.id) as items_count,
               CAST(MAX(0, (strftime('%s', 'now', 'localtime') - strftime('%s', o.created_at)) / 60) AS INTEGER) as elapsed_minutes,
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
               ) as items_summary
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        LEFT JOIN order_items oi ON o.id = oi.order_id
        WHERE o.payment_status = 'PENDING' AND o.status != 'CANCELLED'
        GROUP BY o.id
        ORDER BY o.id DESC
    """)
    return orders

@router.get("/tables/status")
def get_tables_status():
    """Retorna el estado en vivo de las 5 mesas (1 a 5)."""
    active_orders = query_all("""
        SELECT o.id, o.order_number, o.table_number, o.status, o.total, o.created_at,
               COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), 'CONSUMIDOR FINAL') as customer_name,
               CAST(MAX(0, (strftime('%s', 'now', 'localtime') - strftime('%s', o.created_at)) / 60) AS INTEGER) as elapsed_minutes,
               COUNT(oi.id) as items_count,
               (
                   SELECT GROUP_CONCAT(
                       p.name || ' (' || COALESCE(pv.size_name, 'Único') || ')' || ' x' || oi.quantity, 
                       ', '
                   )
                   FROM order_items oi
                   JOIN products p ON oi.product_id = p.id
                   LEFT JOIN product_variants pv ON oi.variant_id = pv.id
                   WHERE oi.order_id = o.id
               ) as items_summary
        FROM orders o
        LEFT JOIN order_items oi ON o.id = oi.order_id
        WHERE o.order_type = 'LOCAL' 
          AND o.payment_status = 'PENDING' 
          AND o.status != 'CANCELLED'
        GROUP BY o.id
        ORDER BY o.id DESC
    """)

    table_map = {}
    for o in active_orders:
        tbl = str(o["table_number"]).strip()
        if tbl and tbl not in table_map:
            table_map[tbl] = o

    tables_cfg = query_one("SELECT value FROM settings WHERE key = 'tables_count'")
    try:
        max_tables = max(1, int(tables_cfg["value"])) if tables_cfg and tables_cfg.get("value") else 5
    except (ValueError, TypeError):
        max_tables = 5

    table_numbers = [str(i) for i in range(1, max_tables + 1)]
    for extra_tbl in table_map.keys():
        if extra_tbl not in table_numbers:
            table_numbers.append(extra_tbl)

    result = []
    for tbl_str in table_numbers:
        order = table_map.get(tbl_str)
        if order:
            result.append({
                "table_number": tbl_str,
                "is_occupied": True,
                "order_id": order["id"],
                "order_number": order["order_number"],
                "total": float(order["total"]),
                "status": order["status"],
                "customer_name": order["customer_name"],
                "elapsed_minutes": max(0, order["elapsed_minutes"] or 0),
                "items_count": order["items_count"],
                "items_summary": order["items_summary"] or ""
            })
        else:
            result.append({
                "table_number": tbl_str,
                "is_occupied": False,
                "order_id": None,
                "order_number": None,
                "total": 0.0,
                "status": None,
                "customer_name": None,
                "elapsed_minutes": 0,
                "items_count": 0,
                "items_summary": ""
            })
    return result

@router.get("/orders/{order_id}")
def get_order_details(order_id: int):
    order = query_one("""
        SELECT o.*, 
               COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), NULLIF(c.name, 'CONSUMIDOR FINAL'), o.customer_name, c.name, 'CONSUMIDOR FINAL') as customer_name, 
               COALESCE(NULLIF(o.customer_phone, ''), c.phone, '') as customer_phone, 
               COALESCE(NULLIF(o.customer_address, ''), c.address, '') as customer_address,
               COALESCE(NULLIF(o.customer_reference, ''), c.reference, '') as customer_reference
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        WHERE o.id = ?
    """, (order_id,))

    if not order:
        raise HTTPException(status_code=404, detail="Pedido no encontrado.")

    # El POS usa este dato para exigir la autorización del SRI antes de imprimir el ticket
    sri_row = query_one("SELECT value FROM settings WHERE key = 'sri_enabled'")
    order["sri_enabled"] = str(sri_row["value"]).strip() == "1" if sri_row else False

    # Items con nombres de productos y tamaños
    items = query_all("""
        SELECT oi.*, 
               p1.name as product_name, 
               pv1.size_name as variant_name
        FROM order_items oi
        JOIN products p1 ON oi.product_id = p1.id
        LEFT JOIN product_variants pv1 ON oi.variant_id = pv1.id
        WHERE oi.order_id = ?
        ORDER BY oi.id ASC
    """, (order_id,))

    item_ids = [it["id"] for it in items]
    modifiers_by_item = {}
    if item_ids:
        placeholders = ",".join("?" for _ in item_ids)
        mods = query_all(f"""
            SELECT * FROM order_item_modifiers 
            WHERE order_item_id IN ({placeholders})
        """, item_ids)
        for m in mods:
            item_id = m["order_item_id"]
            if item_id not in modifiers_by_item:
                modifiers_by_item[item_id] = []
            modifiers_by_item[item_id].append(m)

    for it in items:
        it["modifiers"] = modifiers_by_item.get(it["id"], [])

    order["items"] = items

    # Configuración pública del negocio para impresión (sin exponer contraseñas ni PINs)
    hidden_keys = {"admin_pin", "sri_signature_password", "smtp_password"}
    settings_rows = query_all("SELECT key, value FROM settings")
    settings = {s["key"]: s["value"] for s in settings_rows if s["key"] not in hidden_keys}
    order["settings"] = settings

    return order

@router.post("/orders/{order_id}/pay")
def pay_order(order_id: int, req: OrderPayRequest):
    """Liquida y cobra una orden que estaba pendiente de pago (cuenta abierta)."""
    with get_db() as conn:
        cursor = conn.cursor()
        # Exclusivo: si llegan dos cobros a la vez (doble Enter), el segundo ve la cuenta ya cobrada
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        order = cursor.fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Pedido no encontrado.")

        if order["payment_status"] == "PAID":
            raise HTTPException(status_code=400, detail="Este pedido ya ha sido cobrado previamente.")

        # Obtener o abrir caja activa
        cursor.execute("SELECT id FROM cash_registers WHERE status = 'OPEN' ORDER BY id DESC LIMIT 1")
        open_reg = cursor.fetchone()
        cash_register_id = open_reg["id"] if open_reg else None
        if not cash_register_id:
            cursor.execute("INSERT INTO cash_registers (initial_amount, notes, status) VALUES (0.0, 'Apertura automática del sistema', 'OPEN')")
            cash_register_id = cursor.lastrowid

        c_name = req.customer_name.strip() if req.customer_name else (order["customer_name"] or "CONSUMIDOR FINAL")
        c_ident = req.customer_identification.strip() if req.customer_identification else (order["customer_identification"] or "9999999999999")
        c_email = req.customer_email.strip() if req.customer_email else (order["customer_email"] or "")
        c_phone = req.customer_phone.strip() if req.customer_phone else (order["customer_phone"] or "")
        c_addr = req.customer_address.strip() if req.customer_address else (order["customer_address"] or "")
        c_ref = req.customer_reference.strip() if req.customer_reference else (order["customer_reference"] or "")
        inv_type = req.invoice_type.upper() if req.invoice_type else (order["invoice_type"] or "CONSUMIDOR_FINAL")

        local_now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        mix_cash, mix_card, mix_transfer = resolve_mixed_breakdown(req, float(order["total"] or 0))
        customer_id = upsert_customer(cursor, c_name, c_ident, c_email, c_phone, c_addr, c_ref) or order["customer_id"]

        cursor.execute("""
            UPDATE orders
            SET payment_status = 'PAID',
                payment_method = ?,
                cash_received = ?,
                change_returned = ?,
                invoice_type = ?,
                customer_name = ?,
                customer_identification = ?,
                customer_email = ?,
                customer_phone = ?,
                customer_address = ?,
                customer_reference = ?,
                cash_register_id = ?,
                paid_at = ?,
                updated_at = ?,
                notes = ?,
                customer_id = ?,
                mix_cash = ?, mix_card = ?, mix_transfer = ?
            WHERE id = ?
        """, (
            req.payment_method, req.cash_received, req.change_returned,
            inv_type, c_name, c_ident, c_email, c_phone, c_addr, c_ref,
            cash_register_id, local_now_str, local_now_str, req.notes,
            customer_id, mix_cash, mix_card, mix_transfer, order_id
        ))

    # Procesar Facturación Electrónica SRI ANTES de generar PDFs para garantizar misma Clave de Acceso y secuencial
    try:
        from app.services.sri_service import process_order_electronic_invoice
        process_order_electronic_invoice(order_id)
    except Exception as e:
        print(f"Aviso: Error procesando comprobante SRI para orden {order_id}: {e}")

    # Generar comprobante en PDF
    try:
        from app.services.pdf_generator import generate_order_documents
        generate_order_documents(order_id)
    except Exception as e:
        print(f"Aviso: Error generando PDFs para orden {order_id}: {e}")

    return get_order_details(order_id)

@router.post("/orders/{order_id}/items")
def add_items_to_order(order_id: int, req: OrderAddItemsRequest):
    """Agrega productos adicionales a una comanda abierta y recalcula totales."""
    with get_db() as conn:
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        order = cursor.fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Pedido no encontrado.")

        if order["payment_status"] == "PAID":
            raise HTTPException(status_code=400, detail="No se pueden agregar productos a una orden ya cobrada.")

        added_subtotal = 0.0

        for item in req.items:
            v_id = item.variant_id
            if v_id:
                cursor.execute("SELECT id FROM product_variants WHERE id = ?", (v_id,))
                if not cursor.fetchone():
                    v_id = None

            cursor.execute("""
                INSERT INTO order_items (
                    order_id, product_id, variant_id, flavor_details, is_custom_combo,
                    quantity, unit_price, total_price, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                order_id, item.product_id, v_id, item.flavor_details or "",
                1 if (item.is_custom_combo or item.flavor_details) else 0,
                item.quantity, item.unit_price, item.total_price, item.notes or ""
            ))
            order_item_id = cursor.lastrowid
            added_subtotal += item.total_price

            for mod in item.modifiers:
                mod_id = mod.modifier_id
                if mod_id:
                    cursor.execute("SELECT id FROM modifiers WHERE id = ?", (mod_id,))
                    if not cursor.fetchone():
                        mod_id = None

                if not mod_id:
                    cursor.execute("SELECT id FROM modifiers WHERE name = ?", (mod.name,))
                    found_m = cursor.fetchone()
                    if found_m:
                        mod_id = found_m["id"]
                    else:
                        cursor.execute("INSERT INTO modifiers (name, category, price, is_active) VALUES (?, 'TOPPING', ?, 1)", (mod.name, mod.price))
                        mod_id = cursor.lastrowid

                cursor.execute("""
                    INSERT INTO order_item_modifiers (order_item_id, modifier_id, name, price)
                    VALUES (?, ?, ?, ?)
                """, (order_item_id, mod_id, mod.name, mod.price))

        # Recalcular totales con IVA incluido
        new_subtotal = float(order["subtotal"]) + added_subtotal
        new_delivery = float(order["delivery_fee"] or 0.0)
        new_discount = float(order["discount"] or 0.0)
        new_total = max(0.0, new_subtotal + new_delivery - new_discount)

        tax_setting = query_one("SELECT value FROM settings WHERE key = 'tax_rate'")
        tax_rate = float(tax_setting["value"]) if tax_setting and tax_setting.get("value") else 15.0
        base_imponible = new_total / (1 + (tax_rate / 100))
        new_tax_amount = new_total - base_imponible

        local_now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        cursor.execute("""
            UPDATE orders
            SET subtotal = ?,
                tax_amount = ?,
                total = ?,
                updated_at = ?
            WHERE id = ?
        """, (new_subtotal, new_tax_amount, new_total, local_now_str, order_id))

    # Regenerar comanda de cocina para los nuevos items
    try:
        from app.services.pdf_generator import generate_kitchen_ticket_pdf
        generate_kitchen_ticket_pdf(order_id, is_addition=True)
    except Exception as e:
        print(f"Aviso: Error generando comanda para nuevos items: {e}")

    return get_order_details(order_id)

@router.get("/orders/{order_id}/prebill")
def get_order_prebill(order_id: int):
    """Retorna la información formateada para imprimir la pre-cuenta para la mesa."""
    return get_order_details(order_id)

@router.delete("/orders/{order_id}/items/{item_id}")
def delete_order_item(order_id: int, item_id: int):
    """Elimina un ítem específico de una comanda abierta y recalcula totales (o anula la orden si queda vacía)."""
    with get_db() as conn:
        cursor = conn.cursor()

        cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        order = cursor.fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Comanda no encontrada.")

        if order["payment_status"] == "PAID":
            raise HTTPException(status_code=400, detail="No se pueden eliminar productos de una orden ya cobrada.")

        cursor.execute("SELECT id FROM order_items WHERE id = ? AND order_id = ?", (item_id, order_id))
        item = cursor.fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Producto no encontrado en esta comanda.")

        # 1. Eliminar modificadores del ítem
        cursor.execute("DELETE FROM order_item_modifiers WHERE order_item_id = ?", (item_id,))

        # 2. Eliminar el ítem
        cursor.execute("DELETE FROM order_items WHERE id = ?", (item_id,))

        # 3. Contar ítems restantes
        cursor.execute("SELECT COUNT(*) as count FROM order_items WHERE order_id = ?", (order_id,))
        remaining_count = cursor.fetchone()["count"]

        if remaining_count == 0:
            order_deleted = True
        else:
            order_deleted = False
            cursor.execute("SELECT SUM(total_price) as subtotal FROM order_items WHERE order_id = ?", (order_id,))
            subtotal_row = cursor.fetchone()
            new_subtotal = float(subtotal_row["subtotal"] or 0.0)
            delivery_fee = float(order["delivery_fee"] or 0.0)
            discount = float(order["discount"] or 0.0)
            new_total = max(0.0, new_subtotal + delivery_fee - discount)

            tax_setting = query_one("SELECT value FROM settings WHERE key = 'tax_rate'")
            tax_rate = float(tax_setting["value"]) if tax_setting and tax_setting.get("value") else 15.0
            base_imponible = new_total / (1 + (tax_rate / 100))
            new_tax_amount = new_total - base_imponible

            local_now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute("""
                UPDATE orders
                SET subtotal = ?,
                    tax_amount = ?,
                    total = ?,
                    updated_at = ?
                WHERE id = ?
            """, (new_subtotal, new_tax_amount, new_total, local_now_str, order_id))

    if order_deleted:
        try:
            from app.services.pdf_generator import delete_order_documents
            delete_order_documents(order_id)
        except Exception as e:
            print(f"Aviso al limpiar PDFs de orden eliminada {order_id}: {e}")
        execute_query("DELETE FROM orders WHERE id = ?", (order_id,))
        return {"status": "order_deleted", "order_id": order_id}
    else:
        try:
            from app.services.pdf_generator import generate_kitchen_ticket_pdf
            generate_kitchen_ticket_pdf(order_id)
        except Exception as e:
            print(f"Aviso regenerando comanda tras eliminar ítem: {e}")
        return get_order_details(order_id)

@router.post("/orders/{order_id}/split-pay")
def split_pay_order(order_id: int, req: OrderSplitPayRequest):
    """Realiza el cobro parcial o total de ítems específicos de una comanda abierta."""
    if not req.item_ids:
        raise HTTPException(status_code=400, detail="Debe seleccionar al menos un producto para cobrar.")

    with get_db() as conn:
        cursor = conn.cursor()

        # Exclusivo: dos cobros simultáneos de la misma cuenta no pueden pasar ambos
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        order = cursor.fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Comanda no encontrada.")

        if order["payment_status"] == "PAID":
            raise HTTPException(status_code=400, detail="Esta comanda ya ha sido cobrada.")

        cursor.execute("SELECT id FROM order_items WHERE order_id = ?", (order_id,))
        current_items = cursor.fetchall()
        all_ids = {r["id"] for r in current_items}
        selected_ids = set(req.item_ids)

        if not selected_ids.issubset(all_ids):
            raise HTTPException(status_code=400, detail="Algunos productos seleccionados no pertenecen a esta comanda.")

        # Obtener o abrir caja activa
        cursor.execute("SELECT id FROM cash_registers WHERE status = 'OPEN' ORDER BY id DESC LIMIT 1")
        open_reg = cursor.fetchone()
        cash_register_id = open_reg["id"] if open_reg else None
        if not cash_register_id:
            cursor.execute("INSERT INTO cash_registers (initial_amount, notes, status) VALUES (0.0, 'Apertura automática del sistema', 'OPEN')")
            cash_register_id = cursor.lastrowid

        local_now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        inv_type = req.invoice_type.upper() if req.invoice_type else "CONSUMIDOR_FINAL"
        c_name = req.customer_name.strip() if req.customer_name else "CONSUMIDOR FINAL"
        c_ident = req.customer_identification.strip() if req.customer_identification else "9999999999999"
        c_email = req.customer_email.strip() if req.customer_email else ""
        c_phone = req.customer_phone.strip() if req.customer_phone else ""
        c_addr = req.customer_address.strip() if req.customer_address else ""
        c_ref = req.customer_reference.strip() if req.customer_reference else ""

        cursor.execute("SELECT value FROM settings WHERE key = 'tax_rate'")
        tax_setting = cursor.fetchone()
        tax_rate = float(tax_setting["value"]) if tax_setting and tax_setting.get("value") else 15.0

        customer_id = upsert_customer(cursor, c_name, c_ident, c_email, c_phone, c_addr, c_ref) or order["customer_id"]

        # CASO A: Cobro total de todos los productos
        if selected_ids == all_ids:
            cursor.execute("""
                UPDATE orders
                SET payment_status = 'PAID',
                    payment_method = ?,
                    cash_received = ?,
                    change_returned = ?,
                    invoice_type = ?,
                    customer_name = ?,
                    customer_identification = ?,
                    customer_email = ?,
                    customer_phone = ?,
                    customer_address = ?,
                    customer_reference = ?,
                    cash_register_id = ?,
                    paid_at = ?,
                    updated_at = ?,
                    notes = ?,
                    customer_id = ?,
                    mix_cash = ?, mix_card = ?, mix_transfer = ?
                WHERE id = ?
            """, (
                req.payment_method, req.cash_received, req.change_returned,
                inv_type, c_name, c_ident, c_email, c_phone, c_addr, c_ref,
                cash_register_id, local_now_str, local_now_str, req.notes,
                customer_id, *resolve_mixed_breakdown(req, float(order["total"] or 0)), order_id
            ))
            paid_order_id = order_id
            rem_order_id = None
            is_full = True

        # CASO B: Cobro Parcial (Cuenta Separada)
        else:
            placeholders = ",".join("?" for _ in req.item_ids)
            cursor.execute(f"SELECT SUM(total_price) as subtotal FROM order_items WHERE id IN ({placeholders})", tuple(req.item_ids))
            paid_subtotal = float(cursor.fetchone()["subtotal"] or 0.0)
            paid_total = paid_subtotal
            base_imp = paid_total / (1 + (tax_rate / 100))
            paid_tax = paid_total - base_imp

            cursor.execute("""
                SELECT COALESCE(MAX(order_number), 0) + 1 as next_num
                FROM orders
                WHERE date(created_at) = date('now', 'localtime')
            """)
            next_num_row = cursor.fetchone()
            new_order_number = next_num_row["next_num"] if next_num_row else 1

            split_notes = req.notes or f"Cobro separado de comanda #{order['order_number']}"
            cursor.execute("""
                INSERT INTO orders (
                    order_number, order_type, table_number,
                    invoice_type, customer_name, customer_identification,
                    customer_email, customer_phone, customer_address, customer_reference,
                    status, payment_status, payment_mode, paid_at, payment_method,
                    subtotal, tax_amount, discount, delivery_fee, total,
                    cash_received, change_returned, notes, cash_register_id,
                    created_at, updated_at, customer_id, mix_cash, mix_card, mix_transfer
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'DELIVERED', 'PAID', 'INMEDIATO', ?, ?, ?, ?, 0.0, 0.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                new_order_number, order["order_type"], order["table_number"],
                inv_type, c_name, c_ident,
                c_email, c_phone, c_addr, c_ref,
                local_now_str, req.payment_method,
                paid_subtotal, paid_tax, paid_total,
                req.cash_received, req.change_returned, split_notes, cash_register_id,
                local_now_str, local_now_str, customer_id,
                *resolve_mixed_breakdown(req, paid_total)
            ))
            paid_order_id = cursor.lastrowid

            # Mover los ítems seleccionados a la nueva orden pagada
            cursor.execute(f"UPDATE order_items SET order_id = ? WHERE id IN ({placeholders})", (paid_order_id, *req.item_ids))

            # Recalcular la orden restante
            cursor.execute("SELECT SUM(total_price) as subtotal FROM order_items WHERE order_id = ?", (order_id,))
            rem_subtotal = float(cursor.fetchone()["subtotal"] or 0.0)
            delivery_fee = float(order["delivery_fee"] or 0.0)
            discount = float(order["discount"] or 0.0)
            rem_total = max(0.0, rem_subtotal + delivery_fee - discount)
            rem_base = rem_total / (1 + (tax_rate / 100))
            rem_tax = rem_total - rem_base

            cursor.execute("""
                UPDATE orders
                SET subtotal = ?,
                    tax_amount = ?,
                    total = ?,
                    updated_at = ?
                WHERE id = ?
            """, (rem_subtotal, rem_tax, rem_total, local_now_str, order_id))
            rem_order_id = order_id
            is_full = False

    # Procesar Facturación Electrónica SRI ANTES de generar PDFs del comprobante pagado
    try:
        from app.services.sri_service import process_order_electronic_invoice
        process_order_electronic_invoice(paid_order_id)
    except Exception as e:
        print(f"Aviso procesando SRI comprobante de pago dividido {paid_order_id}: {e}")

    try:
        from app.services.pdf_generator import generate_order_documents
        generate_order_documents(paid_order_id)
    except Exception as e:
        print(f"Aviso generando comprobante de pago dividido {paid_order_id}: {e}")

    if rem_order_id:
        try:
            from app.services.pdf_generator import generate_kitchen_ticket_pdf
            generate_kitchen_ticket_pdf(rem_order_id)
        except Exception as e:
            print(f"Aviso regenerando comanda remanente: {e}")

    return {
        "status": "success",
        "is_full_payment": is_full,
        "paid_order": get_order_details(paid_order_id),
        "remaining_order": get_order_details(rem_order_id) if rem_order_id else None
    }

@router.delete("/orders/{order_id}")
def delete_order(order_id: int):
    """Elimina o anula una comanda / venta individual (útil para modo de pruebas o corrección)."""
    existing = query_one("SELECT id, sri_xml_path FROM orders WHERE id = ?", (order_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Comanda no encontrada.")

    # 1. Eliminar primero los archivos PDF/XML del disco antes de que ON DELETE CASCADE borre order_documents
    try:
        from app.services.pdf_generator import delete_order_documents
        delete_order_documents(order_id)
    except Exception as e:
        print(f"Aviso al eliminar PDFs de orden {order_id}: {e}")
    if existing.get("sri_xml_path") and os.path.exists(existing["sri_xml_path"]):
        try:
            os.remove(existing["sri_xml_path"])
        except OSError:
            pass

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM order_item_modifiers 
            WHERE order_item_id IN (SELECT id FROM order_items WHERE order_id = ?)
        """, (order_id,))
        cursor.execute("DELETE FROM order_items WHERE order_id = ?", (order_id,))
        cursor.execute("DELETE FROM orders WHERE id = ?", (order_id,))

    return {"status": "deleted", "order_id": order_id}

@router.post("/reset-sales")
def reset_all_sales(x_admin_pin: Optional[str] = Header(default=None)):
    """Elimina todo el historial de ventas, arqueos de caja y todos los PDFs/XMLs de data."""
    _verify_optional_admin_pin(x_admin_pin)

    all_xmls = query_all("SELECT sri_xml_path FROM orders WHERE sri_xml_path IS NOT NULL AND sri_xml_path != ''")
    for row in all_xmls:
        if row.get("sri_xml_path") and os.path.exists(row["sri_xml_path"]):
            try:
                os.remove(row["sri_xml_path"])
            except OSError:
                pass

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM order_item_modifiers")
        cursor.execute("DELETE FROM order_items")
        cursor.execute("DELETE FROM orders")
        cursor.execute("DELETE FROM cash_movements")
        cursor.execute("DELETE FROM cash_registers")

    # Eliminar todos los archivos PDF del directorio data/pdfs
    try:
        from app.services.pdf_generator import delete_all_pdf_documents
        delete_all_pdf_documents()
    except Exception as e:
        print(f"Aviso al limpiar PDFs: {e}")

    return {"message": "Historial de ventas, caja y archivos PDF reseteados exitosamente."}

@router.post("/reset-daily-sales")
def reset_daily_sales(x_admin_pin: Optional[str] = Header(default=None)):
    """Elimina las ventas del día actual y sus PDFs asociados."""
    _verify_optional_admin_pin(x_admin_pin)
    today_orders = query_all("SELECT id, sri_xml_path FROM orders WHERE date(created_at, 'localtime') = date('now', 'localtime')")

    try:
        from app.services.pdf_generator import delete_order_documents
        for o in today_orders:
            delete_order_documents(o["id"])
            if o.get("sri_xml_path") and os.path.exists(o["sri_xml_path"]):
                try:
                    os.remove(o["sri_xml_path"])
                except OSError:
                    pass
    except Exception as e:
        print(f"Aviso al limpiar PDFs diarios: {e}")

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            DELETE FROM order_item_modifiers WHERE order_item_id IN (
                SELECT oi.id FROM order_items oi
                JOIN orders o ON oi.order_id = o.id
                WHERE date(o.created_at, 'localtime') = date('now', 'localtime')
            )
        """)
        cursor.execute("""
            DELETE FROM order_items WHERE order_id IN (
                SELECT id FROM orders WHERE date(created_at, 'localtime') = date('now', 'localtime')
            )
        """)
        cursor.execute("""
            DELETE FROM orders WHERE date(created_at, 'localtime') = date('now', 'localtime')
        """)

    return {"message": "Ventas y PDFs del día reseteados exitosamente."}
