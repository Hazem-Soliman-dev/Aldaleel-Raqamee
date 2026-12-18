const isUserAuthenticated = document.body.dataset.authenticated === 'true';
const isStaff = document.body.dataset.isStaff === 'true';
const cart = new Map();
let currentIdempotencyKey = null;
let activeOrderStatusFilter = 'ALL';

function generateIdempotencyKey() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
        return window.crypto.randomUUID();
    }
    return `order-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function getOrCreateIdempotencyKey() {
    if (!currentIdempotencyKey) {
        currentIdempotencyKey = generateIdempotencyKey();
    }
    return currentIdempotencyKey;
}

function resetIdempotencyKey() {
    currentIdempotencyKey = null;
}

function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
        const cookies = document.cookie.split(';');
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.substring(0, name.length + 1) === `${name}=`) {
                cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                break;
            }
        }
    }
    return cookieValue;
}

function showAlert(msg, type = 'success', allowHtml = false) {
    const box = document.getElementById('alertBox');
    const txt = document.getElementById('alertMsg');
    box.className = `alert alert-${type} alert-dismissible fade show shadow-sm`;
    if (allowHtml === true) {
        txt.innerHTML = msg;
    } else {
        txt.textContent = msg;
    }
    box.classList.remove('d-none');
    window.scrollTo({ top: 0, behavior: 'smooth' });
}

function formatApiError(data) {
    if (!data) return 'Unexpected server error.';
    return data.error || data.detail || (data.items ? JSON.stringify(data.items) : JSON.stringify(data));
}

async function apiPost(url, payload = null, extraHeaders = {}) {
    const csrftoken = getCookie('csrftoken');
    const headers = { 'Content-Type': 'application/json', ...extraHeaders };
    if (csrftoken) {
        headers['X-CSRFToken'] = csrftoken;
    }
    const options = {
        method: 'POST',
        headers: headers,
    };
    if (payload !== null) {
        options.body = JSON.stringify(payload);
    }

    const res = await fetch(url, options);
    let data = null;
    try {
        data = await res.json();
    } catch (_) {
        data = null;
    }
    return { ok: res.ok, status: res.status, data };
}

function handleAddToCart(btn) {
    const id = parseInt(btn.dataset.id, 10);
    const name = btn.dataset.name;
    const sku = btn.dataset.sku;
    const price = parseFloat(btn.dataset.price);
    const stock = parseInt(btn.dataset.stock, 10);
    addToCart(id, name, sku, price, stock);
}

function addToCart(id, name, sku, price, maxStock) {
    if (!isUserAuthenticated) {
        showAlert('Please <a href="/api-auth/login/?next=/shop/" class="alert-link">Log in</a> to reserve products and place orders.', 'warning', true);
        return;
    }

    if (maxStock <= 0) {
        showAlert(`Product "${name}" is currently out of stock.`, 'danger');
        return;
    }

    if (cart.has(id)) {
        const item = cart.get(id);
        if (item.quantity < maxStock) {
            item.quantity += 1;
        } else {
            showAlert(`Maximum available stock (${maxStock}) reached for "${name}".`, 'warning');
            return;
        }
    } else {
        cart.set(id, {
            id: id,
            name: name,
            sku: sku,
            price: parseFloat(price),
            stock: maxStock,
            quantity: 1,
        });
    }

    resetIdempotencyKey();
    renderCart();
    showAlert(`Added ${name} to your reservation builder.`, 'info');
}

function updateCartQty(id, delta) {
    if (!cart.has(id)) return;
    const item = cart.get(id);
    const newQty = item.quantity + delta;

    if (newQty <= 0) {
        cart.delete(id);
    } else if (newQty > item.stock) {
        showAlert(`Cannot reserve more than ${item.stock} units of "${item.name}".`, 'warning');
        return;
    } else {
        item.quantity = newQty;
    }
    resetIdempotencyKey();
    renderCart();
}

function setCartQtyDirect(id, value) {
    if (!cart.has(id)) return;
    const item = cart.get(id);
    let parsed = parseInt(value, 10);
    if (isNaN(parsed) || parsed < 1) parsed = 1;
    if (parsed > item.stock) {
        showAlert(`Max available stock is ${item.stock}.`, 'warning');
        parsed = item.stock;
    }
    item.quantity = parsed;
    resetIdempotencyKey();
    renderCart();
}

function removeFromCart(id) {
    cart.delete(id);
    resetIdempotencyKey();
    renderCart();
}

function clearCart() {
    cart.clear();
    resetIdempotencyKey();
    renderCart();
}

function renderCart() {
    const emptyBox = document.getElementById('emptyCartBox');
    const cartContainer = document.getElementById('cartItemsContainer');
    const tableBody = document.getElementById('cartTableBody');
    const countBadge = document.getElementById('cartCountBadge');
    const totalItemsElem = document.getElementById('cartTotalItems');
    const grandTotalElem = document.getElementById('cartGrandTotal');

    if (!emptyBox || !cartContainer) return;

    if (cart.size === 0) {
        emptyBox.classList.remove('d-none');
        cartContainer.classList.add('d-none');
        if (countBadge) countBadge.innerText = '0 items';
        return;
    }

    emptyBox.classList.add('d-none');
    cartContainer.classList.remove('d-none');

    tableBody.replaceChildren();
    let totalQty = 0;
    let grandTotal = 0;

    cart.forEach(item => {
        const subtotal = item.quantity * item.price;
        totalQty += item.quantity;
        grandTotal += subtotal;

        const tr = document.createElement('tr');

        const nameTd = document.createElement('td');
        const nameDiv = document.createElement('div');
        nameDiv.className = 'fw-bold text-dark';
        nameDiv.textContent = item.name;
        const metaSmall = document.createElement('small');
        metaSmall.className = 'text-muted';
        metaSmall.appendChild(document.createTextNode(`$${item.price.toFixed(2)} each • `));
        const skuCode = document.createElement('code');
        skuCode.textContent = item.sku;
        metaSmall.appendChild(skuCode);
        nameTd.appendChild(nameDiv);
        nameTd.appendChild(metaSmall);

        const qtyTd = document.createElement('td');
        qtyTd.className = 'text-center';
        const qtyWrap = document.createElement('div');
        qtyWrap.className = 'd-flex align-items-center justify-content-center';

        const decBtn = document.createElement('button');
        decBtn.type = 'button';
        decBtn.className = 'btn btn-outline-secondary qty-btn btn-sm';
        decBtn.textContent = '-';
        decBtn.addEventListener('click', () => updateCartQty(item.id, -1));

        const qtyInput = document.createElement('input');
        qtyInput.type = 'number';
        qtyInput.className = 'form-control cart-qty-input mx-1 form-control-sm';
        qtyInput.value = String(item.quantity);
        qtyInput.min = '1';
        qtyInput.max = String(item.stock);
        qtyInput.addEventListener('change', (e) => setCartQtyDirect(item.id, e.target.value));

        const incBtn = document.createElement('button');
        incBtn.type = 'button';
        incBtn.className = 'btn btn-outline-secondary qty-btn btn-sm';
        incBtn.textContent = '+';
        incBtn.addEventListener('click', () => updateCartQty(item.id, 1));

        qtyWrap.appendChild(decBtn);
        qtyWrap.appendChild(qtyInput);
        qtyWrap.appendChild(incBtn);
        qtyTd.appendChild(qtyWrap);

        const totalTd = document.createElement('td');
        totalTd.className = 'text-end fw-bold text-dark';
        totalTd.textContent = `$${subtotal.toFixed(2)}`;

        const removeTd = document.createElement('td');
        removeTd.className = 'text-end';
        const removeBtn = document.createElement('button');
        removeBtn.type = 'button';
        removeBtn.className = 'btn btn-link text-danger p-0';
        removeBtn.title = 'Remove';
        const removeIcon = document.createElement('i');
        removeIcon.className = 'bi bi-x-circle-fill';
        removeBtn.appendChild(removeIcon);
        removeBtn.addEventListener('click', () => removeFromCart(item.id));
        removeTd.appendChild(removeBtn);

        tr.appendChild(nameTd);
        tr.appendChild(qtyTd);
        tr.appendChild(totalTd);
        tr.appendChild(removeTd);
        tableBody.appendChild(tr);
    });

    if (countBadge) countBadge.innerText = `${cart.size} product${cart.size > 1 ? 's' : ''}`;
    if (totalItemsElem) totalItemsElem.innerText = `${totalQty} unit${totalQty > 1 ? 's' : ''}`;
    if (grandTotalElem) grandTotalElem.innerText = `$${grandTotal.toFixed(2)}`;
}

function buildStockBadge(stock) {
    const badge = document.createElement('span');
    const icon = document.createElement('i');
    if (stock > 10) {
        badge.className = 'badge bg-success-subtle text-success border border-success stock-pill stock-badge';
        icon.className = 'bi bi-check-circle me-1';
        badge.appendChild(icon);
        badge.appendChild(document.createTextNode(`${stock} in stock`));
    } else if (stock > 0) {
        badge.className = 'badge bg-warning-subtle text-warning-emphasis border border-warning stock-pill stock-badge';
        icon.className = 'bi bi-exclamation-triangle me-1';
        badge.appendChild(icon);
        badge.appendChild(document.createTextNode(`${stock} low stock`));
    } else {
        badge.className = 'badge bg-danger-subtle text-danger border border-danger stock-pill stock-badge';
        icon.className = 'bi bi-x-circle me-1';
        badge.appendChild(icon);
        badge.appendChild(document.createTextNode('Out of stock'));
    }
    return badge;
}

function updateProductRowStock(productId, delta) {
    const row = document.getElementById(`product-row-${productId}`);
    if (!row) return;
    const currentStock = parseInt(row.dataset.stock || '0', 10);
    const nextStock = Math.max(0, currentStock + delta);
    row.dataset.stock = String(nextStock);

    const existingBadge = row.querySelector('.stock-badge');
    if (existingBadge) {
        existingBadge.replaceWith(buildStockBadge(nextStock));
    }

    const addBtn = row.querySelector('.add-product-btn');
    if (addBtn) {
        addBtn.dataset.stock = String(nextStock);
        if (nextStock > 0) {
            addBtn.disabled = false;
            addBtn.className = 'btn btn-sm btn-outline-primary px-3 add-product-btn';
            addBtn.replaceChildren();
            const plusIcon = document.createElement('i');
            plusIcon.className = 'bi bi-plus-lg me-1';
            addBtn.appendChild(plusIcon);
            addBtn.appendChild(document.createTextNode('Add'));
        } else {
            addBtn.disabled = true;
            addBtn.className = 'btn btn-sm btn-secondary px-3 add-product-btn';
            addBtn.textContent = 'Unavailable';
        }
    }

    applyProductFilters();
}

function buildStatusBadge(status) {
    const badge = document.createElement('span');
    const icon = document.createElement('i');
    if (status === 'PENDING') {
        badge.className = 'badge badge-pending px-2 py-1 order-status-badge';
        icon.className = 'bi bi-hourglass-split me-1';
    } else if (status === 'APPROVED') {
        badge.className = 'badge bg-success-subtle text-success border border-success px-2 py-1 fw-bold order-status-badge';
        icon.className = 'bi bi-check-circle-fill me-1';
    } else if (status === 'REJECTED') {
        badge.className = 'badge bg-danger-subtle text-danger border border-danger px-2 py-1 fw-bold order-status-badge';
        icon.className = 'bi bi-x-circle-fill me-1';
    } else {
        badge.className = 'badge badge-cancelled px-2 py-1 order-status-badge';
        icon.className = 'bi bi-x-circle me-1';
    }
    badge.appendChild(icon);
    badge.appendChild(document.createTextNode(status));
    return badge;
}

function buildOrderElement(orderData) {
    const card = document.createElement('div');
    card.className = 'list-group-item p-3 order-card';
    card.dataset.orderId = String(orderData.id);
    card.dataset.status = orderData.status;

    const topRow = document.createElement('div');
    topRow.className = 'd-flex justify-content-between align-items-center mb-2';
    const titleWrap = document.createElement('div');
    const titleSpan = document.createElement('span');
    titleSpan.className = 'fw-bold text-dark fs-6';
    titleSpan.textContent = `Order #${orderData.id}`;
    const timeSmall = document.createElement('small');
    timeSmall.className = 'text-muted ms-1';
    timeSmall.textContent = '(Just now)';
    titleWrap.appendChild(titleSpan);
    titleWrap.appendChild(timeSmall);
    topRow.appendChild(titleWrap);
    topRow.appendChild(buildStatusBadge(orderData.status));

    const metaRow = document.createElement('div');
    metaRow.className = 'small text-muted mb-2';
    metaRow.appendChild(document.createTextNode('Customer: '));
    const custStrong = document.createElement('strong');
    custStrong.textContent = orderData.customer_name;
    metaRow.appendChild(custStrong);
    metaRow.appendChild(document.createTextNode(' • Total: '));
    const totalStrong = document.createElement('strong');
    totalStrong.className = 'text-dark';
    totalStrong.textContent = `$${Number(orderData.total_amount).toFixed(2)}`;
    metaRow.appendChild(totalStrong);

    const itemsBox = document.createElement('div');
    itemsBox.className = 'bg-light p-2 rounded-2 mb-2 small border';
    (orderData.items || []).forEach(item => {
        const lineDiv = document.createElement('div');
        lineDiv.className = 'd-flex justify-content-between py-0.5';
        const leftSpan = document.createElement('span');
        leftSpan.textContent = `• ${item.quantity}x ${item.product_name}`;
        const rightSpan = document.createElement('span');
        rightSpan.className = 'text-muted';
        rightSpan.textContent = `$${Number(item.line_total).toFixed(2)}`;
        lineDiv.appendChild(leftSpan);
        lineDiv.appendChild(rightSpan);
        itemsBox.appendChild(lineDiv);
    });

    card.appendChild(topRow);
    card.appendChild(metaRow);
    card.appendChild(itemsBox);

    if (orderData.status === 'PENDING') {
        const actionsDiv = document.createElement('div');
        if (isStaff) {
            actionsDiv.className = 'd-flex gap-2 order-actions';
            const approveBtn = document.createElement('button');
            approveBtn.type = 'button';
            approveBtn.className = 'btn btn-sm btn-success flex-fill';
            approveBtn.dataset.orderId = String(orderData.id);
            const appIcon = document.createElement('i');
            appIcon.className = 'bi bi-check-lg me-1';
            approveBtn.appendChild(appIcon);
            approveBtn.appendChild(document.createTextNode('Approve Order'));
            approveBtn.addEventListener('click', () => approveOrder(orderData.id));

            const rejectBtn = document.createElement('button');
            rejectBtn.type = 'button';
            rejectBtn.className = 'btn btn-sm btn-danger flex-fill';
            rejectBtn.dataset.orderId = String(orderData.id);
            const rejIcon = document.createElement('i');
            rejIcon.className = 'bi bi-x-lg me-1';
            rejectBtn.appendChild(rejIcon);
            rejectBtn.appendChild(document.createTextNode('Reject & Release'));
            rejectBtn.addEventListener('click', () => rejectOrder(orderData.id));

            actionsDiv.appendChild(approveBtn);
            actionsDiv.appendChild(rejectBtn);
        } else {
            actionsDiv.className = 'order-actions';
            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.className = 'btn btn-sm btn-outline-danger w-100';
            cancelBtn.dataset.orderId = String(orderData.id);
            const canIcon = document.createElement('i');
            canIcon.className = 'bi bi-arrow-counterclockwise me-1';
            cancelBtn.appendChild(canIcon);
            cancelBtn.appendChild(document.createTextNode('Cancel & Release Stock'));
            cancelBtn.addEventListener('click', () => cancelOrder(orderData.id));
            actionsDiv.appendChild(cancelBtn);
        }
        card.appendChild(actionsDiv);
    }

    return card;
}

function updateOrderCardStatus(orderId, newStatus) {
    const card = document.querySelector(`.order-card[data-order-id="${orderId}"]`);
    if (!card) return;
    card.dataset.status = newStatus;

    const badge = card.querySelector('.order-status-badge');
    if (badge) {
        badge.replaceWith(buildStatusBadge(newStatus));
    }
    const actions = card.querySelector('.order-actions');
    if (actions && newStatus !== 'PENDING') {
        actions.remove();
    }
    filterOrdersByStatus(activeOrderStatusFilter);
}

async function submitMultiProductOrder() {
    if (!isUserAuthenticated) {
        showAlert('Please <a href="/api-auth/login/?next=/shop/" class="alert-link">Log in</a> to place your order.', 'warning', true);
        return;
    }

    if (cart.size === 0) {
        showAlert('Please select at least one product to reserve.', 'warning');
        return;
    }

    const customerNameElem = document.getElementById('customerName');
    const customerName = customerNameElem ? customerNameElem.value.trim() : '';

    const itemsArray = [];
    cart.forEach(item => {
        itemsArray.push({
            product_id: item.id,
            quantity: item.quantity,
        });
    });

    const submitBtn = document.getElementById('submitOrderBtn');
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Reserving Stock...';

    try {
        const idempotencyKey = getOrCreateIdempotencyKey();
        const { ok, status, data } = await apiPost(
            '/api/orders/',
            {
                customer_name: customerName,
                items: itemsArray,
            },
            { 'Idempotency-Key': idempotencyKey }
        );
        if (ok) {
            if (status === 201) {
                itemsArray.forEach(item => updateProductRowStock(item.product_id, -item.quantity));
                const listGroup = document.getElementById('ordersListGroup');
                const emptyNotice = document.getElementById('emptyOrdersNotice');
                if (emptyNotice) emptyNotice.remove();
                if (listGroup && !document.querySelector(`.order-card[data-order-id="${data.id}"]`)) {
                    listGroup.prepend(buildOrderElement(data));
                }
                filterOrdersByStatus(activeOrderStatusFilter);
            }
            clearCart();
            showAlert(`Reservation confirmed! Order #${data.id} created successfully with reserved stock.`, 'success');
        } else {
            showAlert(`Reservation Failed: ${formatApiError(data)}`, 'danger');
        }
    } catch (err) {
        showAlert(`Network error: ${err.message}`, 'danger');
    } finally {
        submitBtn.disabled = false;
        submitBtn.innerHTML = '<i class="bi bi-lock me-1"></i>Reserve Stock & Place Order';
    }
}

async function performOrderAction(orderId, actionPath, confirmMessage, successMessage, successType, failurePrefix) {
    if (!confirm(confirmMessage)) return;
    try {
        const { ok, data } = await apiPost(`/api/orders/${orderId}/${actionPath}/`);
        if (ok) {
            if (actionPath === 'reject' || actionPath === 'cancel') {
                (data.items || []).forEach(item => updateProductRowStock(item.product_id, item.quantity));
            }
            updateOrderCardStatus(orderId, data.status);
            showAlert(successMessage, successType);
        } else {
            showAlert(`${failurePrefix}: ${formatApiError(data)}`, 'danger');
        }
    } catch (err) {
        showAlert(`Network error: ${err.message}`, 'danger');
    }
}

function approveOrder(orderId) {
    return performOrderAction(
        orderId,
        'approve',
        `Are you sure you want to APPROVE Order #${orderId}?`,
        `Order #${orderId} has been APPROVED successfully!`,
        'success',
        'Approval Failed'
    );
}

function rejectOrder(orderId) {
    return performOrderAction(
        orderId,
        'reject',
        `Are you sure you want to REJECT Order #${orderId} and release reserved stock back to inventory?`,
        `Order #${orderId} was REJECTED. Reserved stock has been restored to catalog.`,
        'info',
        'Rejection Failed'
    );
}

function cancelOrder(orderId) {
    return performOrderAction(
        orderId,
        'cancel',
        `Are you sure you want to cancel Order #${orderId} and release the reserved stock back to inventory?`,
        `Order #${orderId} was cancelled. Reserved stock has been restored to catalog.`,
        'info',
        'Cancellation Failed'
    );
}

function applyProductFilters() {
    const tbody = document.getElementById('productTableBody');
    if (!tbody) return;

    const searchInput = document.getElementById('productSearch');
    const stockFilter = document.getElementById('stockFilter');
    const sortSelect = document.getElementById('productSort');
    const countBadge = document.getElementById('visibleProductCount');
    const noMatchRow = document.getElementById('noFilterMatchRow');

    const query = (searchInput ? searchInput.value : '').trim().toLowerCase();
    const stockMode = stockFilter ? stockFilter.value : 'all';
    const sortMode = sortSelect ? sortSelect.value : 'default';

    const rows = Array.from(tbody.querySelectorAll('tr[data-product-id]'));

    rows.sort((a, b) => {
        if (sortMode === 'price_asc') {
            return parseFloat(a.dataset.price) - parseFloat(b.dataset.price);
        }
        if (sortMode === 'price_desc') {
            return parseFloat(b.dataset.price) - parseFloat(a.dataset.price);
        }
        if (sortMode === 'stock_desc') {
            return parseInt(b.dataset.stock, 10) - parseInt(a.dataset.stock, 10);
        }
        if (sortMode === 'name_asc') {
            return (a.dataset.name || '').localeCompare(b.dataset.name || '');
        }
        return parseInt(a.dataset.index || '0', 10) - parseInt(b.dataset.index || '0', 10);
    });

    let visibleCount = 0;
    rows.forEach(row => {
        tbody.appendChild(row);
        const name = row.dataset.name || '';
        const sku = row.dataset.sku || '';
        const desc = row.dataset.description || '';
        const stock = parseInt(row.dataset.stock || '0', 10);

        const matchesQuery = !query || name.includes(query) || sku.includes(query) || desc.includes(query);
        let matchesStock = true;
        if (stockMode === 'in_stock') matchesStock = stock > 10;
        else if (stockMode === 'low_stock') matchesStock = stock > 0 && stock <= 10;
        else if (stockMode === 'out_of_stock') matchesStock = stock === 0;

        if (matchesQuery && matchesStock) {
            row.classList.remove('d-none');
            visibleCount += 1;
        } else {
            row.classList.add('d-none');
        }
    });

    if (noMatchRow) {
        tbody.appendChild(noMatchRow);
        if (rows.length > 0 && visibleCount === 0) {
            noMatchRow.classList.remove('d-none');
        } else {
            noMatchRow.classList.add('d-none');
        }
    }

    if (countBadge) {
        countBadge.textContent = `${visibleCount} Item${visibleCount === 1 ? '' : 's'}`;
    }
}

function filterOrdersByStatus(status) {
    activeOrderStatusFilter = status;
    const pills = document.querySelectorAll('#orderStatusFilters .order-filter-pill');
    pills.forEach(pill => {
        if (pill.dataset.status === status) {
            pill.classList.add('active');
        } else {
            pill.classList.remove('active');
        }
    });

    const cards = document.querySelectorAll('#ordersListGroup .order-card');
    cards.forEach(card => {
        if (status === 'ALL' || card.dataset.status === status) {
            card.classList.remove('d-none');
        } else {
            card.classList.add('d-none');
        }
    });
}

document.addEventListener('DOMContentLoaded', () => {
    const searchInput = document.getElementById('productSearch');
    const stockFilter = document.getElementById('stockFilter');
    const productSort = document.getElementById('productSort');
    if (searchInput) searchInput.addEventListener('input', applyProductFilters);
    if (stockFilter) stockFilter.addEventListener('change', applyProductFilters);
    if (productSort) productSort.addEventListener('change', applyProductFilters);

    document.querySelectorAll('#orderStatusFilters .order-filter-pill').forEach(pill => {
        pill.addEventListener('click', () => filterOrdersByStatus(pill.dataset.status));
    });
});
