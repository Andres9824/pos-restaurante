import os
import sys
import json
import re
from datetime import datetime
from reportlab.lib.pagesizes import A4, portrait
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.graphics.barcode.code128 import Code128

from app.database import get_db, query_one, query_all

if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if os.path.exists("/data") and os.path.isdir("/data"):
    DEFAULT_DATA = "/data"
else:
    DEFAULT_DATA = os.path.join(BASE_DIR, "data")

DATA_DIR = os.environ.get("DATA_DIR", DEFAULT_DATA)
PDF_ROOT = os.path.join(DATA_DIR, "pdfs")
SALES_DIR = os.path.join(PDF_ROOT, "comprobantes")
KITCHEN_DIR = os.path.join(PDF_ROOT, "comandas")

os.makedirs(SALES_DIR, exist_ok=True)
os.makedirs(KITCHEN_DIR, exist_ok=True)

def sanitize_filename(text: str) -> str:
    """Limpia caracteres especiales para nombres de archivo válidos"""
    text = re.sub(r'[\\/*?:"<>| ]', '_', text)
    return re.sub(r'_+', '_', text).strip('_')

def get_order_full_data(order_id: int):
    order = query_one("""
        SELECT o.*, 
               COALESCE(NULLIF(o.customer_name, 'CONSUMIDOR FINAL'), NULLIF(c.name, 'CONSUMIDOR FINAL'), o.customer_name, c.name, 'CONSUMIDOR FINAL') as customer_name,
               COALESCE(NULLIF(o.customer_phone, ''), c.phone, '') as customer_phone, 
               COALESCE(NULLIF(o.customer_address, ''), c.address, '') as customer_address, 
               COALESCE(NULLIF(o.customer_reference, ''), c.reference, '') as customer_ref
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.id
        WHERE o.id = ?
    """, (order_id,))
    if not order:
        return None, []

    items = query_all("""
        SELECT oi.*, p.name as product_name, pv.size_name, pv.portions
        FROM order_items oi
        JOIN products p ON oi.product_id = p.id
        LEFT JOIN product_variants pv ON oi.variant_id = pv.id
        WHERE oi.order_id = ?
        ORDER BY oi.id ASC
    """, (order_id,))

    for it in items:
        mods = query_all("SELECT name, price FROM order_item_modifiers WHERE order_item_id = ?", (it["id"],))
        it["modifiers"] = mods

    return order, items

def get_business_settings():
    rows = query_all("SELECT key, value FROM settings")
    return {r["key"]: r["value"] for r in rows}

def wrap_text_lines(text: str, max_chars: int) -> list:
    """Divide un texto largo en líneas sin cortar palabras arbitrariamente."""
    if not text:
        return []
    words = str(text).split()
    lines = []
    current_line = []
    current_length = 0

    for word in words:
        if current_length + len(word) + (1 if current_line else 0) <= max_chars:
            current_line.append(word)
            current_length += len(word) + (1 if len(current_line) > 1 else 0)
        else:
            if current_line:
                lines.append(" ".join(current_line))
            current_line = [word]
            current_length = len(word)
    if current_line:
        lines.append(" ".join(current_line))
    return lines


# ==============================================================================
# 1. COMANDAS DE COCINA (LETRAS GRANDES Y MÁXIMA VISIBILIDAD PARA EL COCINERO)
# ==============================================================================
def generate_kitchen_ticket_pdf(order_id: int, is_addition: bool = False) -> dict | None:
    order, items = get_order_full_data(order_id)
    if not order:
        return None

    if order.get("created_at"):
        clean_dt = str(order["created_at"])[:19].replace("T", " ")
        try:
            created_dt = datetime.strptime(clean_dt, "%Y-%m-%d %H:%M:%S")
        except Exception:
            created_dt = datetime.now()
    else:
        created_dt = datetime.now()
    date_str = created_dt.strftime("%Y-%m-%d")
    time_str = created_dt.strftime("%H:%M:%S")

    filename = f"Comanda_ORD-{order['order_number']:05d}_{date_str}_Cocina.pdf"
    filepath = os.path.join(KITCHEN_DIR, filename)

    # Ancho térmico 80mm
    width = 76 * mm
    margin = 3.5 * mm
    right = width - margin

    # Pre-calcular altura requerida
    total_lines = 10
    for it in items:
        p_name = it["product_name"]
        var_name = it.get("size_name") or ""
        desc_lines = wrap_text_lines(p_name, 19)
        total_lines += max(1, len(desc_lines)) + 1
        if var_name:
            total_lines += 1
        if it.get("flavor_details") and it.get("is_custom_combo"):
            f_lines = wrap_text_lines(it["flavor_details"], 24)
            total_lines += max(1, len(f_lines)) + 1
        total_lines += len(it.get("modifiers", []))
        if it.get("notes"):
            n_lines = wrap_text_lines(it["notes"], 22)
            total_lines += max(1, len(n_lines)) + 1

    if order.get("notes"):
        ord_notes_lines = wrap_text_lines(order["notes"], 24)
        total_lines += len(ord_notes_lines) + 2

    height = max(135 * mm, (total_lines * 5.8 + 30) * mm)

    c = canvas.Canvas(filepath, pagesize=(width, height))
    c.setTitle(filename)

    y = height - 7 * mm

    # Gran número de orden centrado, hora y fecha arriba
    c.setFont("Helvetica-Bold", 15 if (is_addition or order.get("is_addition")) else 16)
    order_header = f"ORDEN #{order['order_number']}"
    if is_addition or order.get("is_addition"):
        order_header += " (ADICIONAL)"
    c.drawCentredString(width / 2.0, y, order_header)
    y -= 5.0 * mm
    c.setFont("Helvetica-Bold", 9.5)
    c.drawCentredString(width / 2.0, y, f"{time_str} • {date_str}")
    y -= 5.5 * mm

    # BANNER DESTACADO DE SERVICIO: SALÓN (MESA #X) / PARA LLEVAR / DELIVERY
    ord_type = (order.get("order_type") or "LOCAL").upper()
    if ord_type == "LOCAL":
        mesa_num = str(order.get("table_number") or "1")
        banner_text = f"MESA #{mesa_num} (EN SALON)"
    elif ord_type in ["TAKEOUT", "LLEVAR", "PARA_LLEVAR"]:
        banner_text = "PEDIDO PARA LLEVAR"
    elif ord_type == "DELIVERY":
        banner_text = "PEDIDO DELIVERY A DOMICILIO"
    else:
        banner_text = f"PEDIDO {ord_type}"

    # Marco rectangular delineado con letras negras (sin fondo negro)
    banner_h = 7.5 * mm
    c.setLineWidth(1.5)
    c.setStrokeColor(colors.black)
    c.roundRect(margin, y - banner_h, right - margin, banner_h, 1.5 * mm, stroke=1, fill=0)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(width / 2.0, y - banner_h + 2.2 * mm, banner_text)
    y -= (banner_h + 3.5 * mm)

    # Si es Delivery o Llevar, detallar datos del cliente
    if ord_type == "DELIVERY":
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(margin, y, f"Cliente: {(order.get('customer_name') or 'N/A')[:28]}")
        y -= 3.8 * mm
        if order.get("customer_phone"):
            c.setFont("Helvetica", 8.5)
            c.drawString(margin, y, f"Tel: {order['customer_phone']}")
            y -= 3.5 * mm
        if order.get("customer_address"):
            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(margin, y, f"Dir: {(order['customer_address'])[:30]}")
            y -= 3.8 * mm
        if order.get("customer_ref"):
            c.setFont("Helvetica-Oblique", 8)
            c.drawString(margin, y, f"Ref: {(order['customer_ref'])[:32]}")
            y -= 3.5 * mm
    elif ord_type in ["TAKEOUT", "LLEVAR", "PARA_LLEVAR"] and order.get("customer_name") and order["customer_name"] != "CONSUMIDOR FINAL":
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(margin, y, f"Cliente: {order['customer_name'][:28]}")
        y -= 4.0 * mm

    # Separador grueso
    c.setLineWidth(1.5)
    c.line(margin, y, right, y)
    y -= 5.0 * mm

    # Lista de items con TIPOGRAFÍA GRANDE
    for it in items:
        p_name = it["product_name"]
        var_name = it.get("size_name") or ""
        qty_str = f"[{it['quantity']}x]"

        # 1. Cantidad y Nombre de Producto (13.5pt / 14pt Bold)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(margin, y, qty_str)
        
        c.setFont("Helvetica-Bold", 13)
        p_lines = wrap_text_lines(p_name, 17)
        c.drawString(margin + 11 * mm, y, p_lines[0] if p_lines else p_name)
        y -= 4.8 * mm

        for extra_line in p_lines[1:]:
            c.drawString(margin + 11 * mm, y, extra_line)
            y -= 4.8 * mm

        # 2. Tamaño de Pizza / Variante (11.5pt Bold)
        if var_name:
            c.setFont("Helvetica-Bold", 11.5)
            c.drawString(margin + 4 * mm, y, f"TAMAÑO: {var_name}")
            y -= 4.5 * mm

        # 3. Combinación de Sabores si es combo (10.5pt Bold)
        if it.get("flavor_details") and it.get("is_custom_combo"):
            c.setFont("Helvetica-Bold", 10.5)
            c.drawString(margin + 4 * mm, y, "SABORES:")
            y -= 4.0 * mm
            c.setFont("Helvetica", 10)
            f_lines = wrap_text_lines(it["flavor_details"], 24)
            for fl in f_lines:
                c.drawString(margin + 7 * mm, y, f"• {fl}")
                y -= 4.0 * mm

        # 4. Modificadores / Extras (10.5pt Bold)
        for m in it.get("modifiers", []):
            c.setFont("Helvetica-Bold", 10.5)
            c.drawString(margin + 4 * mm, y, f"+ {m['name']}")
            y -= 4.2 * mm

        # 5. Notas / Observaciones del plato (10pt Bold Oblique)
        if it.get("notes"):
            c.setFont("Helvetica-BoldOblique", 10)
            n_lines = wrap_text_lines(f"NOTA: {it['notes']}", 22)
            for nl in n_lines:
                c.drawString(margin + 4 * mm, y, nl)
                y -= 4.0 * mm

        # Separador ligero entre productos
        c.setLineWidth(0.5)
        c.setDash(2, 2)
        c.line(margin + 2 * mm, y, right - 2 * mm, y)
        c.setDash()
        y -= 4.5 * mm

    # Notas Generales de la Orden
    if order.get("notes"):
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(margin, y, "OBSERVACIÓN GENERAL:")
        y -= 4.2 * mm
        c.setFont("Helvetica-BoldOblique", 10)
        ord_n_lines = wrap_text_lines(order["notes"], 26)
        for onl in ord_n_lines:
            c.drawString(margin + 3 * mm, y, onl)
            y -= 4.0 * mm
        y -= 2.0 * mm

    # Fin de comanda
    c.setLineWidth(1.2)
    c.line(margin, y, right, y)
    y -= 5.0 * mm
    c.setFont("Helvetica-Bold", 9)
    fin_text = "- FIN DE COMANDA (ADICIONAL) -" if (is_addition or order.get("is_addition")) else "- FIN DE COMANDA -"
    c.drawCentredString(width / 2.0, y, fin_text)

    c.save()

    file_size = os.path.getsize(filepath) if os.path.exists(filepath) else 0
    now_local = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM order_documents WHERE order_id = ? AND doc_type = 'COMANDA'", (order_id,))
        doc_row = cursor.fetchone()
        if not doc_row:
            cursor.execute("""
                INSERT INTO order_documents (order_id, doc_type, filename, file_path, file_size, created_at)
                VALUES (?, 'COMANDA', ?, ?, ?, ?)
            """, (order_id, filename, filepath, file_size, now_local))
            doc_id = cursor.lastrowid
        else:
            cursor.execute("""
                UPDATE order_documents SET filename = ?, file_path = ?, file_size = ?, created_at = ?
                WHERE id = ?
            """, (filename, filepath, file_size, now_local, doc_row["id"]))
            doc_id = doc_row["id"]

    return {
        "id": doc_id,
        "doc_type": "COMANDA",
        "filename": filename,
        "file_path": filepath,
        "file_size": file_size
    }


# ==============================================================================
# 2. RIDE OFICIAL DE FACTURA ELECTRÓNICA SRI (FORMATO ESTÁNDAR A4 ECUADOR)
# ==============================================================================
def store_order_document(order_id: int, doc_type: str, filename: str, file_path: str, keep_content: bool = False) -> int:
    """
    Registra (o actualiza) un documento de la orden. Con keep_content=True el archivo también se guarda
    dentro de la base de datos, para que el RIDE y el XML autorizado no se pierdan si se borra la carpeta.
    """
    file_size = os.path.getsize(file_path) if os.path.exists(file_path) else 0
    content = None
    if keep_content and os.path.exists(file_path):
        with open(file_path, "rb") as f:
            content = f.read()
    now_local = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM order_documents WHERE order_id = ? AND doc_type = ?", (order_id, doc_type))
        row = cursor.fetchone()
        if not row:
            cursor.execute("""
                INSERT INTO order_documents (order_id, doc_type, filename, file_path, file_size, created_at, content)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (order_id, doc_type, filename, file_path, file_size, now_local, content))
            return cursor.lastrowid
        cursor.execute("""
            UPDATE order_documents SET filename = ?, file_path = ?, file_size = ?, created_at = ?, content = ?
            WHERE id = ?
        """, (filename, file_path, file_size, now_local, content, row["id"]))
        return row["id"]


SRI_PAYMENT_LABELS = {
    "01": "SIN UTILIZACIÓN DEL SISTEMA FINANCIERO",
    "15": "COMPENSACIÓN DE DEUDAS",
    "16": "TARJETA DE DÉBITO",
    "17": "DINERO ELECTRÓNICO",
    "18": "TARJETA PREPAGO",
    "19": "TARJETA DE CRÉDITO",
    "20": "OTROS CON UTILIZACIÓN DEL SISTEMA FINANCIERO",
    "21": "ENDOSO DE TÍTULOS",
}


def _extract_invoice_xml(order: dict) -> str:
    """Devuelve el XML del comprobante (<factura>) a partir del XML autorizado/firmado en disco o en la base de datos."""
    import html as html_lib
    text = ""
    path = order.get("sri_xml_path") or ""
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    if not text:
        row = query_one("SELECT content FROM order_documents WHERE order_id = ? AND doc_type = 'XML_SRI'", (order["id"],))
        if row and row.get("content"):
            text = bytes(row["content"]).decode("utf-8", errors="replace")
    if not text:
        return ""
    if "<comprobante>" in text:
        m = re.search(r"<comprobante>(.*?)</comprobante>", text, re.DOTALL)
        if m:
            inner = m.group(1).strip()
            if inner.startswith("<![CDATA["):
                inner = inner[len("<![CDATA["):]
                inner = inner[:inner.rfind("]]>")] if "]]>" in inner else inner
            else:
                inner = html_lib.unescape(inner)
            text = inner.strip()
    text = re.sub(r"^<\?xml[^>]*\?>", "", text.strip()).strip()
    return text if "<factura" in text else ""


def _format_sri_datetime(value: str) -> str:
    """'2026-11-01T10:20:30-05:00' -> '01/11/2026 10:20:30'"""
    raw = str(value or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
        try:
            return datetime.strptime(raw[:19], fmt).strftime("%d/%m/%Y %H:%M:%S")
        except ValueError:
            continue
    return raw


def get_ride_data(order_id: int) -> dict | None:
    """
    Datos del RIDE. Se leen del XML enviado al SRI para que el RIDE coincida exactamente con el comprobante autorizado.
    Si la orden aún no tiene XML, se arma una aproximación con los datos de la venta.
    """
    import xml.etree.ElementTree as ET
    order, items = get_order_full_data(order_id)
    if not order:
        return None
    settings = get_business_settings()
    tax_rate = float(settings.get("tax_rate", 15.0))

    data = {
        "order": order,
        "auth_number": order.get("sri_authorization_number") or "",
        "auth_date": _format_sri_datetime(order.get("sri_authorization_date")) if order.get("sri_authorization_date") else "",
        "tax_rate": tax_rate,
        "phone": settings.get("business_phone", ""),
    }

    xml_text = _extract_invoice_xml(order)
    root = None
    if xml_text:
        try:
            root = ET.fromstring(xml_text.encode("utf-8"))
        except ET.ParseError:
            root = None

    if root is not None:
        def t(path, default=""):
            el = root.find(path)
            return (el.text or "").strip() if el is not None and el.text else default

        data.update({
            "razon_social": t("infoTributaria/razonSocial"),
            "nombre_comercial": t("infoTributaria/nombreComercial"),
            "ruc": t("infoTributaria/ruc"),
            "ambiente": "PRODUCCIÓN" if t("infoTributaria/ambiente") == "2" else "PRUEBAS",
            "access_key": t("infoTributaria/claveAcceso"),
            "numero": f"{t('infoTributaria/estab')}-{t('infoTributaria/ptoEmi')}-{t('infoTributaria/secuencial')}",
            "dir_matriz": t("infoTributaria/dirMatriz"),
            "rimpe": t("infoTributaria/contribuyenteRimpe"),
            "dir_establecimiento": t("infoFactura/dirEstablecimiento"),
            "obligado": t("infoFactura/obligadoContabilidad", "NO"),
            "fecha_emision": t("infoFactura/fechaEmision"),
            "comprador": t("infoFactura/razonSocialComprador"),
            "comprador_id": t("infoFactura/identificacionComprador"),
            "comprador_dir": t("infoFactura/direccionComprador"),
            "total_sin_impuestos": float(t("infoFactura/totalSinImpuestos", "0") or 0),
            "total_descuento": float(t("infoFactura/totalDescuento", "0") or 0),
            "propina": float(t("infoFactura/propina", "0") or 0),
            "importe_total": float(t("infoFactura/importeTotal", "0") or 0),
        })
        base_iva, base_0, iva = 0.0, 0.0, 0.0
        for ti in root.findall("infoFactura/totalConImpuestos/totalImpuesto"):
            base = float((ti.findtext("baseImponible") or "0").strip() or 0)
            valor = float((ti.findtext("valor") or "0").strip() or 0)
            if (ti.findtext("codigoPorcentaje") or "").strip() == "0":
                base_0 += base
            else:
                base_iva += base
                iva += valor
        data.update({"base_iva": base_iva, "base_0": base_0, "iva": iva})
        data["pagos"] = [
            ((p.findtext("formaPago") or "01").strip(), float((p.findtext("total") or "0").strip() or 0))
            for p in root.findall("infoFactura/pagos/pago")
        ]
        data["detalles"] = [{
            "codigo": (d.findtext("codigoPrincipal") or "").strip(),
            "descripcion": (d.findtext("descripcion") or "").strip(),
            "cantidad": float((d.findtext("cantidad") or "0").strip() or 0),
            "precio_unitario": (d.findtext("precioUnitario") or "0").strip(),
            "descuento": float((d.findtext("descuento") or "0").strip() or 0),
            "total": float((d.findtext("precioTotalSinImpuesto") or "0").strip() or 0),
        } for d in root.findall("detalles/detalle")]
        data["adicional"] = [
            (ca.get("nombre", ""), (ca.text or "").strip()) for ca in root.findall("infoAdicional/campoAdicional")
        ]
        return data

    # Aproximación sin XML (facturación electrónica desactivada o aún no emitida)
    factor = 1 + tax_rate / 100.0
    total = round(float(order["total"] or 0), 2)
    base = round(total / factor, 2)
    seq_val = order.get("sri_sequential") or order["order_number"]
    created = str(order.get("created_at") or "")[:10]
    try:
        fecha = datetime.strptime(created, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        fecha = datetime.now().strftime("%d/%m/%Y")
    detalles = []
    for it in items:
        desc = it["product_name"] + (f" ({it['size_name']})" if it.get("size_name") else "")
        line_total = round(float(it["total_price"]) / factor, 2)
        qty = max(1, it["quantity"])
        detalles.append({"codigo": f"PZ-{int(it['product_id']):03d}", "descripcion": desc, "cantidad": float(qty),
                         "precio_unitario": f"{line_total / qty:.2f}", "descuento": 0.0, "total": line_total})
    fee = float(order.get("delivery_fee") or 0)
    if fee > 0:
        detalles.append({"codigo": "SRV-DELIV", "descripcion": "Servicio de Entrega a Domicilio (Delivery)", "cantidad": 1.0,
                         "precio_unitario": f"{fee / factor:.2f}", "descuento": 0.0, "total": round(fee / factor, 2)})
    adicional = []
    if order.get("customer_email"):
        adicional.append(("Email", order["customer_email"]))
    if order.get("customer_phone"):
        adicional.append(("Telefono", order["customer_phone"]))
    from app.services.sri_service import invoice_number_for
    data.update({
        "razon_social": settings.get("business_name", ""),
        "nombre_comercial": settings.get("business_commercial_name", ""),
        "ruc": settings.get("business_ruc", ""),
        "ambiente": "PRODUCCIÓN" if str(settings.get("sri_environment", "1")) == "2" else "PRUEBAS",
        "access_key": order.get("sri_access_key") or "",
        "numero": invoice_number_for(order, settings),
        "dir_matriz": (settings.get("business_matriz_address") or "").strip() or settings.get("business_address", ""),
        "rimpe": "",
        "dir_establecimiento": settings.get("business_address", ""),
        "obligado": settings.get("sri_obligado_contabilidad", "NO"),
        "fecha_emision": fecha,
        "comprador": (order.get("customer_name") or "CONSUMIDOR FINAL") if (order.get("invoice_type") or "").upper() == "FACTURA" else "CONSUMIDOR FINAL",
        "comprador_id": order.get("customer_identification") or "9999999999999",
        "comprador_dir": order.get("customer_address") or "",
        "total_sin_impuestos": base, "total_descuento": 0.0, "propina": 0.0, "importe_total": total,
        "base_iva": base, "base_0": 0.0, "iva": round(total - base, 2),
        "pagos": [("20" if order.get("payment_method") in ("TRANSFERENCIA", "TARJETA") else "01", total)],
        "detalles": detalles,
        "adicional": adicional,
    })
    return data


def _find_logo_path() -> str:
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for candidate in (os.path.join(here, "static", "img", "logo.png"),
                      os.path.join(BASE_DIR, "app", "static", "img", "logo.png")):
        if os.path.exists(candidate):
            return candidate
    return ""


def generate_ride_pdf(order_id: int) -> dict | None:
    """
    Genera la Representación Impresa de Documento Electrónico (RIDE) en hoja A4,
    con la estructura oficial del SRI (emisor, autorización, comprador, detalle, pagos y totales).
    El PDF queda guardado en disco y dentro de la base de datos.
    """
    data = get_ride_data(order_id)
    if not data:
        return None
    order = data["order"]

    numero = data["numero"]
    try:
        emision_dt = datetime.strptime(data["fecha_emision"], "%d/%m/%Y")
    except ValueError:
        emision_dt = datetime.now()
    filename = f"RIDE_Factura_{numero}_{emision_dt.strftime('%Y%m%d')}.pdf"
    filepath = os.path.join(SALES_DIR, filename)

    page_w, page_h = A4
    c = canvas.Canvas(filepath, pagesize=A4)
    c.setTitle(f"Factura {numero}")
    c.setAuthor(data["razon_social"])

    ink = colors.HexColor("#111111")
    line = colors.HexColor("#555555")
    soft = colors.HexColor("#eeeeee")
    margin = 12 * mm
    full_w = page_w - 2 * margin
    col_gap = 4 * mm
    half_w = (full_w - col_gap) / 2.0
    right_x = margin + half_w + col_gap

    def label_value(x, y, label, value, label_w, size=8, max_chars=60, leading=3.6 * mm):
        """Etiqueta en negrita + valor que se ajusta en varias líneas. Devuelve la y siguiente."""
        c.setFillColor(ink)
        c.setFont("Helvetica-Bold", size)
        c.drawString(x, y, label)
        c.setFont("Helvetica", size)
        lines = wrap_text_lines(value, max_chars) or [""]
        for i, ln in enumerate(lines):
            c.drawString(x + label_w, y - i * leading, ln)
        return y - max(1, len(lines)) * leading - 1.6 * mm

    c.setStrokeColor(line)
    c.setLineWidth(0.7)

    # ------------------------------------------------------------------
    # A. Encabezado: logo + datos del emisor (izq.)  |  datos de autorización (der.)
    # ------------------------------------------------------------------
    top = page_h - margin
    right_h = 86 * mm
    c.roundRect(right_x, top - right_h, half_w, right_h, 2.5 * mm, stroke=1, fill=0)

    rx = right_x + 4 * mm
    ry = top - 7 * mm
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(rx, ry, "R.U.C.:")
    c.drawString(rx + 22 * mm, ry, data["ruc"])
    ry -= 8 * mm
    c.setFont("Helvetica-Bold", 15)
    c.drawString(rx, ry, "FACTURA")
    ry -= 7 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(rx, ry, "No.")
    c.setFont("Helvetica", 9.5)
    c.drawString(rx + 22 * mm, ry, numero)
    ry -= 7 * mm
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(rx, ry, "NÚMERO DE AUTORIZACIÓN")
    ry -= 4.6 * mm
    c.setFont("Helvetica", 7.6)
    c.drawString(rx, ry, data["auth_number"] or "PENDIENTE DE AUTORIZACIÓN")
    ry -= 7 * mm
    c.setFont("Helvetica-Bold", 8)
    c.drawString(rx, ry, "FECHA Y HORA DE")
    c.drawString(rx, ry - 3.4 * mm, "AUTORIZACIÓN:")
    c.setFont("Helvetica", 8.5)
    c.drawString(rx + 30 * mm, ry - 1.7 * mm, data["auth_date"] or "—")
    ry -= 10 * mm
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(rx, ry, "AMBIENTE:")
    c.setFont("Helvetica", 8.5)
    c.drawString(rx + 22 * mm, ry, data["ambiente"])
    ry -= 5.5 * mm
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(rx, ry, "EMISIÓN:")
    c.setFont("Helvetica", 8.5)
    c.drawString(rx + 22 * mm, ry, "NORMAL")
    ry -= 6.5 * mm
    c.setFont("Helvetica-Bold", 9)
    c.drawString(rx, ry, "CLAVE DE ACCESO")

    access_key = data["access_key"]
    if access_key and len(access_key) == 49 and access_key.isdigit():
        bar_w = half_w - 8 * mm
        barcode = Code128(access_key, barHeight=11 * mm, barWidth=1)
        barcode = Code128(access_key, barHeight=11 * mm, barWidth=bar_w / max(1.0, barcode.width), quiet=0)
        barcode.drawOn(c, rx, top - right_h + 8.5 * mm)
        c.setFont("Helvetica", 7.4)
        c.drawCentredString(right_x + half_w / 2.0, top - right_h + 4 * mm, access_key)

    # Logo y nombre comercial
    logo_h = 26 * mm
    logo_path = _find_logo_path()
    name_x = margin
    if logo_path:
        try:
            from reportlab.lib.utils import ImageReader
            from PIL import Image
            import io
            # Escala de grises y grises claros a blanco: limpia el fondo cuadriculado del logo
            img = Image.open(logo_path).convert("L").point(lambda v: 255 if v > 175 else v)
            img.thumbnail((200, 200))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=72)  # JPEG mantiene el RIDE liviano para el correo y la BD
            buf.seek(0)
            ir = ImageReader(buf)
            iw, ih = ir.getSize()
            draw_h = logo_h
            draw_w = draw_h * iw / ih
            c.drawImage(ir, margin, top - logo_h, width=draw_w, height=draw_h, mask=None)
            name_x = margin + draw_w + 4 * mm
        except Exception as e:
            print(f"Aviso: no se pudo dibujar el logo en el RIDE: {e}")
    if data["nombre_comercial"]:
        c.setFillColor(ink)
        c.setFont("Helvetica-Bold", 13)
        ny = top - 10 * mm
        for ln in wrap_text_lines(data["nombre_comercial"], 22)[:2]:
            c.drawString(name_x, ny, ln)
            ny -= 5.5 * mm

    # Cuadro del emisor
    em_top = top - logo_h - 4 * mm
    em_bottom = top - right_h
    c.setStrokeColor(line)
    c.roundRect(margin, em_bottom, half_w, em_top - em_bottom, 2.5 * mm, stroke=1, fill=0)
    ex = margin + 4 * mm
    ey = em_top - 7 * mm
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 11)
    for ln in wrap_text_lines(data["razon_social"].upper(), 34)[:2]:
        c.drawString(ex, ey, ln)
        ey -= 5 * mm
    ey -= 1.5 * mm
    ey = label_value(ex, ey, "Dir. Matriz:", data["dir_matriz"], 22 * mm, max_chars=38)
    if data["dir_establecimiento"] and data["dir_establecimiento"] != data["dir_matriz"]:
        ey = label_value(ex, ey, "Dir. Sucursal:", data["dir_establecimiento"], 22 * mm, max_chars=38)
    ey = label_value(ex, ey, "OBLIGADO A LLEVAR CONTABILIDAD:", data["obligado"], 56 * mm)
    if data["rimpe"]:
        c.setFont("Helvetica-Bold", 8)
        for ln in wrap_text_lines(data["rimpe"].upper(), 48)[:2]:
            c.drawString(ex, ey, ln)
            ey -= 3.6 * mm

    # ------------------------------------------------------------------
    # B. Datos del comprador
    # ------------------------------------------------------------------
    buy_top = top - right_h - 4 * mm
    buy_h = 19 * mm
    c.setStrokeColor(line)
    c.rect(margin, buy_top - buy_h, full_w, buy_h, stroke=1, fill=0)
    bx = margin + 4 * mm
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(bx, buy_top - 5.5 * mm, "Razón Social / Nombres y Apellidos:")
    c.setFont("Helvetica", 8)
    c.drawString(bx + 52 * mm, buy_top - 5.5 * mm, data["comprador"][:60])
    c.setFont("Helvetica-Bold", 8)
    c.drawString(bx + 134 * mm, buy_top - 5.5 * mm, "Identificación:")
    c.setFont("Helvetica", 8)
    c.drawString(bx + 155 * mm, buy_top - 5.5 * mm, data["comprador_id"])
    c.setFont("Helvetica-Bold", 8)
    c.drawString(bx, buy_top - 10.5 * mm, "Fecha de Emisión:")
    c.setFont("Helvetica", 8)
    c.drawString(bx + 52 * mm, buy_top - 10.5 * mm, data["fecha_emision"])
    c.setFont("Helvetica-Bold", 8)
    c.drawString(bx + 134 * mm, buy_top - 10.5 * mm, "Guía de Remisión:")
    c.setFont("Helvetica-Bold", 8)
    c.drawString(bx, buy_top - 15.5 * mm, "Dirección:")
    c.setFont("Helvetica", 8)
    c.drawString(bx + 52 * mm, buy_top - 15.5 * mm, (data["comprador_dir"] or "")[:95])

    # ------------------------------------------------------------------
    # C. Detalle
    # ------------------------------------------------------------------
    # (título, ancho mm, alineación)
    cols = [("Cod. Principal", 24, "c"), ("Cant.", 14, "c"), ("Descripción", 86, "l"),
            ("Precio Unitario", 20, "r"), ("Descuento", 20, "r"), ("Precio Total", 22, "r")]
    scale = full_w / (sum(w for _, w, _ in cols) * mm)
    col_x = [margin]
    for _, w, _ in cols:
        col_x.append(col_x[-1] + w * mm * scale)

    def draw_table_header(y):
        h = 8 * mm
        c.setFillColor(soft)
        c.setStrokeColor(line)
        c.rect(margin, y - h, full_w, h, stroke=1, fill=1)
        c.setFillColor(ink)
        c.setFont("Helvetica-Bold", 7.6)
        for i, (title, _, _) in enumerate(cols):
            c.drawCentredString((col_x[i] + col_x[i + 1]) / 2.0, y - 5.2 * mm, title)
            if i > 0:
                c.line(col_x[i], y, col_x[i], y - h)
        return y - h

    def page_footer():
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#666666"))
        c.drawCentredString(page_w / 2.0, 7 * mm, "Documento generado electrónicamente. Verifique su validez en www.sri.gob.ec")
        c.setFillColor(ink)

    y = draw_table_header(buy_top - buy_h - 4 * mm)
    for det in data["detalles"]:
        desc_lines = wrap_text_lines(det["descripcion"], 58) or [""]
        row_h = max(6 * mm, (len(desc_lines) * 3.4 + 2.6) * mm)
        if y - row_h < 20 * mm:
            page_footer()
            c.showPage()
            c.setLineWidth(0.7)
            y = draw_table_header(page_h - margin)
        c.setStrokeColor(line)
        c.rect(margin, y - row_h, full_w, row_h, stroke=1, fill=0)
        for i in range(1, len(cols)):
            c.line(col_x[i], y, col_x[i], y - row_h)
        c.setFillColor(ink)
        c.setFont("Helvetica", 7.6)
        ty = y - 4.2 * mm
        qty = det["cantidad"]
        qty_str = f"{qty:.0f}" if abs(qty - round(qty)) < 1e-9 else f"{qty:.2f}"
        try:
            unit_str = f"{float(det['precio_unitario']):.2f}" if len(det["precio_unitario"].split(".")[-1]) <= 2 else det["precio_unitario"]
        except ValueError:
            unit_str = det["precio_unitario"]
        values = [det["codigo"], qty_str, None, unit_str, f"{det['descuento']:.2f}", f"{det['total']:.2f}"]
        for i, (_, _, align) in enumerate(cols):
            if i == 2:
                for li, dl in enumerate(desc_lines):
                    c.drawString(col_x[i] + 1.5 * mm, ty - li * 3.4 * mm, dl)
                continue
            if align == "r":
                c.drawRightString(col_x[i + 1] - 1.5 * mm, ty, values[i])
            else:
                c.drawCentredString((col_x[i] + col_x[i + 1]) / 2.0, ty, values[i])
        y -= row_h

    # ------------------------------------------------------------------
    # D. Información adicional + formas de pago (izq.)  |  totales (der.)
    # ------------------------------------------------------------------
    tax_label = f"{data['tax_rate']:.0f}%"
    tot_rows = [
        (f"SUBTOTAL {tax_label}", data["base_iva"]),
        ("SUBTOTAL 0%", data["base_0"]),
        ("SUBTOTAL no objeto de IVA", 0.0),
        ("SUBTOTAL Exento de IVA", 0.0),
        ("SUBTOTAL SIN IMPUESTOS", data["total_sin_impuestos"]),
        ("TOTAL DESCUENTO", data["total_descuento"]),
        ("ICE", 0.0),
        (f"IVA {tax_label}", data["iva"]),
        ("IRBPNR", 0.0),
        ("PROPINA", data["propina"]),
        ("VALOR TOTAL", data["importe_total"]),
    ]
    tot_row_h = 5.4 * mm
    adicional = data["adicional"]
    pagos = data["pagos"] or [("01", data["importe_total"])]
    left_block_h = (9 + 4.6 * max(1, len(adicional))) * mm + 4 * mm + (8 + 8.5 * len(pagos)) * mm
    needed = max(len(tot_rows) * tot_row_h, left_block_h) + 6 * mm
    if y - needed < 14 * mm:
        page_footer()
        c.showPage()
        c.setLineWidth(0.7)
        y = page_h - margin
    sec_top = y - 4 * mm

    # Totales
    tw_label = half_w * 0.72
    ty = sec_top
    for label, val in tot_rows:
        is_total = label == "VALOR TOTAL"
        c.setStrokeColor(line)
        c.setFillColor(soft if is_total else colors.white)
        c.rect(right_x, ty - tot_row_h, half_w, tot_row_h, stroke=1, fill=1)
        c.line(right_x + tw_label, ty, right_x + tw_label, ty - tot_row_h)
        c.setFillColor(ink)
        c.setFont("Helvetica-Bold", 7.8 if not is_total else 8.6)
        c.drawString(right_x + 2 * mm, ty - 3.8 * mm, label)
        c.setFont("Helvetica-Bold" if is_total else "Helvetica", 7.8 if not is_total else 8.6)
        c.drawRightString(right_x + half_w - 2 * mm, ty - 3.8 * mm, f"{val:.2f}")
        ty -= tot_row_h

    # Información adicional
    ia_h = (9 + 4.6 * max(1, len(adicional))) * mm
    c.setStrokeColor(line)
    c.rect(margin, sec_top - ia_h, half_w, ia_h, stroke=1, fill=0)
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(margin + half_w / 2.0, sec_top - 5.5 * mm, "Información Adicional")
    iy = sec_top - 10.5 * mm
    if not adicional:
        c.setFont("Helvetica", 7.6)
        c.drawString(margin + 4 * mm, iy, "—")
    for nombre, valor in adicional:
        c.setFont("Helvetica-Bold", 7.6)
        c.drawString(margin + 4 * mm, iy, nombre[:22])
        c.setFont("Helvetica", 7.6)
        c.drawString(margin + 34 * mm, iy, valor[:52])
        iy -= 4.6 * mm

    # Formas de pago
    fp_top = sec_top - ia_h - 4 * mm
    fp_val_w = 22 * mm
    c.setFillColor(soft)
    c.rect(margin, fp_top - 6.5 * mm, half_w, 6.5 * mm, stroke=1, fill=1)
    c.line(margin + half_w - fp_val_w, fp_top, margin + half_w - fp_val_w, fp_top - 6.5 * mm)
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 8.4)
    c.drawCentredString(margin + (half_w - fp_val_w) / 2.0, fp_top - 4.5 * mm, "Forma de Pago")
    c.drawCentredString(margin + half_w - fp_val_w / 2.0, fp_top - 4.5 * mm, "Valor")
    py = fp_top - 6.5 * mm
    for code, monto in pagos:
        label = SRI_PAYMENT_LABELS.get(code, code)
        lines = wrap_text_lines(label, 36) or [label]
        ph = (3.6 * len(lines) + 3) * mm
        c.setStrokeColor(line)
        c.rect(margin, py - ph, half_w, ph, stroke=1, fill=0)
        c.line(margin + half_w - fp_val_w, py, margin + half_w - fp_val_w, py - ph)
        c.setFont("Helvetica", 7.8)
        for li, ln in enumerate(lines):
            c.drawCentredString(margin + (half_w - fp_val_w) / 2.0, py - 4.2 * mm - li * 3.6 * mm, ln)
        c.drawRightString(margin + half_w - 2 * mm, py - 4.2 * mm, f"{monto:.2f}")
        py -= ph

    page_footer()
    c.save()

    doc_id = store_order_document(order_id, "RIDE", filename, filepath, keep_content=True)
    return {
        "id": doc_id,
        "doc_type": "RIDE",
        "filename": filename,
        "file_path": filepath,
        "file_size": os.path.getsize(filepath) if os.path.exists(filepath) else 0
    }


# ==============================================================================
# 3. COMPROBANTE TÉRMICO POS (80mm) CON DESGLOSE TRIBUTARIO RIGUROSO COMPLETO
# ==============================================================================
def generate_sales_receipt_pdf(order_id: int) -> dict | None:
    order, items = get_order_full_data(order_id)
    if not order:
        return None

    inv_type = (order.get("invoice_type") or "CONSUMIDOR_FINAL").upper()
    is_factura = (inv_type == "FACTURA")

    # Si es Factura electrónica y se desea A4, generate_ride_pdf genera el RIDE oficial.
    # Para impresión térmica de 80mm en caja, generamos el ticket térmico con todo el desglose tributario riguroso.
    settings = get_business_settings()
    b_name = settings.get("business_name", "Nombre del Propietario")
    b_slogan = settings.get("business_slogan", "El auténtico sabor a la leña")
    b_ruc = settings.get("business_ruc", "0000000000001")
    b_phone = settings.get("business_phone", "0990000000")
    b_address = settings.get("business_address", "Av. Principal 123 y Calle Secundaria")
    b_footer = settings.get("receipt_footer", "¡Gracias por visitar Mi Restaurante!")
    b_obligado = settings.get("sri_obligado_contabilidad", "NO")
    b_regime_raw = settings.get("sri_regime", "CONTRIBUYENTE RÉGIMEN RIMPE")
    b_regime = "RÉGIMEN GENERAL" if (b_regime_raw in ["GENERAL", "REGIMEN GENERAL", ""] or not b_regime_raw) else b_regime_raw
    curr = settings.get("currency_symbol", "$")

    from app.services.sri_service import get_sri_settings, generate_access_key
    sri_settings = get_sri_settings()
    amb_val = str(sri_settings.get("sri_environment", "1")).strip()
    amb_label = "PRODUCCIÓN" if amb_val == "2" else "PRUEBAS"

    estab = settings.get("sri_establishment", "001")
    pto_emi = settings.get("sri_emission_point", "001")
    seq_val = order.get("sri_sequential") or order["order_number"]
    from app.services.sri_service import invoice_number_for
    invoice_num_formatted = invoice_number_for(order, settings)

    if order.get("created_at"):
        clean_dt = str(order["created_at"])[:19].replace("T", " ")
        try:
            created_dt = datetime.strptime(clean_dt, "%Y-%m-%d %H:%M:%S")
        except Exception:
            created_dt = datetime.now()
    else:
        created_dt = datetime.now()
    date_str = created_dt.strftime("%Y-%m-%d")
    time_str = created_dt.strftime("%H:%M:%S")

    type_slug = "Mesa" + str(order.get("table_number") or "1") if order["order_type"] == "LOCAL" else order["order_type"]
    safe_type = sanitize_filename(type_slug)
    doc_prefix = "Factura" if is_factura else "Venta"
    filename = f"{doc_prefix}_ORD-{order['order_number']:05d}_{date_str}_{safe_type}.pdf"
    filepath = os.path.join(SALES_DIR, filename)

    width = 76 * mm
    # Altura para soportar todos los subtotales e info tributaria rigurosa SRI en el footer
    line_count = 52 + len(items) * 4 + sum(len(it.get("modifiers", [])) for it in items)
    height = max(225 * mm, (line_count * 4.6) * mm)

    c = canvas.Canvas(filepath, pagesize=(width, height))
    c.setTitle(filename)

    y = height - 7 * mm
    margin = 3.5 * mm
    right = width - margin

    # Encabezado Fiscal del Emisor
    c.setFont("Helvetica-Bold", 10.5)
    c.drawCentredString(width / 2.0, y, b_name[:32])
    y -= 4.0 * mm

    if b_slogan:
        c.setFont("Helvetica-Oblique", 7.5)
        c.drawCentredString(width / 2.0, y, b_slogan[:36])
        y -= 3.5 * mm

    c.setFont("Helvetica-Bold", 8)
    c.drawCentredString(width / 2.0, y, f"R.U.C.: {b_ruc}")
    y -= 3.2 * mm

    c.setFont("Helvetica", 7.2)
    c.drawCentredString(width / 2.0, y, f"Matriz/Sucursal: {b_address[:34]}")
    y -= 3.0 * mm
    c.drawCentredString(width / 2.0, y, f"Obligado Contabilidad: {b_obligado} • Tel: {b_phone}")
    y -= 3.0 * mm

    if b_regime_raw and str(b_regime_raw).upper().strip() not in ["GENERAL", "REGIMEN GENERAL", "RÉGIMEN GENERAL", "NO", ""]:
        c.drawCentredString(width / 2.0, y, f"Régimen: {b_regime_raw[:34]}")
        y -= 3.0 * mm

    # Separador
    c.setLineWidth(0.6)
    c.setDash(2, 2)
    c.line(margin, y, right, y)
    c.setDash()
    y -= 3.8 * mm

    # Título del Documento
    c.setFont("Helvetica-Bold", 9)
    doc_title = f"FACTURA Nº {invoice_num_formatted}"
    c.drawString(margin, y, doc_title)
    if order['order_type'] == 'LOCAL':
        type_display = f"MESA {order['table_number']}"
    elif order['order_type'] == 'TAKEOUT':
        type_display = 'PARA LLEVAR'
    elif order['order_type'] == 'DELIVERY':
        type_display = 'A DOMICILIO'
    else:
        type_display = order['order_type']
    c.drawRightString(right, y, type_display)
    y -= 3.5 * mm

    c.setFont("Helvetica", 7.5)
    c.drawString(margin, y, f"Fecha: {date_str} {time_str}")
    y -= 3.5 * mm

    # Datos del Cliente / Comprador
    deliver_to = ""
    if not is_factura:
        c_ident = "9999999999999"
        c_raw = (order.get("customer_name") or "").replace("(Para Llevar)", "").strip()
        c_name = "CONSUMIDOR FINAL"
        if c_raw and c_raw.upper() not in ["CONSUMIDOR FINAL", "CLIENTE", "CLIENTE PARA LLEVAR"] and not c_raw.startswith("Mesa "):
            deliver_to = c_raw
    else:
        c_name = order.get("customer_name") or "CONSUMIDOR FINAL"
        c_ident = order.get("customer_identification") or "9999999999999"

    c_phone = order.get("customer_phone") or ""
    c_email = order.get("customer_email") or ""
    c_addr = order.get("customer_address") or ""

    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(margin, y, f"Cliente: {c_name[:28]}")
    y -= 3.2 * mm
    if deliver_to:
        c.setFont("Helvetica", 7.2)
        c.drawString(margin, y, f"Entregar a: {deliver_to[:30]}")
        y -= 3.2 * mm
    c.setFont("Helvetica", 7.2)
    c.drawString(margin, y, f"RUC/CI: {c_ident}")
    if c_phone:
        c.drawRightString(right, y, f"Tel: {c_phone}")
    y -= 3.2 * mm
    if c_addr and c_addr != "N/A":
        c.drawString(margin, y, f"Dir: {c_addr[:32]}")
        y -= 3.2 * mm
    if c_email:
        c.drawString(margin, y, f"Email: {c_email[:32]}")
        y -= 3.2 * mm

    # Separador tabla
    c.setDash(2, 2)
    c.line(margin, y, right, y)
    c.setDash()
    y -= 3.8 * mm

    # Encabezado tabla productos
    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(margin, y, "CANT  DESCRIPCIÓN")
    c.drawRightString(right, y, "TOTAL")
    y -= 3.5 * mm

    # Items
    tax_rate = float(settings.get("tax_rate", 15.0))
    for it in items:
        c.setFont("Helvetica-Bold", 8)
        p_name = it["product_name"]
        var_name = it.get("size_name") or ""
        qty_str = f"{it['quantity']}x"
        c.drawString(margin, y, qty_str)
        
        desc_text = f"{p_name} ({var_name})" if var_name else p_name
        c.drawString(margin + 6 * mm, y, desc_text[:27])
        c.drawRightString(right, y, f"{curr}{it['total_price']:.2f}")
        y -= 3.2 * mm

        if it.get("flavor_details") and it.get("is_custom_combo"):
            c.setFont("Helvetica", 6.8)
            c.drawString(margin + 6 * mm, y, f"• {it['flavor_details'][:34]}")
            y -= 2.8 * mm

        for m in it.get("modifiers", []):
            c.setFont("Helvetica", 6.8)
            c.drawString(margin + 6 * mm, y, f"+ {m['name']} ({curr}{m['price']:.2f})")
            y -= 2.8 * mm

        y -= 0.8 * mm

    # Detalle de Servicio de Entrega (Delivery) si aplica
    deliv_fee = float(order.get("delivery_fee") or 0.0)
    if deliv_fee > 0:
        c.setFont("Helvetica-Bold", 8)
        c.drawString(margin, y, "1x")
        c.drawString(margin + 6 * mm, y, "Servicio Entrega (Delivery)")
        c.drawRightString(right, y, f"{curr}{deliv_fee:.2f}")
        y -= 3.2 * mm

    # Separador
    c.setDash(2, 2)
    c.line(margin, y, right, y)
    c.setDash()
    y -= 3.8 * mm

    # --------------------------------------------------------------------------
    # DESGLOSE TRIBUTARIO RIGUROSO IGUAL AL RIDE DEL SRI
    # --------------------------------------------------------------------------
    subtotal_con_iva = order["total"] / (1 + (tax_rate / 100))
    iva_val = order["total"] - subtotal_con_iva
    discount_val = order.get("discount", 0.0)

    c.setFont("Helvetica", 7.2)
    c.drawString(margin, y, f"Subtotal {tax_rate:.0f}%:")
    c.drawRightString(right, y, f"{curr}{subtotal_con_iva:.2f}")
    y -= 3.0 * mm

    c.drawString(margin, y, "Subtotal 0%:")
    c.drawRightString(right, y, f"{curr}0.00")
    y -= 3.0 * mm

    c.drawString(margin, y, "Subtotal no objeto IVA:")
    c.drawRightString(right, y, f"{curr}0.00")
    y -= 3.0 * mm

    c.drawString(margin, y, "Subtotal Exento IVA:")
    c.drawRightString(right, y, f"{curr}0.00")
    y -= 3.0 * mm

    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(margin, y, "SUBTOTAL SIN IMPUESTOS:")
    c.drawRightString(right, y, f"{curr}{subtotal_con_iva:.2f}")
    y -= 3.0 * mm

    if discount_val > 0:
        disc_sin_iva = discount_val / (1 + (tax_rate / 100))
        c.setFont("Helvetica", 7.2)
        c.drawString(margin, y, "Descuento:")
        c.drawRightString(right, y, f"{curr}{disc_sin_iva:.2f}")
        y -= 3.0 * mm

    c.setFont("Helvetica", 7.2)
    c.drawString(margin, y, "ICE:")
    c.drawRightString(right, y, f"{curr}0.00")
    y -= 3.0 * mm

    c.setFont("Helvetica-Bold", 7.5)
    c.drawString(margin, y, f"IVA {tax_rate:.0f}%:")
    c.drawRightString(right, y, f"{curr}{iva_val:.2f}")
    y -= 3.0 * mm

    c.setFont("Helvetica", 7.2)
    c.drawString(margin, y, "Propina:")
    c.drawRightString(right, y, f"{curr}0.00")
    y -= 3.2 * mm

    # VALOR TOTAL DESTACADO
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(margin, y, "VALOR TOTAL:")
    c.drawRightString(right, y, f"{curr}{order['total']:.2f}")
    y -= 4.5 * mm

    # Forma de Pago
    pay_method_label = "OTROS CON UTILIZACION DEL SISTEMA FINANCIERO" if order["payment_method"] in ["TRANSFERENCIA", "TARJETA", "TARJETA_DEBITO"] else "SIN UTILIZACION DEL SISTEMA FINANCIERO"
    c.setFont("Helvetica-Bold", 7.2)
    c.drawString(margin, y, "Forma de Pago:")
    y -= 3.0 * mm
    c.setFont("Helvetica", 6.8)
    c.drawString(margin, y, pay_method_label[:34])
    c.drawRightString(right, y, f"{curr}{order['total']:.2f}")
    y -= 3.2 * mm

    # Desglose del pago mixto (efectivo / transferencia / tarjeta)
    if order["payment_method"] == "MIXTO":
        for mix_label, mix_key in (("  Efectivo", "mix_cash"), ("  Transferencia / DeUna", "mix_transfer"), ("  Tarjeta", "mix_card")):
            mix_val = float(order.get(mix_key) or 0.0)
            if mix_val > 0:
                c.setFont("Helvetica", 6.8)
                c.drawString(margin, y, mix_label)
                c.drawRightString(right, y, f"{curr}{mix_val:.2f}")
                y -= 3.0 * mm

    if order["payment_method"] in ["EFECTIVO", "MIXTO"] and order.get("cash_received", 0) > 0:
        c.setFont("Helvetica", 7.2)
        c.drawString(margin, y, f"Efectivo Recibido: {curr}{order['cash_received']:.2f}")
        c.drawRightString(right, y, f"Cambio: {curr}{order.get('change_returned', 0):.2f}")
        y -= 3.5 * mm

    # --------------------------------------------------------------------------
    # FOOTER: BLOQUE OFICIAL DE INFORMACIÓN TRIBUTARIA SRI
    # --------------------------------------------------------------------------
    c.setDash(2, 2)
    c.line(margin, y, right, y)
    c.setDash()
    y -= 3.5 * mm

    access_key = order.get("sri_access_key") or order.get("sri_authorization_number") or ""
    if not access_key:
        try:
            access_key = generate_access_key(
                emission_date=created_dt,
                doc_type="01",
                ruc=b_ruc,
                environment=amb_val,
                establishment=estab,
                emission_point=pto_emi,
                sequential=seq_val
            )
            execute_query("UPDATE orders SET sri_access_key = ? WHERE id = ? AND (sri_access_key IS NULL OR sri_access_key = '')", (access_key, order_id))
        except Exception:
            access_key = ""

    auth_num = order.get("sri_authorization_number") or access_key or "EN PROCESO DE AUTORIZACIÓN"
    auth_date = order.get("sri_authorization_date") or f"{date_str} {time_str}"

    c.setFont("Helvetica-Bold", 7.5)
    c.drawCentredString(width / 2.0, y, "INFORMACIÓN TRIBUTARIA SRI")
    y -= 3.2 * mm

    c.setFont("Helvetica-Bold", 6.8)
    c.drawString(margin, y, "NRO. AUTORIZACIÓN:")
    y -= 2.6 * mm
    c.setFont("Courier-Bold", 5.5)
    c.drawString(margin, y, auth_num[:49])
    y -= 3.0 * mm

    c.setFont("Helvetica-Bold", 6.8)
    c.drawString(margin, y, "CLAVE DE ACCESO:")
    y -= 2.6 * mm
    c.setFont("Courier", 5.5)
    c.drawString(margin, y, access_key[:49] if access_key else auth_num[:49])
    y -= 3.0 * mm

    c.setFont("Helvetica", 6.8)
    c.drawString(margin, y, f"Fecha Aut.: {str(auth_date)[:19]}")
    c.drawRightString(right, y, f"Ambiente: {amb_label}")
    y -= 2.8 * mm

    c.drawString(margin, y, "Emisión: NORMAL")
    c.drawRightString(right, y, f"Contabilidad: {b_obligado}")
    y -= 3.2 * mm

    c.setFont("Helvetica-Oblique", 6.2)
    c.drawCentredString(width / 2.0, y, "Consulte su comprobante en: https://sri.gob.ec")
    y -= 3.5 * mm

    # Separador
    c.setDash(2, 2)
    c.line(margin, y, right, y)
    c.setDash()
    y -= 3.8 * mm

    # Despedida
    c.setFont("Helvetica-Bold", 7.5)
    for f_line in b_footer.split("\n"):
        c.drawCentredString(width / 2.0, y, f_line[:38])
        y -= 3.2 * mm

    c.save()

    file_size = os.path.getsize(filepath) if os.path.exists(filepath) else 0
    now_local = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM order_documents WHERE order_id = ? AND doc_type = 'VENTA'", (order_id,))
        doc_row = cursor.fetchone()
        if not doc_row:
            cursor.execute("""
                INSERT INTO order_documents (order_id, doc_type, filename, file_path, file_size, created_at)
                VALUES (?, 'VENTA', ?, ?, ?, ?)
            """, (order_id, filename, filepath, file_size, now_local))
            doc_id = cursor.lastrowid
        else:
            cursor.execute("""
                UPDATE order_documents SET filename = ?, file_path = ?, file_size = ?, created_at = ?
                WHERE id = ?
            """, (filename, filepath, file_size, now_local, doc_row["id"]))
            doc_id = doc_row["id"]

    return {
        "id": doc_id,
        "doc_type": "VENTA",
        "filename": filename,
        "file_path": filepath,
        "file_size": file_size
    }


def generate_order_documents(order_id: int):
    """Genera automáticamente ambos PDFs (Venta y Comanda) para una orden"""
    doc_sale = generate_sales_receipt_pdf(order_id)
    doc_kitchen = generate_kitchen_ticket_pdf(order_id)
    return {
        "sale_document": doc_sale,
        "kitchen_document": doc_kitchen
    }

def delete_order_documents(order_id: int):
    """Elimina los archivos PDF del disco y el registro en BD de una orden específica"""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, file_path FROM order_documents WHERE order_id = ?", (order_id,))
        docs = cursor.fetchall()
        for doc in docs:
            f_path = doc["file_path"]
            if f_path and os.path.exists(f_path):
                try:
                    os.remove(f_path)
                except Exception as e:
                    print(f"Aviso al eliminar PDF {f_path}: {e}")
        cursor.execute("DELETE FROM order_documents WHERE order_id = ?", (order_id,))

def delete_all_pdf_documents():
    """Elimina todos los archivos PDF y XML de la carpeta data y vacía la tabla order_documents"""
    data_dir = os.path.dirname(PDF_ROOT)
    xml_dir = os.path.join(data_dir, "xmls")
    for folder in [SALES_DIR, KITCHEN_DIR, xml_dir]:
        if os.path.exists(folder):
            for fname in os.listdir(folder):
                if fname.lower().endswith(".pdf") or fname.lower().endswith(".xml"):
                    fpath = os.path.join(folder, fname)
                    try:
                        os.remove(fpath)
                    except Exception as e:
                        print(f"Aviso al eliminar {fpath}: {e}")
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM order_documents")
