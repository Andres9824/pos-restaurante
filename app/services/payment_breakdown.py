"""Totales por forma de pago repartiendo los pagos mixtos en su parte de efectivo, tarjeta y transferencia."""
from app.database import query_all

METHODS = ("EFECTIVO", "TARJETA", "TRANSFERENCIA")


def order_payment_parts(order) -> dict:
    """Reparte el total de una orden por forma de pago.

    Los pagos MIXTO usan su desglose (mix_cash / mix_card / mix_transfer). Las ventas mixtas
    antiguas sin desglose se consideran efectivo, igual que antes de existir el desglose.
    """
    total = float(order.get("total") or 0.0)
    method = (order.get("payment_method") or "EFECTIVO").upper()
    if method == "MIXTO":
        parts = {
            "EFECTIVO": float(order.get("mix_cash") or 0.0),
            "TARJETA": float(order.get("mix_card") or 0.0),
            "TRANSFERENCIA": float(order.get("mix_transfer") or 0.0),
        }
        if sum(parts.values()) <= 0:
            parts["EFECTIVO"] = total
        return parts
    if method not in METHODS:
        method = "EFECTIVO"
    return {m: (total if m == method else 0.0) for m in METHODS}


def sales_by_method(where_sql: str, params: tuple = ()) -> dict:
    """Agrega las ventas pagadas que cumplen `where_sql` (sobre la tabla orders con alias o).

    Devuelve {"totals": {EFECTIVO, TARJETA, TRANSFERENCIA, MIXTO}, "counts": {...}, "rows": [...]},
    donde MIXTO es informativo (monto cobrado con pago mixto, ya incluido en los otros tres).
    """
    rows = query_all(f"""
        SELECT o.payment_method, o.total, o.mix_cash, o.mix_card, o.mix_transfer
        FROM orders o
        WHERE {where_sql} AND o.status != 'CANCELLED' AND (o.payment_status IS NULL OR o.payment_status = 'PAID')
    """, params)

    totals = {m: 0.0 for m in METHODS}
    counts = {m: 0 for m in METHODS}
    mixed_total, mixed_count = 0.0, 0
    for r in rows:
        for m, amt in order_payment_parts(r).items():
            if amt > 0:
                totals[m] += amt
                counts[m] += 1
        if (r.get("payment_method") or "").upper() == "MIXTO":
            mixed_total += float(r.get("total") or 0.0)
            mixed_count += 1

    totals = {m: round(v, 2) for m, v in totals.items()}
    totals["MIXTO"] = round(mixed_total, 2)
    counts["MIXTO"] = mixed_count
    # Formato compatible con el listado anterior (payment_method, count, total_amount)
    rows_out = [
        {"payment_method": m, "count": counts[m], "order_count": counts[m], "total_amount": totals[m]}
        for m in METHODS if totals[m] > 0 or counts[m] > 0
    ]
    return {"totals": totals, "counts": counts, "rows": rows_out, "order_count": len(rows)}
