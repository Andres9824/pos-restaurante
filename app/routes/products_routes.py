from fastapi import APIRouter, HTTPException
from typing import List, Dict, Any
from app.database import query_all, query_one, execute_query, get_db
from app.models.schemas import ProductSaveRequest, ModifierSaveRequest

router = APIRouter(prefix="/api", tags=["products"])

@router.get("/categories")
def get_categories():
    categories = query_all("SELECT * FROM categories WHERE is_active = 1 ORDER BY display_order ASC")
    return categories

@router.get("/products")
def get_products():
    products = query_all("""
        SELECT p.*, c.name as category_name, c.display_order as category_order 
        FROM products p 
        JOIN categories c ON p.category_id = c.id 
        WHERE p.is_active = 1
        ORDER BY c.display_order ASC, p.name ASC
    """)
    
    variants = query_all("SELECT * FROM product_variants WHERE is_active = 1 ORDER BY price ASC")
    
    # Agrupar variantes por producto
    variants_by_prod = {}
    for v in variants:
        pid = v["product_id"]
        if pid not in variants_by_prod:
            variants_by_prod[pid] = []
        variants_by_prod[pid].append(v)
        
    for p in products:
        p["variants"] = variants_by_prod.get(p["id"], [])
        
    return products

@router.get("/modifiers")
def get_modifiers():
    return query_all("SELECT * FROM modifiers WHERE is_active = 1 ORDER BY category ASC, price ASC")

@router.post("/products")
def save_product(req: ProductSaveRequest):
    with get_db() as conn:
        cursor = conn.cursor()
        if req.id:
            cursor.execute("""
                UPDATE products 
                SET category_id = ?, name = ?, description = ?, is_pizza = ?, is_active = ?
                WHERE id = ?
            """, (req.category_id, req.name, req.description, 1 if req.is_pizza else 0, 1 if req.is_active else 0, req.id))
            prod_id = req.id
        else:
            cursor.execute("""
                INSERT INTO products (category_id, name, description, is_pizza, is_active)
                VALUES (?, ?, ?, ?, ?)
            """, (req.category_id, req.name, req.description, 1 if req.is_pizza else 0, 1 if req.is_active else 0))
            prod_id = cursor.lastrowid

        # Actualizar variantes
        # Desactivar variantes existentes no incluidas
        existing_variant_ids = [v.id for v in req.variants if v.id]
        if existing_variant_ids:
            placeholders = ",".join("?" for _ in existing_variant_ids)
            cursor.execute(f"UPDATE product_variants SET is_active = 0 WHERE product_id = ? AND id NOT IN ({placeholders})", [prod_id] + existing_variant_ids)
        else:
            cursor.execute("UPDATE product_variants SET is_active = 0 WHERE product_id = ?", (prod_id,))

        for v in req.variants:
            if v.id:
                cursor.execute("""
                    UPDATE product_variants 
                    SET size_name = ?, portions = ?, price = ?, is_active = 1
                    WHERE id = ? AND product_id = ?
                """, (v.size_name, v.portions, v.price, v.id, prod_id))
            else:
                cursor.execute("""
                    INSERT INTO product_variants (product_id, size_name, portions, price, is_active)
                    VALUES (?, ?, ?, ?, 1)
                """, (prod_id, v.size_name, v.portions, v.price))

    return {"status": "ok", "product_id": prod_id}

@router.delete("/products/{product_id}")
def delete_product(product_id: int):
    execute_query("UPDATE products SET is_active = 0 WHERE id = ?", (product_id,))
    execute_query("UPDATE product_variants SET is_active = 0 WHERE product_id = ?", (product_id,))
    return {"status": "deleted"}

@router.post("/modifiers")
def save_modifier(req: ModifierSaveRequest):
    p_pers = req.price_personal
    p_med = req.price_mediana
    p_fam = req.price_familiar
    p_gig = req.price_gigante
    p_gen = req.price if req.price is not None else (p_med or p_pers or p_fam or p_gig or 0.0)

    if req.id:
        execute_query("""
            UPDATE modifiers 
            SET name = ?, category = ?, price_personal = ?, price_mediana = ?, price_familiar = ?, price_gigante = ?, price = ?, is_active = ?
            WHERE id = ?
        """, (req.name, req.category, p_pers, p_med, p_fam, p_gig, p_gen, 1 if req.is_active else 0, req.id))
        mod_id = req.id
    else:
        mod_id = execute_query("""
            INSERT INTO modifiers (name, category, price_personal, price_mediana, price_familiar, price_gigante, price, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (req.name, req.category, p_pers, p_med, p_fam, p_gig, p_gen, 1 if req.is_active else 0))
    return {"status": "ok", "modifier_id": mod_id}

@router.delete("/modifiers/{mod_id}")
def delete_modifier(mod_id: int):
    execute_query("UPDATE modifiers SET is_active = 0 WHERE id = ?", (mod_id,))
    return {"status": "deleted"}
