import os
import re
import random
import base64
import hashlib
from datetime import datetime
from typing import Dict, Any, Optional, Tuple, List
import requests
import xml.etree.ElementTree as ET

from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import serialization

from app.database import query_one, query_all, execute_query, get_db
from app.services.pdf_generator import PDF_ROOT

# Directorios para firmas y XMLs generados
DATA_DIR = os.path.dirname(PDF_ROOT)
SIGNATURES_DIR = os.path.join(DATA_DIR, "signatures")
XML_DIR = os.path.join(DATA_DIR, "xmls")
os.makedirs(SIGNATURES_DIR, exist_ok=True)
os.makedirs(XML_DIR, exist_ok=True)

# Endpoints oficiales del SRI (Ecuador)
SRI_URLS = {
    "1": { # Ambiente 1: Pruebas (Celcer)
        "recepcion": "https://celcer.sri.gob.ec/comprobantes-electronicos-ws/RecepcionComprobantesOffline",
        "autorizacion": "https://celcer.sri.gob.ec/comprobantes-electronicos-ws/AutorizacionComprobantesOffline"
    },
    "2": { # Ambiente 2: Producción (Cel)
        "recepcion": "https://cel.sri.gob.ec/comprobantes-electronicos-ws/RecepcionComprobantesOffline",
        "autorizacion": "https://cel.sri.gob.ec/comprobantes-electronicos-ws/AutorizacionComprobantesOffline"
    }
}

# Códigos de Tipo de Identificación SRI
ID_TYPES = {
    "RUC": "04",
    "CEDULA": "05",
    "PASAPORTE": "06",
    "CONSUMIDOR_FINAL": "07",
    "EXTERIOR": "08"
}

# Códigos de Formas de Pago SRI
PAYMENT_METHODS_SRI = {
    "EFECTIVO": "01", # Sin utilización del sistema financiero
    "TARJETA": "19", # Tarjeta de crédito
    "TARJETA_DEBITO": "16", # Tarjeta de débito
    "TRANSFERENCIA": "20", # Otros con utilización del sistema financiero (DeUna/Transf)
    "MIXTO": "01"
}


def invoice_number_for(order: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> str:
    """Número de factura (001-001-000000123). Si la venta ya tiene clave de acceso, sale de ella:
    así una venta emitida con otro establecimiento conserva su número aunque cambien los ajustes."""
    key = str(order.get("sri_access_key") or "")
    if len(key) == 49 and key.isdigit():
        return f"{key[24:27]}-{key[27:30]}-{key[30:39]}"
    s = settings or {}
    seq = order.get("sri_sequential") or order.get("order_number") or 0
    return f"{str(s.get('sri_establishment', '001')).zfill(3)}-{str(s.get('sri_emission_point', '001')).zfill(3)}-{int(seq):09d}"


def get_sri_settings() -> Dict[str, Any]:
    from app.services.crypto_service import decrypt_value
    rows = query_all("SELECT key, value FROM settings")
    settings = {r["key"]: r["value"] for r in rows}
    if "sri_signature_password" in settings:
        settings["sri_signature_password"] = decrypt_value(settings["sri_signature_password"])
    return settings


def determine_id_type(ident: str) -> str:
    if not ident or ident == "9999999999999":
        return ID_TYPES["CONSUMIDOR_FINAL"]
    ident = ident.strip()
    if len(ident) == 10 and ident.isdigit():
        return ID_TYPES["CEDULA"]
    if len(ident) == 13 and ident.isdigit():
        return ID_TYPES["RUC"]
    return ID_TYPES["PASAPORTE"]


def get_sri_tax_percentage_code(tax_rate: float) -> str:
    """
    Retorna el código de porcentaje de IVA según la Tabla 17 de la ficha técnica del SRI:
    0 = 0%
    2 = 12%
    3 = 14%
    4 = 15% (vigente)
    5 = 5%
    10 = 13%
    """
    r = round(float(tax_rate), 1)
    if r == 15.0:
        return "4"
    elif r == 12.0:
        return "2"
    elif r == 14.0:
        return "3"
    elif r == 5.0:
        return "5"
    elif r == 13.0:
        return "10"
    elif r == 0.0:
        return "0"
    return "4" if r > 0 else "0"



def compute_modulo_11(digits_48: str) -> int:
    """
    Calcula el dígito verificador Módulo 11 con ponderación [2,3,4,5,6,7]
    según la ficha técnica oficial del SRI Ecuador.
    """
    factors = [2, 3, 4, 5, 6, 7]
    factor_idx = 0
    total = 0
    
    # Recorrer de derecha a izquierda
    for d in reversed(digits_48):
        total += int(d) * factors[factor_idx]
        factor_idx = (factor_idx + 1) % len(factors)
        
    remainder = total % 11
    verifier = 11 - remainder
    
    if verifier == 11:
        return 0
    elif verifier == 10:
        return 1
    return verifier


def generate_access_key(
    emission_date: datetime,
    doc_type: str, # '01' para Factura
    ruc: str,
    environment: str, # '1' Pruebas, '2' Producción
    establishment: str, # ej '001'
    emission_point: str, # ej '001'
    sequential: int, # ej 1 -> '000000001'
    numeric_code: Optional[str] = None
) -> str:
    """
    Genera la clave de acceso oficial de 49 dígitos requerida por el SRI.
    """
    date_str = emission_date.strftime("%d%m%Y")
    clean_ruc = re.sub(r"\D", "", ruc).zfill(13)[:13]
    clean_doc = str(doc_type).zfill(2)[:2]
    clean_env = str(environment).strip()[:1]
    clean_estab = str(establishment).zfill(3)[:3]
    clean_pto = str(emission_point).zfill(3)[:3]
    clean_seq = str(sequential).zfill(9)[:9]
    
    if not numeric_code:
        numeric_code = f"{random.randint(10000000, 99999999):08d}"
    clean_num = str(numeric_code).zfill(8)[:8]
    
    emission_type = "1" # 1 = Emisión Normal
    
    digits_48 = f"{date_str}{clean_doc}{clean_ruc}{clean_env}{clean_estab}{clean_pto}{clean_seq}{clean_num}{emission_type}"
    verifier = compute_modulo_11(digits_48)
    
    return f"{digits_48}{verifier}"


def build_factura_xml(order_id: int, custom_settings: Optional[Dict[str, Any]] = None) -> Tuple[str, str, str]:
    """
    Construye el XML formal v2.1.0 para la orden dada.
    Retorna: (access_key, xml_string, filename)
    """
    order = query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise ValueError(f"Orden #{order_id} no encontrada")
        
    items = query_all("""
        SELECT oi.*, p.name as product_name, pv.size_name as variant_name
        FROM order_items oi
        JOIN products p ON oi.product_id = p.id
        LEFT JOIN product_variants pv ON oi.variant_id = pv.id
        WHERE oi.order_id = ?
    """, (order_id,))
    
    settings = custom_settings or get_sri_settings()
    
    # Parámetros del negocio
    ruc = settings.get("business_ruc", "0000000000001").strip()
    razon_social = settings.get("business_name", "Nombre del Propietario").strip()
    nombre_comercial = settings.get("business_commercial_name", "Mi Restaurante").strip()
    dir_establecimiento = settings.get("business_address", "Av. Principal 123 y Calle Secundaria").strip()
    # La matriz del RUC puede ser otro establecimiento (p. ej. 001); si no se configura, se usa la del local
    dir_matriz = (settings.get("business_matriz_address") or "").strip() or dir_establecimiento
    
    # Parámetros SRI
    ambiente = str(settings.get("sri_environment", "1")).strip()
    estab = str(settings.get("sri_establishment", "001")).zfill(3)
    pto_emi = str(settings.get("sri_emission_point", "001")).zfill(3)
    regimen = settings.get("sri_regime", "CONTRIBUYENTE RÉGIMEN RIMPE").strip()
    obligado_cont = settings.get("sri_obligado_contabilidad", "NO").strip().upper()
    
    # Fecha de emisión local (Hora Ecuador)
    created_dt = datetime.now()
    fecha_emision_str = created_dt.strftime("%d/%m/%Y")
    
    # Secuencial oficial continuo para el SRI (inteligente: toma el mayor entre settings y lo emitido en BD)
    seq_num = order.get("sri_sequential")
    serie = estab + pto_emi
    prev_key = str(order.get("sri_access_key") or "")
    if seq_num and len(prev_key) == 49 and prev_key[24:30] != serie:
        # La venta tenía número de otro establecimiento/punto y no está autorizada: recibe uno de la serie actual
        execute_query("UPDATE orders SET sri_sequential = NULL WHERE id = ?", (order_id,))
        order = dict(order, sri_sequential=None)
        seq_num = None
    if not seq_num:
        with get_db() as conn:
            cursor = conn.cursor()
            # Transacción exclusiva: dos ventas simultáneas nunca reciben el mismo secuencial,
            # y una misma venta nunca recibe dos secuenciales distintos
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT sri_sequential FROM orders WHERE id = ?", (order_id,))
            fresh = cursor.fetchone()
            seq_num = fresh["sri_sequential"] if fresh else None
            if not seq_num:
                # Mayor secuencial ya usado en ESTA serie (cada establecimiento/punto lleva su propia numeración)
                cursor.execute("""
                    SELECT MAX(m) AS max_seq FROM (
                        SELECT MAX(sri_sequential) AS m FROM orders
                        WHERE sri_sequential IS NOT NULL AND substr(sri_access_key, 25, 6) = ?
                        UNION ALL
                        SELECT MAX(sequential) FROM sri_submissions WHERE substr(access_key, 25, 6) = ?
                    )
                """, (serie, serie))
                max_row = cursor.fetchone()
                max_db_seq = int(max_row["max_seq"]) if max_row and max_row["max_seq"] else 0

                cursor.execute("SELECT key, value FROM settings WHERE key IN ('sri_sequential', 'sri_sequential_series')")
                srows = {r["key"]: r["value"] for r in cursor.fetchall()}
                raw_seq = str(srows.get("sri_sequential") or "")
                setting_seq = int(raw_seq) if raw_seq.isdigit() else 1
                # El "siguiente secuencial" de Ajustes solo vale para la serie con la que se guardó
                setting_series = srows.get("sri_sequential_series") or ""
                if setting_series and setting_series != serie:
                    setting_seq = 1

                candidate_seq = max(setting_seq, max_db_seq + 1, 1)
                seq_num = candidate_seq
                cursor.execute("UPDATE orders SET sri_sequential = ? WHERE id = ?", (seq_num, order_id))
                cursor.execute("UPDATE settings SET value = ? WHERE key = 'sri_sequential'", (str(candidate_seq + 1),))
                cursor.execute("""
                    INSERT INTO settings (key, value) VALUES ('sri_sequential_series', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """, (serie,))
            else:
                # Otro proceso asignó el secuencial mientras tanto: usar también su clave de acceso
                cursor.execute("SELECT sri_access_key FROM orders WHERE id = ?", (order_id,))
                order = dict(order, sri_sequential=seq_num, sri_access_key=(cursor.fetchone() or {}).get("sri_access_key"))
    
    secuencial_str = f"{seq_num:09d}"
    
    # Clave de acceso 49 dígitos (reutilizar si ya fue asignada para este mismo secuencial, RUC y ambiente)
    existing_key = str(order.get("sri_access_key") or "").strip()
    if (
        len(existing_key) == 49
        and existing_key.isdigit()
        and existing_key[10:23] == ruc.zfill(13)
        and existing_key[23] == ambiente
        and existing_key[24:27] == estab
        and existing_key[27:30] == pto_emi
        and existing_key[30:39] == secuencial_str
    ):
        clave_acceso = existing_key
        # Al reenviar, la fecha de emisión debe ser la misma que va dentro de la clave de acceso (Error SRI 58)
        try:
            created_dt = datetime.strptime(existing_key[:8], "%d%m%Y")
            fecha_emision_str = created_dt.strftime("%d/%m/%Y")
        except ValueError:
            pass
    else:
        clave_acceso = generate_access_key(
            emission_date=created_dt,
            doc_type="01", # 01 = Factura
            ruc=ruc,
            environment=ambiente,
            establishment=estab,
            emission_point=pto_emi,
            sequential=seq_num
        )
        execute_query("UPDATE orders SET sri_access_key = ? WHERE id = ?", (clave_acceso, order_id))
    
    # Datos del cliente
    inv_type = (order.get("invoice_type") or "CONSUMIDOR_FINAL").upper()
    c_ident = (order.get("customer_identification") or "9999999999999").strip()
    c_name = (order.get("customer_name") or "CONSUMIDOR FINAL").strip()
    c_email = (order.get("customer_email") or "").strip()
    c_phone = (order.get("customer_phone") or "").strip()
    c_address = (order.get("customer_address") or "Quito, Ecuador").strip()
    
    is_cf = (inv_type == "CONSUMIDOR_FINAL") or not c_ident or c_ident == "9999999999999"
    if is_cf:
        tipo_ident = "07" # 07 = Consumidor Final SRI
        c_ident = "9999999999999"
        # El SRI exige esta leyenda exacta (error 69). El nombre de quien recibe el delivery
        # queda en la venta para la comanda y el ticket, nunca como comprador.
        c_name = "CONSUMIDOR FINAL"
    else:
        tipo_ident = determine_id_type(c_ident)
    
    # Tasas de impuestos (IVA) y cuadre exacto de centavos entre <detalles> e <infoFactura>
    tax_rate = float(settings.get("tax_rate", 15.0))
    tax_factor = 1.0 + (tax_rate / 100.0)
    total_factura = round(float(order["total"]), 2)
    discount_gross = max(0.0, float(order.get("discount") or 0.0))
    delivery_fee = max(0.0, float(order.get("delivery_fee") or 0.0))
    cod_porc = get_sri_tax_percentage_code(tax_rate)

    # Validación oficial del SRI: Límite máximo de $50.00 para comprobantes a Consumidor Final
    if is_cf and total_factura > 50.00:
        raise ValueError(
            f"Por normativa del SRI (Art. 19 Reglamento de Comprobantes de Venta), no se puede emitir a Consumidor Final por montos superiores a $50.00 (Total actual: ${total_factura:.2f}). Se requiere registrar Cédula/RUC y Nombres del comprador."
        )

    # Construir líneas brutas (productos + envío si aplica) para prorratear descuentos y redondeos sin descuadre
    raw_lines = []
    for it in items:
        item_title = it["product_name"]
        if it.get("flavor_details") and it.get("is_custom_combo"):
            item_title += f" ({it['flavor_details']})"
        elif it.get("variant_name"):
            item_title += f" ({it['variant_name']})"
        raw_lines.append({
            "codigo": f"PZ-{it['product_id']:03d}",
            "descripcion": item_title[:300],
            "cantidad": max(0.01, float(it["quantity"])),
            "gross": max(0.0, float(it["total_price"])),
        })

    if delivery_fee > 0:
        raw_lines.append({
            "codigo": "SRV-DELIV",
            "descripcion": "Servicio de Entrega a Domicilio (Delivery)",
            "cantidad": 1.0,
            "gross": delivery_fee,
        })

    sum_gross = sum(ln["gross"] for ln in raw_lines)
    base_imponible = round(total_factura / tax_factor, 2)
    valor_iva = round(total_factura - base_imponible, 2)
    total_descuento = round(discount_gross / tax_factor, 2) if discount_gross > 0 else 0.0

    computed_lines = []
    acc_base = 0.0
    acc_disc = 0.0
    acc_iva = 0.0

    for idx, ln in enumerate(raw_lines):
        is_last = (idx == len(raw_lines) - 1)
        weight = (ln["gross"] / sum_gross) if sum_gross > 0 else (1.0 / max(1, len(raw_lines)))

        if is_last:
            ln_base = round(max(0.0, base_imponible - acc_base), 2)
            ln_disc = round(max(0.0, total_descuento - acc_disc), 2)
            ln_iva = round(max(0.0, valor_iva - acc_iva), 2)
        else:
            ln_base = round(base_imponible * weight, 2)
            ln_disc = round(total_descuento * weight, 2)
            ln_iva = round(ln_base * (tax_rate / 100.0), 2)
            acc_base += ln_base
            acc_disc += ln_disc
            acc_iva += ln_iva

        qty = ln["cantidad"]
        unit_base_raw = (ln_base + ln_disc) / qty
        # Usar 2 decimales si es exacto, o hasta 6 decimales (permitido en Ficha Técnica SRI v2.1.0) para evitar descuadre
        if abs(round(unit_base_raw, 2) * qty - (ln_base + ln_disc)) < 0.001:
            unit_str = f"{round(unit_base_raw, 2):.2f}"
        else:
            unit_str = f"{unit_base_raw:.6f}".rstrip("0")
            if len(unit_str.split(".")[1]) < 2:
                unit_str = f"{unit_base_raw:.2f}"

        computed_lines.append({
            "codigo": ln["codigo"],
            "descripcion": ln["descripcion"],
            "cantidad": qty,
            "unit_str": unit_str,
            "descuento": ln_disc,
            "base": ln_base,
            "iva": ln_iva,
        })

    if computed_lines:
        base_imponible = round(sum(c["base"] for c in computed_lines), 2)
        total_descuento = round(sum(c["descuento"] for c in computed_lines), 2)
        valor_iva = round(sum(c["iva"] for c in computed_lines), 2)

    # Construcción de ElementTree XML
    root = ET.Element("factura", attrib={"id": "comprobante", "version": "2.1.0"})
    
    # 1. infoTributaria
    info_trib = ET.SubElement(root, "infoTributaria")
    ET.SubElement(info_trib, "ambiente").text = ambiente
    ET.SubElement(info_trib, "tipoEmision").text = "1"
    ET.SubElement(info_trib, "razonSocial").text = razon_social
    ET.SubElement(info_trib, "nombreComercial").text = nombre_comercial
    ET.SubElement(info_trib, "ruc").text = ruc
    ET.SubElement(info_trib, "claveAcceso").text = clave_acceso
    ET.SubElement(info_trib, "codDoc").text = "01"
    ET.SubElement(info_trib, "estab").text = estab
    ET.SubElement(info_trib, "ptoEmi").text = pto_emi
    ET.SubElement(info_trib, "secuencial").text = secuencial_str
    ET.SubElement(info_trib, "dirMatriz").text = dir_matriz
    if regimen and str(regimen).upper().strip() not in ["GENERAL", "REGIMEN GENERAL", "RÉGIMEN GENERAL", "NO", ""]:
        ET.SubElement(info_trib, "contribuyenteRimpe").text = regimen
        
    # 2. infoFactura
    info_fac = ET.SubElement(root, "infoFactura")
    ET.SubElement(info_fac, "fechaEmision").text = fecha_emision_str
    ET.SubElement(info_fac, "dirEstablecimiento").text = dir_establecimiento
    ET.SubElement(info_fac, "obligadoContabilidad").text = obligado_cont
    ET.SubElement(info_fac, "tipoIdentificacionComprador").text = tipo_ident
    ET.SubElement(info_fac, "razonSocialComprador").text = c_name
    ET.SubElement(info_fac, "identificacionComprador").text = c_ident
    if c_address:
        ET.SubElement(info_fac, "direccionComprador").text = c_address
    ET.SubElement(info_fac, "totalSinImpuestos").text = f"{base_imponible:.2f}"
    ET.SubElement(info_fac, "totalDescuento").text = f"{total_descuento:.2f}"
    
    # totalConImpuestos
    total_con_imp = ET.SubElement(info_fac, "totalConImpuestos")
    tot_imp = ET.SubElement(total_con_imp, "totalImpuesto")
    ET.SubElement(tot_imp, "codigo").text = "2" # 2 = IVA
    ET.SubElement(tot_imp, "codigoPorcentaje").text = cod_porc
    ET.SubElement(tot_imp, "baseImponible").text = f"{base_imponible:.2f}"
    ET.SubElement(tot_imp, "valor").text = f"{valor_iva:.2f}"
    
    ET.SubElement(info_fac, "propina").text = "0.00"
    ET.SubElement(info_fac, "importeTotal").text = f"{total_factura:.2f}"
    ET.SubElement(info_fac, "moneda").text = "DOLAR"
    
    # pagos
    pagos = ET.SubElement(info_fac, "pagos")
    metodo_pago = order.get("payment_method", "EFECTIVO")
    mix_parts = [
        ("EFECTIVO", float(order.get("mix_cash") or 0.0)),
        ("TARJETA", float(order.get("mix_card") or 0.0)),
        ("TRANSFERENCIA", float(order.get("mix_transfer") or 0.0)),
    ]
    mix_parts = [(m, round(v, 2)) for m, v in mix_parts if v > 0]
    if metodo_pago == "MIXTO" and len(mix_parts) >= 2:
        # Pago mixto: un <pago> por cada forma; el último absorbe el redondeo para cuadrar con importeTotal
        acumulado = 0.0
        for idx, (m, v) in enumerate(mix_parts):
            monto = v if idx < len(mix_parts) - 1 else round(total_factura - acumulado, 2)
            acumulado += monto
            pago = ET.SubElement(pagos, "pago")
            ET.SubElement(pago, "formaPago").text = PAYMENT_METHODS_SRI.get(m, "01")
            ET.SubElement(pago, "total").text = f"{monto:.2f}"
    else:
        pago = ET.SubElement(pagos, "pago")
        cod_pago = PAYMENT_METHODS_SRI.get(metodo_pago, "01")
        ET.SubElement(pago, "formaPago").text = cod_pago
        ET.SubElement(pago, "total").text = f"{total_factura:.2f}"
    
    # 3. detalles
    detalles = ET.SubElement(root, "detalles")
    for cl in computed_lines:
        det = ET.SubElement(detalles, "detalle")
        ET.SubElement(det, "codigoPrincipal").text = cl["codigo"]
        ET.SubElement(det, "descripcion").text = cl["descripcion"]
        ET.SubElement(det, "cantidad").text = f"{cl['cantidad']:.2f}"
        ET.SubElement(det, "precioUnitario").text = cl["unit_str"]
        ET.SubElement(det, "descuento").text = f"{cl['descuento']:.2f}"
        ET.SubElement(det, "precioTotalSinImpuesto").text = f"{cl['base']:.2f}"
        
        impuestos = ET.SubElement(det, "impuestos")
        imp = ET.SubElement(impuestos, "impuesto")
        ET.SubElement(imp, "codigo").text = "2"
        ET.SubElement(imp, "codigoPorcentaje").text = cod_porc
        ET.SubElement(imp, "tarifa").text = f"{tax_rate:.2f}"
        ET.SubElement(imp, "baseImponible").text = f"{cl['base']:.2f}"
        ET.SubElement(imp, "valor").text = f"{cl['iva']:.2f}"

        
    # 4. infoAdicional (Email, Teléfono, Notas) - Solo si hay campos (el esquema XSD prohíbe infoAdicional vacío)
    campos_adicionales = []
    if c_email:
        campos_adicionales.append(("Email", c_email))
    if c_phone:
        campos_adicionales.append(("Telefono", c_phone))
    if order.get("notes"):
        campos_adicionales.append(("Observaciones", str(order["notes"])[:300]))
        
    if campos_adicionales:
        info_adicional = ET.SubElement(root, "infoAdicional")
        for nom, val in campos_adicionales:
            campo = ET.SubElement(info_adicional, "campoAdicional", attrib={"nombre": nom})
            campo.text = val
        
    xml_str = ET.tostring(root, encoding="utf-8", method="xml").decode("utf-8")
    xml_declaration = '<?xml version="1.0" encoding="UTF-8"?>\n'
    full_xml = xml_declaration + xml_str
    
    filename = f"Factura_{clave_acceso}.xml"
    return clave_acceso, full_xml, filename


def load_pkcs12_safely(p12_data: bytes, password: str):
    """
    Carga un archivo PKCS#12 (.p12 / .pfx) probando múltiples codificaciones de contraseña
    (UTF-8, Latin-1, CP1252, ISO-8859-1) compatibles con todas las entidades certificadoras de Ecuador
    (Security Data, Banco Central, ANF, Uanataca, Consejo de la Judicatura, etc.).
    """
    if password is None:
        password = ""

    encodings = ["utf-8", "latin-1", "cp1252", "iso-8859-1"]
    passwords_to_try = []

    if password == "":
        passwords_to_try = [None, b""]
    else:
        for enc in encodings:
            try:
                b = password.encode(enc)
                if b not in passwords_to_try:
                    passwords_to_try.append(b)
            except Exception:
                pass
        passwords_to_try.append(password.encode("utf-8", errors="ignore"))

    last_err = None
    for p_bytes in passwords_to_try:
        try:
            return pkcs12.load_key_and_certificates(p12_data, p_bytes)
        except Exception as e:
            last_err = e
            continue

    raise last_err or ValueError("No se pudo descifrar el archivo PKCS#12")


def verify_p12_certificate(p12_path: str, password: str) -> Dict[str, Any]:
    """
    Verifica si el archivo .p12 y la contraseña son válidos y extrae la fecha de vigencia.
    """
    if not os.path.exists(p12_path):
        return {"valid": False, "error": "El archivo de firma .p12 no existe en el almacenamiento. Por favor súbelo nuevamente."}

    try:
        with open(p12_path, "rb") as f:
            p12_data = f.read()

        private_key, certificate, additional_certificates = load_pkcs12_safely(p12_data, password)

        if not certificate:
            return {"valid": False, "error": "No se encontró un certificado digital X.509 dentro del archivo .p12"}

        subject = certificate.subject.rfc4514_string()
        issuer = certificate.issuer.rfc4514_string()
        not_before = certificate.not_valid_before_utc.strftime("%Y-%m-%d %H:%M:%S")
        not_after = certificate.not_valid_after_utc.strftime("%Y-%m-%d %H:%M:%S")
        is_expired = datetime.now() > certificate.not_valid_after_utc.replace(tzinfo=None)

        return {
            "valid": True,
            "subject": subject,
            "issuer": issuer,
            "not_before": not_before,
            "not_after": not_after,
            "is_expired": is_expired,
            "has_private_key": private_key is not None
        }
    except Exception as e:
        err_text = str(e)
        if "PKCS12" in err_text or "password" in err_text.lower() or "mac" in err_text.lower() or "bad decrypt" in err_text.lower():
            friendly_err = "Contraseña de la firma incorrecta. Verifica mayúsculas, minúsculas o números."
        else:
            friendly_err = f"Error al abrir la firma: {err_text}"
        return {"valid": False, "error": friendly_err}


def sign_xml_xades_bes(xml_content: str, p12_path: str, password: str) -> str:
    """
    Firma digitalmente el XML con el estándar XAdES-BES oficial de Ecuador (SRI).
    """
    with open(p12_path, "rb") as f:
        p12_data = f.read()

    private_key, cert, additional_certs = load_pkcs12_safely(p12_data, password)
    if not private_key or not cert:
        raise ValueError("No se pudo extraer la clave privada o el certificado del archivo .p12")

    # Limpiar declaración previa si existe
    clean_xml = xml_content.strip()
    if clean_xml.startswith("<?xml"):
        clean_xml = clean_xml.split("?>", 1)[1].strip()

    import lxml.etree as etree
    import xades
    from xades import XAdESContext, template
    import xmlsig
    from xmlsig import constants

    parser = etree.XMLParser(remove_blank_text=False)
    root = etree.fromstring(clean_xml.encode("utf-8"), parser)

    rand_num = random.randint(100000, 999999)
    sig_name = f"Signature{rand_num}"
    ref_name = f"Reference-ID-{rand_num}"
    key_info_name = f"KeyInfo{rand_num}"
    qualifying_name = f"QualifyingProperties{rand_num}"
    signed_props_name = f"SignedProperties{rand_num}"

    # Crear plantilla de firma XML-DSig
    signature = xmlsig.template.create(
        c14n_method=constants.TransformInclC14N,
        sign_method=constants.TransformRsaSha1,
        name=sig_name
    )

    # 1. Referencia al comprobante raíz
    ref = xmlsig.template.add_reference(
        signature,
        constants.TransformSha1,
        name=ref_name,
        uri="#comprobante"
    )
    xmlsig.template.add_transform(ref, constants.TransformEnveloped)

    # 2. KeyInfo y X509Data
    key_info = xmlsig.template.ensure_key_info(signature, name=key_info_name)
    x509_data = xmlsig.template.add_x509_data(key_info)
    xmlsig.template.x509_data_add_certificate(x509_data)

    # Referencia a KeyInfo
    xmlsig.template.add_reference(
        signature,
        constants.TransformSha1,
        uri=f"#{key_info_name}"
    )

    # 3. XAdES QualifyingProperties y SignedProperties
    qualifying = template.create_qualifying_properties(signature, name=qualifying_name)
    signed_props = template.create_signed_properties(qualifying, name=signed_props_name, datetime=datetime.now())
    template.add_data_object_format(
        signed_props,
        f"#{ref_name}",
        description="contenido comprobante",
        mime_type="text/xml"
    )

    # Referencia a SignedProperties
    ref_signed_props = xmlsig.template.add_reference(
        signature,
        constants.TransformSha1,
        name=f"SignedPropertiesID{rand_num}",
        uri=f"#{signed_props_name}"
    )
    ref_signed_props.attrib["Type"] = "http://uri.etsi.org/01903#SignedProperties"

    root.append(signature)

    # Firmar con el contexto XAdES
    ctx = XAdESContext()
    ctx.x509 = cert
    ctx.private_key = private_key
    ctx.sign(signature)

    return etree.tostring(root, xml_declaration=True, encoding="utf-8").decode("utf-8")


def extract_sri_error_message(soap_xml_text: str) -> str:
    """
    Extrae un mensaje de error limpio y legible desde la respuesta SOAP del SRI.
    """
    messages = re.findall(r"<mensaje>(.*?)</mensaje>", soap_xml_text)
    adicional = re.findall(r"<informacionAdicional>(.*?)</informacionAdicional>", soap_xml_text)
    combined = []
    for m in messages:
        clean_m = re.sub(r"<[^>]+>", "", m.replace("</identificador>", " - ")).strip()
        if clean_m and clean_m not in combined:
            combined.append(clean_m)
    for a in adicional:
        clean_a = re.sub(r"<[^>]+>", "", a).strip()
        if clean_a and clean_a not in combined:
            combined.append(clean_a)
    return " | ".join(combined) if combined else "Comprobante devuelto por el SRI"


def send_to_sri_reception(xml_signed: str, environment: str = "1") -> Dict[str, Any]:
    """
    Envía el XML firmado al WebService de Recepción del SRI (SOAP).
    """
    url = SRI_URLS.get(str(environment), SRI_URLS["1"])["recepcion"]
    xml_b64 = base64.b64encode(xml_signed.encode("utf-8")).decode("utf-8")
    
    soap_body = f"""<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ec="http://ec.gob.sri.ws.recepcion">
   <soapenv:Header/>
   <soapenv:Body>
      <ec:validarComprobante>
         <xml>{xml_b64}</xml>
      </ec:validarComprobante>
   </soapenv:Body>
</soapenv:Envelope>"""
    
    try:
        headers = {"Content-Type": "text/xml;charset=UTF-8"}
        res = requests.post(url, data=soap_body.encode("utf-8"), headers=headers, timeout=(5, 10))
        res_text = res.text
        
        # Parsear respuesta SOAP
        if "<estado>RECIBIDA</estado>" in res_text:
            return {"status": "RECIBIDA", "raw": res_text}
        elif "<estado>DEVUELTA</estado>" in res_text:
            err_msg = extract_sri_error_message(res_text)
            return {"status": "DEVUELTA", "error": err_msg, "raw": res_text}
        else:
            fault = re.search(r"<faultstring>(.*?)</faultstring>", res_text, re.DOTALL)
            detail = (f"El servidor del SRI tuvo una falla interna (HTTP {res.status_code}): {fault.group(1).strip()[:160]}. "
                      "Vuelve a intentar en unos minutos: al reintentar, el sistema primero consulta al SRI para no duplicarlo.") if fault else f"Respuesta no esperada del SRI (HTTP {res.status_code})"
            return {"status": "ERROR_SRI", "error": detail, "raw": res_text}
            
    except requests.exceptions.RequestException as e:
        return {"status": "TIMEOUT", "error": f"No hubo respuesta del servidor SRI ({str(e)})"}


def build_authorized_xml_wrapper(signed_xml: str, auth_number: str, auth_date: str, environment: str = "1", raw_soap: Optional[str] = None) -> str:
    """
    Construye el XML final con la estructura oficial <autorizacion> del SRI Ecuador.
    """
    if raw_soap and "<autorizacion>" in raw_soap and "</autorizacion>" in raw_soap:
        match = re.search(r"(<autorizacion>.*?</autorizacion>)", raw_soap, re.DOTALL)
        if match:
            auth_block = match.group(1)
            return f'<?xml version="1.0" encoding="UTF-8"?>\n{auth_block}'

    clean_signed = signed_xml.replace('<?xml version="1.0" encoding="UTF-8"?>', '').strip()
    env_label = "PRODUCCION" if str(environment) == "2" else "PRUEBAS"

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<autorizacion>
  <estado>AUTORIZADO</estado>
  <numeroAutorizacion>{auth_number}</numeroAutorizacion>
  <fechaAutorizacion class="fechaAutorizacion">{auth_date}</fechaAutorizacion>
  <ambiente>{env_label}</ambiente>
  <comprobante><![CDATA[<?xml version="1.0" encoding="UTF-8"?>
{clean_signed}]]></comprobante>
  <mensajes/>
</autorizacion>"""


def query_sri_authorization(access_key: str, environment: str = "1") -> Dict[str, Any]:
    """
    Consulta el estado de autorización de un comprobante en el SRI (SOAP).
    """
    url = SRI_URLS.get(str(environment), SRI_URLS["1"])["autorizacion"]
    
    soap_body = f"""<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ec="http://ec.gob.sri.ws.autorizacion">
   <soapenv:Header/>
   <soapenv:Body>
      <ec:autorizacionComprobante>
         <claveAccesoComprobante>{access_key}</claveAccesoComprobante>
      </ec:autorizacionComprobante>
   </soapenv:Body>
</soapenv:Envelope>"""
    
    try:
        headers = {"Content-Type": "text/xml;charset=UTF-8"}
        res = requests.post(url, data=soap_body.encode("utf-8"), headers=headers, timeout=(5, 10))
        res_text = res.text
        
        if "<estado>AUTORIZADO</estado>" in res_text:
            auth_num_match = re.search(r"<numeroAutorizacion>(.*?)</numeroAutorizacion>", res_text)
            auth_date_match = re.search(r"<fechaAutorizacion.*?>([^<]+)</fechaAutorizacion>", res_text)
            
            auth_number = auth_num_match.group(1) if auth_num_match else access_key
            auth_date = auth_date_match.group(1) if auth_date_match else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            return {
                "status": "AUTORIZADO",
                "authorization_number": auth_number,
                "authorization_date": auth_date,
                "raw": res_text
            }
        elif "<estado>NO AUTORIZADO</estado>" in res_text:
            err_msg = extract_sri_error_message(res_text)
            return {"status": "NO_AUTORIZADO", "error": err_msg, "raw": res_text}
        else:
            return {"status": "PENDIENTE", "error": "El comprobante aún no registra autorización", "raw": res_text}
            
    except requests.exceptions.RequestException as e:
        return {"status": "TIMEOUT", "error": f"Fallo al consultar autorización SRI ({str(e)})"}


def is_key_already_registered(err_msg: str) -> bool:
    """Error 43 (CLAVE ACCESO REGISTRADA) o 70 (EN PROCESAMIENTO): el SRI ya tiene este comprobante."""
    up = (err_msg or "").upper()
    return (
        "CLAVE ACCESO REGISTRADA" in up
        or "CLAVE DE ACCESO REGISTRADA" in up
        or "EN PROCESAMIENTO" in up
        or up.startswith("43")
        or up.startswith("70")
    )


def query_sri_authorization_with_retries(access_key: str, environment: str = "1", waits=(0.5, 1.0, 1.5)) -> Dict[str, Any]:
    """Consulta la autorización varias veces: el SRI suele tardar 1-3 segundos en autorizar un comprobante recibido."""
    import time
    res = {"status": "PENDIENTE", "error": "El comprobante aún no registra autorización"}
    for wait in waits:
        time.sleep(wait)
        res = query_sri_authorization(access_key, environment)
        if res["status"] != "PENDIENTE":
            break
    return res


def _read_text_file(path: str) -> str:
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    return ""


def finalize_authorized_invoice(order_id: int, access_key: str, auth_res: Dict[str, Any],
                                signed_xml: str, xml_path: str, env: str, settings: Dict[str, Any]) -> Dict[str, Any]:
    """
    Comprobante AUTORIZADO: guarda el XML autorizado (disco + base de datos), regenera el ticket térmico,
    genera y guarda el RIDE, y solo entonces envía el correo al cliente.
    """
    auth_num = auth_res["authorization_number"]
    auth_date = auth_res["authorization_date"]

    try:
        authorized_xml = build_authorized_xml_wrapper(
            signed_xml=signed_xml,
            auth_number=auth_num,
            auth_date=auth_date,
            environment=env,
            raw_soap=auth_res.get("raw")
        )
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(authorized_xml)
    except Exception as e:
        print(f"Aviso: no se pudo reescribir XML con <autorizacion>: {e}")

    execute_query("""
        UPDATE orders
        SET sri_access_key = ?, sri_authorization_number = ?, sri_authorization_date = ?,
            sri_status = 'AUTORIZADO', sri_error_message = NULL, sri_xml_path = ?
        WHERE id = ?
    """, (access_key, auth_num, auth_date, xml_path, order_id))

    # XML autorizado guardado también dentro de la base de datos
    try:
        from app.services.pdf_generator import store_order_document
        store_order_document(order_id, "XML_SRI", os.path.basename(xml_path), xml_path, keep_content=True)
    except Exception as e:
        print(f"Aviso: no se pudo guardar el XML autorizado en la base de datos: {e}")

    # Ticket térmico + RIDE con el número de autorización oficial
    try:
        from app.services.pdf_generator import generate_order_documents, generate_ride_pdf
        generate_order_documents(order_id)
        generate_ride_pdf(order_id)
    except Exception as e:
        print(f"Aviso: no se pudieron generar los PDFs autorizados de la orden {order_id}: {e}")

    # Envío automático al cliente (solo comprobantes autorizados)
    try:
        smtp_enabled = str(settings.get("smtp_enabled", "1")).strip()
        smtp_auto = str(settings.get("smtp_auto_send", "1")).strip()
        if smtp_enabled == "1" and smtp_auto == "1":
            from app.services.email_service import send_invoice_email
            order = query_one("SELECT customer_email FROM orders WHERE id = ?", (order_id,))
            if order and (order.get("customer_email") or "").strip():
                send_invoice_email(order_id)
    except Exception as e:
        print(f"Aviso: no se pudo enviar email de factura automáticamente: {e}")

    return {
        "success": True,
        "status": "AUTORIZADO",
        "access_key": access_key,
        "authorization_number": auth_num,
        "authorization_date": auth_date
    }


def _save_pending_status(order_id: int, access_key: str, auth_res: Dict[str, Any], xml_path: str) -> Dict[str, Any]:
    """Guarda un resultado no autorizado (PENDIENTE / NO_AUTORIZADO / TIMEOUT) devuelto por la consulta de autorización."""
    status_final = auth_res["status"]
    if status_final == "TIMEOUT":
        status_final = "PENDIENTE"
    err_msg = auth_res.get("error", "Pendiente de autorización")
    execute_query("""
        UPDATE orders
        SET sri_access_key = ?, sri_status = ?, sri_error_message = ?, sri_xml_path = ?
        WHERE id = ?
    """, (access_key, status_final, err_msg, xml_path, order_id))
    return {
        "success": (status_final == "PENDIENTE"),
        "status": status_final,
        "access_key": access_key,
        "error": err_msg,
        "message": err_msg
    }


def check_existing_authorization(order_id: int) -> Optional[Dict[str, Any]]:
    """
    Si la orden ya tiene clave de acceso, pregunta al SRI si ya está autorizada antes de volver a transmitirla.
    Evita el error 43 (CLAVE ACCESO REGISTRADA) cuando el comprobante sí llegó al SRI en un intento anterior.
    Retorna el resultado final si quedó AUTORIZADO, o None si hay que (re)enviarlo.
    """
    order = query_one("SELECT sri_access_key, sri_xml_path FROM orders WHERE id = ?", (order_id,))
    access_key = str((order or {}).get("sri_access_key") or "").strip()
    if len(access_key) != 49:
        return None
    settings = get_sri_settings()
    env = str(settings.get("sri_environment", "1")).strip()
    auth_res = query_sri_authorization(access_key, env)
    if auth_res["status"] != "AUTORIZADO":
        return None
    xml_path = order.get("sri_xml_path") or os.path.join(XML_DIR, f"Factura_{access_key}.xml")
    return finalize_authorized_invoice(order_id, access_key, auth_res, _read_text_file(xml_path), xml_path, env, settings)


# Si el SRI responde "SECUENCIAL REGISTRADO" (45) y la venta no estaba ya registrada con otra clave,
# se avanza al siguiente secuencial como máximo este número de veces; después se detiene para revisión manual.
MAX_SEQ_BUMPS = 3
SRI_LOCK_SECONDS = 180


def _claim_order_lock(order_id: int) -> bool:
    """Reserva la orden para transmitirla al SRI. Funciona aunque haya dos ventanas o dos servidores abiertos."""
    from datetime import timedelta
    now = datetime.now()
    until = (now + timedelta(seconds=SRI_LOCK_SECONDS)).strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE orders SET sri_lock_until = ?
            WHERE id = ? AND (sri_lock_until IS NULL OR sri_lock_until < ?)
        """, (until, order_id, now.strftime("%Y-%m-%d %H:%M:%S")))
        return cursor.rowcount == 1


def _release_order_lock(order_id: int) -> None:
    execute_query("UPDATE orders SET sri_lock_until = NULL WHERE id = ?", (order_id,))


def _log_submission(order_id: int, access_key: str, total: float) -> int:
    seq = int(access_key[30:39]) if len(access_key) == 49 and access_key[30:39].isdigit() else None
    return execute_query("""
        INSERT INTO sri_submissions (order_id, access_key, sequential, total, sent_at, reception_status)
        VALUES (?, ?, ?, ?, ?, 'ENVIANDO')
    """, (order_id, access_key, seq, total, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))


def _update_submission(sub_id: int, status: str, message: str = "") -> None:
    execute_query("UPDATE sri_submissions SET reception_status = ?, message = ? WHERE id = ?", (status, (message or "")[:500], sub_id))


def xml_summary(xml_text: str) -> Dict[str, str]:
    """Datos clave de un XML de factura (sirve para firmados, autorizados o sin firmar)."""
    # El SRI de producción devuelve el comprobante autorizado escapado (&lt;factura&gt;) dentro de <comprobante>
    if xml_text and "&lt;" in xml_text and "<importeTotal>" not in xml_text:
        import html as html_lib
        xml_text = html_lib.unescape(xml_text)
    def tag(name):
        m = re.search(f"<{name}>(.*?)</{name}>", xml_text or "", re.DOTALL)
        return m.group(1).strip() if m else ""
    return {
        "access_key": tag("claveAcceso"),
        "secuencial": tag("secuencial"),
        "fecha": tag("fechaEmision"),
        "comprador_id": tag("identificacionComprador"),
        "comprador": tag("razonSocialComprador"),
        "total": tag("importeTotal"),
    }


def _previous_keys_for_order(order_id: int, current_key: str, current_xml: str) -> List[str]:
    """
    Claves de acceso que esta MISMA venta usó en intentos anteriores (bitácora + XML guardados en disco
    con el mismo secuencial, comprador y total). Sirve para no volver a emitir una venta que ya está en el SRI.
    """
    keys = [r["access_key"] for r in query_all(
        "SELECT DISTINCT access_key FROM sri_submissions WHERE order_id = ? AND access_key != ?", (order_id, current_key))]
    cur = xml_summary(current_xml)
    # Fechas en que esta venta pudo transmitirse: día de creación y día de cobro.
    # (Versiones antiguas cambiaban el secuencial en cada reintento, así que no basta con buscar el mismo número.)
    order = query_one("SELECT created_at, paid_at FROM orders WHERE id = ?", (order_id,)) or {}
    sale_days = set()
    for v in (order.get("created_at"), order.get("paid_at")):
        try:
            sale_days.add(datetime.strptime(str(v)[:10], "%Y-%m-%d").strftime("%d%m%Y"))
        except ValueError:
            pass
    if len(current_key) == 49 and os.path.isdir(XML_DIR):
        serie = current_key[24:39]  # establecimiento + punto de emisión + secuencial
        for fname in os.listdir(XML_DIR):
            k = fname[len("Factura_"):-len(".xml")] if fname.startswith("Factura_") and fname.endswith(".xml") else ""
            if len(k) != 49 or k == current_key or k in keys or k[10:24] != current_key[10:24]:
                continue
            same_serie = k[24:39] == serie
            same_day_same_point = k[:8] in sale_days and k[24:30] == current_key[24:30]
            if not (same_serie or same_day_same_point):
                continue
            other = xml_summary(_read_text_file(os.path.join(XML_DIR, fname)))
            if other["total"] == cur["total"] and other["comprador_id"] == cur["comprador_id"]:
                keys.append(k)
    # Nunca adoptar la clave vigente de OTRA venta
    if keys:
        placeholders = ",".join("?" for _ in keys)
        taken = {r["sri_access_key"] for r in query_all(
            f"SELECT sri_access_key FROM orders WHERE id != ? AND sri_access_key IN ({placeholders})", (order_id, *keys))}
        keys = [k for k in keys if k not in taken]
    return keys


def _sri_has_record(auth_res: Dict[str, Any]) -> bool:
    """La consulta de autorización devuelve numeroComprobantes 0 cuando el SRI no tiene esa clave."""
    raw = auth_res.get("raw") or ""
    m = re.search(r"<numeroComprobantes>\s*(\d+)\s*</numeroComprobantes>", raw)
    return bool(m and int(m.group(1)) > 0) or "<autorizacion>" in raw


def _adopt_previous_submission(order_id: int, keys: List[str], env: str, settings: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Si un intento anterior de esta venta ya está en el SRI, la orden pasa a usar esa clave (no se emite otra factura)."""
    for k in keys:
        auth_res = query_sri_authorization(k, env)
        if auth_res["status"] == "TIMEOUT":
            # Sin poder confirmarlo con el SRI no se arriesga una segunda emisión
            execute_query("UPDATE orders SET sri_access_key = ?, sri_sequential = ? WHERE id = ?", (k, int(k[30:39]), order_id))
            return _save_pending_status(order_id, k, dict(auth_res, status="PENDIENTE",
                error="No se pudo confirmar con el SRI si esta venta ya fue registrada. Vuelve a intentar en unos minutos."),
                os.path.join(XML_DIR, f"Factura_{k}.xml")) | {"adopted_key": k}
        if auth_res["status"] == "NO_AUTORIZADO" or not (auth_res["status"] == "AUTORIZADO" or _sri_has_record(auth_res)):
            continue
        xml_path = os.path.join(XML_DIR, f"Factura_{k}.xml")
        execute_query("UPDATE orders SET sri_access_key = ?, sri_sequential = ? WHERE id = ?", (k, int(k[30:39]), order_id))
        if auth_res["status"] == "AUTORIZADO":
            return finalize_authorized_invoice(order_id, k, auth_res, _read_text_file(xml_path), xml_path, env, settings)
        return _save_pending_status(order_id, k, dict(auth_res, status="PENDIENTE",
            error="Esta venta ya fue recibida por el SRI en un intento anterior; está en proceso de autorización."), xml_path)
    return None


def _all_keys_rejected(keys: List[str], env: str) -> bool:
    """True solo si el SRI confirma que ninguna de estas claves está autorizada ni en proceso."""
    if not keys:
        return False
    for k in keys:
        res = query_sri_authorization(k, env)
        if res["status"] == "NO_AUTORIZADO":
            continue
        if res["status"] == "PENDIENTE" and not _sri_has_record(res):
            continue
        return False
    return True


def process_order_electronic_invoice(order_id: int, max_seq_retries: int = MAX_SEQ_BUMPS + 1) -> Dict[str, Any]:
    """
    Transmite la venta al SRI garantizando una sola transmisión a la vez por venta.
    Si otra petición ya la está enviando (doble Enter, doble clic en Reintentar, dos ventanas), no se vuelve a enviar.
    """
    if not query_one("SELECT id FROM orders WHERE id = ?", (order_id,)):
        return {"success": False, "status": "ERROR", "error": f"Orden #{order_id} no encontrada"}
    if not _claim_order_lock(order_id):
        return {"success": False, "status": "EN_CURSO",
                "error": "Este comprobante ya se está enviando al SRI. Espera unos segundos y vuelve a consultar."}
    try:
        return _process_order_electronic_invoice(order_id, max_seq_retries)
    finally:
        _release_order_lock(order_id)


def _process_order_electronic_invoice(order_id: int, max_seq_retries: int) -> Dict[str, Any]:
    """
    Flujo completo: Generación XML + Firma Digital XAdES-BES + Envío WebService SRI + Consulta Autorización.
    """
    settings = get_sri_settings()
    sri_enabled = str(settings.get("sri_enabled", "1")).strip()
    if sri_enabled == "0":
        return {"success": False, "status": "DESACTIVADO", "message": "Facturación electrónica SRI desactivada en ajustes."}
    sig_filename = settings.get("sri_signature_filename", "").strip()
    sig_pass = settings.get("sri_signature_password", "").strip()
    env = str(settings.get("sri_environment", "1")).strip()

    sig_path = os.path.join(SIGNATURES_DIR, sig_filename) if sig_filename else ""
    has_sig = bool(sig_filename and os.path.exists(sig_path))

    current = query_one("SELECT sri_status, sri_access_key, sri_authorization_number FROM orders WHERE id = ?", (order_id,))
    # Una venta que ya tuvo clave de acceso o transmisiones registradas es un REENVÍO
    was_sent_before = bool((current or {}).get("sri_access_key")) or bool(
        query_one("SELECT 1 FROM sri_submissions WHERE order_id = ? LIMIT 1", (order_id,)))
    if not current:
        return {"success": False, "status": "ERROR", "error": f"Orden #{order_id} no encontrada"}

    # Ya autorizado: no se vuelve a transmitir
    if current.get("sri_status") == "AUTORIZADO":
        return {
            "success": True,
            "status": "AUTORIZADO",
            "access_key": current.get("sri_access_key"),
            "authorization_number": current.get("sri_authorization_number"),
            "message": "El comprobante ya estaba autorizado por el SRI."
        }

    # Reenvío: primero preguntar al SRI si el comprobante ya fue autorizado en un intento anterior
    if has_sig and current.get("sri_access_key"):
        try:
            already = check_existing_authorization(order_id)
            if already:
                return already
        except Exception as e:
            print(f"Aviso consultando autorización previa de la orden {order_id}: {e}")

    # Si esta venta ya se transmitió antes con OTRA clave (p. ej. un intento que quedó sin respuesta),
    # se verifica en el SRI antes de emitir nada nuevo
    if has_sig:
        try:
            prev = [r["access_key"] for r in query_all(
                "SELECT DISTINCT access_key FROM sri_submissions WHERE order_id = ? AND access_key != COALESCE(?, '')",
                (order_id, current.get("sri_access_key")))]
            if prev:
                adopted = _adopt_previous_submission(order_id, prev, env, settings)
                if adopted:
                    return adopted
        except Exception as e:
            print(f"Aviso verificando envíos anteriores de la orden {order_id}: {e}")

    # Un comprobante NO AUTORIZADO no puede volver a usar su clave de acceso: se emite con una clave nueva
    rejected_retry = current.get("sri_status") == "NO_AUTORIZADO"
    rejected_keys = [k for k in {current.get("sri_access_key")} | {r["access_key"] for r in query_all(
        "SELECT DISTINCT access_key FROM sri_submissions WHERE order_id = ?", (order_id,))} if k]
    if rejected_retry:
        execute_query("UPDATE orders SET sri_access_key = NULL WHERE id = ?", (order_id,))

    for attempt in range(max_seq_retries):
        # 1. Generar XML base con el secuencial actual
        try:
            access_key, xml_raw, filename = build_factura_xml(order_id, settings)
        except Exception as e:
            err_msg = str(e)
            execute_query("UPDATE orders SET sri_status = 'ERROR', sri_error_message = ? WHERE id = ?", (err_msg, order_id))
            return {"success": False, "status": "ERROR", "error": err_msg}
        xml_path = os.path.join(XML_DIR, filename)

        # Guardar XML preliminar
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(xml_raw)

        # Si no hay firma configurada aún, guardar XML y dejar estado PENDIENTE_FIRMA
        if not has_sig:
            execute_query("""
                UPDATE orders
                SET sri_access_key = ?, sri_status = 'PENDIENTE_FIRMA', sri_xml_path = ?,
                    sri_error_message = 'Falta la firma electrónica (.p12). Súbela en Ajustes para enviar al SRI.'
                WHERE id = ?
            """, (access_key, xml_path, order_id))

            return {
                "success": False,
                "status": "PENDIENTE_FIRMA",
                "access_key": access_key,
                "error": "Falta la firma electrónica (.p12). Súbela en Ajustes para enviar al SRI.",
                "message": "XML generado exitosamente. Sube tu archivo .p12 en Ajustes para enviar al SRI."
            }

        # 2. Firmar XML
        try:
            signed_xml = sign_xml_xades_bes(xml_raw, sig_path, sig_pass)
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(signed_xml)
        except Exception as e:
            err_msg = f"Error al firmar XML con .p12: {str(e)}"
            execute_query("""
                UPDATE orders
                SET sri_access_key = ?, sri_status = 'ERROR_FIRMA', sri_error_message = ?, sri_xml_path = ?
                WHERE id = ?
            """, (access_key, err_msg, xml_path, order_id))
            return {"success": False, "status": "ERROR_FIRMA", "error": err_msg}

        # 3. Registrar documento XML en la base de datos (con hora local)
        try:
            from app.services.pdf_generator import store_order_document
            store_order_document(order_id, "XML_SRI", filename, xml_path)
        except Exception as e:
            print(f"Aviso registrando XML de la orden {order_id}: {e}")

        # 4. Enviar a Recepción SRI (cada transmisión queda en la bitácora)
        order_total = float((query_one("SELECT total FROM orders WHERE id = ?", (order_id,)) or {}).get("total") or 0)
        sub_id = _log_submission(order_id, access_key, order_total)
        rec_res = send_to_sri_reception(signed_xml, env)
        _update_submission(sub_id, rec_res["status"], rec_res.get("error", ""))
        if rec_res["status"] == "DEVUELTA":
            err_msg = rec_res.get("error", "Comprobante devuelto por el SRI")

            # Error 43 / 70: el SRI ya tiene este comprobante. No es un rechazo: se consulta su autorización.
            if is_key_already_registered(err_msg):
                auth_res = query_sri_authorization_with_retries(access_key, env, waits=(0.0, 1.0, 1.5))
                if auth_res["status"] == "AUTORIZADO":
                    return finalize_authorized_invoice(order_id, access_key, auth_res, signed_xml, xml_path, env, settings)
                if auth_res["status"] in ("PENDIENTE", "TIMEOUT"):
                    auth_res = dict(auth_res, status="PENDIENTE",
                                    error="El SRI ya recibió este comprobante y lo está procesando. Vuelve a consultar en unos minutos.")
                return _save_pending_status(order_id, access_key, auth_res, xml_path)

            # Detectar si el error es por secuencial ya registrado en el SRI (Error 45)
            is_seq_registered = "SECUENCIAL REGISTRADO" in err_msg.upper() or "45ERROR" in err_msg.upper() or "ERROR 45" in err_msg.upper()
            if is_seq_registered:
                # ¿El secuencial lo ocupa esta MISMA venta (intento anterior con otra clave)? Entonces no se emite otra.
                adopted = _adopt_previous_submission(order_id, _previous_keys_for_order(order_id, access_key, signed_xml), env, settings)
                if adopted:
                    return adopted
            if is_seq_registered and was_sent_before and not (rejected_retry and _all_keys_rejected(rejected_keys, env)):
                err_msg = (f"{err_msg} | Esta venta ya se había transmitido antes y el SRI tiene ocupado su número. "
                           "No se emitió otra factura para evitar un duplicado: revisa en Comprobantes > Auditar duplicados SRI "
                           "si ya existe una factura autorizada para esta venta.")
                execute_query("""
                    UPDATE orders SET sri_access_key = ?, sri_status = 'DEVUELTA', sri_error_message = ?, sri_xml_path = ?
                    WHERE id = ?
                """, (access_key, err_msg, xml_path, order_id))
                return {"success": False, "status": "DEVUELTA", "error": err_msg, "access_key": access_key}
            if is_seq_registered and attempt < (max_seq_retries - 1):
                # Venta que nunca se había transmitido: el número lo ocupa otra venta o sistema, se avanza al siguiente
                curr_order = query_one("SELECT sri_sequential FROM orders WHERE id = ?", (order_id,))
                cur_seq = curr_order["sri_sequential"] if curr_order and curr_order["sri_sequential"] else 1
                next_seq = cur_seq + 1

                with get_db() as conn:
                    c = conn.cursor()
                    c.execute("UPDATE orders SET sri_sequential = ?, sri_access_key = NULL WHERE id = ?", (next_seq, order_id))
                    c.execute("UPDATE settings SET value = ? WHERE key = 'sri_sequential'", (str(next_seq + 1),))

                # Recargar settings actualizados e intentar inmediatamente con el siguiente número
                settings = get_sri_settings()
                continue

            if is_seq_registered:
                err_msg = (f"{err_msg} | Se detuvo el envío tras {max_seq_retries} secuenciales ocupados para no duplicar facturas. "
                           "Revisa el secuencial en Ajustes y en el portal del SRI.")
            execute_query("""
                UPDATE orders
                SET sri_access_key = ?, sri_status = 'DEVUELTA', sri_error_message = ?, sri_xml_path = ?
                WHERE id = ?
            """, (access_key, err_msg, xml_path, order_id))
            return {"success": False, "status": "DEVUELTA", "error": err_msg, "access_key": access_key}

        elif rec_res["status"] in ["ERROR_SRI", "TIMEOUT"]:
            err_msg = rec_res.get("error", "Fallo de comunicación con el SRI")
            execute_query("""
                UPDATE orders
                SET sri_access_key = ?, sri_status = 'PENDIENTE', sri_error_message = ?, sri_xml_path = ?
                WHERE id = ?
            """, (access_key, err_msg, xml_path, order_id))
            return {"success": False, "status": "PENDIENTE", "error": err_msg,
                    "message": "No se pudo confirmar la recepción en el SRI. Reenvíalo desde Comprobantes.", "access_key": access_key}

        # 5. Consultar Autorización SRI (el SRI procesa de forma asíncrona: se reintenta unos segundos)
        auth_res = query_sri_authorization_with_retries(access_key, env)
        if auth_res["status"] == "AUTORIZADO":
            return finalize_authorized_invoice(order_id, access_key, auth_res, signed_xml, xml_path, env, settings)
        return _save_pending_status(order_id, access_key, auth_res, xml_path)

    err_msg = (f"El SRI indicó {max_seq_retries} veces seguidas que el secuencial ya está registrado. "
               "Se detuvo el envío para no duplicar facturas: revisa el secuencial en Ajustes y en el portal del SRI.")
    execute_query("UPDATE orders SET sri_status = 'DEVUELTA', sri_error_message = ? WHERE id = ?", (err_msg, order_id))
    return {"success": False, "status": "DEVUELTA", "error": err_msg}


def audit_duplicate_emissions(date_from: Optional[str] = None, date_to: Optional[str] = None, check_sri: bool = False) -> Dict[str, Any]:
    """
    Auditoría de emisiones huérfanas: claves de acceso que se transmitieron (o se prepararon) para el SRI
    pero que hoy no corresponden a ninguna venta del sistema. Si el SRI las tiene AUTORIZADAS, son facturas
    duplicadas que inflan el IVA y deben anularse en el portal del SRI.
    """
    def key_date(k: str) -> str:
        try:
            return datetime.strptime(k[:8], "%d%m%Y").strftime("%Y-%m-%d")
        except ValueError:
            return ""

    current = {}
    for o in query_all("SELECT id, order_number, sri_access_key, sri_status, total, created_at FROM orders WHERE sri_access_key IS NOT NULL AND sri_access_key != ''"):
        current[o["sri_access_key"]] = o

    candidates: Dict[str, Dict[str, Any]] = {}
    for sub in query_all("SELECT order_id, access_key, sent_at, reception_status FROM sri_submissions ORDER BY id"):
        k = sub["access_key"]
        if k not in current:
            candidates.setdefault(k, {"access_key": k, "order_id": sub["order_id"], "sent_at": sub["sent_at"], "reception_status": sub["reception_status"]})
    if os.path.isdir(XML_DIR):
        for fname in os.listdir(XML_DIR):
            if not (fname.startswith("Factura_") and fname.endswith(".xml")):
                continue
            k = fname[len("Factura_"):-len(".xml")]
            if len(k) == 49 and k.isdigit() and k not in current:
                path = os.path.join(XML_DIR, fname)
                c = candidates.setdefault(k, {"access_key": k, "order_id": None, "reception_status": None})
                c.setdefault("sent_at", datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d %H:%M:%S"))

    settings = get_sri_settings()
    env = str(settings.get("sri_environment", "1")).strip()
    ruc = re.sub(r"\D", "", settings.get("business_ruc", "")).zfill(13)

    results = []
    for k, c in candidates.items():
        d = key_date(k)
        if (date_from and d < date_from) or (date_to and d > date_to) or (ruc.strip("0") and k[10:23] != ruc):
            continue
        xml_text = _read_text_file(os.path.join(XML_DIR, f"Factura_{k}.xml"))
        if xml_text and "&lt;" in xml_text and "<importeTotal>" not in xml_text:
            import html as html_lib
            xml_text = html_lib.unescape(xml_text)
        info = xml_summary(xml_text)
        iva = sum(float(v) for v in re.findall(r"<totalImpuesto>.*?<valor>([\d.]+)</valor>", xml_text, re.DOTALL)) if xml_text else 0.0
        order = query_one("SELECT id, order_number, sri_access_key, sri_status, total FROM orders WHERE id = ?", (c["order_id"],)) if c.get("order_id") else None
        if not order and info["total"]:
            # Venta vigente con el mismo comprador y total en la misma fecha
            order = query_one("""
                SELECT id, order_number, sri_access_key, sri_status, total FROM orders
                WHERE ABS(total - ?) < 0.005 AND COALESCE(NULLIF(customer_identification, ''), '9999999999999') = ?
                  AND date(created_at) BETWEEN date(?, '-1 day') AND date(?, '+1 day')
                  AND payment_status = 'PAID'
                ORDER BY ABS(COALESCE(sri_sequential, 0) - ?) LIMIT 1
            """, (float(info["total"]), info["comprador_id"] or "9999999999999", d, d, int(k[30:39])))
        row = {
            "access_key": k,
            "fecha": info["fecha"] or d,
            "sent_at": c.get("sent_at"),
            "secuencial": f"{k[24:27]}-{k[27:30]}-{k[30:39]}",
            "ambiente": "PRODUCCION" if k[23] == "2" else "PRUEBAS",
            "comprador": info["comprador"],
            "comprador_id": info["comprador_id"],
            "total": float(info["total"] or 0),
            "iva": round(iva, 2),
            "firmado": "ds:Signature" in xml_text or "<autorizacion>" in xml_text,
            "reception_status": c.get("reception_status"),
            "venta_order_id": order["id"] if order else None,
            "venta_numero": order["order_number"] if order else None,
            "venta_clave_vigente": order["sri_access_key"] if order else None,
            "sri_estado": None,
        }
        results.append(row)

    results.sort(key=lambda r: (r["sent_at"] or "", r["access_key"]))

    if check_sri:
        # Solo se consulta (lectura); nunca se transmite nada desde la auditoría
        for r in results:
            if not r["firmado"]:
                r["sri_estado"] = "NO_TRANSMITIDO"
                continue
            res = query_sri_authorization(r["access_key"], r["access_key"][23])
            if res["status"] == "AUTORIZADO":
                r["sri_estado"] = "AUTORIZADO"
            elif res["status"] == "NO_AUTORIZADO":
                r["sri_estado"] = "NO_AUTORIZADO"
            elif res["status"] == "TIMEOUT":
                r["sri_estado"] = "SIN_RESPUESTA"
            else:
                r["sri_estado"] = "EN_PROCESO" if _sri_has_record(res) else "NO_EXISTE_EN_SRI"

    dup = [r for r in results if r["sri_estado"] == "AUTORIZADO"]
    return {
        "checked_sri": check_sri,
        "count": len(results),
        "authorized_duplicates": len(dup),
        "authorized_duplicates_total": round(sum(r["total"] for r in dup), 2),
        "authorized_duplicates_iva": round(sum(r["iva"] for r in dup), 2),
        "items": results,
    }
