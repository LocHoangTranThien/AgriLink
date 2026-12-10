from typing import Any


def get_sorted_tiers(product) -> list[dict[str, Any]]:
    """Trả về danh sách bậc giá đã chuẩn hóa theo thứ tự min_qty tăng dần."""
    tiers = list(product.price_tiers.order_by("min_qty"))
    if not tiers:
        return [
            {
                "min_qty": 1,
                "max_qty": None,
                "unit_price": int(product.base_price),
                "label": "Từ 1 bao",
            }
        ]
    return [
        {
            "min_qty": int(t.min_qty),
            "max_qty": int(t.max_qty) if t.max_qty is not None else None,
            "unit_price": int(t.unit_price),
            "label": t.label(),
        }
        for t in tiers
    ]


def calculate_tier_pricing(product, quantity: int) -> dict[str, Any]:
    """
    Hàm tính giá sỉ duy nhất phía Django theo bậc số lượng.
    Áp dụng đơn giá bậc cho toàn bộ số bao của dòng sản phẩm.
    """
    qty = max(1, int(quantity))
    tiers = get_sorted_tiers(product)

    matched = tiers[0]
    for tier in tiers:
        min_q = tier["min_qty"]
        max_q = tier["max_qty"]
        if qty >= min_q and (max_q is None or qty <= max_q):
            matched = tier
            break
        if qty >= min_q:
            matched = tier

    unit_price = matched["unit_price"]
    subtotal = unit_price * qty
    base_unit_price = tiers[0]["unit_price"]
    savings_vs_base = max(0, (base_unit_price - unit_price) * qty)

    next_tier = None
    for tier in tiers:
        if tier["min_qty"] > qty:
            next_tier = tier
            break

    return {
        "quantity": qty,
        "unit_price": unit_price,
        "subtotal": subtotal,
        "tier_label": matched["label"],
        "applied_min_qty": matched["min_qty"],
        "base_unit_price": base_unit_price,
        "savings_vs_base": savings_vs_base,
        "next_tier_min_qty": next_tier["min_qty"] if next_tier else None,
        "next_tier_unit_price": next_tier["unit_price"] if next_tier else None,
        "qty_to_next_tier": (next_tier["min_qty"] - qty) if next_tier else 0,
    }
