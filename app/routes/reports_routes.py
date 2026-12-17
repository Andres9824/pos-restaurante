from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
import io
from datetime import datetime, timedelta
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from app.database import query_all, query_one
from app.services.payment_breakdown import sales_by_method as compute_sales_by_method

router = APIRouter(prefix="/api/reports", tags=["reports"])

MONTH_NAMES_ES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
                  "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

# Normaliza el nombre del tamaño de pizza para agrupar (cajas por tamaño)
PIZZA_SIZE_SQL = """
    CASE
        WHEN pv.size_name LIKE '%20%' OR pv.size_name LIKE '%ersonal%' OR pv.size_name LIKE '%eque%' THEN 'Personal (20 cm)'
        WHEN pv.size_name LIKE '%28%' OR pv.size_name LIKE '%ediana%' THEN 'Mediana (28 cm)'
        WHEN pv.size_name LIKE '%35%' OR pv.size_name LIKE '%amiliar%' THEN 'Familiar (35 cm)'
        WHEN pv.size_name LIKE '%40%' OR pv.size_name LIKE '%igante%' THEN 'Gigante (40 cm)'
        ELSE COALESCE(pv.size_name, 'Sin tamaño')
    END
"""
SIZE_ORDER = ["Personal (20 cm)", "Mediana (28 cm)", "Familiar (35 cm)", "Gigante (40 cm)"]


def _parse_date(value: str, field: str) -> str:
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").strftime("%Y-%m-%d")
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail=f"Fecha inválida en '{field}'. Usa el formato AAAA-MM-DD.")


def resolve_date_range(range_type: str = "today", start: str = None, end: str = None, month: str = None):
    """Devuelve (filtro_sql, params, etiqueta, dia_unico) para filtrar o.created_at.

    Prioridad: mes específico (AAAA-MM) > rango/fecha exacta (start/end) > rango rápido.
    o.created_at se guarda en hora local de Ecuador.
    """
    if month:
        try:
            m = datetime.strptime(month.strip(), "%Y-%m")
        except ValueError:
            raise HTTPException(status_code=400, detail="Mes inválido. Usa el formato AAAA-MM.")
        first = m.strftime("%Y-%m-01")
        nxt = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
        last = (nxt - timedelta(days=1)).strftime("%Y-%m-%d")
        return ("date(o.created_at) BETWEEN ? AND ?", (first, last),
                f"{MONTH_NAMES_ES[m.month - 1]} {m.year}", None)

    if start or end:
        s = _parse_date(start or end, "start")
        e = _parse_date(end or start, "end")
        if s > e:
            s, e = e, s
        label = s if s == e else f"{s} al {e}"
        return ("date(o.created_at) BETWEEN ? AND ?", (s, e), label, s if s == e else None)

    today = datetime.now().strftime("%Y-%m-%d")
    if range_type == "today":
        return ("date(o.created_at) = ?", (today,), "Hoy", today)
    if range_type == "week":
        return ("date(o.created_at) >= date('now', 'localtime', '-7 days')", (), "Últimos 7 días", None)
    if range_type == "month":
        return ("date(o.created_at) >= date('now', 'localtime', '-30 days')", (), "Últimos 30 días", None)
    return ("1=1", (), "Histórico completo", None)


def pizza_sizes_summary(date_filter: str, params: tuple):
    """Pizzas vendidas por tamaño, separando salón de para llevar / delivery (cajas necesarias)."""
    rows = query_all(f"""
        SELECT {PIZZA_SIZE_SQL} as size_label,
               COALESCE(SUM(oi.quantity), 0) as total_qty,
               COALESCE(SUM(CASE WHEN o.order_type IN ('TAKEOUT', 'DELIVERY') THEN oi.quantity ELSE 0 END), 0) as takeaway_qty,
               COALESCE(SUM(CASE WHEN o.order_type = 'LOCAL' THEN oi.quantity ELSE 0 END), 0) as local_qty
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        LEFT JOIN product_variants pv ON oi.variant_id = pv.id
        WHERE {date_filter} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID') AND p.is_pizza = 1
        GROUP BY size_label
    """, params)
    by_label = {r["size_label"]: r for r in rows}
    ordered = [s for s in SIZE_ORDER] + sorted(k for k in by_label if k not in SIZE_ORDER)
    result = []
    for label in ordered:
        r = by_label.get(label)
        if not r and label not in SIZE_ORDER:
            continue
        result.append({
            "size": label,
            "total_qty": int(r["total_qty"]) if r else 0,
            "takeaway_qty": int(r["takeaway_qty"]) if r else 0,
            "local_qty": int(r["local_qty"]) if r else 0,
        })
    return result


@router.get("/dashboard")
def get_dashboard_metrics(
    range_type: str = Query("today", pattern="^(today|week|month|all|custom)$"),
    start: str = None,
    end: str = None,
    month: str = None,
):
    date_filter, date_params, range_label, single_day = resolve_date_range(range_type, start, end, month)

    # 1. KPIs Generales
    kpi_query = f"""
        SELECT 
            COUNT(o.id) as total_orders,
            COALESCE(SUM(o.total), 0) as total_sales,
            COALESCE(AVG(o.total), 0) as avg_ticket,
            COALESCE(SUM(o.delivery_fee), 0) as total_delivery_fees
        FROM orders o
        WHERE {date_filter} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
    """
    kpis = query_one(kpi_query, date_params)

    # Total pizzas vendidas
    pizzas_query = f"""
        SELECT COALESCE(SUM(oi.quantity), 0) as total_pizzas
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        WHERE {date_filter} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID') AND p.is_pizza = 1
    """
    pizzas_row = query_one(pizzas_query, date_params)
    total_pizzas = pizzas_row["total_pizzas"] if pizzas_row else 0

    # 2. Ventas por Día / Fecha
    sales_by_date = query_all(f"""
        SELECT date(o.created_at) as sale_date,
               COUNT(o.id) as order_count,
               COALESCE(SUM(o.total), 0) as total_amount
        FROM orders o
        WHERE {date_filter} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
        GROUP BY date(o.created_at)
        ORDER BY sale_date ASC
    """, date_params)

    # 2.1 Ventas por Hora (Específico para "today" o análisis horario del día)
    sales_by_hour = []
    peak_hour_info = None
    if single_day:
        hourly_rows = query_all("""
            SELECT strftime('%H:00', o.created_at) as sale_hour,
                   COUNT(o.id) as order_count,
                   COALESCE(SUM(o.total), 0) as total_amount
            FROM orders o
            WHERE date(o.created_at) = ? AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
            GROUP BY strftime('%H:00', o.created_at)
            ORDER BY sale_hour ASC
        """, (single_day,))
        hour_map = {r["sale_hour"]: r for r in hourly_rows}

        # Generar rango continuo de horas (por defecto de 11:00 a 23:00, o expandido según pedidos)
        start_h = 11
        end_h = 23
        if hourly_rows:
            hours_int = [int(r["sale_hour"].split(":")[0]) for r in hourly_rows]
            start_h = min(start_h, min(hours_int))
            end_h = max(end_h, max(hours_int))

        for h in range(start_h, end_h + 1):
            h_str = f"{h:02d}:00"
            r = hour_map.get(h_str)
            amt = round(float(r["total_amount"]), 2) if r else 0.0
            cnt = int(r["order_count"]) if r else 0
            sales_by_hour.append({
                "sale_hour": h_str,
                "order_count": cnt,
                "total_amount": amt
            })

        if hourly_rows:
            best_h = max(hourly_rows, key=lambda x: float(x["total_amount"]))
            if float(best_h["total_amount"]) > 0:
                peak_hour_info = {
                    "hour": best_h["sale_hour"],
                    "amount": round(float(best_h["total_amount"]), 2),
                    "orders": int(best_h["order_count"])
                }

    # 3. Ventas por Método de Pago (los pagos mixtos se reparten en efectivo / tarjeta / transferencia)
    payment_breakdown = compute_sales_by_method(date_filter, date_params)
    sales_by_payment = payment_breakdown["rows"]

    # 4. Ventas por Tipo de Pedido (Local, Llevar, Delivery)
    sales_by_type = query_all(f"""
        SELECT o.order_type,
               COUNT(o.id) as order_count,
               COALESCE(SUM(o.total), 0) as total_amount
        FROM orders o
        WHERE {date_filter} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
        GROUP BY o.order_type
    """, date_params)

    total_sales_float = round(float(kpis["total_sales"] or 0), 2)
    type_labels = {
        "LOCAL": "Salón / Mesas",
        "DELIVERY": "Delivery a Domicilio",
        "TAKEOUT": "Para Llevar"
    }
    type_icons = {
        "LOCAL": "utensils",
        "DELIVERY": "bike",
        "TAKEOUT": "shopping-bag"
    }
    enriched_channels = []
    for st in sales_by_type:
        amt = round(float(st["total_amount"] or 0), 2)
        pct = round((amt / total_sales_float * 100), 1) if total_sales_float > 0 else 0.0
        enriched_channels.append({
            "order_type": st["order_type"],
            "label": type_labels.get(st["order_type"], st["order_type"]),
            "icon": type_icons.get(st["order_type"], "tag"),
            "order_count": int(st["order_count"] or 0),
            "total_amount": amt,
            "percentage": pct
        })

    # 5. Top 5 Pizzas más vendidas
    top_pizzas = query_all(f"""
        SELECT p.name as product_name,
               SUM(oi.quantity) as total_qty,
               SUM(oi.total_price) as total_revenue
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        WHERE {date_filter} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
        GROUP BY p.id
        ORDER BY total_qty DESC
        LIMIT 5
    """, date_params)

    # 6. Insights Inteligentes para la cabecera
    best_day_info = None
    if not single_day and sales_by_date:
        best_d = max(sales_by_date, key=lambda x: float(x["total_amount"]))
        if float(best_d["total_amount"]) > 0:
            best_day_info = {
                "date": best_d["sale_date"],
                "amount": round(float(best_d["total_amount"]), 2),
                "orders": int(best_d["order_count"])
            }

    top_channel_info = None
    if enriched_channels and total_sales_float > 0:
        best_chan = max(enriched_channels, key=lambda x: x["total_amount"])
        top_channel_info = best_chan

    top_pizza_info = None
    if top_pizzas and int(total_pizzas or 0) > 0:
        tp = top_pizzas[0]
        tp_qty = int(tp["total_qty"])
        tp_pct = round((tp_qty / int(total_pizzas) * 100), 1)
        top_pizza_info = {
            "name": tp["product_name"],
            "qty": tp_qty,
            "revenue": round(float(tp["total_revenue"]), 2),
            "percentage": tp_pct
        }

    insights = {
        "peak_hour": peak_hour_info,
        "best_day": best_day_info,
        "top_channel": top_channel_info,
        "top_pizza": top_pizza_info,
        "avg_daily_sales": round(total_sales_float / max(len(sales_by_date), 1), 2) if sales_by_date else 0.0
    }

    return {
        "kpis": {
            "total_sales": total_sales_float,
            "total_orders": int(kpis["total_orders"] or 0),
            "avg_ticket": round(float(kpis["avg_ticket"] or 0), 2),
            "total_pizzas": int(total_pizzas or 0),
            "total_delivery_fees": round(float(kpis["total_delivery_fees"] or 0), 2)
        },
        "sales_by_date": sales_by_date,
        "sales_by_hour": sales_by_hour,
        "sales_by_payment": sales_by_payment,
        "sales_by_type": sales_by_type,
        "sales_by_type_detail": enriched_channels,
        "top_pizzas": top_pizzas,
        "pizza_sizes": pizza_sizes_summary(date_filter, date_params),
        "mixed_payments_total": payment_breakdown["totals"]["MIXTO"],
        "range_label": range_label,
        "is_single_day": bool(single_day),
        "insights": insights
    }

@router.get("/export-excel")
def export_sales_excel(
    range_type: str = Query("all", pattern="^(today|week|month|all|custom)$"),
    start: str = None,
    end: str = None,
    month: str = None,
):
    # Periodo del reporte: mes específico (consolidado mensual), rango de fechas o histórico completo
    f, fp, period_label, _ = resolve_date_range(range_type, start, end, month)
    f_cm = f.replace("o.created_at", "cm.created_at")
    wb = openpyxl.Workbook()
    
    # Fuentes y estilos
    title_font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    bold_font = Font(name="Calibri", size=11, bold=True)
    normal_font = Font(name="Calibri", size=11)
    italic_font = Font(name="Calibri", size=10, italic=True)
    
    header_fill = PatternFill(start_color="B45309", end_color="B45309", fill_type="solid") # Ámbar Dorado / Pizzería
    dark_fill = PatternFill(start_color="1C1917", end_color="1C1917", fill_type="solid") # Stone 900
    green_fill = PatternFill(start_color="047857", end_color="047857", fill_type="solid")
    blue_fill = PatternFill(start_color="1D4ED8", end_color="1D4ED8", fill_type="solid")
    alt_fill = PatternFill(start_color="F9FAFB", end_color="F9FAFB", fill_type="solid")
    
    thin_border = Border(
        left=Side(style='thin', color='E5E7EB'),
        right=Side(style='thin', color='E5E7EB'),
        top=Side(style='thin', color='E5E7EB'),
        bottom=Side(style='thin', color='E5E7EB')
    )

    # ------------------ HOJA 1: RESUMEN EJECUTIVO ------------------
    ws_summary = wb.active
    ws_summary.title = "Resumen de Ventas"
    ws_summary.views.sheetView[0].showGridLines = True

    # Encabezado
    ws_summary.merge_cells("A1:G2")
    title_cell = ws_summary["A1"]
    title_cell.value = f"MI RESTAURANTE - REPORTE DE VENTAS • {period_label.upper()}"
    title_cell.font = title_font
    title_cell.fill = dark_fill
    title_cell.alignment = Alignment(horizontal="center", vertical="center")

    ws_summary["A3"] = f"Generado el: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} • Emisor: Nombre del Propietario • RUC: 0000000000001"
    ws_summary["A3"].font = italic_font
    ws_summary["A4"] = f"Periodo del reporte: {period_label}" + (f" ({fp[0]} al {fp[1]})" if len(fp) == 2 and fp[0] != fp[1] else "")
    ws_summary["A4"].font = bold_font

    # Obtener Métricas Generales
    general_kpis = query_one(f"""
        SELECT COUNT(id) as total_orders,
               COALESCE(SUM(total), 0) as total_sales,
               COALESCE(AVG(total), 0) as avg_ticket,
               COALESCE(SUM(subtotal), 0) as total_subtotal,
               COALESCE(SUM(tax_amount), 0) as total_tax,
               COALESCE(SUM(delivery_fee), 0) as total_delivery_fees,
               COALESCE(SUM(discount), 0) as total_discounts
        FROM orders o WHERE {f} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
    """, fp) or {}

    total_pizzas = query_one(f"""
        SELECT COALESCE(SUM(oi.quantity), 0) as total_pizzas
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        WHERE {f} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID') AND p.is_pizza = 1
    """, fp)
    total_pizzas_count = total_pizzas["total_pizzas"] if total_pizzas else 0

    sales_by_invoice = query_all(f"""
        SELECT invoice_type, COUNT(id) as order_count, COALESCE(SUM(total), 0) as total_amount
        FROM orders o WHERE {f} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
        GROUP BY invoice_type
    """, fp)

    sales_cf = next((s for s in sales_by_invoice if s["invoice_type"] == "CONSUMIDOR_FINAL"), {"order_count": 0, "total_amount": 0})
    sales_fac = next((s for s in sales_by_invoice if s["invoice_type"] == "FACTURA"), {"order_count": 0, "total_amount": 0})

    # Métricas de Movimientos de Caja (Entradas y Salidas)
    cash_movs_kpis = query_one(f"""
        SELECT COALESCE(SUM(CASE WHEN type = 'INGRESO' THEN amount ELSE 0 END), 0) as total_ingresos,
               COALESCE(SUM(CASE WHEN type = 'EGRESO' THEN amount ELSE 0 END), 0) as total_egresos,
               COUNT(id) as total_movements
        FROM cash_movements cm WHERE {f_cm}
    """, fp) or {"total_ingresos": 0, "total_egresos": 0, "total_movements": 0}

    total_ingresos_caja = float(cash_movs_kpis["total_ingresos"])
    total_egresos_caja = float(cash_movs_kpis["total_egresos"])
    flujo_neto_caja = total_ingresos_caja - total_egresos_caja

    ws_summary["A5"] = "INDICADOR PRINCIPAL"
    ws_summary["B5"] = "VALOR ACUMULADO"
    ws_summary["A5"].font = header_font
    ws_summary["A5"].fill = header_fill
    ws_summary["B5"].font = header_font
    ws_summary["B5"].fill = header_fill

    total_sales_acc = float(general_kpis.get("total_sales", 0) or 0)
    total_tax_acc = float(general_kpis.get("total_tax", 0) or 0)
    total_base_sin_iva = max(0.0, total_sales_acc - total_tax_acc)
    pay = compute_sales_by_method(f, fp)["totals"]

    summary_rows = [
        ("Total de Pedidos Realizados", general_kpis.get("total_orders", 0)),
        ("Ventas Totales Facturadas ($)", f"${total_sales_acc:.2f}"),
        ("Subtotal sin IVA ($)", f"${total_base_sin_iva:.2f}"),
        ("IVA 15% Recaudado ($)", f"${total_tax_acc:.2f}"),
        ("Recaudación por Envíos Delivery ($)", f"${general_kpis.get('total_delivery_fees', 0):.2f}"),
        ("Descuentos Otorgados ($)", f"${general_kpis.get('total_discounts', 0):.2f}"),
        ("Ticket Promedio por Pedido ($)", f"${general_kpis.get('avg_ticket', 0):.2f}"),
        ("Total de Pizzas Horneadas (Uds)", total_pizzas_count),
        ("Ventas Consumidor Final ($)", f"${float(sales_cf['total_amount']):.2f} ({sales_cf['order_count']} pedidos)"),
        ("Ventas Factura con Datos ($)", f"${float(sales_fac['total_amount']):.2f} ({sales_fac['order_count']} facturas)"),
        ("Cobrado en Efectivo ($)", f"${pay['EFECTIVO']:.2f}"),
        ("Cobrado con Tarjeta ($)", f"${pay['TARJETA']:.2f}"),
        ("Cobrado por Transferencia / DeUna ($)", f"${pay['TRANSFERENCIA']:.2f}"),
        ("  └ de ello, en Pagos Mixtos ($)", f"${pay['MIXTO']:.2f}"),
        ("Ingresos Extra Registrados en Caja ($)", f"${total_ingresos_caja:.2f}"),
        ("Egresos / Gastos Registrados de Caja ($)", f"${total_egresos_caja:.2f}"),
        ("Balance Neto de Movimientos de Caja ($)", f"${flujo_neto_caja:.2f}")
    ]

    for idx, (label, val) in enumerate(summary_rows, start=6):
        ws_summary[f"A{idx}"] = label
        ws_summary[f"B{idx}"] = val
        ws_summary[f"A{idx}"].font = bold_font
        ws_summary[f"B{idx}"].font = normal_font
        ws_summary[f"A{idx}"].border = thin_border
        ws_summary[f"B{idx}"].border = thin_border

    ws_summary.column_dimensions["A"].width = 42
    ws_summary.column_dimensions["B"].width = 28

    # ------------------ HOJA 2: HISTORIAL DE PEDIDOS ------------------
    ws_orders = wb.create_sheet(title="Historial de Pedidos")
    ws_orders.views.sheetView[0].showGridLines = True

    headers_orders = [
        "ID Pedido", "N° Ticket", "Fecha y Hora", "Tipo Comprobante", 
        "Identificación (Cédula/RUC)", "Nombre del Cliente / Receptor", "Teléfono", "Email", 
        "Canal de Atención", "Mesa", "Dirección Entrega", "Referencia / Ubicación Entrega", "Método de Pago", 
        "Subtotal sin IVA ($)", "IVA ($)", "Descuento ($)", "Envío ($)", "Total Facturado ($)", 
        "Estado Pedido", "Estado SRI", "Notas del Pedido"
    ]
    for col_num, h_text in enumerate(headers_orders, start=1):
        cell = ws_orders.cell(row=1, column=col_num)
        cell.value = h_text
        cell.font = header_font
        cell.fill = dark_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    orders = query_all(f"""
        SELECT o.id, o.order_number, o.created_at, o.invoice_type,
               CASE 
                   WHEN o.invoice_type = 'FACTURA' 
                   THEN COALESCE(NULLIF(o.customer_identification, '9999999999999'), c.identification, '9999999999999')
                   ELSE o.customer_identification
               END as customer_identification,
               CASE
                   WHEN o.invoice_type = 'FACTURA'
                   THEN COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), NULLIF(c.name, 'CONSUMIDOR FINAL'), o.customer_name, 'CONSUMIDOR FINAL')
                   ELSE COALESCE(o.customer_name, 'CONSUMIDOR FINAL')
               END as customer_name,
               COALESCE(NULLIF(o.customer_phone, ''), c.phone, '-') as customer_phone,
               COALESCE(NULLIF(o.customer_email, ''), c.email, '-') as customer_email,
               COALESCE(NULLIF(o.customer_address, ''), c.address, '-') as customer_address,
               COALESCE(NULLIF(o.customer_reference, ''), c.reference, '-') as customer_reference,
               o.order_type, o.table_number, o.payment_method,
               o.subtotal, o.tax_amount, o.discount, o.delivery_fee, o.total,
               o.status, o.sri_status, COALESCE(o.notes, '') as notes
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        WHERE {f} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
        ORDER BY o.id DESC
    """, fp)

    status_map = {'PENDING': 'Pendiente', 'KITCHEN': 'En Cocina', 'READY': 'Listo', 'DELIVERED': 'Entregado', 'COMPLETED': 'Cobrado', 'CANCELLED': 'Anulado'}

    for row_idx, o in enumerate(orders, start=2):
        tipo_comprobante = "FACTURA" if o["invoice_type"] == "FACTURA" else "CONSUMIDOR FINAL"
        tipo_canal = "Salón / Mesa" if o["order_type"] == "LOCAL" else ("Para Llevar" if o["order_type"] == "TAKEOUT" else "Delivery")
        
        ws_orders.cell(row=row_idx, column=1, value=o["id"]) # ID Pedido para cruce relacional
        ws_orders.cell(row=row_idx, column=2, value=f"#{o['order_number']}")
        ws_orders.cell(row=row_idx, column=3, value=str(o["created_at"]))
        ws_orders.cell(row=row_idx, column=4, value=tipo_comprobante)
        ws_orders.cell(row=row_idx, column=5, value=str(o["customer_identification"]))
        ws_orders.cell(row=row_idx, column=6, value=str(o["customer_name"]))
        ws_orders.cell(row=row_idx, column=7, value=str(o["customer_phone"]))
        ws_orders.cell(row=row_idx, column=8, value=str(o["customer_email"]))
        ws_orders.cell(row=row_idx, column=9, value=tipo_canal)
        ws_orders.cell(row=row_idx, column=10, value=str(o["table_number"] or "-"))
        ws_orders.cell(row=row_idx, column=11, value=str(o["customer_address"]))
        ws_orders.cell(row=row_idx, column=12, value=str(o["customer_reference"]))
        ws_orders.cell(row=row_idx, column=13, value=str(o["payment_method"]))
        ord_total = float(o["total"] or 0)
        ord_tax = float(o["tax_amount"] or 0)
        ord_base_sin_iva = max(0.0, ord_total - ord_tax)
        ws_orders.cell(row=row_idx, column=14, value=round(ord_base_sin_iva, 2))
        ws_orders.cell(row=row_idx, column=15, value=round(ord_tax, 2))
        ws_orders.cell(row=row_idx, column=16, value=round(float(o["discount"] or 0), 2))
        ws_orders.cell(row=row_idx, column=17, value=round(float(o["delivery_fee"] or 0), 2))
        ws_orders.cell(row=row_idx, column=18, value=round(ord_total, 2))
        ws_orders.cell(row=row_idx, column=19, value=str(status_map.get(o["status"], o["status"])))
        ws_orders.cell(row=row_idx, column=20, value=str(o["sri_status"] or "NO_APLICA"))
        ws_orders.cell(row=row_idx, column=21, value=str(o["notes"]))

        for c_idx in range(1, 22):
            cell = ws_orders.cell(row=row_idx, column=c_idx)
            cell.border = thin_border
            if row_idx % 2 == 1:
                cell.fill = alt_fill

    for col in ws_orders.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws_orders.column_dimensions[col_letter].width = max(max_len + 3, 12)

    # ------------------ HOJA 3: DETALLE DE PRODUCTOS VENDIDOS (CON ID PEDIDO) ------------------
    ws_items = wb.create_sheet(title="Detalle Productos Vendidos")
    ws_items.views.sheetView[0].showGridLines = True

    headers_items = [
        "ID Pedido", "N° Ticket", "Fecha y Hora", "Tipo Comprobante", "Canal de Atención", 
        "Cliente / Receptor", "Cédula / RUC", "Teléfono", "Dirección Entrega",
        "Categoría", "Producto", "Tamaño / Presentación", "Sabores / Combinación", "Extras / Modificadores",
        "Cantidad", "Precio Unitario ($)", "Total Ítem ($)", "Instrucciones / Notas Ítem"
    ]
    for col_num, h_text in enumerate(headers_items, start=1):
        cell = ws_items.cell(row=1, column=col_num)
        cell.value = h_text
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    items_detail = query_all(f"""
        SELECT oi.id as item_id,
               oi.order_id,
               o.order_number,
               o.created_at as order_date,
               o.invoice_type,
               o.order_type,
               CASE
                   WHEN o.invoice_type = 'FACTURA'
                   THEN COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), NULLIF(c.name, 'CONSUMIDOR FINAL'), o.customer_name, 'CONSUMIDOR FINAL')
                   ELSE COALESCE(o.customer_name, 'CONSUMIDOR FINAL')
               END as customer_name,
               CASE 
                   WHEN o.invoice_type = 'FACTURA' 
                   THEN COALESCE(NULLIF(o.customer_identification, '9999999999999'), c.identification, '9999999999999')
                   ELSE o.customer_identification
               END as customer_identification,
               COALESCE(NULLIF(o.customer_phone, ''), c.phone, '-') as customer_phone,
               COALESCE(NULLIF(o.customer_address, ''), c.address, '-') as customer_address,
               COALESCE(cat.name, 'General') as category_name,
               p.name as product_name,
               COALESCE(pv.size_name, 'Único / Estándar') as variant_name,
               COALESCE(oi.flavor_details, '') as flavor_details,
               (
                   SELECT GROUP_CONCAT(oim.name || ' (+$' || printf('%.2f', oim.price) || ')', ', ')
                   FROM order_item_modifiers oim
                   WHERE oim.order_item_id = oi.id
               ) as modifiers_list,
               oi.quantity,
               oi.unit_price,
               oi.total_price,
               COALESCE(oi.notes, '') as item_notes
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        LEFT JOIN categories cat ON p.category_id = cat.id
        LEFT JOIN product_variants pv ON oi.variant_id = pv.id
        LEFT JOIN customers c ON o.customer_id = c.id
        WHERE {f} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
        ORDER BY o.id DESC, oi.id ASC
    """, fp)

    for row_idx, it in enumerate(items_detail, start=2):
        tipo_comprobante = "FACTURA" if it["invoice_type"] == "FACTURA" else "CONSUMIDOR FINAL"
        canal_item = "Salón / Mesa" if it["order_type"] == "LOCAL" else ("Para Llevar" if it["order_type"] == "TAKEOUT" else "Delivery")

        ws_items.cell(row=row_idx, column=1, value=it["order_id"]) # ID Pedido de cruce relacional
        ws_items.cell(row=row_idx, column=2, value=f"#{it['order_number']}")
        ws_items.cell(row=row_idx, column=3, value=str(it["order_date"]))
        ws_items.cell(row=row_idx, column=4, value=tipo_comprobante)
        ws_items.cell(row=row_idx, column=5, value=canal_item)
        ws_items.cell(row=row_idx, column=6, value=str(it["customer_name"]))
        ws_items.cell(row=row_idx, column=7, value=str(it["customer_identification"]))
        ws_items.cell(row=row_idx, column=8, value=str(it["customer_phone"]))
        ws_items.cell(row=row_idx, column=9, value=str(it["customer_address"]))
        ws_items.cell(row=row_idx, column=10, value=str(it["category_name"]))
        ws_items.cell(row=row_idx, column=11, value=str(it["product_name"]))
        ws_items.cell(row=row_idx, column=12, value=str(it["variant_name"]))
        ws_items.cell(row=row_idx, column=13, value=str(it["flavor_details"] or "-"))
        ws_items.cell(row=row_idx, column=14, value=str(it["modifiers_list"] or "-"))
        ws_items.cell(row=row_idx, column=15, value=it["quantity"])
        ws_items.cell(row=row_idx, column=16, value=round(float(it["unit_price"] or 0), 2))
        ws_items.cell(row=row_idx, column=17, value=round(float(it["total_price"] or 0), 2))
        ws_items.cell(row=row_idx, column=18, value=str(it["item_notes"] or "-"))

        for c_idx in range(1, 19):
            cell = ws_items.cell(row=row_idx, column=c_idx)
            cell.border = thin_border
            if row_idx % 2 == 1:
                cell.fill = alt_fill

    for col in ws_items.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws_items.column_dimensions[col_letter].width = max(max_len + 3, 12)

    # ------------------ HOJA 4: RESUMEN Y RANKING POR PRODUCTO ------------------
    ws_prods = wb.create_sheet(title="Resumen por Producto")
    ws_prods.views.sheetView[0].showGridLines = True

    headers_prods = ["Categoría", "Producto", "Tamaño / Variante", "Cantidad Vendida (Uds)", "Total Recaudado ($)", "Precio Promedio ($)"]
    for col_num, h_text in enumerate(headers_prods, start=1):
        cell = ws_prods.cell(row=1, column=col_num)
        cell.value = h_text
        cell.font = header_font
        cell.fill = green_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    prod_sales = query_all(f"""
        SELECT c.name as category_name,
               p.name as product_name,
               COALESCE(pv.size_name, 'Único / Estándar') as variant_name,
               SUM(oi.quantity) as total_qty,
               SUM(oi.total_price) as total_revenue,
               AVG(oi.unit_price) as avg_unit_price
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        JOIN categories c ON p.category_id = c.id
        LEFT JOIN product_variants pv ON oi.variant_id = pv.id
        WHERE {f} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
        GROUP BY p.id, pv.id
        ORDER BY total_qty DESC, total_revenue DESC
    """, fp)

    for row_idx, ps in enumerate(prod_sales, start=2):
        ws_prods.cell(row=row_idx, column=1, value=ps["category_name"])
        ws_prods.cell(row=row_idx, column=2, value=ps["product_name"])
        ws_prods.cell(row=row_idx, column=3, value=ps["variant_name"])
        ws_prods.cell(row=row_idx, column=4, value=ps["total_qty"])
        ws_prods.cell(row=row_idx, column=5, value=round(float(ps["total_revenue"] or 0), 2))
        ws_prods.cell(row=row_idx, column=6, value=round(float(ps["avg_unit_price"] or 0), 2))

        for c_idx in range(1, 7):
            cell = ws_prods.cell(row=row_idx, column=c_idx)
            cell.border = thin_border
            if row_idx % 2 == 1:
                cell.fill = alt_fill

    for col in ws_prods.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws_prods.column_dimensions[col_letter].width = max(max_len + 3, 14)

    # ------------------ HOJA 5: MOVIMIENTOS DE CAJA (ENTRADAS Y SALIDAS) ------------------
    ws_cash = wb.create_sheet(title="Movimientos de Caja")
    ws_cash.views.sheetView[0].showGridLines = True

    headers_cash = [
        "ID Movimiento", "N° Turno Caja", "Fecha y Hora", "Tipo de Movimiento",
        "Monto ($)", "Motivo / Concepto", "Estado del Turno",
        "Apertura del Turno", "Cierre del Turno"
    ]
    for col_num, h_text in enumerate(headers_cash, start=1):
        cell = ws_cash.cell(row=1, column=col_num)
        cell.value = h_text
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    cash_movements = query_all(f"""
        SELECT cm.id, cm.cash_register_id, cm.type, cm.amount, cm.reason, cm.created_at,
               COALESCE(cr.status, 'DESCONOCIDO') as register_status,
               COALESCE(cr.opened_at, '-') as opened_at,
               COALESCE(cr.closed_at, 'En Curso') as closed_at
        FROM cash_movements cm
        LEFT JOIN cash_registers cr ON cm.cash_register_id = cr.id
        WHERE {f_cm}
        ORDER BY cm.id DESC
    """, fp)

    green_font = Font(name="Calibri", size=11, bold=True, color="047857")
    red_font = Font(name="Calibri", size=11, bold=True, color="B91C1C")

    for row_idx, cm in enumerate(cash_movements, start=2):
        is_ingreso = (cm["type"] == "INGRESO")
        tipo_label = "INGRESO (+)" if is_ingreso else "EGRESO (-)"
        monto_val = round(float(cm["amount"] or 0), 2)
        if not is_ingreso:
            monto_val = -monto_val

        ws_cash.cell(row=row_idx, column=1, value=cm["id"])
        ws_cash.cell(row=row_idx, column=2, value=f"Turno #{cm['cash_register_id']}")
        ws_cash.cell(row=row_idx, column=3, value=str(cm["created_at"]))
        ws_cash.cell(row=row_idx, column=4, value=tipo_label)
        
        m_cell = ws_cash.cell(row=row_idx, column=5, value=monto_val)
        m_cell.font = green_font if is_ingreso else red_font

        ws_cash.cell(row=row_idx, column=6, value=str(cm["reason"] or "-"))
        ws_cash.cell(row=row_idx, column=7, value="Abierto" if cm["register_status"] == "OPEN" else "Cerrado")
        ws_cash.cell(row=row_idx, column=8, value=str(cm["opened_at"]))
        ws_cash.cell(row=row_idx, column=9, value=str(cm["closed_at"]))

        for c_idx in range(1, 10):
            cell = ws_cash.cell(row=row_idx, column=c_idx)
            cell.border = thin_border
            if row_idx % 2 == 1:
                cell.fill = alt_fill

    for col in ws_cash.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws_cash.column_dimensions[col_letter].width = max(max_len + 3, 14)

    # ------------------ HOJA: CONSOLIDADO DIARIO (una fila por día del periodo + total) ------------------
    ws_daily = wb.create_sheet(title="Consolidado Diario", index=1)
    ws_daily.views.sheetView[0].showGridLines = True
    headers_daily = [
        "Fecha", "Día", "N° Pedidos", "Facturas", "Pizzas (Uds)", "Subtotal sin IVA ($)", "IVA ($)",
        "Envíos ($)", "Efectivo ($)", "Tarjeta ($)", "Transferencia ($)", "Total Vendido ($)"
    ]
    for col_num, h_text in enumerate(headers_daily, start=1):
        cell = ws_daily.cell(row=1, column=col_num, value=h_text)
        cell.font = header_font
        cell.fill = dark_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    daily_orders = query_all(f"""
        SELECT date(o.created_at) as d, o.id, o.invoice_type, o.total, o.tax_amount, o.delivery_fee,
               o.payment_method, o.mix_cash, o.mix_card, o.mix_transfer,
               (SELECT COALESCE(SUM(oi.quantity), 0) FROM order_items oi JOIN products p ON p.id = oi.product_id
                 WHERE oi.order_id = o.id AND p.is_pizza = 1) as pizzas
        FROM orders o
        WHERE {f} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
        ORDER BY o.created_at ASC
    """, fp)
    from app.services.payment_breakdown import order_payment_parts
    days = {}
    for o in daily_orders:
        d = days.setdefault(o["d"], {"orders": 0, "invoices": 0, "pizzas": 0, "tax": 0.0, "delivery": 0.0,
                                     "EFECTIVO": 0.0, "TARJETA": 0.0, "TRANSFERENCIA": 0.0, "total": 0.0})
        d["orders"] += 1
        d["invoices"] += 1 if o["invoice_type"] == "FACTURA" else 0
        d["pizzas"] += int(o["pizzas"] or 0)
        d["tax"] += float(o["tax_amount"] or 0)
        d["delivery"] += float(o["delivery_fee"] or 0)
        d["total"] += float(o["total"] or 0)
        for m, amt in order_payment_parts(o).items():
            d[m] += amt

    # En un mes específico se listan todos los días (también los que no tuvieron ventas)
    day_keys = sorted(days)
    if month and len(fp) == 2:
        cur = datetime.strptime(fp[0], "%Y-%m-%d")
        last_day = datetime.strptime(fp[1], "%Y-%m-%d")
        day_keys = []
        while cur <= last_day:
            day_keys.append(cur.strftime("%Y-%m-%d"))
            cur += timedelta(days=1)

    weekday_es = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
    totals_row = {k: 0 for k in ["orders", "invoices", "pizzas", "tax", "delivery", "EFECTIVO", "TARJETA", "TRANSFERENCIA", "total"]}
    row_idx = 1
    for row_idx, day in enumerate(day_keys, start=2):
        d = days.get(day, {k: 0 for k in totals_row})
        for k in totals_row:
            totals_row[k] += d[k]
        values = [
            day, weekday_es[datetime.strptime(day, "%Y-%m-%d").weekday()], d["orders"], d["invoices"], d["pizzas"],
            round(d["total"] - d["tax"], 2), round(d["tax"], 2), round(d["delivery"], 2),
            round(d["EFECTIVO"], 2), round(d["TARJETA"], 2), round(d["TRANSFERENCIA"], 2), round(d["total"], 2),
        ]
        for c_idx, val in enumerate(values, start=1):
            cell = ws_daily.cell(row=row_idx, column=c_idx, value=val)
            cell.border = thin_border
            if c_idx >= 6:
                cell.number_format = '"$"#,##0.00'
            if row_idx % 2 == 1:
                cell.fill = alt_fill

    total_values = [
        "TOTAL", period_label, totals_row["orders"], totals_row["invoices"], totals_row["pizzas"],
        round(totals_row["total"] - totals_row["tax"], 2), round(totals_row["tax"], 2), round(totals_row["delivery"], 2),
        round(totals_row["EFECTIVO"], 2), round(totals_row["TARJETA"], 2), round(totals_row["TRANSFERENCIA"], 2),
        round(totals_row["total"], 2),
    ]
    for c_idx, val in enumerate(total_values, start=1):
        cell = ws_daily.cell(row=row_idx + 1, column=c_idx, value=val)
        cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.border = thin_border
        if c_idx >= 6:
            cell.number_format = '"$"#,##0.00'
    for c_idx, width in enumerate([13, 12, 11, 10, 12, 18, 12, 12, 14, 14, 16, 16], start=1):
        ws_daily.column_dimensions[openpyxl.utils.get_column_letter(c_idx)].width = width
    ws_daily.freeze_panes = "A2"

    # ------------------ HOJA: TAMAÑOS DE PIZZA (cajas a pedir) ------------------
    ws_sizes = wb.create_sheet(title="Tamaños de Pizza", index=2)
    ws_sizes.views.sheetView[0].showGridLines = True
    headers_sizes = ["Tamaño", "Pizzas Vendidas (Uds)", "Para Llevar + Delivery (cajas)", "Consumidas en Salón", "% del Total"]
    for col_num, h_text in enumerate(headers_sizes, start=1):
        cell = ws_sizes.cell(row=1, column=col_num, value=h_text)
        cell.font = header_font
        cell.fill = green_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    sizes = pizza_sizes_summary(f, fp)
    total_size_qty = sum(s["total_qty"] for s in sizes) or 0
    for r_idx, s_row in enumerate(sizes, start=2):
        pct = round(s_row["total_qty"] / total_size_qty * 100, 1) if total_size_qty else 0.0
        for c_idx, val in enumerate([s_row["size"], s_row["total_qty"], s_row["takeaway_qty"], s_row["local_qty"], f"{pct}%"], start=1):
            ws_sizes.cell(row=r_idx, column=c_idx, value=val).border = thin_border
    tot_r = len(sizes) + 2
    for c_idx, val in enumerate(["TOTAL", total_size_qty, sum(s["takeaway_qty"] for s in sizes), sum(s["local_qty"] for s in sizes), "100%" if total_size_qty else "0%"], start=1):
        cell = ws_sizes.cell(row=tot_r, column=c_idx, value=val)
        cell.font = bold_font
        cell.border = thin_border
    ws_sizes.cell(row=tot_r + 2, column=1, value="Nota: 'Para Llevar + Delivery' es la cantidad de cajas usadas. Si también se empacan sobrantes del salón, considera un margen adicional.").font = italic_font
    for c_idx, width in enumerate([22, 20, 28, 22, 12], start=1):
        ws_sizes.column_dimensions[openpyxl.utils.get_column_letter(c_idx)].width = width

    output = io.BytesIO()
    wb.save(output)
    excel_bytes = output.getvalue()

    import unicodedata
    ascii_label = unicodedata.normalize("NFKD", period_label.lower()).encode("ascii", "ignore").decode("ascii")
    period_slug = "_".join("".join(ch if ch.isalnum() else " " for ch in ascii_label).split())
    filename = f"reporte_ventas_mi_restaurante_{period_slug}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    headers = {
        "Content-Disposition": f"attachment; filename={filename}"
    }
    return Response(content=excel_bytes, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers=headers)
