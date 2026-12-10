(function () {
  "use strict";

  function formatVnd(amount) {
    return new Intl.NumberFormat("vi-VN").format(Math.round(amount)) + "đ";
  }

  /**
   * Hàm tính giá sỉ phía trình duyệt đồng bộ 100% với catalog.pricing.calculate_tier_pricing.
   * Dữ liệu tiers được Django xuất trực tiếp qua json_script.
   */
  function calculateTierPricing(tiers, rawQty) {
    const qty = Math.max(1, parseInt(rawQty || "1", 10) || 1);
    const sorted = (tiers || []).slice().sort((a, b) => a.min_qty - b.min_qty);
    if (!sorted.length) {
      return null;
    }

    let matched = sorted[0];
    for (const tier of sorted) {
      const minQ = tier.min_qty;
      const maxQ = tier.max_qty;
      if (qty >= minQ && (maxQ === null || maxQ === undefined || qty <= maxQ)) {
        matched = tier;
        break;
      }
      if (qty >= minQ) {
        matched = tier;
      }
    }

    const basePrice = sorted[0].unit_price;
    const unitPrice = matched.unit_price;
    const subtotal = unitPrice * qty;
    const savings = Math.max(0, (basePrice - unitPrice) * qty);
    const nextTier = sorted.find((t) => t.min_qty > qty) || null;

    return {
      quantity: qty,
      unitPrice,
      subtotal,
      tierLabel: matched.label,
      appliedMinQty: matched.min_qty,
      savings,
      nextTier,
      qtyToNext: nextTier ? nextTier.min_qty - qty : 0,
    };
  }

  function initProductDetailPricing() {
    const tierDataEl = document.getElementById("product-tiers-json");
    const qtyInput = document.getElementById("qty-input");
    if (!tierDataEl || !qtyInput) return;

    const tiers = JSON.parse(tierDataEl.textContent);
    const shippingFee = parseInt(qtyInput.dataset.shippingFee || "0", 10) || 0;
    const stock = qtyInput.dataset.stock !== undefined ? parseInt(qtyInput.dataset.stock, 10) : 1;
    const unitNoun = qtyInput.dataset.unitNoun || "bao";

    function refresh() {
      const res = calculateTierPricing(tiers, qtyInput.value);
      if (!res) return;

      const unitEl = document.getElementById("live-unit-price");
      const subtotalEl = document.getElementById("live-subtotal");
      const totalWithShipEl = document.getElementById("live-total-with-ship");
      const tierBadgeEl = document.getElementById("live-tier-label");
      const hintEl = document.getElementById("live-next-tier-hint");

      if (unitEl) unitEl.textContent = formatVnd(res.unitPrice) + "/" + unitNoun;
      if (subtotalEl) subtotalEl.textContent = formatVnd(res.subtotal);
      if (totalWithShipEl) totalWithShipEl.textContent = formatVnd(res.subtotal + shippingFee);
      if (tierBadgeEl) tierBadgeEl.textContent = res.tierLabel;

      if (hintEl) {
        if (stock <= 0) {
          hintEl.textContent = "Sản phẩm hiện tạm hết hàng. Bạn có thể gửi yêu cầu báo giá hoặc xem vật tư tương tự.";
          hintEl.className = "small text-muted mt-2";
        } else if (res.nextTier) {
          hintEl.textContent =
            `Thêm ${res.qtyToNext} ${unitNoun} nữa (đạt ${res.nextTier.min_qty} ${unitNoun}) để giảm còn ${formatVnd(res.nextTier.unit_price)}/${unitNoun}.`;
          hintEl.className = "small text-primary mt-2";
        } else {
          hintEl.textContent = "Bạn đang hưởng mức giá sỉ tốt nhất của sản phẩm này.";
          hintEl.className = "small text-success fw-semibold mt-2";
        }
      }

      document.querySelectorAll("[data-tier-min]").forEach((row) => {
        const rowMin = parseInt(row.dataset.tierMin || "0", 10);
        row.classList.toggle("tier-row-active", rowMin === res.appliedMinQty);
      });
    }

    qtyInput.addEventListener("input", refresh);
    qtyInput.addEventListener("change", refresh);
    document.querySelectorAll("[data-quick-qty]").forEach((btn) => {
      btn.addEventListener("click", () => {
        qtyInput.value = btn.dataset.quickQty;
        qtyInput.dispatchEvent(new Event("input", { bubbles: true }));
      });
    });

    refresh();
  }

  function initCartPricing() {
    const rows = document.querySelectorAll("[data-cart-item-id]");
    if (!rows.length) return;

    function recalcAll() {
      let grandSubtotal = 0;
      rows.forEach((row) => {
        const tiersEl = document.getElementById(`tiers-item-${row.dataset.cartItemId}`);
        const qtyEl = row.querySelector(".cart-qty-input");
        if (!tiersEl || !qtyEl) return;

        const tiers = JSON.parse(tiersEl.textContent);
        const res = calculateTierPricing(tiers, qtyEl.value);
        if (!res) return;

        grandSubtotal += res.subtotal;
        const unitCell = row.querySelector(".cart-unit-price");
        const lineCell = row.querySelector(".cart-line-total");
        const tierCell = row.querySelector(".cart-tier-label");
        if (unitCell) unitCell.textContent = formatVnd(res.unitPrice);
        if (lineCell) lineCell.textContent = formatVnd(res.subtotal);
        if (tierCell) tierCell.textContent = res.tierLabel;
      });

      const grandEl = document.getElementById("cart-grand-subtotal");
      if (grandEl) grandEl.textContent = formatVnd(grandSubtotal);
    }

    rows.forEach((row) => {
      const qtyEl = row.querySelector(".cart-qty-input");
      if (qtyEl) {
        qtyEl.addEventListener("input", recalcAll);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initProductDetailPricing();
    initCartPricing();
  });
})();
