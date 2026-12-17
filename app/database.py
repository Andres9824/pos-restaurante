import sqlite3
import os
import sys
from contextlib import contextmanager
from typing import Generator, Any, List, Dict

if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Si existe un disco persistente montado en /data (en la nube Render/VPS), usarlo
if os.path.exists("/data") and os.path.isdir("/data"):
    DEFAULT_DB = "/data/pizzeria.db"
else:
    DEFAULT_DB = os.path.join(BASE_DIR, "pizzeria.db")

DB_PATH = os.environ.get("DATABASE_PATH", DEFAULT_DB)

def dict_factory(cursor, row):
    d = {}
    for idx, col in enumerate(cursor.description):
        d[col[0]] = row[idx]
    return d

@contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = dict_factory
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def query_all(query: str, params: tuple = ()) -> List[Dict[str, Any]]:
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        return cursor.fetchall()

def query_one(query: str, params: tuple = ()) -> Dict[str, Any] | None:
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        return cursor.fetchone()

def execute_query(query: str, params: tuple = ()) -> int:
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        return cursor.lastrowid

def execute_script(script: str) -> None:
    with get_db() as conn:
        conn.executescript(script)

def init_db(reset_pins: bool = False):
    try:
        with get_db() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
    except Exception:
        pass
    schema = """
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        icon TEXT DEFAULT 'pizza',
        description TEXT,
        display_order INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        description TEXT,
        is_pizza INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        image_url TEXT,
        FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS product_variants (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL,
        size_name TEXT NOT NULL,
        portions INTEGER DEFAULT 1,
        price REAL NOT NULL,
        is_active INTEGER DEFAULT 1,
        FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS modifiers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT DEFAULT 'TOPPING', -- 'TOPPING', 'BORDE', 'SALSA'
        price_personal REAL DEFAULT 0.75,
        price_mediana REAL DEFAULT 1.50,
        price_familiar REAL DEFAULT 2.25,
        price_gigante REAL DEFAULT 3.00,
        price REAL NOT NULL DEFAULT 1.50,
        is_active INTEGER DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        phone TEXT,
        identification TEXT, -- Cédula o RUC
        email TEXT,
        address TEXT,
        reference TEXT,
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS cash_registers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        opened_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        closed_at TIMESTAMP,
        initial_amount REAL NOT NULL DEFAULT 0.0,
        final_cash_amount REAL,
        expected_cash_amount REAL,
        difference REAL,
        notes TEXT,
        status TEXT NOT NULL DEFAULT 'OPEN' -- 'OPEN', 'CLOSED'
    );

    CREATE TABLE IF NOT EXISTS cash_movements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cash_register_id INTEGER NOT NULL,
        type TEXT NOT NULL, -- 'INGRESO', 'EGRESO'
        amount REAL NOT NULL,
        reason TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (cash_register_id) REFERENCES cash_registers (id)
    );

    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_number INTEGER NOT NULL,
        order_type TEXT NOT NULL, -- 'LOCAL', 'TAKEOUT', 'DELIVERY'
        table_number TEXT,
        customer_id INTEGER,
        cash_register_id INTEGER,
        invoice_type TEXT NOT NULL DEFAULT 'CONSUMIDOR_FINAL', -- 'CONSUMIDOR_FINAL', 'FACTURA'
        customer_name TEXT DEFAULT 'CONSUMIDOR FINAL',
        customer_identification TEXT DEFAULT '9999999999999',
        customer_email TEXT,
        customer_phone TEXT,
        customer_address TEXT,
        customer_reference TEXT,
        status TEXT NOT NULL DEFAULT 'PENDING', -- 'PENDING', 'KITCHEN', 'READY', 'DELIVERED', 'CANCELLED'
        payment_status TEXT NOT NULL DEFAULT 'PAID', -- 'PAID', 'PENDING'
        payment_mode TEXT NOT NULL DEFAULT 'INMEDIATO', -- 'INMEDIATO', 'AL_SALIR'
        paid_at TIMESTAMP,
        payment_method TEXT NOT NULL DEFAULT 'EFECTIVO', -- 'EFECTIVO', 'TARJETA', 'TRANSFERENCIA', 'MIXTO'
        subtotal REAL NOT NULL DEFAULT 0.0,
        tax_amount REAL NOT NULL DEFAULT 0.0,
        discount REAL NOT NULL DEFAULT 0.0,
        delivery_fee REAL NOT NULL DEFAULT 0.0,
        total REAL NOT NULL DEFAULT 0.0,
        cash_received REAL DEFAULT 0.0,
        change_returned REAL DEFAULT 0.0,
        notes TEXT,
        sri_access_key TEXT,
        sri_authorization_number TEXT,
        sri_authorization_date TEXT,
        sri_status TEXT NOT NULL DEFAULT 'NO_ENVIADO', -- 'NO_ENVIADO', 'PENDIENTE', 'RECIBIDA', 'AUTORIZADO', 'NO_AUTORIZADO', 'DEVUELTA'
        sri_error_message TEXT,
        sri_xml_path TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (customer_id) REFERENCES customers (id),
        FOREIGN KEY (cash_register_id) REFERENCES cash_registers (id)
    );

    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL,
        variant_id INTEGER,
        flavor_details TEXT, -- JSON con los sabores combinados (hasta 4 sabores y sus porcentajes)
        is_custom_combo INTEGER DEFAULT 0,
        quantity INTEGER NOT NULL DEFAULT 1,
        unit_price REAL NOT NULL,
        total_price REAL NOT NULL,
        notes TEXT,
        FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE,
        FOREIGN KEY (product_id) REFERENCES products (id),
        FOREIGN KEY (variant_id) REFERENCES product_variants (id)
    );

    CREATE TABLE IF NOT EXISTS order_item_modifiers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_item_id INTEGER NOT NULL,
        modifier_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        price REAL NOT NULL,
        FOREIGN KEY (order_item_id) REFERENCES order_items (id) ON DELETE CASCADE,
        FOREIGN KEY (modifier_id) REFERENCES modifiers (id)
    );

    CREATE TABLE IF NOT EXISTS inventory_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT NOT NULL, -- 'INGREDIENTE', 'BEBIDA', 'EMPAQUE', 'OTRO'
        unit TEXT NOT NULL DEFAULT 'UNIDADES', -- 'KG', 'LITROS', 'UNIDADES', 'PORCIONES'
        current_stock REAL NOT NULL DEFAULT 0.0,
        min_stock REAL NOT NULL DEFAULT 5.0,
        cost_price REAL NOT NULL DEFAULT 0.0,
        is_active INTEGER DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS inventory_movements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        inventory_item_id INTEGER NOT NULL,
        movement_type TEXT NOT NULL, -- 'ENTRADA', 'SALIDA', 'AJUSTE'
        quantity REAL NOT NULL,
        reason TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (inventory_item_id) REFERENCES inventory_items (id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'CASHIER', -- 'ADMIN', 'CASHIER'
        pin TEXT UNIQUE NOT NULL,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS order_documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        doc_type TEXT NOT NULL, -- 'VENTA', 'COMANDA', 'XML_SRI'
        filename TEXT NOT NULL,
        file_path TEXT NOT NULL,
        file_size INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE
    );

    -- Bitácora de cada transmisión al SRI: permite detectar y evitar comprobantes duplicados
    CREATE TABLE IF NOT EXISTS sri_submissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        access_key TEXT NOT NULL,
        sequential INTEGER,
        total REAL,
        sent_at TEXT NOT NULL,
        reception_status TEXT,
        message TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_sri_submissions_order ON sri_submissions (order_id);
    CREATE INDEX IF NOT EXISTS idx_sri_submissions_key ON sri_submissions (access_key);
    """
    execute_script(schema)

    # Migraciones automáticas seguras para bases de datos existentes
    with get_db() as conn:
        cursor = conn.cursor()
        migrations = [
            ("orders", "invoice_type", "TEXT NOT NULL DEFAULT 'CONSUMIDOR_FINAL'"),
            ("orders", "customer_name", "TEXT DEFAULT 'CONSUMIDOR FINAL'"),
            ("orders", "customer_identification", "TEXT DEFAULT '9999999999999'"),
            ("orders", "customer_email", "TEXT"),
            ("orders", "customer_phone", "TEXT"),
            ("orders", "customer_address", "TEXT"),
            ("orders", "customer_reference", "TEXT"),
            ("orders", "sri_access_key", "TEXT"),
            ("orders", "sri_authorization_number", "TEXT"),
            ("orders", "sri_authorization_date", "TEXT"),
            ("orders", "sri_status", "TEXT NOT NULL DEFAULT 'NO_ENVIADO'"),
            ("orders", "sri_error_message", "TEXT"),
            ("orders", "sri_xml_path", "TEXT"),
            ("orders", "sri_sequential", "INTEGER"),
            ("customers", "identification", "TEXT"),
            ("customers", "email", "TEXT"),
            ("modifiers", "price_gigante", "REAL DEFAULT 3.00"),
            ("orders", "payment_status", "TEXT NOT NULL DEFAULT 'PAID'"),
            ("orders", "payment_mode", "TEXT NOT NULL DEFAULT 'INMEDIATO'"),
            ("orders", "paid_at", "TIMESTAMP"),
            # Desglose del pago mixto (efectivo / tarjeta / transferencia)
            ("orders", "mix_cash", "REAL NOT NULL DEFAULT 0.0"),
            ("orders", "mix_card", "REAL NOT NULL DEFAULT 0.0"),
            ("orders", "mix_transfer", "REAL NOT NULL DEFAULT 0.0"),
            ("customers", "updated_at", "TIMESTAMP"),
            ("order_documents", "content", "BLOB"),
            # Bloqueo de envío al SRI por orden (evita transmisiones simultáneas de la misma venta)
            ("orders", "sri_lock_until", "TEXT"),
        ]
        for table, col, col_def in migrations:
            try:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
            except sqlite3.OperationalError:
                pass # Columna ya existe

        # Recuperar en el directorio a clientes de facturas anteriores que no quedaron guardados.
        # Se ejecuta una sola vez para no recrear clientes que el administrador elimine después.
        try:
            cursor.execute("SELECT value FROM settings WHERE key = 'customers_backfill_v1'")
            if not cursor.fetchone():
                from app.services.customer_service import backfill_customers_from_orders
                backfill_customers_from_orders(cursor)
                cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('customers_backfill_v1', '1')")
        except Exception as e:
            print(f"Aviso al recuperar clientes de facturas anteriores: {e}")

    # Cifrar credenciales sensibles en disco
    try:
        from app.services.crypto_service import migrate_sensitive_settings
        migrate_sensitive_settings()
    except Exception as e:
        print(f"Aviso durante migración de seguridad: {e}")

    # Garantizar usuarios iniciales sin sobrescribir PINs personalizados (salvo solicitud explícita o archivo reset_pins.flag)
    try:
        from app.services.crypto_service import encrypt_value
        import hashlib
        flag_candidates = [
            os.path.join(BASE_DIR, "reset_pins.flag"),
            os.path.join(BASE_DIR, "data", "reset_pins.flag"),
        ]
        flag_found = next((fp for fp in flag_candidates if os.path.exists(fp)), None)
        should_reset = bool(reset_pins or flag_found)

        admin_pwd = hashlib.sha256("1234".encode("utf-8")).hexdigest()
        cajero_pwd = hashlib.sha256("0000".encode("utf-8")).hexdigest()
        enc_pin = encrypt_value("1234")

        with get_db() as conn:
            c = conn.cursor()
            c.execute("""
                INSERT OR IGNORE INTO users (username, password_hash, full_name, role, pin, is_active)
                VALUES ('admin', ?, 'Administrador General', 'ADMIN', '1234', 1)
            """, (admin_pwd,))
            c.execute("""
                INSERT OR IGNORE INTO users (username, password_hash, full_name, role, pin, is_active)
                VALUES ('cajero', ?, 'Cajero de Turno', 'CASHIER', '0000', 1)
            """, (cajero_pwd,))
            c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('admin_pin', ?)", (enc_pin,))

            if should_reset:
                c.execute("UPDATE users SET pin = '1234', password_hash = ?, is_active = 1 WHERE username = 'admin'", (admin_pwd,))
                c.execute("UPDATE users SET pin = '0000', password_hash = ?, is_active = 1 WHERE username = 'cajero'", (cajero_pwd,))
                c.execute("""
                    INSERT INTO settings (key, value) VALUES ('admin_pin', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """, (enc_pin,))

        if flag_found:
            try:
                os.remove(flag_found)
            except OSError:
                pass
    except Exception as e:
        print(f"Aviso durante inicialización/recuperación de PINs: {e}")

    # Migración oficial a 4 clasificadores de menú: Combos (1), Clásicas (2), Especialidad (3), Bebidas (4)
    try:
        canonical_categories = [
            ("Combos", "package", "Combos y promociones de la casa", 1),
            ("Clásicas", "pizza", "Las combinaciones clásicas e irresistibles de la casa", 2),
            ("Especialidad", "flame", "Recetas especiales de la casa con proteínas seleccionadas, vegetarianas y dulces", 3),
            ("Bebidas", "cup-soda", "Limonadas, cervezas, gaseosas, jugos y cafetería", 4)
        ]
        with get_db() as conn:
            c = conn.cursor()
            for cat_name, icon, desc, order_num in canonical_categories:
                c.execute("""
                    INSERT INTO categories (name, icon, description, display_order, is_active)
                    VALUES (?, ?, ?, ?, 1)
                    ON CONFLICT(name) DO UPDATE SET icon = excluded.icon, description = excluded.description, display_order = excluded.display_order, is_active = 1
                """, (cat_name, icon, desc, order_num))

            # Mapear los IDs de las 4 categorías canónicas
            c.execute("SELECT id, name FROM categories WHERE name IN ('Combos', 'Clásicas', 'Especialidad', 'Bebidas')")
            cat_map = {row["name"]: row["id"] for row in c.fetchall()}

            # Reasignar productos de categorías anteriores a las nuevas canónicas
            # 1. Clásicas: 'Pizzas Tradicionales', 'Tradicionales', 'Clasicas'
            if "Clásicas" in cat_map:
                c.execute("""
                    UPDATE products SET category_id = ? 
                    WHERE category_id IN (SELECT id FROM categories WHERE name LIKE '%Tradicional%' OR name = 'Clasicas')
                """, (cat_map["Clásicas"],))

            # 2. Especialidad: 'Pizzas Especiales & Gourmet', 'Pizzas Vegetarianas', 'Pizzas Dulces', 'Especiales'
            if "Especialidad" in cat_map:
                c.execute("""
                    UPDATE products SET category_id = ? 
                    WHERE category_id IN (SELECT id FROM categories WHERE name LIKE '%Especial%' OR name LIKE '%Vegetarian%' OR name LIKE '%Dulce%' OR name LIKE '%Gourmet%')
                """, (cat_map["Especialidad"],))

            # 3. Bebidas: 'Bebidas & Refrescos', 'Cafetería & Bebidas Calientes', 'Cafeteria'
            if "Bebidas" in cat_map:
                c.execute("""
                    UPDATE products SET category_id = ? 
                    WHERE category_id IN (SELECT id FROM categories WHERE name LIKE '%Bebida%' OR name LIKE '%Refresco%' OR name LIKE '%Café%' OR name LIKE '%Cafeteria%')
                """, (cat_map["Bebidas"],))

            # 4. Combos
            if "Combos" in cat_map:
                c.execute("""
                    UPDATE products SET category_id = ? 
                    WHERE category_id IN (SELECT id FROM categories WHERE name LIKE '%Combo%' OR name LIKE '%Promocion%')
                """, (cat_map["Combos"],))

            # Reasignar cualquier producto restante huérfano
            if "Especialidad" in cat_map and "Bebidas" in cat_map:
                c.execute("""
                    UPDATE products SET category_id = ? 
                    WHERE category_id NOT IN (?, ?, ?, ?) AND is_pizza = 1
                """, (cat_map["Especialidad"], cat_map.get("Combos", 0), cat_map.get("Clásicas", 0), cat_map["Especialidad"], cat_map["Bebidas"]))

                c.execute("""
                    UPDATE products SET category_id = ? 
                    WHERE category_id NOT IN (?, ?, ?, ?) AND is_pizza = 0
                """, (cat_map["Bebidas"], cat_map.get("Combos", 0), cat_map.get("Clásicas", 0), cat_map["Especialidad"], cat_map["Bebidas"]))

            # Desactivar categorías obsoletas
            c.execute("""
                UPDATE categories SET is_active = 0 
                WHERE name NOT IN ('Combos', 'Clásicas', 'Especialidad', 'Bebidas')
            """)
    except Exception as e:
        print(f"Aviso durante migración de categorías a 4 clasificadores: {e}")

