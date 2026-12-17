"""Gestión centralizada del directorio de clientes (Cédula / RUC).

Se usa en todos los flujos de cobro (venta directa, cuenta abierta y cuenta separada)
para que cada cliente facturado quede guardado y pueda autocompletarse en futuras ventas.
"""

FINAL_CONSUMER_ID = "9999999999999"
FINAL_CONSUMER_NAME = "CONSUMIDOR FINAL"


def clean_identification(ident) -> str:
    """Normaliza Cédula / RUC: sin espacios ni guiones. Devuelve '' para consumidor final."""
    if not ident:
        return ""
    val = "".join(ch for ch in str(ident) if ch.isalnum()).upper()
    return "" if val == FINAL_CONSUMER_ID else val


def upsert_customer(cursor, name="", identification="", email="", phone="", address="", reference=""):
    """Crea o actualiza un cliente a partir de los datos de un cobro.

    Busca primero por Cédula/RUC y luego por teléfono. Los campos vacíos nunca
    sobrescriben datos ya guardados. Devuelve el id del cliente o None si no hay
    datos suficientes (consumidor final anónimo).
    """
    ident = clean_identification(identification)
    name = (name or "").strip()
    email = (email or "").strip()
    phone = (phone or "").strip()
    address = (address or "").strip()
    reference = (reference or "").strip()
    has_real_name = bool(name) and name.upper() != FINAL_CONSUMER_NAME

    if not (ident or phone or (has_real_name and (email or address))):
        return None

    row = None
    if ident:
        cursor.execute("SELECT * FROM customers WHERE identification = ?", (ident,))
        row = cursor.fetchone()
    if not row and phone:
        cursor.execute(
            "SELECT * FROM customers WHERE phone = ? AND (identification IS NULL OR identification = '' OR identification = ?)",
            (phone, ident),
        )
        row = cursor.fetchone()

    if row:
        cursor.execute("""
            UPDATE customers
            SET name = ?, identification = ?, email = ?, phone = ?, address = ?, reference = ?
            WHERE id = ?
        """, (
            name if has_real_name else (row["name"] or ""),
            ident or (row["identification"] or ""),
            email or (row["email"] or ""),
            phone or (row["phone"] or ""),
            address or (row["address"] or ""),
            reference or (row["reference"] or ""),
            row["id"],
        ))
        return row["id"]

    cursor.execute("""
        INSERT INTO customers (name, identification, email, phone, address, reference)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (name if has_real_name else (phone or ident), ident, email, phone, address, reference))
    return cursor.lastrowid


def backfill_customers_from_orders(cursor):
    """Recupera en el directorio a los clientes de facturas anteriores que no quedaron guardados
    (por ejemplo, cuentas abiertas cobradas con factura antes de esta versión) y enlaza sus órdenes.

    Solo inserta clientes que no existen: nunca modifica los datos ya editados por el administrador."""
    cursor.execute("""
        SELECT id, customer_name, customer_identification, customer_email, customer_phone,
               customer_address, customer_reference
        FROM orders
        WHERE customer_id IS NULL
          AND customer_identification IS NOT NULL
          AND TRIM(customer_identification) NOT IN ('', ?)
        ORDER BY id DESC
    """, (FINAL_CONSUMER_ID,))
    for o in cursor.fetchall():
        ident = clean_identification(o["customer_identification"])
        if not ident:
            continue
        cursor.execute("SELECT id FROM customers WHERE identification = ?", (ident,))
        existing = cursor.fetchone()
        if existing:
            cust_id = existing["id"]
        else:
            # Se procesa de la orden más reciente a la más antigua: el primer registro trae los datos más actuales
            name = (o["customer_name"] or "").strip()
            cursor.execute("""
                INSERT INTO customers (name, identification, email, phone, address, reference)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                name if name and name.upper() != FINAL_CONSUMER_NAME else ident, ident,
                (o["customer_email"] or "").strip(), (o["customer_phone"] or "").strip(),
                (o["customer_address"] or "").strip(), (o["customer_reference"] or "").strip(),
            ))
            cust_id = cursor.lastrowid
        cursor.execute("UPDATE orders SET customer_id = ? WHERE id = ?", (cust_id, o["id"]))
