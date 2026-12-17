import os
import sys
import unittest
from fastapi.testclient import TestClient

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app.main import app
from app.database import init_db, execute_query, query_all, query_one
from app.seed_data import seed_initial_data

class TestPizzeriaSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        seed_initial_data(force_reset=True)
        cls.client = TestClient(app)

    def test_00_root_and_favicon(self):
        res_root = self.client.get("/")
        self.assertEqual(res_root.status_code, 200)
        self.assertIn("Mi Restaurante", res_root.text)

        res_fav = self.client.get("/favicon.ico")
        self.assertIn(res_fav.status_code, [200, 204])

    def test_01_get_categories_and_products(self):
        res_cats = self.client.get("/api/categories")
        self.assertEqual(res_cats.status_code, 200)
        cats = res_cats.json()
        self.assertGreater(len(cats), 0)

        res_prods = self.client.get("/api/products")
        self.assertEqual(res_prods.status_code, 200)
        prods = res_prods.json()
        self.assertEqual(len(prods), 22)
        pizzas = [p for p in prods if p.get("is_pizza")]
        self.assertEqual(len(pizzas), 9)

    def test_02_get_modifiers_row_10(self):
        res = self.client.get("/api/modifiers")
        self.assertEqual(res.status_code, 200)
        mods = res.json()
        self.assertEqual(len(mods), 3) # Queso, Champiñones, Proteínas
        mod_names = [m["name"] for m in mods]
        self.assertTrue(any("Queso" in n for n in mod_names))
        self.assertTrue(any("Champiñones" in n for n in mod_names))
        self.assertTrue(any("Proteínas" in n for n in mod_names))

    def test_03_create_order_4_flavors_combination_and_manual_price(self):
        prods = self.client.get("/api/products").json()
        pizzas = [p for p in prods if p.get("is_pizza")]
        p1, p2, p3, p4 = pizzas[0], pizzas[1], pizzas[2], pizzas[3]
        mods = self.client.get("/api/modifiers").json()

        manual_unit_price = 14.00

        payload = {
            "order_type": "LOCAL",
            "table_number": "2",
            "payment_method": "EFECTIVO",
            "subtotal": 16.25, # 14.00 pizza + 2.25 extra queso familiar (IVA incluido)
            "tax_amount": 2.12, # Desglose IVA incluido (15%)
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": 16.25,
            "cash_received": 20.00,
            "change_returned": 3.75,
            "notes": "Bien tostada y crujiente",
            "items": [
                {
                    "product_id": p1["id"],
                    "variant_id": p1["variants"][2]["id"], # Familiar (35 cm)
                    "flavor_details": f"1/4 {p1['name']} + 1/4 {p2['name']} + 1/4 {p3['name']} + 1/4 {p4['name']}",
                    "is_custom_combo": True,
                    "quantity": 1,
                    "unit_price": manual_unit_price,
                    "total_price": 14.00,
                    "notes": "Masa delgada crujiente",
                    "modifiers": [
                        {"modifier_id": mods[0]["id"], "name": "Extra Queso", "price": 2.25}
                    ]
                }
            ]
        }

        res = self.client.post("/api/pos/orders", json=payload)
        self.assertEqual(res.status_code, 200)
        order = res.json()
        self.assertEqual(order["total"], 16.25)
        self.assertEqual(order["table_number"], "2")
        self.assertEqual(len(order["items"]), 1)
        self.assertIn("1/4", order["items"][0]["flavor_details"])

        # Verificar que aparezca en el monitor de cocina
        k_res = self.client.get("/api/kitchen/orders")
        self.assertEqual(k_res.status_code, 200)
        k_orders = k_res.json()
        matched = [o for o in k_orders if o["id"] == order["id"]]
        self.assertEqual(len(matched), 1)

        # Avanzar estado a KITCHEN y luego a READY
        self.client.post(f"/api/kitchen/orders/{order['id']}/status", json={"status": "KITCHEN"})
        up_res = self.client.post(f"/api/kitchen/orders/{order['id']}/status", json={"status": "READY"})
        self.assertEqual(up_res.status_code, 200)

    def test_04_inventory_initial_zero(self):
        res = self.client.get("/api/inventory")
        self.assertEqual(res.status_code, 200)
        items = res.json()
        self.assertGreater(len(items), 0)
        for it in items:
            self.assertEqual(it["current_stock"], 0.0, f"Insumo {it['name']} no inicia en 0.0")

    def test_05_reset_sales_endpoint(self):
        # Ejecutar reseteo total de ventas
        res = self.client.post("/api/pos/reset-sales")
        self.assertEqual(res.status_code, 200)

        # Comprobar que no hay órdenes
        orders_res = self.client.get("/api/pos/orders/today")
        self.assertEqual(orders_res.status_code, 200)
        self.assertEqual(len(orders_res.json()), 0)

        # Comprobar que cocina quedó limpia
        k_res = self.client.get("/api/kitchen/orders")
        self.assertEqual(k_res.status_code, 200)
        self.assertEqual(len(k_res.json()), 0)

    def test_06_exact_numbered_menu_validation(self):
        res = self.client.get("/api/products")
        self.assertEqual(res.status_code, 200)
        all_products = res.json()
        products = [p for p in all_products if p.get("is_pizza")]
        self.assertEqual(len(products), 9)

        expected_menu = {
            "1. Clásica 2 Ingredientes": {"Personal (20 cm)": 2.50, "Mediana (28 cm)": 7.50, "Familiar (35 cm)": 13.00},
            "2. Clásica 3 Ingredientes": {"Personal (20 cm)": 3.25, "Mediana (28 cm)": 8.75, "Familiar (35 cm)": 15.00},
            "3. Clásica 3 Proteínas": {"Personal (20 cm)": 3.75, "Mediana (28 cm)": 9.50, "Familiar (35 cm)": 16.50},
            "4. 4 Ingredientes + 3 Vegetales": {"Personal (20 cm)": 4.50, "Mediana (28 cm)": 10.50, "Familiar (35 cm)": 18.50},
            "5. Tropi-Hawayana": {"Personal (20 cm)": 3.25, "Mediana (28 cm)": 8.75, "Familiar (35 cm)": 15.75},
            "6. Picante - Carnívora": {"Personal (20 cm)": 3.75, "Mediana (28 cm)": 9.50, "Familiar (35 cm)": 16.50},
            "7. Chocolatosa": {"Personal (20 cm)": 3.25, "Mediana (28 cm)": 8.75, "Familiar (35 cm)": 15.75},
            "8. Campirana": {"Personal (20 cm)": 3.75, "Mediana (28 cm)": 9.50, "Familiar (35 cm)": 16.50},
            "9. Vegetariana": {"Personal (20 cm)": 3.75, "Mediana (28 cm)": 9.50, "Familiar (35 cm)": 16.50},
        }

        for p in products:
            p_name = p["name"]
            self.assertIn(p_name, expected_menu, f"Producto inesperado: {p_name}")
            expected_sizes = expected_menu[p_name]
            actual_variants = {v["size_name"]: v["price"] for v in p["variants"]}
            for s_name, exp_price in expected_sizes.items():
                self.assertIn(s_name, actual_variants, f"Tamaño {s_name} falta en {p_name}")
                self.assertEqual(actual_variants[s_name], exp_price, f"Precio incorrecto en {p_name} {s_name}")

    def test_07_modifier_prices_per_size(self):
        res = self.client.get("/api/modifiers")
        self.assertEqual(res.status_code, 200)
        mods = res.json()
        for m in mods:
            self.assertEqual(m["price_personal"], 0.75, f"Precio personal incorrecto en {m['name']}")
            self.assertEqual(m["price_mediana"], 1.50, f"Precio mediana incorrecto en {m['name']}")
            self.assertEqual(m["price_familiar"], 2.25, f"Precio familiar incorrecto en {m['name']}")

    def test_08_order_deletion_and_shift_inspection(self):
        # 1. Crear una orden de prueba
        prods = self.client.get("/api/products").json()
        p = prods[0]
        res = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "3",
            "payment_method": "EFECTIVO",
            "subtotal": 13.00,
            "tax_amount": 1.70,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": 13.00,
            "cash_received": 20.0,
            "change_returned": 7.00,
            "items": [{
                "product_id": p["id"],
                "variant_id": p["variants"][2]["id"],
                "flavor_details": p["name"],
                "quantity": 1,
                "unit_price": 13.00,
                "total_price": 13.00,
                "modifiers": []
            }]
        })
        self.assertEqual(res.status_code, 200)
        order = res.json()

        # 2. Verificar que aparezca en el estado de caja actual
        cash_res = self.client.get("/api/cash/current")
        self.assertEqual(cash_res.status_code, 200)
        cash_data = cash_res.json()
        self.assertTrue(cash_data["is_open"])
        self.assertTrue(any(o["id"] == order["id"] for o in cash_data["data"]["orders"]))

        # 3. Eliminar la comanda
        del_res = self.client.delete(f"/api/pos/orders/{order['id']}")
        self.assertEqual(del_res.status_code, 200)

        # 4. Comprobar que ya no exista
        get_res = self.client.get(f"/api/pos/orders/{order['id']}")
        self.assertEqual(get_res.status_code, 404)

    def test_09_shift_deletion(self):
        self.client.post("/api/pos/reset-sales")
        open_res = self.client.post("/api/cash/open", json={"initial_amount": 50.0, "notes": "Turno test"})
        self.assertEqual(open_res.status_code, 200)
        reg_id = open_res.json()["register_id"]

        self.client.post("/api/cash/movement", json={"type": "EGRESO", "amount": 10.0, "reason": "Insumos"})
        self.client.post("/api/cash/close", json={"final_cash_amount": 40.0, "notes": "Cierre test"})

        hist_res = self.client.get("/api/cash/history")
        self.assertEqual(hist_res.status_code, 200)
        self.assertTrue(any(c["id"] == reg_id for c in hist_res.json()))

        del_shift_res = self.client.delete(f"/api/cash/registers/{reg_id}")
        self.assertEqual(del_shift_res.status_code, 200)

        hist_res2 = self.client.get("/api/cash/history")
        self.assertFalse(any(c["id"] == reg_id for c in hist_res2.json()))

    def test_10_auth_login_and_roles(self):
        # 1. Login con PIN de Admin
        res_admin = self.client.post("/api/auth/login", json={"pin": "1234"})
        self.assertEqual(res_admin.status_code, 200)
        self.assertEqual(res_admin.json()["user"]["role"], "ADMIN")

        # 2. Login con PIN de Cajero
        res_cajero = self.client.post("/api/auth/login", json={"pin": "0000"})
        self.assertEqual(res_cajero.status_code, 200)
        self.assertEqual(res_cajero.json()["user"]["role"], "CASHIER")

        # 3. Login fallido con PIN incorrecto
        res_fail = self.client.post("/api/auth/login", json={"pin": "9999"})
        self.assertEqual(res_fail.status_code, 401)

    def test_11_documents_pdf_generation_and_listing(self):
        # Crear una orden
        prods = self.client.get("/api/products").json()
        p = prods[0]
        order_res = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "1",
            "payment_method": "EFECTIVO",
            "subtotal": 7.50,
            "tax_amount": 0.98,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": 7.50,
            "cash_received": 10.0,
            "change_returned": 2.50,
            "items": [{
                "product_id": p["id"],
                "variant_id": p["variants"][1]["id"], # Mediana
                "flavor_details": p["name"],
                "quantity": 1,
                "unit_price": 7.50,
                "total_price": 7.50,
                "modifiers": []
            }]
        })
        self.assertEqual(order_res.status_code, 200)
        order_id = order_res.json()["id"]

        # Consultar la lista de documentos generados
        doc_res = self.client.get(f"/api/documents?order_id={order_id}")
        self.assertEqual(doc_res.status_code, 200)
        docs = doc_res.json()
        self.assertEqual(len(docs), 2)
        doc_types = [d["doc_type"] for d in docs]
        self.assertIn("VENTA", doc_types)
        self.assertIn("COMANDA", doc_types)

        # Probar visualización de PDF
        view_res = self.client.get(f"/api/documents/{docs[0]['id']}/view")
        self.assertEqual(view_res.status_code, 200)
        self.assertEqual(view_res.headers["content-type"], "application/pdf")

    def test_12_three_flavor_combination_highest_price_and_proportions(self):
        prods = self.client.get("/api/products").json()
        p1 = prods[0] # Familiar: 13.00
        p2 = prods[1] # Familiar: 15.00
        p4 = prods[3] # Familiar: 18.50

        # El valor de la pizza debe ser el mayor precio entre las elegidas: $18.50
        highest_price = max(p1["variants"][2]["price"], p2["variants"][2]["price"], p4["variants"][2]["price"])
        self.assertEqual(highest_price, 18.50)

        combo_desc = f"1/2 {p1['name']} + 1/4 {p2['name']} + 1/4 {p4['name']}"

        res = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "5",
            "payment_method": "EFECTIVO",
            "subtotal": highest_price,
            "tax_amount": 2.41,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": highest_price,
            "cash_received": 20.0,
            "change_returned": 1.50,
            "items": [{
                "product_id": p1["id"],
                "variant_id": p1["variants"][2]["id"],
                "flavor_details": combo_desc,
                "is_custom_combo": True,
                "quantity": 1,
                "unit_price": highest_price,
                "total_price": highest_price,
                "modifiers": []
            }]
        })
        self.assertEqual(res.status_code, 200)
        order = res.json()
        self.assertEqual(order["total"], 18.50)
        self.assertEqual(order["table_number"], "5")
        self.assertIn("1/2", order["items"][0]["flavor_details"])
        self.assertIn("1/4", order["items"][0]["flavor_details"])

    def test_14_reset_sales_cleans_database_and_pdf_files(self):
        import os
        from app.services.pdf_generator import SALES_DIR, KITCHEN_DIR

        # 1. Crear una orden para generar PDFs
        prods = self.client.get("/api/products").json()
        p = prods[0]
        res = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "1",
            "payment_method": "EFECTIVO",
            "subtotal": 5.00,
            "tax_amount": 0.65,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": 5.00,
            "cash_received": 5.00,
            "change_returned": 0.0,
            "items": [{
                "product_id": p["id"],
                "variant_id": p["variants"][0]["id"],
                "flavor_details": p["name"],
                "quantity": 1,
                "unit_price": 5.00,
                "total_price": 5.00,
                "modifiers": []
            }]
        })
        self.assertEqual(res.status_code, 200)

        # Verificar que existan documentos generados
        doc_res = self.client.get("/api/documents")
        self.assertGreater(len(doc_res.json()), 0)

        # 2. Ejecutar reseteo total de ventas
        reset_res = self.client.post("/api/pos/reset-sales")
        self.assertEqual(reset_res.status_code, 200)

        # 3. Verificar que la lista de documentos en BD esté vacía
        doc_res_after = self.client.get("/api/documents")
        self.assertEqual(len(doc_res_after.json()), 0)

        # 4. Verificar que no queden archivos .pdf huérfanos en disco
        sales_pdfs = [f for f in os.listdir(SALES_DIR) if f.endswith(".pdf")] if os.path.exists(SALES_DIR) else []
        kitchen_pdfs = [f for f in os.listdir(KITCHEN_DIR) if f.endswith(".pdf")] if os.path.exists(KITCHEN_DIR) else []
        self.assertEqual(len(sales_pdfs), 0)
        self.assertEqual(len(kitchen_pdfs), 0)

    def test_15_factura_and_consumidor_final_receipt_generation(self):
        prods = self.client.get("/api/products").json()
        p = prods[0]

        # 1. Crear orden con FACTURA
        res_fac = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "3",
            "invoice_type": "FACTURA",
            "customer_identification": "1792345678001",
            "customer_name": "Empresa Acme S.A.",
            "customer_email": "facturas@acme.com",
            "customer_phone": "0998877665",
            "customer_address": "Av. República 123",
            "payment_method": "TARJETA",
            "subtotal": 13.00,
            "tax_amount": 1.70,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": 13.00,
            "cash_received": 13.00,
            "change_returned": 0.0,
            "items": [{
                "product_id": p["id"],
                "variant_id": p["variants"][2]["id"],
                "flavor_details": p["name"],
                "quantity": 1,
                "unit_price": 13.00,
                "total_price": 13.00,
                "modifiers": []
            }]
        })
        self.assertEqual(res_fac.status_code, 200)
        order_fac = res_fac.json()
        self.assertEqual(order_fac["invoice_type"], "FACTURA")
        self.assertEqual(order_fac["customer_identification"], "1792345678001")
        self.assertEqual(order_fac["customer_name"], "Empresa Acme S.A.")

        # Verificar que el cliente se guardó en la tabla customers para búsqueda rápida
        cust_search = self.client.get("/api/customers/search?q=1792345678001").json()
        self.assertEqual(len(cust_search), 1)
        self.assertEqual(cust_search[0]["name"], "Empresa Acme S.A.")

        # Verificar documentos PDF generados
        doc_fac = self.client.get(f"/api/documents?order_id={order_fac['id']}").json()
        self.assertEqual(len(doc_fac), 2)
        sale_doc = [d for d in doc_fac if d["doc_type"] == "VENTA"][0]
        self.assertIn("Factura_", sale_doc["filename"])
        self.assertEqual(sale_doc["invoice_type"], "FACTURA")

        # 2. Crear orden con CONSUMIDOR FINAL
        res_cf = self.client.post("/api/pos/orders", json={
            "order_type": "TAKEOUT",
            "invoice_type": "CONSUMIDOR_FINAL",
            "payment_method": "EFECTIVO",
            "subtotal": 7.50,
            "tax_amount": 0.98,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": 7.50,
            "cash_received": 10.00,
            "change_returned": 2.50,
            "items": [{
                "product_id": p["id"],
                "variant_id": p["variants"][1]["id"],
                "flavor_details": p["name"],
                "quantity": 1,
                "unit_price": 7.50,
                "total_price": 7.50,
                "modifiers": []
            }]
        })
        self.assertEqual(res_cf.status_code, 200)
        order_cf = res_cf.json()
        self.assertEqual(order_cf["invoice_type"], "CONSUMIDOR_FINAL")
        self.assertEqual(order_cf["customer_identification"], "9999999999999")

        doc_cf = self.client.get(f"/api/documents?order_id={order_cf['id']}").json()
        self.assertEqual(len(doc_cf), 2)
        cf_doc = [d for d in doc_cf if d["doc_type"] == "VENTA"][0]
        self.assertIn("Venta_", cf_doc["filename"])

    def test_16_sri_access_key_modulo_11_and_xml_generation(self):
        from datetime import datetime
        from app.services.sri_service import compute_modulo_11, generate_access_key, build_factura_xml

        # 1. Probar algoritmo Módulo 11 oficial
        # Caso de prueba: cadena 48 dígitos
        test_48 = "300820260117923456780011001001000000001123456781"
        verifier = compute_modulo_11(test_48)
        self.assertIn(verifier, range(0, 10))

        # 2. Generar clave de acceso de 49 dígitos
        dt = datetime(2026, 8, 30, 12, 0, 0)
        access_key = generate_access_key(
            emission_date=dt,
            doc_type="01",
            ruc="1792345678001",
            environment="1",
            establishment="001",
            emission_point="001",
            sequential=1,
            numeric_code="12345678"
        )
        self.assertEqual(len(access_key), 49)
        self.assertTrue(access_key.isdigit())
        self.assertTrue(access_key.startswith("300820260117923456780011001001000000001123456781"))

        # 3. Probar construcción de XML para una orden
        prods = self.client.get("/api/products").json()
        p = prods[0]
        res = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "4",
            "invoice_type": "FACTURA",
            "customer_identification": "1712345678",
            "customer_name": "Juan Perez",
            "customer_email": "juan@correo.com",
            "customer_phone": "0991122334",
            "payment_method": "EFECTIVO",
            "subtotal": 10.00,
            "tax_amount": 1.30,
            "total": 10.00,
            "items": [{
                "product_id": p["id"],
                "variant_id": p["variants"][0]["id"],
                "flavor_details": p["name"],
                "quantity": 2,
                "unit_price": 5.00,
                "total_price": 10.00,
                "modifiers": []
            }]
        })
        order = res.json()
        
        clave, xml_content, filename = build_factura_xml(order["id"])
        self.assertEqual(len(clave), 49)
        self.assertIn("<factura id=\"comprobante\" version=\"2.1.0\">", xml_content)
        self.assertIn("<razonSocialComprador>Juan Perez</razonSocialComprador>", xml_content)
        self.assertIn("<identificacionComprador>1712345678</identificacionComprador>", xml_content)
        self.assertIn("<tipoIdentificacionComprador>05</tipoIdentificacionComprador>", xml_content) # 05 = Cédula
        self.assertIn("<campoAdicional nombre=\"Email\">juan@correo.com</campoAdicional>", xml_content)

    def test_17_sri_api_config_and_invoice_emission(self):
        # 1. Probar GET y POST /api/sri/config
        config_res = self.client.get("/api/sri/config")
        self.assertEqual(config_res.status_code, 200)

        save_res = self.client.post("/api/sri/config", json={
            "sri_enabled": "1",
            "sri_environment": "1",
            "sri_establishment": "001",
            "sri_emission_point": "001",
            "sri_regime": "CONTRIBUYENTE RÉGIMEN RIMPE",
            "sri_obligado_contabilidad": "NO"
        })
        self.assertEqual(save_res.status_code, 200)
        self.assertTrue(save_res.json()["success"])

        # 2. Crear orden con FACTURA y verificar trazabilidad SRI
        prods = self.client.get("/api/products").json()
        p = prods[0]
        res = self.client.post("/api/pos/orders", json={
            "order_type": "DELIVERY",
            "invoice_type": "FACTURA",
            "customer_identification": "1792345678001",
            "customer_name": "Empresa Ejemplo S.A.",
            "customer_email": "facturas@ejemplo.com",
            "customer_phone": "022999999",
            "customer_address": "Av. General Enríquez",
            "payment_method": "TRANSFERENCIA",
            "subtotal": 16.00,
            "tax_amount": 2.09,
            "total": 16.00,
            "items": [{
                "product_id": p["id"],
                "variant_id": p["variants"][2]["id"],
                "flavor_details": p["name"],
                "quantity": 1,
                "unit_price": 16.00,
                "total_price": 16.00,
                "modifiers": []
            }]
        })
        self.assertEqual(res.status_code, 200)
        order = res.json()

        # Consultar estado de la orden
        status_res = self.client.get(f"/api/sri/orders/{order['id']}/status")
        self.assertEqual(status_res.status_code, 200)
        status_data = status_res.json()
        self.assertTrue(len(status_data["sri_access_key"]) == 49)

    def test_17_email_config_and_html_generation(self):
        # 1. GET /api/email/config
        get_res = self.client.get("/api/email/config")
        self.assertEqual(get_res.status_code, 200)
        config = get_res.json()
        self.assertIn("smtp_user", config)
        self.assertEqual(config["smtp_host"], "smtp.gmail.com")

        # 2. POST /api/email/config
        save_res = self.client.post("/api/email/config", json={
            "smtp_enabled": "1",
            "smtp_user": "correo@ejemplo.com",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": "587",
            "smtp_from_name": "Mi Restaurante",
            "smtp_auto_send": "1"
        })
        self.assertEqual(save_res.status_code, 200)
        self.assertTrue(save_res.json()["success"])

        # 3. Test HTML Template Generation
        from app.services.email_service import build_invoice_html_template
        order_mock = {
            "order_number": 105,
            "sri_sequential": 105,
            "customer_name": "Flor Maria Chicango",
            "total": 15.00,
            "subtotal": 13.04,
            "tax_amount": 1.96,
            "sri_authorization_number": "3008202601000000000000120010010000001051234567812",
            "sri_access_key": "3008202601000000000000120010010000001051234567812"
        }
        items_mock = [{
            "product_name": "Pizza Familiar Cuatro Sabores",
            "variant_name": "Familiar 12 Porciones",
            "quantity": 1,
            "total_price": 15.00,
            "flavor_details": "Pepperoni, Champiñones, Hawaiana, Cuatro Quesos"
        }]
        settings_mock = {
            "business_name": "Mi Restaurante",
            "business_ruc": "0000000000001",
            "currency_symbol": "$"
        }
        html = build_invoice_html_template(order_mock, items_mock, settings_mock)
        self.assertIn("Flor Maria Chicango", html)
        self.assertIn("FACTURA", html)
        self.assertIn("Pepperoni, Champiñones", html)
        self.assertIn("15.00", html)

    def test_18_admin_pin_security(self):
        # 1. Verificar PIN por defecto 1234
        res_ok = self.client.post("/api/auth/verify-admin-pin", json={"pin": "1234"})
        self.assertEqual(res_ok.status_code, 200)
        self.assertTrue(res_ok.json()["success"])

        # 2. PIN incorrecto debe fallar con 401
        res_bad = self.client.post("/api/auth/verify-admin-pin", json={"pin": "0000"})
        self.assertEqual(res_bad.status_code, 401)

        # 3. Cambiar PIN con PIN actual incorrecto debe fallar
        res_chg_bad = self.client.post("/api/auth/change-admin-pin", json={
            "current_pin": "9999",
            "new_pin": "5678"
        })
        self.assertEqual(res_chg_bad.status_code, 401)

        # 4. Cambiar PIN con éxito
        res_chg_ok = self.client.post("/api/auth/change-admin-pin", json={
            "current_pin": "1234",
            "new_pin": "5678"
        })
        self.assertEqual(res_chg_ok.status_code, 200)
        self.assertTrue(res_chg_ok.json()["success"])

        # 5. Verificar con el nuevo PIN
        res_new = self.client.post("/api/auth/verify-admin-pin", json={"pin": "5678"})
        self.assertEqual(res_new.status_code, 200)

        # 6. Reestablecer a 1234 para tests limpios
        self.client.post("/api/auth/change-admin-pin", json={
            "current_pin": "5678",
            "new_pin": "1234"
        })

    def test_19_sensitive_data_encryption(self):
        from app.services.crypto_service import encrypt_value, decrypt_value
        from app.database import query_one

        # 1. Probar cifrado y descifrado de texto plano
        sample_secret = "ClaveSecretaSRI2026!#"
        encrypted = encrypt_value(sample_secret)
        self.assertTrue(encrypted.startswith("enc:"))
        self.assertNotEqual(encrypted, sample_secret)

        decrypted = decrypt_value(encrypted)
        self.assertEqual(decrypted, sample_secret)

        # 2. Probar que la configuración SMTP cifra en la base de datos
        res_smtp = self.client.post("/api/email/config", json={
            "smtp_enabled": "1",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": "587",
            "smtp_user": "test@gmail.com",
            "smtp_password": "abcd efgh ijkl mnop",
            "smtp_from_name": "Test Pizzería",
            "smtp_auto_send": "1"
        })
        self.assertEqual(res_smtp.status_code, 200)

        # Verificar en SQLite directamente
        row = query_one("SELECT value FROM settings WHERE key = 'smtp_password'")
        self.assertIsNotNone(row)
        self.assertTrue(row["value"].startswith("enc:"))
        self.assertNotIn("abcd efgh", row["value"])

        # Verificar que el servicio lo recupera descifrado
        from app.services.email_service import get_email_settings
        settings = get_email_settings()
        self.assertEqual(settings["smtp_password"], "abcd efgh ijkl mnop")

    def test_20_backup_system(self):
        import os
        # 1. Crear respaldo manual
        res = self.client.post("/api/settings/backups/create")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertTrue(os.path.exists(data["file_path"]))

        # 2. Listar respaldos
        res_list = self.client.get("/api/settings/backups")
        self.assertEqual(res_list.status_code, 200)
        backups = res_list.json()
        self.assertGreaterEqual(len(backups), 1)

        # 3. Descargar respaldo
        fn = data["filename"]
        res_dl = self.client.get(f"/api/settings/backups/download/{fn}")
        self.assertEqual(res_dl.status_code, 200)
        self.assertEqual(res_dl.headers["content-type"], "application/x-sqlite3")

        # 4. Restauración con PIN incorrecto debe fallar
        res_rest_bad = self.client.post("/api/settings/backups/restore", json={
            "filename": fn,
            "admin_pin": "9999"
        })
        self.assertEqual(res_rest_bad.status_code, 401)

        # 5. Restauración con PIN correcto debe pasar
        res_rest_ok = self.client.post("/api/settings/backups/restore", json={
            "filename": fn,
            "admin_pin": "1234"
        })
        self.assertEqual(res_rest_ok.status_code, 200)
        self.assertTrue(res_rest_ok.json()["success"])

    def test_22_large_kitchen_ticket_and_ride_pdf(self):
        from app.database import execute_query, query_all
        from app.services.pdf_generator import generate_kitchen_ticket_pdf, generate_ride_pdf

        prods = query_all("SELECT id FROM products LIMIT 1")
        pid = prods[0]["id"] if prods else 1

        order_id = execute_query("""
            INSERT INTO orders (order_number, order_type, table_number, status, payment_method, total, subtotal, tax_amount, customer_name, customer_identification, customer_phone, customer_email, customer_address, sri_sequential, sri_access_key, sri_authorization_number)
            VALUES (106, 'LOCAL', '5', 'PAID', 'TRANSFERENCIA', 26.45, 23.00, 3.45, 'NOMBRE DEL PROPIETARIO', '0000000000', '0986357872', 'correo@ejemplo.com', 'AZOGUES 225', 106, '0808202601179128754100120010120244302881074354418', '0808202601179128754100120010120244302881074354418')
        """)

        execute_query("""
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, total_price, flavor_details, is_custom_combo, notes)
            VALUES (?, ?, 2, 23.00, 23.00, 'Pepperoni, Jamón, Salami, Queso Extra', 1, 'BIEN DORADA Y CRUJIENTE')
        """, (order_id, pid))

        # Probar generación de comanda
        comanda = generate_kitchen_ticket_pdf(order_id)
        self.assertIsNotNone(comanda)
        self.assertTrue(os.path.exists(comanda["file_path"]))

        # Probar generación de RIDE A4
        ride = generate_ride_pdf(order_id)
        self.assertIsNotNone(ride)
        self.assertTrue(os.path.exists(ride["file_path"]))
        self.assertTrue(ride["filename"].startswith("RIDE_Factura_"))

        # Limpiar
        execute_query("DELETE FROM order_items WHERE order_id = ?", (order_id,))
        execute_query("DELETE FROM orders WHERE id = ?", (order_id,))

    def test_23_customer_auto_management_and_clean_ride(self):
        from app.database import execute_query, query_one, query_all
        from app.services.pdf_generator import generate_sales_receipt_pdf, generate_ride_pdf

        # 1. Configurar Régimen General y validar que no se revierta a RIMPE
        save_sri = self.client.post("/api/sri/config", json={
            "sri_enabled": "1",
            "sri_environment": "1",
            "sri_establishment": "001",
            "sri_emission_point": "001",
            "sri_sequential": "1",
            "sri_regime": "GENERAL",
            "sri_obligado_contabilidad": "NO"
        })
        self.assertEqual(save_sri.status_code, 200)
        
        get_sri = self.client.get("/api/sri/config")
        self.assertEqual(get_sri.status_code, 200)
        self.assertEqual(get_sri.json()["sri_regime"], "GENERAL")

        # 2. Crear una orden con nuevo cliente mediante POS y verificar auto-guardado en customers table
        prods = query_all("SELECT id FROM products LIMIT 1")
        pid = prods[0]["id"] if prods else 1

        pos_payload = {
            "order_type": "LOCAL",
            "table_number": "4",
            "invoice_type": "FACTURA",
            "payment_method": "TRANSFERENCIA",
            "customer_name": "Carlos Mendoza",
            "customer_identification": "1712345678",
            "customer_email": "carlos.mendoza@gmail.com",
            "customer_phone": "0998877665",
            "customer_address": "Av. Amazonas y Colón",
            "subtotal": 13.04,
            "tax_amount": 1.96,
            "total": 15.00,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "items": [{
                "product_id": pid,
                "quantity": 1,
                "unit_price": 15.00,
                "total_price": 15.00,
                "modifiers": []
            }]
        }

        order_res = self.client.post("/api/pos/orders", json=pos_payload)
        self.assertEqual(order_res.status_code, 200)
        order_data = order_res.json()
        order_id = order_data["id"]

        # Verificar que el cliente existe en la tabla customers
        cust = query_one("SELECT * FROM customers WHERE identification = ?", ("1712345678",))
        self.assertIsNotNone(cust)
        self.assertEqual(cust["name"], "Carlos Mendoza")
        self.assertEqual(cust["email"], "carlos.mendoza@gmail.com")

        # 3. Probar comprobante térmico con desglose tributario riguroso
        ticket_res = generate_sales_receipt_pdf(order_id)
        self.assertIsNotNone(ticket_res)
        self.assertTrue(os.path.exists(ticket_res["file_path"]))

        # 4. Probar RIDE A4 con Información Adicional limpia
        ride_res = generate_ride_pdf(order_id)
        self.assertIsNotNone(ride_res)
        self.assertTrue(os.path.exists(ride_res["file_path"]))

        # Limpiar datos de prueba
        execute_query("DELETE FROM order_item_modifiers")
        execute_query("DELETE FROM order_items")
        execute_query("DELETE FROM order_documents")
        execute_query("DELETE FROM orders")
        execute_query("DELETE FROM customers WHERE identification = ?", ("1712345678",))

    def test_24_gigante_size_and_kitchen_comanda_destination_banner(self):
        from app.database import execute_query, query_all
        from app.services.pdf_generator import generate_kitchen_ticket_pdf

        # 1. Verificar que todas las pizzas tienen la variante Gigante
        pizzas = query_all("SELECT id, name FROM products WHERE is_pizza = 1")
        self.assertGreater(len(pizzas), 0)
        for p in pizzas:
            variants = query_all("SELECT size_name FROM product_variants WHERE product_id = ?", (p["id"],))
            var_names = [v["size_name"] for v in variants]
            has_gigante = any("Gigante" in vn or "40" in vn for vn in var_names)
            self.assertTrue(has_gigante, f"Pizza {p['name']} no tiene variante Gigante")

        # 2. Probar comanda con MESA (Salón)
        order_mesa_id = execute_query("""
            INSERT INTO orders (order_number, order_type, table_number, status, payment_method, total, subtotal, tax_amount)
            VALUES (201, 'LOCAL', '3', 'PENDING', 'EFECTIVO', 20.00, 17.39, 2.61)
        """)
        execute_query("""
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, total_price, flavor_details)
            VALUES (?, ?, 1, 20.00, 20.00, '1. Clásica 2 Ingredientes (Gigante)')
        """, (order_mesa_id, pizzas[0]["id"]))
        
        doc_mesa = generate_kitchen_ticket_pdf(order_mesa_id)
        self.assertIsNotNone(doc_mesa)
        self.assertTrue(os.path.exists(doc_mesa["file_path"]))

        # 3. Probar comanda con DELIVERY (A Domicilio)
        order_del_id = execute_query("""
            INSERT INTO orders (order_number, order_type, customer_name, customer_phone, customer_address, status, payment_method, total, subtotal, tax_amount)
            VALUES (202, 'DELIVERY', 'Maria Lopez', '0981122334', 'Av. 10 de Agosto y Colón', 'PENDING', 'EFECTIVO', 22.00, 17.39, 2.61)
        """)
        execute_query("""
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, total_price, flavor_details)
            VALUES (?, ?, 1, 22.00, 22.00, '4. 4 Ingredientes (Gigante)')
        """, (order_del_id, pizzas[0]["id"]))

        doc_del = generate_kitchen_ticket_pdf(order_del_id)
        self.assertIsNotNone(doc_del)
        self.assertTrue(os.path.exists(doc_del["file_path"]))

        # 4. Probar comanda con LLEVAR (Takeout)
        order_take_id = execute_query("""
            INSERT INTO orders (order_number, order_type, customer_name, status, payment_method, total, subtotal, tax_amount)
            VALUES (203, 'TAKEOUT', 'Juan Perez', 'PENDING', 'EFECTIVO', 20.00, 17.39, 2.61)
        """)
        execute_query("""
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, total_price, flavor_details)
            VALUES (?, ?, 1, 20.00, 20.00, '2. Clásica 3 Ingredientes (Gigante)')
        """, (order_take_id, pizzas[0]["id"]))

        doc_take = generate_kitchen_ticket_pdf(order_take_id)
        self.assertIsNotNone(doc_take)
        self.assertTrue(os.path.exists(doc_take["file_path"]))

        # Limpiar
        execute_query("DELETE FROM order_items WHERE order_id IN (?, ?, ?)", (order_mesa_id, order_del_id, order_take_id))
        execute_query("DELETE FROM order_documents WHERE order_id IN (?, ?, ?)", (order_mesa_id, order_del_id, order_take_id))
        execute_query("DELETE FROM orders WHERE id IN (?, ?, ?)", (order_mesa_id, order_del_id, order_take_id))

    def test_25_drinks_catalog_and_owner_fiscal_data(self):
        from app.database import query_all, query_one, execute_query
        from app.services.pdf_generator import generate_ride_pdf, generate_sales_receipt_pdf
        from app.services.sri_service import build_factura_xml

        # 1. Validar que las 13 bebidas oficiales están registradas con sus variantes
        drinks = query_all("SELECT id, name FROM products WHERE is_pizza = 0")
        self.assertEqual(len(drinks), 13)

        # 2. Validar que los datos del dueño son los de Nombre del Propietario
        b_name = query_one("SELECT value FROM settings WHERE key = 'business_name'")["value"]
        b_ruc = query_one("SELECT value FROM settings WHERE key = 'business_ruc'")["value"]
        b_phone = query_one("SELECT value FROM settings WHERE key = 'business_phone'")["value"]
        b_slogan = query_one("SELECT value FROM settings WHERE key = 'business_slogan'")["value"]

        self.assertEqual(b_name, "Nombre del Propietario")
        self.assertEqual(b_ruc, "0000000000001")
        self.assertEqual(b_phone, "0990000000")
        self.assertEqual(b_slogan, "Sabor de la casa")

        # 3. Probar una orden mixta (Pizza Gigante + Bebida) y generación de comprobantes
        order_id = execute_query("""
            INSERT INTO orders (order_number, order_type, table_number, status, payment_method, total, subtotal, tax_amount)
            VALUES (301, 'LOCAL', '5', 'COMPLETED', 'EFECTIVO', 23.50, 20.43, 3.07)
        """)
        pizzas = query_all("SELECT id, name FROM products WHERE is_pizza = 1")
        # Pizza Gigante
        execute_query("""
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, total_price, flavor_details)
            VALUES (?, ?, 1, 20.00, 20.00, '1. Clásica 2 Ingredientes (Gigante)')
        """, (order_id, pizzas[0]["id"]))
        # Bebida: Limonada con menta jarra ($3.50)
        execute_query("""
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, total_price, flavor_details)
            VALUES (?, ?, 1, 3.50, 3.50, '1. Limonada con menta de la huerta (Jarra)')
        """, (order_id, drinks[0]["id"]))

        # Generar RIDE y Ticket
        ride_res = generate_ride_pdf(order_id)
        self.assertIsNotNone(ride_res)
        self.assertTrue(os.path.exists(ride_res["file_path"]))

        ticket_res = generate_sales_receipt_pdf(order_id)
        self.assertIsNotNone(ticket_res)
        self.assertTrue(os.path.exists(ticket_res["file_path"]))

        # Generar XML SRI y verificar Razón Social y RUC
        access_key, xml_str, filename = build_factura_xml(order_id)
        self.assertIn("Nombre del Propietario", xml_str)
        self.assertIn("0000000000001", xml_str)
        self.assertIn("Mi Restaurante", xml_str)

        # Limpiar
        execute_query("DELETE FROM order_items WHERE order_id = ?", (order_id,))
        execute_query("DELETE FROM order_documents WHERE order_id = ?", (order_id,))
        execute_query("DELETE FROM orders WHERE id = ?", (order_id,))

    def test_26_updater_status_and_version_parser(self):
        from app.services.updater_service import parse_version
        self.assertEqual(parse_version("v2.1.0"), (2, 1, 0))
        self.assertEqual(parse_version("2.0.0"), (2, 0, 0))
        self.assertGreater(parse_version("v2.1.0"), parse_version("2.0.0"))
        self.assertGreater(parse_version("v2.0.1"), parse_version("v2.0.0"))
        self.assertGreater(parse_version("v3.0.0"), parse_version("v2.9.9"))
        self.assertEqual(parse_version("2"), (2, 0, 0))

        # Test endpoint status
        res = self.client.get("/api/updater/status")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("version", data)
        self.assertIn(data["repo"], ["TU_USUARIO/pos-releases", "TU_USUARIO/pos-beta-releases"])

    def test_27_modifiers_gigante_and_async_checkout(self):
        # 1. Guardar modificador con price_gigante
        mod_res = self.client.post("/api/modifiers", json={
            "name": "Extra Queso Provolone",
            "category": "TOPPING",
            "price_personal": 1.00,
            "price_mediana": 2.00,
            "price_familiar": 3.00,
            "price_gigante": 4.00,
            "price": 2.00
        })
        self.assertEqual(mod_res.status_code, 200)
        mod_id = mod_res.json()["modifier_id"]

        # 2. Verificar que se retorne con el precio gigante
        mods = self.client.get("/api/modifiers").json()
        saved_mod = next((m for m in mods if m["id"] == mod_id), None)
        self.assertIsNotNone(saved_mod)
        self.assertEqual(saved_mod["price_gigante"], 4.00)
        self.assertEqual(saved_mod["price_personal"], 1.00)

        # 3. Eliminar modificador de prueba
        del_res = self.client.delete(f"/api/modifiers/{mod_id}")
        self.assertEqual(del_res.status_code, 200)

    def test_27b_modifiers_allow_none_sizes(self):
        """Verifica que un modificador permita borrar tamaños específicos (guardando null)."""
        # 1. Guardar modificador sin tamaño Personal ni Gigante
        mod_res = self.client.post("/api/modifiers", json={
            "name": "Borde Especial Solo Medianas y Familiares",
            "category": "BORDE",
            "price_personal": None,
            "price_mediana": 2.50,
            "price_familiar": 3.50,
            "price_gigante": None,
            "price": 2.50
        })
        self.assertEqual(mod_res.status_code, 200)
        mod_id = mod_res.json()["modifier_id"]

        # 2. Verificar que retorne None para los tamaños eliminados
        mods = self.client.get("/api/modifiers").json()
        saved_mod = next((m for m in mods if m["id"] == mod_id), None)
        self.assertIsNotNone(saved_mod)
        self.assertIsNone(saved_mod["price_personal"])
        self.assertIsNone(saved_mod["price_gigante"])
        self.assertEqual(saved_mod["price_mediana"], 2.50)
        self.assertEqual(saved_mod["price_familiar"], 3.50)

        # 3. Actualizar reactivando tamaño personal
        upd_res = self.client.post("/api/modifiers", json={
            "id": mod_id,
            "name": "Borde Especial Solo Medianas y Familiares",
            "category": "BORDE",
            "price_personal": 1.25,
            "price_mediana": 2.50,
            "price_familiar": 3.50,
            "price_gigante": None,
            "price": 2.50
        })
        self.assertEqual(upd_res.status_code, 200)
        mods2 = self.client.get("/api/modifiers").json()
        upd_mod = next((m for m in mods2 if m["id"] == mod_id), None)
        self.assertEqual(upd_mod["price_personal"], 1.25)
        self.assertIsNone(upd_mod["price_gigante"])

        # 4. Limpiar
        self.client.delete(f"/api/modifiers/{mod_id}")

    def test_28_exhaustive_menu_combinations_and_orders(self):
        """Prueba exhaustiva de todas las posibilidades de pedidos y combinaciones del menú."""
        products = self.client.get("/api/products").json()
        pizzas = [p for p in products if p.get("is_pizza") == 1]
        drinks = [p for p in products if p.get("is_pizza") != 1]
        modifiers = self.client.get("/api/modifiers").json()

        self.assertGreater(len(pizzas), 0)
        self.assertGreater(len(drinks), 0)

        created_order_ids = []

        # 1. Probar todas las pizzas en todos sus tamaños individuales
        for pizza in pizzas:
            for variant in pizza.get("variants", []):
                order_payload = {
                    "order_type": "LOCAL",
                    "table_number": "5",
                    "invoice_type": "CONSUMIDOR_FINAL",
                    "payment_method": "EFECTIVO",
                    "subtotal": variant["price"],
                    "tax_amount": variant["price"] * 0.15 / 1.15,
                    "discount": 0.0,
                    "delivery_fee": 0.0,
                    "total": variant["price"],
                    "cash_received": variant["price"],
                    "change_returned": 0.0,
                    "notes": f"Prueba unitaria: {pizza['name']} {variant['size_name']}",
                    "items": [{
                        "product_id": pizza["id"],
                        "variant_id": variant["id"],
                        "flavor_details": pizza["name"],
                        "is_custom_combo": False,
                        "quantity": 1,
                        "unit_price": variant["price"],
                        "total_price": variant["price"],
                        "notes": "Sin cebolla",
                        "modifiers": []
                    }]
                }
                res = self.client.post("/api/pos/orders", json=order_payload)
                self.assertEqual(res.status_code, 200, f"Error al pedir {pizza['name']} {variant['size_name']}: {res.text}")
                created_order_ids.append(res.json()["id"])

        # 2. Probar Combos de 2, 3 y 4 Sabores con Modificadores en Pizza Gigante y Familiar
        p1, p2, p3, p4 = pizzas[0], pizzas[1], pizzas[2], pizzas[3] if len(pizzas) > 3 else pizzas[0]
        gigante_var = next((v for v in p1["variants"] if "gigante" in v["size_name"].lower() or "40" in v["size_name"]), p1["variants"][-1])
        familiar_var = next((v for v in p1["variants"] if "familiar" in v["size_name"].lower() or "35" in v["size_name"]), p1["variants"][-2])

        # Combo 2 Sabores
        combo_2_res = self.client.post("/api/pos/orders", json={
            "order_type": "LLEVAR",
            "invoice_type": "CONSUMIDOR_FINAL",
            "payment_method": "TARJETA",
            "subtotal": 18.00,
            "tax_amount": 2.35,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": 18.00,
            "cash_received": 18.00,
            "change_returned": 0.0,
            "items": [{
                "product_id": p1["id"],
                "variant_id": gigante_var["id"],
                "flavor_details": f"1/2 {p1['name']} + 1/2 {p2['name']}",
                "is_custom_combo": True,
                "quantity": 1,
                "unit_price": 18.00,
                "total_price": 18.00,
                "modifiers": [{
                    "modifier_id": modifiers[0]["id"] if modifiers else 1,
                    "name": modifiers[0]["name"] if modifiers else "Extra Queso",
                    "price": 3.00
                }]
            }]
        })
        self.assertEqual(combo_2_res.status_code, 200)
        created_order_ids.append(combo_2_res.json()["id"])

        # Combo 3 Sabores
        combo_3_res = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "12",
            "invoice_type": "CONSUMIDOR_FINAL",
            "payment_method": "TRANSFERENCIA",
            "subtotal": 15.00,
            "tax_amount": 1.96,
            "total": 15.00,
            "cash_received": 15.00,
            "change_returned": 0.0,
            "items": [{
                "product_id": p1["id"],
                "variant_id": familiar_var["id"],
                "flavor_details": f"1/2 {p1['name']} + 1/4 {p2['name']} + 1/4 {p3['name']}",
                "is_custom_combo": True,
                "quantity": 1,
                "unit_price": 15.00,
                "total_price": 15.00,
                "modifiers": []
            }]
        })
        self.assertEqual(combo_3_res.status_code, 200)
        created_order_ids.append(combo_3_res.json()["id"])

        # Combo 4 Sabores con Múltiples Modificadores y Bebidas en Factura
        combo_4_res = self.client.post("/api/pos/orders", json={
            "order_type": "DELIVERY",
            "customer_name": "CARLOS ANDRES ZAMBRANO",
            "customer_identification": "1712345678",
            "customer_email": "carlos@test.com",
            "customer_phone": "0987654321",
            "customer_address": "Av. Principal 123 y Secundaria",
            "invoice_type": "FACTURA",
            "payment_method": "EFECTIVO",
            "subtotal": 29.50,
            "tax_amount": 3.85,
            "discount": 2.00,
            "delivery_fee": 2.00,
            "total": 29.50,
            "cash_received": 30.00,
            "change_returned": 0.50,
            "items": [
                {
                    "product_id": p1["id"],
                    "variant_id": gigante_var["id"],
                    "flavor_details": f"1/4 {p1['name']} + 1/4 {p2['name']} + 1/4 {p3['name']} + 1/4 {p4['name']}",
                    "is_custom_combo": True,
                    "quantity": 1,
                    "unit_price": 24.00,
                    "total_price": 24.00,
                    "modifiers": [
                        {"modifier_id": 1, "name": "Extra Queso", "price": 3.00},
                        {"modifier_id": 2, "name": "Extra Champiñones", "price": 3.00}
                    ]
                },
                {
                    "product_id": drinks[0]["id"],
                    "variant_id": drinks[0]["variants"][0]["id"],
                    "flavor_details": drinks[0]["name"],
                    "is_custom_combo": False,
                    "quantity": 2,
                    "unit_price": 2.75,
                    "total_price": 5.50,
                    "modifiers": []
                }
            ]
        })
        self.assertEqual(combo_4_res.status_code, 200)
        created_order_ids.append(combo_4_res.json()["id"])

        # 3. Limpiar las órdenes de prueba generadas
        for o_id in created_order_ids:
            execute_query("DELETE FROM order_item_modifiers WHERE order_item_id IN (SELECT id FROM order_items WHERE order_id = ?)", (o_id,))
            execute_query("DELETE FROM order_items WHERE order_id = ?", (o_id,))
            execute_query("DELETE FROM orders WHERE id = ?", (o_id,))

    def test_29_delivery_customer_info_persistence_and_excel(self):
        """Verifica que los datos de cliente y entrega en delivery se preserven en consumidor final, cierres y excel."""
        products = self.client.get("/api/products").json()
        pizza = next(p for p in products if p.get("is_pizza") == 1)

        # 1. Crear pedido delivery con CONSUMIDOR FINAL pero con datos completos de cliente y entrega
        order_payload = {
            "order_type": "DELIVERY",
            "invoice_type": "CONSUMIDOR_FINAL",
            "customer_name": "MARIA ELENA LOPEZ",
            "customer_identification": "9999999999999",
            "customer_phone": "0987654321",
            "customer_address": "Av. Los Sauces 456 y Robles",
            "customer_reference": "Casa blanca portón negro",
            "payment_method": "EFECTIVO",
            "subtotal": 12.00,
            "tax_amount": 1.57,
            "discount": 0.0,
            "delivery_fee": 2.00,
            "total": 14.00,
            "cash_received": 20.00,
            "change_returned": 6.00,
            "notes": "Llamar al llegar",
            "items": [{
                "product_id": pizza["id"],
                "variant_id": pizza["variants"][0]["id"],
                "flavor_details": pizza["name"],
                "is_custom_combo": False,
                "quantity": 1,
                "unit_price": 12.00,
                "total_price": 12.00,
                "modifiers": []
            }]
        }

        res = self.client.post("/api/pos/orders", json=order_payload)
        self.assertEqual(res.status_code, 200)
        order_data = res.json()
        order_id = order_data["id"]

        # Verificar que get_order_details retorne los datos completos
        self.assertEqual(order_data["customer_name"], "MARIA ELENA LOPEZ")
        self.assertEqual(order_data["customer_phone"], "0987654321")
        self.assertEqual(order_data["customer_address"], "Av. Los Sauces 456 y Robles")
        self.assertEqual(order_data["customer_reference"], "Casa blanca portón negro")

        # 2. Verificar que en /api/cash/current los datos de entrega de este pedido estén presentes
        cash_res = self.client.get("/api/cash/current")
        self.assertEqual(cash_res.status_code, 200)
        shift_data = cash_res.json()["data"]
        matching_order = next((o for o in shift_data["orders"] if o["id"] == order_id), None)
        self.assertIsNotNone(matching_order)
        self.assertEqual(matching_order["customer_name"], "MARIA ELENA LOPEZ")
        self.assertEqual(matching_order["customer_phone"], "0987654321")
        self.assertEqual(matching_order["customer_address"], "Av. Los Sauces 456 y Robles")
        self.assertEqual(matching_order["customer_reference"], "Casa blanca portón negro")

        # 3. Verificar que en el Excel exportado los datos de entrega y referencia aparezcan
        excel_res = self.client.get("/api/reports/export-excel")
        self.assertEqual(excel_res.status_code, 200)
        self.assertIn("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", excel_res.headers["content-type"])

        import io
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(excel_res.content))
        self.assertIn("Historial de Pedidos", wb.sheetnames)
        ws = wb["Historial de Pedidos"]

        # Buscar la fila de este pedido
        found = False
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[0] == order_id:
                found = True
                # row[3] = Tipo Comprobante
                # row[5] = Nombre Cliente / Receptor
                # row[6] = Teléfono
                # row[8] = Canal (Delivery)
                # row[10] = Dirección Entrega
                # row[11] = Referencia
                self.assertEqual(row[3], "CONSUMIDOR FINAL")
                self.assertEqual(row[5], "MARIA ELENA LOPEZ")
                self.assertEqual(row[6], "0987654321")
                self.assertEqual(row[8], "Delivery")
                self.assertEqual(row[10], "Av. Los Sauces 456 y Robles")
                self.assertEqual(row[11], "Casa blanca portón negro")
                break
        self.assertTrue(found, "La orden no fue encontrada en la hoja de Excel")

        # Limpiar
        execute_query("DELETE FROM order_items WHERE order_id = ?", (order_id,))
        execute_query("DELETE FROM orders WHERE id = ?", (order_id,))

    def test_30_delivery_required_fields_validation(self):
        """Verifica que pedidos de delivery exijan obligatoriamente teléfono, nombre y dirección."""
        products = self.client.get("/api/products").json()
        pizza = next(p for p in products if p.get("is_pizza") == 1)
        item = {
            "product_id": pizza["id"],
            "variant_id": pizza["variants"][0]["id"],
            "flavor_details": pizza["name"],
            "is_custom_combo": False,
            "quantity": 1,
            "unit_price": 10.00,
            "total_price": 10.00
        }

        base_payload = {
            "order_type": "DELIVERY",
            "invoice_type": "CONSUMIDOR_FINAL",
            "customer_name": "PEDRO PEREZ",
            "customer_phone": "0991234567",
            "customer_address": "Calle 10 de Agosto y Bolivar",
            "subtotal": 10.00,
            "tax_amount": 1.30,
            "discount": 0.0,
            "delivery_fee": 2.00,
            "total": 12.00,
            "cash_received": 12.00,
            "change_returned": 0.0,
            "payment_method": "EFECTIVO",
            "items": [item]
        }

        # 1. Falta teléfono
        p1 = dict(base_payload)
        p1["customer_phone"] = ""
        r1 = self.client.post("/api/pos/orders", json=p1)
        self.assertEqual(r1.status_code, 400)
        self.assertIn("Para pedidos de Delivery es obligatorio ingresar nombre, teléfono y dirección", r1.json()["detail"])

        # 2. Falta nombre (o es Consumidor Final)
        p2 = dict(base_payload)
        p2["customer_name"] = ""
        r2 = self.client.post("/api/pos/orders", json=p2)
        self.assertEqual(r2.status_code, 400)

        p2b = dict(base_payload)
        p2b["customer_name"] = "CONSUMIDOR FINAL"
        r2b = self.client.post("/api/pos/orders", json=p2b)
        self.assertEqual(r2b.status_code, 400)

        # 3. Falta dirección
        p3 = dict(base_payload)
        p3["customer_address"] = ""
        r3 = self.client.post("/api/pos/orders", json=p3)
        self.assertEqual(r3.status_code, 400)

        # 4. Con todos los campos obligatorios completos -> Éxito
        r4 = self.client.post("/api/pos/orders", json=base_payload)
        self.assertEqual(r4.status_code, 200)
        del_order_id = r4.json()["id"]

        # 5. Local o Takeout sin cliente -> Éxito (solo delivery es estricto)
        p5 = dict(base_payload)
        p5["order_type"] = "TAKEOUT"
        p5["customer_name"] = "CONSUMIDOR FINAL"
        p5["customer_phone"] = ""
        p5["customer_address"] = ""
        r5 = self.client.post("/api/pos/orders", json=p5)
        self.assertEqual(r5.status_code, 200)
        takeout_order_id = r5.json()["id"]

        # Limpiar
        execute_query("DELETE FROM order_items WHERE order_id IN (?, ?)", (del_order_id, takeout_order_id))
        execute_query("DELETE FROM orders WHERE id IN (?, ?)", (del_order_id, takeout_order_id))

    def test_31_reports_hourly_and_insights_metrics(self):
        """Verifica la generación de ventas por hora para 'today' y los insights rápidos en el módulo de reportes."""
        # 1. Consulta 'today'
        res_today = self.client.get("/api/reports/dashboard?range_type=today")
        self.assertEqual(res_today.status_code, 200)
        data_today = res_today.json()

        self.assertIn("kpis", data_today)
        self.assertIn("sales_by_hour", data_today)
        self.assertIn("sales_by_type_detail", data_today)
        self.assertIn("insights", data_today)
        self.assertIn("top_pizzas", data_today)
        self.assertIn("sales_by_payment", data_today)

        self.assertIsInstance(data_today["sales_by_hour"], list)
        self.assertGreaterEqual(len(data_today["sales_by_hour"]), 1)
        # Cada elemento horario debe tener sale_hour, order_count, total_amount
        first_hour = data_today["sales_by_hour"][0]
        self.assertIn("sale_hour", first_hour)
        self.assertIn("order_count", first_hour)
        self.assertIn("total_amount", first_hour)

        # Validar estructura de insights
        insights = data_today["insights"]
        self.assertIn("peak_hour", insights)
        self.assertIn("best_day", insights)
        self.assertIn("top_channel", insights)
        self.assertIn("top_pizza", insights)
        self.assertIn("avg_daily_sales", insights)

        # 2. Consulta 'week' (no debe generar sales_by_hour, debe poblar sales_by_date)
        res_week = self.client.get("/api/reports/dashboard?range_type=week")
        self.assertEqual(res_week.status_code, 200)
        data_week = res_week.json()
        self.assertEqual(data_week["sales_by_hour"], [])
        self.assertIsInstance(data_week["sales_by_date"], list)
        self.assertIn("insights", data_week)

        # 3. Crear un pedido y verificar que se refleje en sales_by_type_detail e insights
        products = self.client.get("/api/products").json()
        pizza = next(p for p in products if p.get("is_pizza") == 1)
        order_res = self.client.post("/api/pos/orders", json={
            "order_type": "DELIVERY",
            "invoice_type": "CONSUMIDOR_FINAL",
            "customer_name": "TEST METRICS",
            "customer_phone": "0999999999",
            "customer_address": "Av. Test 123",
            "subtotal": 15.00,
            "tax_amount": 1.95,
            "discount": 0.0,
            "delivery_fee": 2.00,
            "total": 17.00,
            "cash_received": 20.00,
            "change_returned": 3.00,
            "payment_method": "EFECTIVO",
            "items": [{
                "product_id": pizza["id"],
                "variant_id": pizza["variants"][0]["id"],
                "flavor_details": pizza["name"],
                "is_custom_combo": False,
                "quantity": 1,
                "unit_price": 15.00,
                "total_price": 15.00
            }]
        })
        self.assertEqual(order_res.status_code, 200)
        new_order_id = order_res.json()["id"]

        # Reconsultar 'today'
        res_after = self.client.get("/api/reports/dashboard?range_type=today")
        self.assertEqual(res_after.status_code, 200)
        data_after = res_after.json()
        delivery_channel = next((c for c in data_after["sales_by_type_detail"] if c["order_type"] == "DELIVERY"), None)
        self.assertIsNotNone(delivery_channel)
        self.assertGreater(delivery_channel["total_amount"], 0)
        self.assertIn("percentage", delivery_channel)
        self.assertIn("icon", delivery_channel)
        self.assertEqual(delivery_channel["icon"], "bike")

        # Limpiar
        execute_query("DELETE FROM order_items WHERE order_id = ?", (new_order_id,))
        execute_query("DELETE FROM orders WHERE id = ?", (new_order_id,))

    def test_32_multichannel_beta_and_stable_resolution(self):
        """Verifica la resolución dinámica de canales de actualización (stable vs beta)."""
        import json
        import os
        from app.version import get_channel_info

        v_path = os.path.join("data", "version.json")
        original_content = None
        if os.path.exists(v_path):
            with open(v_path, "r", encoding="utf-8") as f:
                original_content = f.read()

        try:
            # 1. Modo Stable (por defecto)
            with open(v_path, "w", encoding="utf-8") as f:
                json.dump({"version": "2.2.0", "channel": "stable"}, f)

            info_stable = get_channel_info()
            self.assertEqual(info_stable["channel"], "stable")
            self.assertFalse(info_stable["is_beta"])
            self.assertEqual(info_stable["repo"], "TU_USUARIO/pos-releases")

            res_stable = self.client.get("/api/updater/status")
            self.assertEqual(res_stable.status_code, 200)
            data_stable = res_stable.json()
            self.assertEqual(data_stable["channel"], "stable")
            self.assertFalse(data_stable["is_beta"])
            self.assertEqual(data_stable["repo"], "TU_USUARIO/pos-releases")

            # 2. Modo Beta
            with open(v_path, "w", encoding="utf-8") as f:
                json.dump({"version": "2.2.0-beta", "channel": "beta"}, f)

            info_beta = get_channel_info()
            self.assertEqual(info_beta["channel"], "beta")
            self.assertTrue(info_beta["is_beta"])
            self.assertEqual(info_beta["repo"], "TU_USUARIO/pos-beta-releases")
            self.assertIn("pos-beta-releases", info_beta["api_url"])

            res_beta = self.client.get("/api/updater/status")
            self.assertEqual(res_beta.status_code, 200)
            data_beta = res_beta.json()
            self.assertEqual(data_beta["channel"], "beta")
            self.assertTrue(data_beta["is_beta"])
            self.assertEqual(data_beta["repo"], "TU_USUARIO/pos-beta-releases")

        finally:
            # Restaurar contenido original
            if original_content is not None:
                with open(v_path, "w", encoding="utf-8") as f:
                    f.write(original_content)
            else:
                with open(v_path, "w", encoding="utf-8") as f:
                    json.dump({"version": "2.2.0"}, f)

    def test_33_cart_extras_persistence(self):
        """Verifica que los ingredientes extras agregados a una pizza se persistan en la orden y BD."""
        pizzas = [p for p in self.client.get("/api/products").json() if p.get("is_pizza") or "pizza" in (p.get("category_name") or "").lower()]
        self.assertGreater(len(pizzas), 0)
        pizza = pizzas[0]
        variant = pizza["variants"][1] if len(pizza["variants"]) > 1 else pizza["variants"][0]

        # Simular orden con extras seleccionados sobre la pizza
        unit_price = float(variant["price"]) + 1.50 + 2.25
        order_res = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "4",
            "invoice_type": "CONSUMIDOR_FINAL",
            "customer_identification": "9999999999999",
            "customer_name": "CONSUMIDOR FINAL",
            "payment_method": "EFECTIVO",
            "subtotal": unit_price,
            "tax_amount": 0.0,
            "total": unit_price,
            "items": [{
                "product_id": pizza["id"],
                "variant_id": variant["id"],
                "flavor_details": pizza["name"],
                "quantity": 1,
                "unit_price": unit_price,
                "total_price": unit_price,
                "modifiers": [
                    {"name": "Extra Queso Mozzarella", "price": 1.50},
                    {"name": "Extra Champiñones", "price": 2.25}
                ]
            }]
        })
        self.assertEqual(order_res.status_code, 200)
        order_data = order_res.json()
        order_id = order_data["id"]

        # Verificar en base de datos que se guardaron los modificadores en order_item_modifiers
        mods = query_all("""
            SELECT oim.* FROM order_item_modifiers oim
            JOIN order_items oi ON oim.order_item_id = oi.id
            WHERE oi.order_id = ?
        """, (order_id,))
        self.assertEqual(len(mods), 2)
        mod_names = [m["name"] for m in mods]
        self.assertIn("Extra Queso Mozzarella", mod_names)
        self.assertIn("Extra Champiñones", mod_names)

        # Limpiar orden de prueba
        execute_query("DELETE FROM order_item_modifiers WHERE order_item_id IN (SELECT id FROM order_items WHERE order_id = ?)", (order_id,))
        execute_query("DELETE FROM order_items WHERE order_id = ?", (order_id,))
        execute_query("DELETE FROM orders WHERE id = ?", (order_id,))

    def test_34_cash_movements_in_excel_and_shift_details(self):
        """Verifica que las entradas y salidas de caja se incluyan en el Excel y en el detalle de cierre."""
        import io
        import openpyxl

        # 1. Asegurar caja abierta
        current_res = self.client.get("/api/cash/current")
        reg_id = None
        if not current_res.json()["is_open"]:
            open_res = self.client.post("/api/cash/open", json={"initial_amount": 100.0, "notes": "Caja prueba"})
            reg_id = open_res.json()["register_id"]
        else:
            reg_id = current_res.json()["data"]["register"]["id"]

        # 2. Registrar un INGRESO y un EGRESO de prueba
        ingreso_res = self.client.post("/api/cash/movement", json={
            "type": "INGRESO",
            "amount": 35.50,
            "reason": "Ingreso extra para cambio de billetes"
        })
        self.assertEqual(ingreso_res.status_code, 200)
        mov_ingreso_id = ingreso_res.json()["movement_id"]

        egreso_res = self.client.post("/api/cash/movement", json={
            "type": "EGRESO",
            "amount": 14.25,
            "reason": "Compra de hielo de emergencia"
        })
        self.assertEqual(egreso_res.status_code, 200)
        mov_egreso_id = egreso_res.json()["movement_id"]

        # 3. Probar endpoint /api/cash/registers/{id}/details (usado por el botón 'Ver Cierre')
        detail_res = self.client.get(f"/api/cash/registers/{reg_id}/details")
        self.assertEqual(detail_res.status_code, 200)
        detail_data = detail_res.json()
        self.assertIn("movements", detail_data)
        shift_mov_ids = [m["id"] for m in detail_data["movements"]]
        self.assertIn(mov_ingreso_id, shift_mov_ids)
        self.assertIn(mov_egreso_id, shift_mov_ids)

        # 4. Probar endpoint /api/reports/export-excel
        excel_res = self.client.get("/api/reports/export-excel")
        self.assertEqual(excel_res.status_code, 200)
        self.assertIn("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", excel_res.headers["content-type"])

        # Leer libro excel y validar hojas
        wb = openpyxl.load_workbook(io.BytesIO(excel_res.content))
        self.assertIn("Resumen de Ventas", wb.sheetnames)
        self.assertIn("Movimientos de Caja", wb.sheetnames)

        # Validar hoja Movimientos de Caja
        ws_cash = wb["Movimientos de Caja"]
        headers = [ws_cash.cell(row=1, column=c).value for c in range(1, 10)]
        self.assertIn("ID Movimiento", headers)
        self.assertIn("Tipo de Movimiento", headers)
        self.assertIn("Monto ($)", headers)
        self.assertIn("Motivo / Concepto", headers)

        # Validar que al menos uno de los movimientos insertados esté presente
        mov_found = False
        for r in range(2, ws_cash.max_row + 1):
            if ws_cash.cell(row=r, column=1).value == mov_ingreso_id:
                mov_found = True
                self.assertEqual(ws_cash.cell(row=r, column=4).value, "INGRESO (+)")
                self.assertEqual(ws_cash.cell(row=r, column=5).value, 35.50)
                break
        self.assertTrue(mov_found, f"Movimiento {mov_ingreso_id} no fue encontrado en la hoja de Excel")

        # Limpiar movimientos creados
        self.client.delete(f"/api/cash/movements/{mov_ingreso_id}")
        self.client.delete(f"/api/cash/movements/{mov_egreso_id}")

    def test_34_order_timing_and_pending_accounts_lifecycle(self):
        """Prueba completa del flujo de cobro al retirarse (cuenta abierta):
        1. Creación con payment_status = 'PENDING' y payment_mode = 'AL_SALIR'.
        2. Verificación en /api/pos/orders/pending y /api/pos/tables/status (mesa ocupada).
        3. Verificación de que no suma a ventas cobradas de caja.
        4. Adición de items adicionales a la comanda abierta (/api/pos/orders/{id}/items).
        5. Obtención de datos de pre-cuenta (/api/pos/orders/{id}/prebill).
        6. Cobro y liquidación de la orden (/api/pos/orders/{id}/pay).
        7. Verificación de mesa liberada y registro contable en caja.
        """
        # 1. Crear orden con cuenta abierta en Mesa 3
        prods = self.client.get("/api/products").json()
        pizza = next(p for p in prods if p.get("is_pizza"))
        drink = next(p for p in prods if not p.get("is_pizza"))

        create_payload = {
            "order_type": "LOCAL",
            "table_number": "3",
            "invoice_type": "CONSUMIDOR_FINAL",
            "payment_method": "PENDIENTE",
            "payment_status": "PENDING",
            "payment_mode": "AL_SALIR",
            "customer_name": "Mesa 3",
            "subtotal": 12.00,
            "tax_amount": 1.57,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": 12.00,
            "cash_received": 0.0,
            "change_returned": 0.0,
            "notes": "Comensal paga al salir",
            "items": [
                {
                    "product_id": pizza["id"],
                    "variant_id": pizza["variants"][0]["id"] if pizza.get("variants") else None,
                    "flavor_details": "Pizza Mediana Especial",
                    "quantity": 1,
                    "unit_price": 12.00,
                    "total_price": 12.00,
                    "modifiers": []
                }
            ]
        }

        res_create = self.client.post("/api/pos/orders", json=create_payload)
        self.assertEqual(res_create.status_code, 200)
        order = res_create.json()
        order_id = order["id"]
        self.assertEqual(order["payment_status"], "PENDING")
        self.assertEqual(order["payment_mode"], "AL_SALIR")
        self.assertEqual(order["table_number"], "3")

        # 2. Verificar que aparece en cuentas abiertas (/api/pos/orders/pending)
        res_pending = self.client.get("/api/pos/orders/pending")
        self.assertEqual(res_pending.status_code, 200)
        pending_list = res_pending.json()
        pending_ids = [p["id"] for p in pending_list]
        self.assertIn(order_id, pending_ids)

        # 3. Verificar estado de las mesas (/api/pos/tables/status)
        res_tables = self.client.get("/api/pos/tables/status")
        self.assertEqual(res_tables.status_code, 200)
        tables = res_tables.json()
        table_3 = next((t for t in tables if str(t["table_number"]) == "3"), None)
        self.assertIsNotNone(table_3)
        self.assertTrue(table_3["is_occupied"])
        self.assertEqual(table_3["order_id"], order_id)
        self.assertEqual(table_3["total"], 12.00)

        # 4. Adicionar productos a la cuenta abierta (/api/pos/orders/{id}/items)
        add_payload = {
            "items": [
                {
                    "product_id": drink["id"],
                    "variant_id": drink["variants"][0]["id"] if drink.get("variants") else None,
                    "flavor_details": "Bebida Adicional",
                    "quantity": 2,
                    "unit_price": 2.50,
                    "total_price": 5.00,
                    "modifiers": []
                }
            ],
            "notes": "Adición de 2 bebidas a mesa 3"
        }
        res_add = self.client.post(f"/api/pos/orders/{order_id}/items", json=add_payload)
        self.assertEqual(res_add.status_code, 200)
        updated_order = res_add.json()
        self.assertEqual(updated_order["total"], 17.00)
        self.assertEqual(len(updated_order["items"]), 2)

        # 5. Obtener datos de pre-cuenta (/api/pos/orders/{id}/prebill)
        res_prebill = self.client.get(f"/api/pos/orders/{order_id}/prebill")
        self.assertEqual(res_prebill.status_code, 200)
        prebill_data = res_prebill.json()
        self.assertEqual(prebill_data["id"], order_id)
        self.assertEqual(prebill_data["total"], 17.00)
        self.assertIn("settings", prebill_data)

        # 6. Cobrar y liquidar la comanda (/api/pos/orders/{id}/pay)
        pay_payload = {
            "payment_method": "EFECTIVO",
            "cash_received": 20.00,
            "change_returned": 3.00,
            "invoice_type": "CONSUMIDOR_FINAL",
            "customer_name": "Juan Perez",
            "customer_identification": "1712345678",
            "customer_phone": "0991234567"
        }
        res_pay = self.client.post(f"/api/pos/orders/{order_id}/pay", json=pay_payload)
        self.assertEqual(res_pay.status_code, 200)
        paid_order = res_pay.json()
        self.assertEqual(paid_order["payment_status"], "PAID")
        self.assertEqual(paid_order["customer_name"], "Juan Perez")
        self.assertEqual(paid_order["customer_identification"], "1712345678")

        # 7. Verificar que ya no está en pendientes
        res_pending_after = self.client.get("/api/pos/orders/pending")
        pending_ids_after = [p["id"] for p in res_pending_after.json()]
        self.assertNotIn(order_id, pending_ids_after)

        # 8. Verificar que Mesa 3 está libre ahora
        res_tables_after = self.client.get("/api/pos/tables/status")
        table_3_after = next((t for t in res_tables_after.json() if str(t["table_number"]) == "3"), None)
        self.assertIsNotNone(table_3_after)
        self.assertFalse(table_3_after["is_occupied"])

        # 9. Limpiar orden de prueba
        del_res = self.client.delete(f"/api/pos/orders/{order_id}")
        self.assertEqual(del_res.status_code, 200)

    def test_35_excel_export_consumidor_final_ruc_isolation(self):
        import io
        import openpyxl

        # Obtener un producto válido del menú
        prods_res = self.client.get("/api/products")
        self.assertEqual(prods_res.status_code, 200)
        p = prods_res.json()[0]
        v_id = p["variants"][0]["id"] if p.get("variants") else None

        # Crear orden con Factura y RUC
        order_factura = {
            "order_type": "LOCAL",
            "table_number": "4",
            "invoice_type": "FACTURA",
            "customer_name": "Empresa Test SA",
            "customer_identification": "1790012345001",
            "customer_email": "test@empresa.com",
            "payment_method": "EFECTIVO",
            "payment_status": "PAID",
            "subtotal": 7.50,
            "total": 7.50,
            "items": [
                {
                    "product_id": p["id"],
                    "variant_id": v_id,
                    "quantity": 1,
                    "unit_price": 7.50,
                    "total_price": 7.50
                }
            ]
        }
        res_fac = self.client.post("/api/pos/orders", json=order_factura)
        self.assertEqual(res_fac.status_code, 200)
        fac_id = res_fac.json()["id"]

        # Crear orden como Consumidor Final sin RUC
        order_cf = {
            "order_type": "TAKEOUT",
            "invoice_type": "CONSUMIDOR_FINAL",
            "customer_name": "CONSUMIDOR FINAL",
            "customer_identification": "9999999999999",
            "payment_method": "EFECTIVO",
            "payment_status": "PAID",
            "subtotal": 2.50,
            "total": 2.50,
            "items": [
                {
                    "product_id": p["id"],
                    "variant_id": v_id,
                    "quantity": 1,
                    "unit_price": 2.50,
                    "total_price": 2.50
                }
            ]
        }
        res_cf = self.client.post("/api/pos/orders", json=order_cf)
        self.assertEqual(res_cf.status_code, 200)
        cf_id = res_cf.json()["id"]

        # Exportar Excel
        res_excel = self.client.get("/api/reports/export-excel")
        self.assertEqual(res_excel.status_code, 200)
        
        # Cargar workbook en memoria
        wb = openpyxl.load_workbook(io.BytesIO(res_excel.content))
        self.assertIn("Historial de Pedidos", wb.sheetnames)
        ws = wb["Historial de Pedidos"]

        # Buscar ambas órdenes en las filas
        cf_ident = None
        fac_ident = None
        for row in range(2, ws.max_row + 1):
            order_db_id = ws.cell(row=row, column=1).value
            ident_val = str(ws.cell(row=row, column=5).value)
            if order_db_id == cf_id:
                cf_ident = ident_val
            elif order_db_id == fac_id:
                fac_ident = ident_val

        # Verificar que el RUC NO se filtró a la orden de Consumidor Final
        self.assertEqual(fac_ident, "1790012345001")
        self.assertEqual(cf_ident, "9999999999999", "El RUC se filtró erróneamente a la orden de Consumidor Final")

        # Limpiar
        self.client.delete(f"/api/pos/orders/{fac_id}")
        self.client.delete(f"/api/pos/orders/{cf_id}")

    def test_36_user_roles_authentication(self):
        # 1. Obtener lista de usuarios activos
        res = self.client.get("/api/auth/users")
        self.assertEqual(res.status_code, 200)
        users = res.json()
        self.assertEqual(len(users), 2)

        usernames = [u["username"] for u in users]
        self.assertIn("admin", usernames)
        self.assertIn("cajero", usernames)

        # 2. Login con PIN de Cajero
        res_cajero = self.client.post("/api/auth/login", json={"pin": "0000"})
        self.assertEqual(res_cajero.status_code, 200)
        data_cajero = res_cajero.json()
        self.assertTrue(data_cajero["success"])
        self.assertEqual(data_cajero["user"]["role"], "CASHIER")
        self.assertEqual(data_cajero["user"]["username"], "cajero")

        # 3. Login con PIN de Admin
        res_adm = self.client.post("/api/auth/login", json={"pin": "1234"})
        self.assertEqual(res_adm.status_code, 200)
        data_adm = res_adm.json()
        self.assertTrue(data_adm["success"])
        self.assertEqual(data_adm["user"]["role"], "ADMIN")

        # 4. Login con username y PIN correcto
        res_user_pin = self.client.post("/api/auth/login", json={"username": "cajero", "pin": "0000"})
        self.assertEqual(res_user_pin.status_code, 200)
        self.assertEqual(res_user_pin.json()["user"]["username"], "cajero")

        # 5. Login con PIN que no corresponde al usuario debe ser rechazado
        res_bad = self.client.post("/api/auth/login", json={"username": "admin", "pin": "0000"})
        self.assertEqual(res_bad.status_code, 401)

    def test_37_change_cashier_pin(self):
        # 1. Validación de formato de PIN (mínimo 4 dígitos numéricos)
        res_short = self.client.post("/api/auth/change-cashier-pin", json={"new_pin": "12"})
        self.assertEqual(res_short.status_code, 400)
        self.assertIn("entre 4 y 8", res_short.json()["detail"])

        res_alpha = self.client.post("/api/auth/change-cashier-pin", json={"new_pin": "abcd"})
        self.assertEqual(res_alpha.status_code, 400)

        # 2. Cambiar PIN de cajero a 9876 exitosamente
        res_change = self.client.post("/api/auth/change-cashier-pin", json={"new_pin": "9876"})
        self.assertEqual(res_change.status_code, 200)
        self.assertTrue(res_change.json()["success"])

        # 3. Login con el PIN anterior (0000) debe fallar
        res_old = self.client.post("/api/auth/login", json={"username": "cajero", "pin": "0000"})
        self.assertEqual(res_old.status_code, 401)

        # 4. Login con el nuevo PIN (9876) debe tener éxito
        res_new = self.client.post("/api/auth/login", json={"username": "cajero", "pin": "9876"})
        self.assertEqual(res_new.status_code, 200)
        self.assertEqual(res_new.json()["user"]["username"], "cajero")
        self.assertEqual(res_new.json()["user"]["role"], "CASHIER")

        # 5. Restaurar PIN a 0000 para mantener compatibilidad
        res_restore = self.client.post("/api/auth/change-cashier-pin", json={"new_pin": "0000"})
        self.assertEqual(res_restore.status_code, 200)

        res_restored_login = self.client.post("/api/auth/login", json={"username": "cajero", "pin": "0000"})
        self.assertEqual(res_restored_login.status_code, 200)

    def test_38_receipt_and_ride_do_not_contain_notes(self):
        import zlib, re
        from app.services.pdf_generator import generate_sales_receipt_pdf, generate_kitchen_ticket_pdf, generate_ride_pdf

        # Crear orden con notas tanto generales como en ítems
        prods = self.client.get("/api/products").json()
        p = prods[0]
        payload = {
            "order_type": "LOCAL",
            "table_number": "14",
            "customer_name": "Cliente Prueba Notas",
            "customer_identification": "9999999999999",
            "invoice_type": "CONSUMIDOR_FINAL",
            "payment_method": "EFECTIVO",
            "subtotal": 5.00,
            "total": 5.00,
            "notes": "NOTA_GENERAL_COCINA_SECRETISIMA",
            "items": [
                {
                    "product_id": p["id"],
                    "variant_id": p["variants"][0]["id"] if p.get("variants") else None,
                    "quantity": 1,
                    "unit_price": 5.00,
                    "total_price": 5.00,
                    "notes": "OBS_ITEM_SIN_SAL_SECRETISIMA",
                    "modifiers": []
                }
            ]
        }
        res_order = self.client.post("/api/pos/orders", json=payload)
        self.assertEqual(res_order.status_code, 200)
        order_data = res_order.json()
        order_id = order_data["id"]

        def get_pdf_text(filepath):
            import base64
            with open(filepath, "rb") as f:
                raw = f.read()
            text = ""
            pos = 0
            while True:
                s_idx = raw.find(b"stream", pos)
                if s_idx == -1:
                    break
                e_idx = raw.find(b"endstream", s_idx)
                if e_idx == -1:
                    break
                s_bytes = raw[s_idx + 6:e_idx].strip()
                pos = e_idx + 9
                try:
                    dec = base64.a85decode(s_bytes, adobe=True)
                    text += zlib.decompress(dec).decode("latin1", errors="ignore") + " "
                except Exception:
                    try:
                        text += zlib.decompress(s_bytes).decode("latin1", errors="ignore") + " "
                    except Exception:
                        text += s_bytes.decode("latin1", errors="ignore") + " "
            return text

        # 1. Comanda de cocina: SÍ debe contener las notas para el personal de cocina
        kitch_doc = generate_kitchen_ticket_pdf(order_id)
        self.assertIsNotNone(kitch_doc)
        kitch_text = get_pdf_text(kitch_doc["file_path"])
        self.assertIn("NOTA_GENERAL_COCINA_SECRETISIMA", kitch_text)
        self.assertIn("OBS_ITEM_SIN_SAL_SECRETISIMA", kitch_text)

        # 2. Recibo de venta / Ticket cliente: NO debe contener las notas
        rcpt_doc = generate_sales_receipt_pdf(order_id)
        self.assertIsNotNone(rcpt_doc)
        rcpt_text = get_pdf_text(rcpt_doc["file_path"])
        self.assertNotIn("NOTA_GENERAL_COCINA_SECRETISIMA", rcpt_text)
        self.assertNotIn("OBS_ITEM_SIN_SAL_SECRETISIMA", rcpt_text)

        # 3. RIDE / Factura: NO debe contener las notas
        ride_doc = generate_ride_pdf(order_id)
        if ride_doc:
            ride_text = get_pdf_text(ride_doc["file_path"])
            self.assertNotIn("NOTA_GENERAL_COCINA_SECRETISIMA", ride_text)
            self.assertNotIn("OBS_ITEM_SIN_SAL_SECRETISIMA", ride_text)

        # Limpiar orden
        self.client.delete(f"/api/pos/orders/{order_id}")

    def test_39_order_addition_comanda_disclaimer(self):
        import zlib
        from app.services.pdf_generator import generate_kitchen_ticket_pdf

        prods = self.client.get("/api/products").json()
        p = prods[0]

        # 1. Crear orden inicial
        init_payload = {
            "order_type": "LOCAL",
            "table_number": "5",
            "customer_name": "Mesa 5",
            "customer_identification": "9999999999999",
            "invoice_type": "CONSUMIDOR_FINAL",
            "payment_mode": "AL_SALIR",
            "payment_status": "PENDING",
            "subtotal": 5.00,
            "total": 5.00,
            "items": [
                {
                    "product_id": p["id"],
                    "variant_id": p["variants"][0]["id"] if p.get("variants") else None,
                    "quantity": 1,
                    "unit_price": 5.00,
                    "total_price": 5.00,
                    "notes": "",
                    "modifiers": []
                }
            ]
        }
        res_init = self.client.post("/api/pos/orders", json=init_payload)
        self.assertEqual(res_init.status_code, 200)
        order_id = res_init.json()["id"]

        # 2. Adicionar productos a la orden abierta
        add_payload = {
            "items": [
                {
                    "product_id": p["id"],
                    "variant_id": p["variants"][0]["id"] if p.get("variants") else None,
                    "quantity": 2,
                    "unit_price": 5.00,
                    "total_price": 10.00,
                    "notes": "ADICIONAL_EXTRA_QUESO",
                    "modifiers": []
                }
            ],
            "notes": "Adición a comanda"
        }
        res_add = self.client.post(f"/api/pos/orders/{order_id}/items", json=add_payload)
        self.assertEqual(res_add.status_code, 200)
        updated_order = res_add.json()
        self.assertEqual(len(updated_order["items"]), 2)
        self.assertEqual(updated_order["total"], 15.00)

        # 3. Comprobar que el PDF generado para la adición contiene (ADICIONAL)
        def get_pdf_text(filepath):
            import base64
            with open(filepath, "rb") as f:
                raw = f.read()
            text = ""
            pos = 0
            while True:
                s_idx = raw.find(b"stream", pos)
                if s_idx == -1:
                    break
                e_idx = raw.find(b"endstream", s_idx)
                if e_idx == -1:
                    break
                s_bytes = raw[s_idx + 6:e_idx].strip()
                pos = e_idx + 9
                try:
                    dec = base64.a85decode(s_bytes, adobe=True)
                    text += zlib.decompress(dec).decode("latin1", errors="ignore") + " "
                except Exception:
                    try:
                        text += zlib.decompress(s_bytes).decode("latin1", errors="ignore") + " "
                    except Exception:
                        text += s_bytes.decode("latin1", errors="ignore") + " "
            return text

        doc = generate_kitchen_ticket_pdf(order_id, is_addition=True)
        self.assertIsNotNone(doc)
        pdf_text = get_pdf_text(doc["file_path"])
        self.assertIn("ADICIONAL", pdf_text)
        self.assertIn(r"\(ADICIONAL\)", pdf_text)

        # Limpiar orden
        self.client.delete(f"/api/pos/orders/{order_id}")

    def test_40_factory_pin_reset_and_auth(self):
        from app.database import init_db, execute_query

        # 1. Simular personalización de PINs y comprobar que init_db() normal LOS PRESERVA al reiniciar
        execute_query("UPDATE users SET pin = '9999' WHERE username = 'admin'")
        execute_query("UPDATE users SET pin = '8888' WHERE username = 'cajero'")

        init_db()

        res_custom_adm = self.client.post("/api/auth/login", json={"username": "admin", "pin": "9999"})
        self.assertEqual(res_custom_adm.status_code, 200)
        res_custom_caj = self.client.post("/api/auth/login", json={"username": "cajero", "pin": "8888"})
        self.assertEqual(res_custom_caj.status_code, 200)

        # 2. Ejecutar recuperación explícita de fábrica (reset_pins=True)
        init_db(reset_pins=True)

        # Login de admin con 1234
        res_admin = self.client.post("/api/auth/login", json={"username": "admin", "pin": "1234"})
        self.assertEqual(res_admin.status_code, 200)
        self.assertEqual(res_admin.json()["user"]["role"], "ADMIN")

        # Login de cajero con 0000
        res_cajero = self.client.post("/api/auth/login", json={"username": "cajero", "pin": "0000"})
        self.assertEqual(res_cajero.status_code, 200)
        self.assertEqual(res_cajero.json()["user"]["role"], "CASHIER")

        # Verificación de admin PIN
        res_v = self.client.post("/api/auth/verify-admin-pin", json={"pin": "1234"})
        self.assertEqual(res_v.status_code, 200)
        self.assertTrue(res_v.json()["success"])

    def test_41_canonical_categories_order(self):
        res = self.client.get("/api/categories")
        self.assertEqual(res.status_code, 200)
        cats = [c for c in res.json() if c.get("is_active", 1)]
        cat_names = [c["name"] for c in cats]
        # Verificar que las 4 categorías canónicas estén presentes en el orden exacto
        self.assertEqual(cat_names, ["Combos", "Clásicas", "Especialidad", "Bebidas"])
        for idx, c in enumerate(cats, 1):
            self.assertEqual(c["display_order"], idx)

    def test_42_delete_open_order_item_recalculation_and_clear(self):
        prods = self.client.get("/api/products").json()
        p1 = prods[0]
        v1 = p1["variants"][0]
        p2 = prods[1]
        v2 = p2["variants"][0]

        # Crear orden abierta con 2 productos
        payload = {
            "order_type": "LOCAL",
            "table_number": "3",
            "invoice_type": "CONSUMIDOR_FINAL",
            "customer_name": "Mesa 3",
            "customer_identification": "9999999999999",
            "payment_method": "PENDIENTE",
            "payment_status": "PENDING",
            "payment_mode": "AL_SALIR",
            "subtotal": v1["price"] + v2["price"],
            "tax_amount": 0.0,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": v1["price"] + v2["price"],
            "cash_received": 0.0,
            "change_returned": 0.0,
            "items": [
                {
                    "product_id": p1["id"],
                    "variant_id": v1["id"],
                    "quantity": 1,
                    "unit_price": v1["price"],
                    "total_price": v1["price"],
                    "notes": "Bien cocida"
                },
                {
                    "product_id": p2["id"],
                    "variant_id": v2["id"],
                    "quantity": 1,
                    "unit_price": v2["price"],
                    "total_price": v2["price"],
                    "notes": ""
                }
            ]
        }

        res = self.client.post("/api/pos/orders", json=payload)
        self.assertEqual(res.status_code, 200)
        order = res.json()
        order_id = order["id"]
        self.assertEqual(len(order["items"]), 2)

        item_to_delete = order["items"][1]["id"]
        # Eliminar el segundo producto
        del_res = self.client.delete(f"/api/pos/orders/{order_id}/items/{item_to_delete}")
        self.assertEqual(del_res.status_code, 200)
        updated_order = del_res.json()
        self.assertEqual(len(updated_order["items"]), 1)
        self.assertAlmostEqual(updated_order["total"], v1["price"], places=2)

        # Eliminar el producto restante -> debe anular y liberar la orden
        last_item_id = updated_order["items"][0]["id"]
        del_last_res = self.client.delete(f"/api/pos/orders/{order_id}/items/{last_item_id}")
        self.assertEqual(del_last_res.status_code, 200)
        del_data = del_last_res.json()
        self.assertEqual(del_data["status"], "order_deleted")
        self.assertEqual(del_data["order_id"], order_id)

        # Verificar que la orden ya no existe
        get_res = self.client.get(f"/api/pos/orders/{order_id}")
        self.assertEqual(get_res.status_code, 404)

    def test_43_split_pay_independent_order(self):
        prods = self.client.get("/api/products").json()
        p1, p2, p3 = prods[0], prods[1], prods[2]
        v1, v2, v3 = p1["variants"][0], p2["variants"][0], p3["variants"][0]

        total_init = v1["price"] + v2["price"] + v3["price"]

        payload = {
            "order_type": "LOCAL",
            "table_number": "4",
            "invoice_type": "CONSUMIDOR_FINAL",
            "customer_name": "Mesa 4",
            "customer_identification": "9999999999999",
            "payment_method": "PENDIENTE",
            "payment_status": "PENDING",
            "payment_mode": "AL_SALIR",
            "subtotal": total_init,
            "tax_amount": 0.0,
            "discount": 0.0,
            "delivery_fee": 0.0,
            "total": total_init,
            "cash_received": 0.0,
            "change_returned": 0.0,
            "items": [
                {
                    "product_id": p1["id"],
                    "variant_id": v1["id"],
                    "quantity": 1,
                    "unit_price": v1["price"],
                    "total_price": v1["price"]
                },
                {
                    "product_id": p2["id"],
                    "variant_id": v2["id"],
                    "quantity": 1,
                    "unit_price": v2["price"],
                    "total_price": v2["price"]
                },
                {
                    "product_id": p3["id"],
                    "variant_id": v3["id"],
                    "quantity": 1,
                    "unit_price": v3["price"],
                    "total_price": v3["price"]
                }
            ]
        }

        order = self.client.post("/api/pos/orders", json=payload).json()
        order_id = order["id"]
        item_ids = [it["id"] for it in order["items"]]
        split_items = [item_ids[0], item_ids[2]] # Items 0 y 2
        split_expected_total = v1["price"] + v3["price"]

        split_payload = {
            "item_ids": split_items,
            "payment_method": "EFECTIVO",
            "cash_received": split_expected_total + 5.0,
            "change_returned": 5.0,
            "invoice_type": "FACTURA",
            "customer_identification": "1712345678001",
            "customer_name": "Juan Perez Split",
            "customer_email": "juan@test.com",
            "customer_phone": "0991234567",
            "customer_address": "Av. Amazonas",
            "customer_reference": "",
            "notes": "Cobro parcial comanda"
        }

        split_res = self.client.post(f"/api/pos/orders/{order_id}/split-pay", json=split_payload)
        self.assertEqual(split_res.status_code, 200)
        data = split_res.json()
        self.assertEqual(data["status"], "success")
        self.assertFalse(data["is_full_payment"])

        paid_order = data["paid_order"]
        self.assertEqual(paid_order["payment_status"], "PAID")
        self.assertEqual(paid_order["invoice_type"], "FACTURA")
        self.assertEqual(paid_order["customer_name"], "Juan Perez Split")
        self.assertAlmostEqual(paid_order["total"], split_expected_total, places=2)
        self.assertEqual(len(paid_order["items"]), 2)

        remaining_order = data["remaining_order"]
        self.assertEqual(remaining_order["id"], order_id)
        self.assertEqual(remaining_order["payment_status"], "PENDING")
        self.assertAlmostEqual(remaining_order["total"], v2["price"], places=2)
        self.assertEqual(len(remaining_order["items"]), 1)

        # Limpiar
        self.client.delete(f"/api/pos/orders/{paid_order['id']}")
        self.client.delete(f"/api/pos/orders/{order_id}")

    def test_44_audit_fixes_verification(self):
        """Verifica correcciones críticas de auditoría: XML con descuento/redondeo, paridad Clave de Acceso PDF/BD, RIDE independiente, ocultamiento de secretos y bloqueo de doble mesa."""
        import xml.etree.ElementTree as ET
        import zlib
        import base64
        from app.services.sri_service import build_factura_xml
        from app.services.pdf_generator import generate_ride_pdf

        # 1. GET /api/settings no debe filtrar claves ni PIN de administrador
        pub_settings = self.client.get("/api/settings").json()
        self.assertNotIn("admin_pin", pub_settings)
        self.assertNotIn("sri_signature_password", pub_settings)
        self.assertNotIn("smtp_password", pub_settings)

        # Asegurar que sri_enabled esté en 1 para probar trazabilidad SRI
        self.client.post("/api/sri/config", json={
            "sri_enabled": "1",
            "sri_environment": "1",
            "sri_establishment": "001",
            "sri_emission_point": "001",
            "sri_sequential": "1",
            "sri_regime": "GENERAL",
            "sri_obligado_contabilidad": "NO"
        })

        prods = self.client.get("/api/products").json()
        p1, p2 = prods[0], prods[1]
        v1, v2 = p1["variants"][0], p2["variants"][0]

        # 2. Crear orden pagada con múltiples ítems (3x $5.00 + 1x $7.50) + delivery ($2.00) - descuento ($2.50) = $22.00
        res_ord = self.client.post("/api/pos/orders", json={
            "order_type": "DELIVERY",
            "invoice_type": "FACTURA",
            "customer_identification": "1712345678",
            "customer_name": "Cliente Auditoria SRI",
            "customer_email": "",
            "customer_phone": "0991112233",
            "customer_address": "Av. Prueba 456",
            "payment_method": "EFECTIVO",
            "payment_status": "PAID",
            "subtotal": 22.50,
            "tax_amount": round(22.00 - (22.00 / 1.15), 2),
            "discount": 2.50,
            "delivery_fee": 2.00,
            "total": 22.00,
            "cash_received": 25.00,
            "change_returned": 3.00,
            "items": [
                {"product_id": p1["id"], "variant_id": v1["id"], "quantity": 3, "unit_price": 5.00, "total_price": 15.00},
                {"product_id": p2["id"], "variant_id": v2["id"], "quantity": 1, "unit_price": 7.50, "total_price": 7.50},
            ]
        })
        self.assertEqual(res_ord.status_code, 200)
        ord_data = res_ord.json()
        oid = ord_data["id"]
        self.assertNotIn("admin_pin", ord_data.get("settings", {}))
        self.assertEqual(len(ord_data.get("sri_access_key") or ""), 49)

        # 3. Verificar cuadre aritmético exacto en XML SRI (descuentos + bases + IVA == importeTotal)
        clave, xml_str, _ = build_factura_xml(oid)
        self.assertEqual(clave, ord_data["sri_access_key"])
        root = ET.fromstring(xml_str)
        total_sin_imp = float(root.findtext("./infoFactura/totalSinImpuestos"))
        total_desc = float(root.findtext("./infoFactura/totalDescuento"))
        imp_base = float(root.findtext("./infoFactura/totalConImpuestos/totalImpuesto/baseImponible"))
        imp_val = float(root.findtext("./infoFactura/totalConImpuestos/totalImpuesto/valor"))
        importe_total = float(root.findtext("./infoFactura/importeTotal"))

        det_bases = [float(d.findtext("precioTotalSinImpuesto")) for d in root.findall("./detalles/detalle")]
        det_descs = [float(d.findtext("descuento")) for d in root.findall("./detalles/detalle")]
        det_ivas = [float(d.findtext("./impuestos/impuesto/valor")) for d in root.findall("./detalles/detalle")]

        self.assertAlmostEqual(total_sin_imp, round(sum(det_bases), 2), places=2)
        self.assertAlmostEqual(total_desc, round(sum(det_descs), 2), places=2)
        self.assertGreater(total_desc, 0.0)
        self.assertAlmostEqual(imp_base, total_sin_imp, places=2)
        self.assertAlmostEqual(imp_val, round(sum(det_ivas), 2), places=2)
        self.assertAlmostEqual(round(total_sin_imp + imp_val, 2), importe_total, places=2)

        # 4. Verificar que el PDF térmico en disco contiene exactamente la misma Clave de Acceso y que RIDE no pisa VENTA
        docs_before = self.client.get(f"/api/documents?order_id={oid}").json()
        venta_doc = next(d for d in docs_before if d["doc_type"] == "VENTA")

        def extract_pdf_str(fp):
            with open(fp, "rb") as f:
                raw = f.read()
            out = ""
            pos = 0
            while True:
                s_i = raw.find(b"stream", pos)
                if s_i == -1:
                    break
                e_i = raw.find(b"endstream", s_i)
                if e_i == -1:
                    break
                chunk = raw[s_i + 6:e_i].strip()
                pos = e_i + 9
                for dec_fn in (
                    lambda b: zlib.decompress(base64.a85decode(b, adobe=True)),
                    lambda b: zlib.decompress(b),
                ):
                    try:
                        out += dec_fn(chunk).decode("latin1", errors="ignore") + " "
                        break
                    except Exception:
                        pass
            return out

        thermal_text = extract_pdf_str(venta_doc["file_path"])
        self.assertIn(ord_data["sri_access_key"], thermal_text)

        ride_doc = generate_ride_pdf(oid)
        self.assertEqual(ride_doc["doc_type"], "RIDE")
        ride_text = extract_pdf_str(ride_doc["file_path"])
        self.assertNotIn("correo@ejemplo.com", ride_text)

        docs_after = self.client.get(f"/api/documents?order_id={oid}").json()
        venta_doc_after = next(d for d in docs_after if d["doc_type"] == "VENTA")
        self.assertEqual(venta_doc_after["filename"], venta_doc["filename"])

        # 5. Verificar bloqueo de doble cuenta abierta en la misma mesa
        open_m2 = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "2",
            "payment_status": "PENDING",
            "payment_mode": "AL_SALIR",
            "payment_method": "PENDIENTE",
            "subtotal": 5.00,
            "total": 5.00,
            "items": [{"product_id": p1["id"], "variant_id": v1["id"], "quantity": 1, "unit_price": 5.00, "total_price": 5.00}]
        })
        self.assertEqual(open_m2.status_code, 200)
        open_m2_id = open_m2.json()["id"]

        dup_m2 = self.client.post("/api/pos/orders", json={
            "order_type": "LOCAL",
            "table_number": "2",
            "payment_status": "PENDING",
            "payment_mode": "AL_SALIR",
            "payment_method": "PENDIENTE",
            "subtotal": 5.00,
            "total": 5.00,
            "items": [{"product_id": p1["id"], "variant_id": v1["id"], "quantity": 1, "unit_price": 5.00, "total_price": 5.00}]
        })
        self.assertEqual(dup_m2.status_code, 400)

        # 6. Verificar rechazo de PIN inválido en endpoints administrativos protegidos
        bad_reset = self.client.post("/api/pos/reset-sales", headers={"X-Admin-Pin": "0000"})
        self.assertEqual(bad_reset.status_code, 401)

        # Limpiar
        self.client.delete(f"/api/pos/orders/{open_m2_id}")
        self.client.delete(f"/api/pos/orders/{oid}")

if __name__ == "__main__":
    unittest.main()

