const isUserAuthenticated = document.body.dataset.authenticated === 'true';
const cart = new Map();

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

async function apiPost(url, payload = null) {
    const csrftoken = getCookie('csrftoken');
    const headers = { 'Content-Type': 'application/json' };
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
    renderCart();
}

function removeFromCart(id) {
    cart.delete(id);
    renderCart();
}

function clearCart() {
    cart.clear();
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
        const { ok, data } = await apiPost('/api/orders/', {
            customer_name: customerName,
            items: itemsArray,
        });
        if (ok) {
            clearCart();
            showAlert(`Reservation confirmed! Order #${data.id} created successfully with reserved stock.`, 'success');
            setTimeout(() => location.reload(), 1000);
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
            showAlert(successMessage, successType);
            setTimeout(() => location.reload(), 900);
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
