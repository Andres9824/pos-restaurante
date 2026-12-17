from app.database import query_one, execute_query, execute_script, get_db

def seed_initial_data(force_reset=False):
    # 1. Configuración oficial para Mi Restaurante (Emisor: Nombre del Propietario)
    default_settings = [
        ("business_name", "Nombre del Propietario"),
        ("business_commercial_name", "Mi Restaurante"),
        ("business_ruc", "0000000000001"),
        ("business_phone", "0990000000"),
        ("business_address", "Av. Principal 123 y Calle Secundaria"),
        ("business_slogan", "Sabor de la casa"),
        ("tax_rate", "15.0"), # 15% IVA (ya incluido en precio)
        ("currency_symbol", "$"),
        ("receipt_footer", "¡Gracias por visitar Mi Restaurante!\nSabor de la casa"),
        ("delivery_default_fee", "2.00"),
        # Facturación Electrónica SRI (Ecuador)
        ("sri_enabled", "1"),
        ("sri_environment", "1"), # 1 = Pruebas (celcer), 2 = Producción (cel)
        ("sri_establishment", "001"),
        ("sri_emission_point", "001"),
        ("sri_sequential", "1"),
        ("sri_signature_filename", ""),
        ("sri_signature_password", ""),
        ("sri_regime", "GENERAL"), # GENERAL, CONTRIBUYENTE RÉGIMEN RIMPE, CONTRIBUYENTE NEGOCIO POPULAR - RÉGIMEN RIMPE
        ("sri_obligado_contabilidad", "NO"),
        ("sri_auto_emit", "0"),
        # Configuración de Correo Electrónico SMTP
        ("smtp_enabled", "1"),
        ("smtp_host", "smtp.gmail.com"),
        ("smtp_port", "587"),
        ("smtp_user", ""),
        ("smtp_password", ""),
        ("smtp_from_name", "Mi Restaurante"),
        ("smtp_auto_send", "1"),
        # Capa de Seguridad Administrador
        ("admin_pin", "1234")
    ]
    
    with get_db() as conn:
        cursor = conn.cursor()
        for key, val in default_settings:
            if force_reset:
                cursor.execute("""
                    INSERT INTO settings (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """, (key, val))
            else:
                cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, val))

    if force_reset:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM order_item_modifiers")
            cursor.execute("DELETE FROM order_items")
            cursor.execute("DELETE FROM orders")
            cursor.execute("DELETE FROM cash_movements")
            cursor.execute("DELETE FROM cash_registers")
            cursor.execute("DELETE FROM product_variants")
            cursor.execute("DELETE FROM products")
            cursor.execute("DELETE FROM categories")
            cursor.execute("DELETE FROM modifiers")
            cursor.execute("DELETE FROM inventory_movements")
            cursor.execute("DELETE FROM inventory_items")

        # Limpiar PDFs de data/pdfs
        try:
            from app.services.pdf_generator import delete_all_pdf_documents
            delete_all_pdf_documents()
        except Exception as e:
            print(f"Aviso al limpiar PDFs en reset: {e}")
    # 2. Usuarios del Sistema (Admin, Cajero y Cocineros con rol Cajero)
    import hashlib
    def hash_pwd(pwd: str) -> str:
        return hashlib.sha256(pwd.encode('utf-8')).hexdigest()

    default_users = [
        ("admin", hash_pwd("admin123"), "Administrador General", "ADMIN", "1234"),
        ("cajero", hash_pwd("cajero123"), "Cajero de Turno", "CASHIER", "0000")
    ]
    with get_db() as conn:
        cursor = conn.cursor()
        for uname, pwd_hash, fname, role, pin in default_users:
            cursor.execute("SELECT id FROM users WHERE username = ?", (uname,))
            user_row = cursor.fetchone()
            if not user_row:
                cursor.execute("""
                    INSERT INTO users (username, password_hash, full_name, role, pin, is_active)
                    VALUES (?, ?, ?, ?, ?, 1)
                """, (uname, pwd_hash, fname, role, pin))
            elif force_reset:
                cursor.execute("""
                    UPDATE users SET password_hash = ?, full_name = ?, role = ?, pin = ?, is_active = 1
                    WHERE username = ?
                """, (pwd_hash, fname, role, pin, uname))
            else:
                cursor.execute("""
                    UPDATE users SET full_name = ?, role = ?, is_active = 1
                    WHERE username = ?
                """, (fname, role, uname))
        cursor.execute("DELETE FROM users WHERE username NOT IN ('admin', 'cajero')")

    # Si la base de datos ya tiene productos y no es un reset forzado, PRESERVAR todo el catálogo del cliente
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) as count FROM products")
        row = cursor.fetchone()
        if row and row["count"] > 0 and not force_reset:
            return

    # 2. Categorías oficiales
    categories = [
        ("Combos", "package", "Combos y promociones de la casa", 1),
        ("Clásicas", "pizza", "Las combinaciones clásicas e irresistibles de la casa", 2),
        ("Especialidad", "flame", "Recetas especiales de la casa con proteínas seleccionadas, vegetarianas y dulces", 3),
        ("Bebidas", "cup-soda", "Limonadas, cervezas, gaseosas, jugos y cafetería", 4)
    ]
    
    category_ids = {}
    with get_db() as conn:
        cursor = conn.cursor()
        for cat_name, icon, desc, order in categories:
            cursor.execute("INSERT OR IGNORE INTO categories (name, icon, description, display_order, is_active) VALUES (?, ?, ?, ?, 1)", (cat_name, icon, desc, order))
            cursor.execute("SELECT id FROM categories WHERE name = ?", (cat_name,))
            row = cursor.fetchone()
            if row:
                category_ids[cat_name] = row["id"]

    # 3. Catálogo Oficial de 9 Pizzas Numeradas con Tamaños: Personal (20 cm), Mediana (28 cm), Familiar (35 cm), Gigante (40 cm)
    menu_pizzas = [
        # Categoría: Clásicas
        {
            "category": "Clásicas",
            "name": "1. Clásica 2 Ingredientes",
            "desc": "Pasta de tomate, mozzarella, salami, jamón, cebolla, pimiento y albahaca fresca.",
            "variants": [
                ("Personal (20 cm)", 4, 2.50),
                ("Mediana (28 cm)", 8, 7.50),
                ("Familiar (35 cm)", 12, 13.00),
                ("Gigante (40 cm)", 16, 18.00)
            ]
        },
        {
            "category": "Clásicas",
            "name": "2. Clásica 3 Ingredientes",
            "desc": "Pasta de tomate, mozzarella, salami, peperoni, jamón y pimientos.",
            "variants": [
                ("Personal (20 cm)", 4, 3.25),
                ("Mediana (28 cm)", 8, 8.75),
                ("Familiar (35 cm)", 12, 15.00),
                ("Gigante (40 cm)", 16, 20.00)
            ]
        },
        {
            "category": "Clásicas",
            "name": "3. Clásica 3 Proteínas",
            "desc": "Pasta de tomate de la casa, mozzarella, pollo, carne, tocino, cebolla, pimiento.",
            "variants": [
                ("Personal (20 cm)", 4, 3.75),
                ("Mediana (28 cm)", 8, 9.50),
                ("Familiar (35 cm)", 12, 16.50),
                ("Gigante (40 cm)", 16, 22.00)
            ]
        },
        # Categoría: Especialidad
        {
            "category": "Especialidad",
            "name": "4. 4 Ingredientes + 3 Vegetales",
            "desc": "Pasta de tomate, mozzarella y elije 4 proteínas (tocino, peperoni, salami, jamón, pollo o carne) + 2 vegetales gratis (cebolla, pimientos, aceitunas, champiñones).",
            "variants": [
                ("Personal (20 cm)", 4, 4.50),
                ("Mediana (28 cm)", 8, 10.50),
                ("Familiar (35 cm)", 12, 18.50),
                ("Gigante (40 cm)", 16, 25.00)
            ]
        },
        {
            "category": "Especialidad",
            "name": "5. Tropi-Hawayana",
            "desc": "Pasta de tomate, mozzarella, piña y/o durazno, jamón y orégano.",
            "variants": [
                ("Personal (20 cm)", 4, 3.25),
                ("Mediana (28 cm)", 8, 8.75),
                ("Familiar (35 cm)", 12, 15.75),
                ("Gigante (40 cm)", 16, 21.00)
            ]
        },
        {
            "category": "Especialidad",
            "name": "6. Picante - Carnívora",
            "desc": "Pasta de tomate, mozzarella, carne molida, salchicha con chily y jalapeños verdes, gratis cebolla y pimientos.",
            "variants": [
                ("Personal (20 cm)", 4, 3.75),
                ("Mediana (28 cm)", 8, 9.50),
                ("Familiar (35 cm)", 12, 16.50),
                ("Gigante (40 cm)", 16, 22.00)
            ]
        },
        {
            "category": "Especialidad",
            "name": "7. Chocolatosa",
            "desc": "Crema de almendra y chocolate, frutillas, pistacho y almendras (coco y canela opcional).",
            "variants": [
                ("Personal (20 cm)", 4, 3.25),
                ("Mediana (28 cm)", 8, 8.75),
                ("Familiar (35 cm)", 12, 15.75),
                ("Gigante (40 cm)", 16, 21.00)
            ]
        },
        {
            "category": "Especialidad",
            "name": "8. Campirana",
            "desc": "Pasta de tomate, mozzarella, chorizo, pollo, tocino, aceitunas, tomate cherry, orégano y albahaca.",
            "variants": [
                ("Personal (20 cm)", 4, 3.75),
                ("Mediana (28 cm)", 8, 9.50),
                ("Familiar (35 cm)", 12, 16.50),
                ("Gigante (40 cm)", 16, 22.00)
            ]
        },
        {
            "category": "Especialidad",
            "name": "9. Vegetariana",
            "desc": "Pasta de tomate, mozzarella, champiñones, pimientos rojos y verdes, maíz dulce, aceituna negra, tomate cherry.",
            "variants": [
                ("Personal (20 cm)", 4, 3.75),
                ("Mediana (28 cm)", 8, 9.50),
                ("Familiar (35 cm)", 12, 16.50),
                ("Gigante (40 cm)", 16, 22.00)
            ]
        }
    ]

    with get_db() as conn:
        cursor = conn.cursor()
        for p in menu_pizzas:
            cat_id = category_ids.get(p["category"], list(category_ids.values())[0])
            cursor.execute("SELECT id FROM products WHERE name = ?", (p["name"],))
            existing = cursor.fetchone()
            if not existing:
                cursor.execute("INSERT INTO products (category_id, name, description, is_pizza, is_active) VALUES (?, ?, ?, 1, 1)",
                               (cat_id, p["name"], p["desc"]))
                prod_id = cursor.lastrowid
            else:
                prod_id = existing["id"]
                cursor.execute("UPDATE products SET category_id = ?, description = ?, is_pizza = 1, is_active = 1 WHERE id = ?",
                               (cat_id, p["desc"], prod_id))

            for s_name, port, price in p["variants"]:
                cursor.execute("SELECT id FROM product_variants WHERE product_id = ? AND size_name = ?", (prod_id, s_name))
                var_row = cursor.fetchone()
                if var_row:
                    cursor.execute("UPDATE product_variants SET portions = ?, is_active = 1 WHERE id = ?",
                                   (port, var_row["id"]))
                else:
                    cursor.execute("INSERT INTO product_variants (product_id, size_name, portions, price, is_active) VALUES (?, ?, ?, ?, 1)",
                                   (prod_id, s_name, port, price))

        # Migración automática: Garantizar que CUALQUIER pizza en la BD tenga Gigante (40 cm)
        cursor.execute("SELECT id, name FROM products WHERE is_pizza = 1")
        all_pizzas = cursor.fetchall()
        for pz in all_pizzas:
            cursor.execute("SELECT id FROM product_variants WHERE product_id = ? AND (size_name LIKE '%Gigante%' OR size_name LIKE '%40%')", (pz["id"],))
            if not cursor.fetchone():
                cursor.execute("""
                    INSERT INTO product_variants (product_id, size_name, portions, price, is_active)
                    VALUES (?, 'Gigante (40 cm)', 16, 20.00, 1)
                """, (pz["id"],))

    # 4. Catálogo Oficial de 13 Bebidas y Cafetería
    menu_drinks = [
        {
            "category": "Bebidas",
            "name": "1. Limonada con menta de la huerta",
            "desc": "Limón recién exprimido, menta, hierba buena y hielo.",
            "is_pizza": 0,
            "variants": [
                ("Vaso", 1, 1.10),
                ("Jarra", 1, 3.50)
            ]
        },
        {
            "category": "Bebidas",
            "name": "2. Cerveza Artesanal",
            "desc": "Latitud Cero, 4 presentaciones, ideal para pizzas cárnicas.",
            "is_pizza": 0,
            "variants": [
                ("Personal", 1, 2.75)
            ]
        },
        {
            "category": "Bebidas",
            "name": "3. Cerveza Club Verde clásica",
            "desc": "Cerveza clásica envasada industrial.",
            "is_pizza": 0,
            "variants": [
                ("Personal", 1, 1.75)
            ]
        },
        {
            "category": "Bebidas",
            "name": "4. Vino (botella)",
            "desc": "Vino tinto, blanco o rosado espumoso.",
            "is_pizza": 0,
            "variants": [
                ("Botella", 1, 12.50)
            ]
        },
        {
            "category": "Bebidas",
            "name": "5. Té Helado de Naranja y Roble",
            "desc": "Infusión artesanal con un toque de naranja.",
            "is_pizza": 0,
            "variants": [
                ("Jarra", 1, 4.50)
            ]
        },
        {
            "category": "Bebidas",
            "name": "6. Gaseosas tradicionales",
            "desc": "Coca cola, sprite, fioravanti, fanta.",
            "is_pizza": 0,
            "variants": [
                ("Personal", 1, 0.75),
                ("1 Litro", 1, 2.50)
            ]
        },
        {
            "category": "Bebidas",
            "name": "7. Agua mineral con/sin gas",
            "desc": "Agua con o sin gas personal.",
            "is_pizza": 0,
            "variants": [
                ("Personal", 1, 0.75),
                ("1 Litro", 1, 1.00)
            ]
        },
        {
            "category": "Bebidas",
            "name": "8. Café destilado tradicional",
            "desc": "Café de especialidad, filtrado de manera tradicional.",
            "is_pizza": 0,
            "variants": [
                ("Taza", 1, 1.25)
            ]
        },
        {
            "category": "Bebidas",
            "name": "9. Chocolate tradicional",
            "desc": "De origen ambateño, fino aroma con leche deslactosada.",
            "is_pizza": 0,
            "variants": [
                ("Taza", 1, 1.75)
            ]
        },
        {
            "category": "Bebidas",
            "name": "10. Capuchino tradicional",
            "desc": "Café con leche deslactosada de la mejor calidad.",
            "is_pizza": 0,
            "variants": [
                ("Taza", 1, 1.75)
            ]
        },
        {
            "category": "Bebidas",
            "name": "11. Mocachino tradicional",
            "desc": "Café con chocolate y leche deslactosada de la mejor calidad.",
            "is_pizza": 0,
            "variants": [
                ("Taza", 1, 1.75)
            ]
        },
        {
            "category": "Bebidas",
            "name": "12. Té / infusión natural",
            "desc": "Té de hierbas de la mejor selección.",
            "is_pizza": 0,
            "variants": [
                ("Taza", 1, 0.75)
            ]
        },
        {
            "category": "Bebidas",
            "name": "13. Jugo natural / Batidos",
            "desc": "Las mejores y mas frescas frutas de temporada.",
            "is_pizza": 0,
            "variants": [
                ("Vaso", 1, 1.75)
            ]
        }
    ]

    with get_db() as conn:
        cursor = conn.cursor()
        for d in menu_drinks:
            cat_id = category_ids.get(d["category"], list(category_ids.values())[0])
            cursor.execute("SELECT id FROM products WHERE name = ?", (d["name"],))
            existing = cursor.fetchone()
            if not existing:
                cursor.execute("INSERT INTO products (category_id, name, description, is_pizza, is_active) VALUES (?, ?, ?, 0, 1)",
                               (cat_id, d["name"], d["desc"]))
                prod_id = cursor.lastrowid
            else:
                prod_id = existing["id"]
                cursor.execute("UPDATE products SET category_id = ?, description = ?, is_pizza = 0, is_active = 1 WHERE id = ?",
                               (cat_id, d["desc"], prod_id))

            for s_name, port, price in d["variants"]:
                cursor.execute("SELECT id FROM product_variants WHERE product_id = ? AND size_name = ?", (prod_id, s_name))
                var_row = cursor.fetchone()
                if var_row:
                    cursor.execute("UPDATE product_variants SET portions = ?, price = ?, is_active = 1 WHERE id = ?",
                                   (port, price, var_row["id"]))
                else:
                    cursor.execute("INSERT INTO product_variants (product_id, size_name, portions, price, is_active) VALUES (?, ?, ?, ?, 1)",
                                   (prod_id, s_name, port, price))

    # 5. Modificadores EXCLUSIVOS según Fila 10 del Menú Oficial
    # Queso, Champiñones, Proteínas ($0.75 Personal / $1.50 Mediana / $2.25 Familiar / $3.00 Gigante)
    modifiers = [
        ("Extra Queso", "TOPPING", 0.75, 1.50, 2.25, 1.50),
        ("Extra Champiñones", "TOPPING", 0.75, 1.50, 2.25, 1.50),
        ("Extra Proteínas (Pollo, Carne, Tocino, Peperoni, Salami o Jamón)", "TOPPING", 0.75, 1.50, 2.25, 1.50)
    ]

    with get_db() as conn:
        cursor = conn.cursor()
        for m_name, cat, p_pers, p_med, p_fam, p_def in modifiers:
            cursor.execute("SELECT id FROM modifiers WHERE name = ?", (m_name,))
            existing = cursor.fetchone()
            if not existing:
                cursor.execute("""
                    INSERT INTO modifiers (name, category, price_personal, price_mediana, price_familiar, price, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, 1)
                """, (m_name, cat, p_pers, p_med, p_fam, p_def))
            else:
                cursor.execute("""
                    UPDATE modifiers
                    SET category = ?, price_personal = ?, price_mediana = ?, price_familiar = ?, price = ?, is_active = 1
                    WHERE id = ?
                """, (cat, p_pers, p_med, p_fam, p_def, existing["id"]))

    # 5. Clientes para delivery
    sample_customers = [
        ("Cliente Mostrador", "0900000000", "Consumo en salón Mi Restaurante", "", "Consumo local")
    ]
    with get_db() as conn:
        cursor = conn.cursor()
        for name, phone, addr, ref, notes in sample_customers:
            cursor.execute("SELECT id FROM customers WHERE phone = ?", (phone,))
            if not cursor.fetchone():
                cursor.execute("INSERT INTO customers (name, phone, address, reference, notes) VALUES (?, ?, ?, ?, ?)",
                               (name, phone, addr, ref, notes))

    # 6. Insumos en CERO (0.0) para inicio de producción
    inventory_items = [
        ("Harina de Trigo Especial", "INGREDIENTE", "KG", 0.0, 25.0, 1.25),
        ("Pasta de Tomate de la Casa (Lata 3kg)", "INGREDIENTE", "UNIDADES", 0.0, 5.0, 7.50),
        ("Queso Mozzarella Rallado", "INGREDIENTE", "KG", 0.0, 8.0, 5.50),
        ("Salami", "INGREDIENTE", "KG", 0.0, 3.0, 8.50),
        ("Peperoni", "INGREDIENTE", "KG", 0.0, 4.0, 9.50),
        ("Jamón", "INGREDIENTE", "KG", 0.0, 5.0, 6.00),
        ("Tocino", "INGREDIENTE", "KG", 0.0, 3.0, 7.50),
        ("Pollo Sazonado", "INGREDIENTE", "KG", 0.0, 4.0, 5.00),
        ("Carne Molida / Sazonada", "INGREDIENTE", "KG", 0.0, 4.0, 6.00),
        ("Chorizo", "INGREDIENTE", "KG", 0.0, 3.0, 6.50),
        ("Salchicha con Chily", "INGREDIENTE", "KG", 0.0, 2.5, 7.00),
        ("Jalapeños Verdes", "INGREDIENTE", "KG", 0.0, 2.0, 3.50),
        ("Champiñones", "INGREDIENTE", "KG", 0.0, 3.0, 4.00),
        ("Aceitunas Negras", "INGREDIENTE", "KG", 0.0, 2.0, 4.50),
        ("Maíz Dulce", "INGREDIENTE", "KG", 0.0, 2.5, 3.00),
        ("Piña y Durazno en Almíbar", "INGREDIENTE", "UNIDADES", 0.0, 3.0, 3.20),
        ("Crema de Almendra y Chocolate", "INGREDIENTE", "KG", 0.0, 2.0, 8.00),
        ("Frutillas Frescas", "INGREDIENTE", "KG", 0.0, 2.0, 3.50),
        ("Pistacho y Almendras", "INGREDIENTE", "KG", 0.0, 1.0, 12.00),
        ("Cajas Pizza Personal (20 cm)", "EMPAQUE", "UNIDADES", 0.0, 50.0, 0.25),
        ("Cajas Pizza Mediana (28 cm)", "EMPAQUE", "UNIDADES", 0.0, 40.0, 0.35),
        ("Cajas Pizza Familiar (35 cm)", "EMPAQUE", "UNIDADES", 0.0, 30.0, 0.45)
    ]
    with get_db() as conn:
        cursor = conn.cursor()
        for name, cat, unit, stock, min_s, cost in inventory_items:
            cursor.execute("SELECT id FROM inventory_items WHERE name = ?", (name,))
            if not cursor.fetchone():
                cursor.execute("INSERT INTO inventory_items (name, category, unit, current_stock, min_stock, cost_price) VALUES (?, ?, ?, ?, ?, ?)",
                               (name, cat, unit, stock, min_s, cost))
            else:
                cursor.execute("UPDATE inventory_items SET current_stock = 0.0 WHERE name = ?", (name,))

