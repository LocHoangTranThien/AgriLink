/* Interaction patterns shared by the purchase, group and checkout forms. */
(() => {
  const money = value => new Intl.NumberFormat('vi-VN').format(Math.round(value)) + 'đ';
  document.querySelectorAll('[data-stepper]').forEach(stepper => {
    const input = stepper.querySelector('input');
    const down = stepper.querySelector('[data-step="-1"]');
    const up = stepper.querySelector('[data-step="1"]');
    function sync() {
      down.disabled = input.valueAsNumber <= Number(input.min);
      up.disabled = Boolean(input.max) && input.valueAsNumber >= Number(input.max);
    }
    stepper.addEventListener('click', event => {
      const button = event.target.closest('[data-step]');
      if (!button) return;
      if (Number(button.dataset.step) > 0) input.stepUp(); else input.stepDown();
      input.dispatchEvent(new Event('input', {bubbles:true}));
    });
    input.addEventListener('input', sync);
    sync();
  });

  const qty = document.getElementById('group-qty');
  if (qty) {
    function refreshGroup() {
      const n = qty.valueAsNumber;
      const price = Number(qty.dataset.groupPrice);
      const fee = Number(qty.dataset.fee);
      const text = qty.validity.valid && n > 0
        ? money(n * price) + ' tiền hàng + ' + money(fee) + ' phí nhận = ' + money(n * price + fee) + ' cho ' + n + ' bao.'
        : 'Nhập số bao nguyên từ 1 trở lên.';
      document.getElementById('group-estimate').textContent = text;
    }
    qty.form.querySelectorAll('[data-set]').forEach(button => button.addEventListener('click', () => {
      qty.value = button.dataset.set;
      qty.dispatchEvent(new Event('input', {bubbles:true}));
    }));
    qty.addEventListener('input', refreshGroup);
    refreshGroup();
  }

  const cartNext = document.getElementById('checkout-link');
  if (cartNext) {
    const inputs = [...document.querySelectorAll('.cart-qty-input')];
    const notice = document.getElementById('cart-edit-notice');
    function dirtyRow() { return inputs.find(input => input.value !== input.defaultValue); }
    inputs.forEach(input => input.addEventListener('input', () => {
      notice.hidden = !dirtyRow();
      cartNext.setAttribute('aria-disabled', String(!notice.hidden));
    }));
    cartNext.addEventListener('click', event => {
      const pending = dirtyRow();
      if (pending) { event.preventDefault(); notice.hidden = false; pending.focus(); }
    });
  }

  const receipt = document.getElementById('checkout-receipt');
  if (receipt) {
    const coupons = JSON.parse(document.getElementById('coupon-discounts').textContent);
    const form = document.getElementById('checkout-form');
    const codeInput = form.elements.coupon_code;
    function refreshReceipt() {
      const subtotal = Number(receipt.dataset.subtotal);
      const shipping = Number(form.elements.delivery_mode.value === 'htx_pickup' ? receipt.dataset.pickup : receipt.dataset.door);
      const code = codeInput.value.trim().toUpperCase();
      const discount = Object.hasOwn(coupons, code) ? coupons[code] : 0;
      const total = subtotal + shipping - discount;
      const warning = code && !discount ? 'Mã không hợp lệ hoặc chưa đủ mức tiền hàng.' : '';
      document.getElementById('quote-shipping').textContent = money(shipping);
      document.getElementById('quote-discount').textContent = '−' + money(discount);
      document.getElementById('quote-total').textContent = money(total);
      document.getElementById('quote-average').textContent = money(total / Number(receipt.dataset.bags));
      document.getElementById('coupon-note').textContent = warning;
      codeInput.setCustomValidity(warning);
    }
    form.elements.delivery_mode.addEventListener('change', refreshReceipt);
    codeInput.addEventListener('input', refreshReceipt);
    refreshReceipt();
  }

  const dialog = document.getElementById('confirm-action');
  if (dialog && typeof dialog.showModal === 'function') {
    let pending = null;
    let approved = false;
    document.addEventListener('submit', event => {
      if (approved || !event.target.dataset.confirm) return;
      event.preventDefault();
      pending = {form:event.target, button:event.submitter};
      dialog.querySelector('p').textContent = event.target.dataset.confirm;
      dialog.showModal();
    });
    dialog.addEventListener('close', () => {
      if (dialog.returnValue === 'yes' && pending) {
        approved = true;
        if (pending.button) pending.form.requestSubmit(pending.button); else pending.form.requestSubmit();
        approved = false;
      }
      dialog.returnValue = '';
      pending = null;
    });
  }

  // Keep mobile bottom dock height in sync with body padding and unpin if enlarged font makes it too tall.
  const dock = document.querySelector('.mobile-nav, .action-dock');
  if (dock) {
    function syncDock() {
      const mobile = window.innerWidth <= 767 && window.innerHeight > 470;
      if (!mobile) {
        dock.classList.remove('dock-unpinned');
        document.documentElement.style.removeProperty('--dock-h');
        return;
      }
      const h = dock.offsetHeight;
      if (h > Math.max(112, window.innerHeight * 0.18)) {
        dock.classList.add('dock-unpinned');
        document.documentElement.style.setProperty('--dock-h', '0px');
      } else {
        dock.classList.remove('dock-unpinned');
        document.documentElement.style.setProperty('--dock-h', Math.ceil(h + 10) + 'px');
      }
    }
    if (typeof ResizeObserver === 'function') {
      new ResizeObserver(syncDock).observe(dock);
    }
    window.addEventListener('resize', syncDock);
    syncDock();
  }

  // One-click copy helper for simulated bank transfer reference codes.
  document.querySelectorAll('[data-copy]').forEach(btn => {
    btn.addEventListener('click', () => {
      const text = btn.dataset.copy || '';
      const feedback = btn.dataset.copyFeedback || 'Đã sao chép';
      const original = btn.dataset.copyOriginal || btn.textContent;
      btn.dataset.copyOriginal = original;
      const done = () => {
        btn.textContent = feedback;
        setTimeout(() => { btn.textContent = original; }, 1800);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(done);
      } else {
        done();
      }
    });
  });

  // Render deterministic simulated QR SVG matrix for bank-transfer demo boxes.
  document.querySelectorAll('[data-sim-qr]').forEach(svg => {
    const seedText = svg.dataset.simQr || 'AGRILINK-DEMO';
    const size = 21;
    let hash = 2166136261;
    for (let i = 0; i < seedText.length; i++) {
      hash ^= seedText.charCodeAt(i);
      hash = Math.imul(hash, 16777619);
    }
    function nextBit() {
      hash ^= hash << 13;
      hash ^= hash >>> 17;
      hash ^= hash << 5;
      return (hash >>> 0) & 1;
    }
    function inFinder(r, c) {
      const tl = r < 7 && c < 7;
      const tr = r < 7 && c >= size - 7;
      const bl = r >= size - 7 && c < 7;
      return tl || tr || bl;
    }
    function finderFilled(r, c) {
      const lr = r >= size - 7 ? r - (size - 7) : r;
      const lc = c >= size - 7 ? c - (size - 7) : c;
      if (lr === 0 || lr === 6 || lc === 0 || lc === 6) return true;
      if (lr >= 2 && lr <= 4 && lc >= 2 && lc <= 4) return true;
      return false;
    }
    const ns = 'http://www.w3.org/2000/svg';
    const rects = [];
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        let on = false;
        if (inFinder(r, c)) {
          on = finderFilled(r, c);
        } else if (r === 7 && (c < 8 || c >= size - 8)) {
          on = false;
        } else if (c === 7 && (r < 8 || r >= size - 8)) {
          on = false;
        } else if (r === 6 || c === 6) {
          on = (r + c) % 2 === 0;
        } else {
          on = Boolean(nextBit());
        }
        if (on) {
          const el = document.createElementNS(ns, 'rect');
          el.setAttribute('x', String(c + 1));
          el.setAttribute('y', String(r + 1));
          el.setAttribute('width', '1');
          el.setAttribute('height', '1');
          el.setAttribute('fill', '#162019');
          rects.push(el);
        }
      }
    }
    svg.replaceChildren(...rects);
  });
})();
