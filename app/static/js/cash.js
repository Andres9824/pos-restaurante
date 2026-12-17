// Cash.js - Gestión y Arqueo de Caja, Ventas de Turno y Detalle de Comandas
const Cash = {
    current: null,
    currentViewingOrder: null,
    currentViewingShift: null,

    async init() {
        await this.loadStatus();
        await this.loadHistory();

        // Soporte de Enter para confirmar apertura y movimientos de caja
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                const openCash = document.getElementById('modalOpenCash');
                if (openCash && !openCash.classList.contains('hidden')) {
                    e.preventDefault();
                    this.submitOpenCash();
                    return;
                }

                const cashMov = document.getElementById('modalCashMovement');
                if (cashMov && !cashMov.classList.contains('hidden')) {
                    e.preventDefault();
                    this.submitMovement();
                    return;
                }

                const closeCash = document.getElementById('modalCloseShift');
                if (closeCash && !closeCash.classList.contains('hidden')) {
                    e.preventDefault();
                    this.submitCloseShift();
                    return;
                }
            }
        });
    },

    async refresh() {
        await this.loadStatus();
        if (typeof App !== 'undefined' && App.currentUser && App.currentUser.role === 'CASHIER') {
            const histSec = document.getElementById('cashHistorySection');
            if (histSec) histSec.classList.add('hidden');
        } else {
            await this.loadHistory();
        }
    },

    async loadStatus() {
        try {
            const res = await fetch('/api/cash/current');
            const data = await res.json();
            this.current = data;

            const openBox = document.getElementById('cashOpenSection');
            const closedBox = document.getElementById('cashClosedSection');

            if (!data.is_open) {
                if (openBox) openBox.classList.add('hidden');
                if (closedBox) closedBox.classList.remove('hidden');
                return;
            }

            if (openBox) openBox.classList.remove('hidden');
            if (closedBox) closedBox.classList.add('hidden');

            const info = data.data;
            const reg = info.register;
            const curr = App.getCurrency();

            // 1. Datos Generales del Turno
            if (document.getElementById('cashShiftBadge')) {
                document.getElementById('cashShiftBadge').innerText = `Turno #${reg.id}`;
            }
            if (document.getElementById('cashOpenedAt')) {
                document.getElementById('cashOpenedAt').innerText = `Apertura: ${new Date(reg.opened_at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}`;
            }

            // 2. Tarjetas Individuales de Ventas y Facturación del Turno
            const totalSales = parseFloat(info.total_sales_amount || 0.0);
            const totalCount = parseInt(info.total_sales_count || 0);
            const cashSales = parseFloat((info.totals_by_method && info.totals_by_method.EFECTIVO) || 0.0);
            const cardSales = parseFloat((info.totals_by_method && info.totals_by_method.TARJETA) || 0.0);
            const transfSales = parseFloat((info.totals_by_method && info.totals_by_method.TRANSFERENCIA) || 0.0);

            if (document.getElementById('cashTotalSalesAmount')) {
                document.getElementById('cashTotalSalesAmount').innerText = `${curr}${totalSales.toFixed(2)}`;
            }
            if (document.getElementById('cashTotalSalesCount')) {
                document.getElementById('cashTotalSalesCount').innerText = `${totalCount} ${totalCount === 1 ? 'pedido emitido' : 'pedidos emitidos'}`;
            }
            if (document.getElementById('cashSalesCash')) {
                document.getElementById('cashSalesCash').innerText = `${curr}${cashSales.toFixed(2)}`;
            }
            if (document.getElementById('cashSalesCard')) {
                document.getElementById('cashSalesCard').innerText = `${curr}${cardSales.toFixed(2)}`;
            }
            if (document.getElementById('cashSalesTransf')) {
                document.getElementById('cashSalesTransf').innerText = `${curr}${transfSales.toFixed(2)}`;
            }

            // 3. Arqueo y Dinero Físico Esperado en Gaveta
            const initialAmt = parseFloat(reg.initial_amount || 0.0);
            const totalIngresos = parseFloat(info.total_ingresos || 0.0);
            const totalEgresos = parseFloat(info.total_egresos || 0.0);
            const expectedCash = parseFloat(info.expected_cash || 0.0);

            if (document.getElementById('cashExpectedTotal')) {
                document.getElementById('cashExpectedTotal').innerText = `${curr}${expectedCash.toFixed(2)}`;
            }
            if (document.getElementById('cashInitialAmount')) {
                document.getElementById('cashInitialAmount').innerText = `${curr}${initialAmt.toFixed(2)}`;
            }
            if (document.getElementById('cashGavetaSalesCash')) {
                document.getElementById('cashGavetaSalesCash').innerText = `+${curr}${cashSales.toFixed(2)}`;
            }
            if (document.getElementById('cashGavetaIngresos')) {
                document.getElementById('cashGavetaIngresos').innerText = `+${curr}${totalIngresos.toFixed(2)}`;
            }
            if (document.getElementById('cashGavetaEgresos')) {
                document.getElementById('cashGavetaEgresos').innerText = `-${curr}${totalEgresos.toFixed(2)}`;
            }

            // Renderizar ventas del turno actual
            this.renderShiftOrders(info.orders || []);

            // Renderizar movimientos del turno
            this.renderMovements(info.movements || []);

            if (window.lucide) lucide.createIcons();
        } catch (err) {
            console.error('Error cargando estado de caja:', err);
        }
    },

    renderShiftOrders(orders) {
        const container = document.getElementById('cashOrdersTableBody');
        const badge = document.getElementById('cashOrdersCountBadge');
        if (!container) return;

        if (badge) badge.innerText = `${orders.length} pedidos emitidos`;

        if (orders.length === 0) {
            container.innerHTML = `
                <tr>
                    <td colspan="8" class="text-center py-8 text-stone-400 text-xs">
                        <i data-lucide="receipt" class="w-8 h-8 mx-auto mb-1.5 opacity-30"></i>
                        Aún no se han registrado ventas en este turno de caja.
                    </td>
                </tr>
            `;
            return;
        }

        const curr = App.getCurrency();

        container.innerHTML = orders.map(o => {
            let typeBadge = '';
            if (o.order_type === 'LOCAL') {
                typeBadge = `<span class="px-2 py-0.5 rounded-md font-bold text-[10.5px] bg-amber-100 text-amber-900 border border-amber-200">Mesa ${o.table_number || 'S/N'}</span>`;
            } else if (o.order_type === 'DELIVERY') {
                typeBadge = `<span class="px-2 py-0.5 rounded-md font-bold text-[10.5px] bg-blue-100 text-blue-900 border border-blue-200">A Domicilio 🛵</span>`;
            } else {
                typeBadge = `<span class="px-2 py-0.5 rounded-md font-bold text-[10.5px] bg-stone-100 text-stone-800 border border-stone-200">Para Llevar</span>`;
            }

            const timeStr = App.formatTime(o.created_at);
            const summary = o.items_summary || `${o.items_count || 1} producto(s)`;

            const isDelivery = o.order_type === 'DELIVERY';
            const hasDeliveryInfo = Boolean(o.customer_address || o.customer_reference);
            const isFactura = (o.invoice_type || '').toUpperCase() === 'FACTURA';
            const custDisplay = (o.customer_name && o.customer_name !== 'CONSUMIDOR FINAL') 
                ? o.customer_name 
                : (isDelivery ? 'Cliente A Domicilio' : 'Consumidor Final');

            const invoiceBadge = isFactura 
                ? '<span class="text-[9px] font-black bg-blue-100 text-blue-950 px-1.5 py-0.2 rounded border border-blue-200">FACTURA</span>' 
                : '<span class="text-[9px] font-bold bg-stone-100 text-stone-600 px-1.5 py-0.2 rounded">C. FINAL</span>';

            const safeCustDisplay = App.escapeHtml(custDisplay);
            const safePhone = App.escapeHtml(o.customer_phone || '');
            const safeAddr = App.escapeHtml(o.customer_address || '');
            const safeRef = App.escapeHtml(o.customer_reference || '');
            const safeSummary = App.escapeHtml(summary || '');

            const customerHtml = `
                <div class="space-y-0.5">
                    <div class="flex items-center gap-1.5 flex-wrap">
                        <span class="font-extrabold text-stone-900">${safeCustDisplay}</span>
                        ${invoiceBadge}
                    </div>
                    ${o.customer_phone ? `<div class="text-[10.5px] text-stone-500 font-mono font-bold">📞 ${safePhone}</div>` : ''}
                    ${(isDelivery || hasDeliveryInfo) && o.customer_address ? `
                        <div class="text-[11px] text-blue-950 font-medium leading-tight max-w-xs bg-blue-50/70 p-1.5 rounded-lg border border-blue-200/60 mt-0.5">
                            📍 <span class="font-bold">${safeAddr}</span>
                            ${o.customer_reference ? `<span class="block text-[10px] text-blue-800 font-normal italic mt-0.5">Ref: ${safeRef}</span>` : ''}
                        </div>
                    ` : ''}
                </div>
            `;

            return `
                <tr class="border-b border-stone-100/80 zebra-row text-xs transition">
                    <td class="py-3 px-4 font-black font-mono text-stone-900">#${o.order_number || o.id}</td>
                    <td class="py-3 px-4 text-stone-500 font-mono">${timeStr}</td>
                    <td class="py-3 px-4">${typeBadge}</td>
                    <td class="py-3 px-4">${customerHtml}</td>
                    <td class="py-3 px-4 text-stone-600 max-w-xs truncate" title="${safeSummary}">${safeSummary}</td>
                    <td class="py-3 px-4 font-mono font-bold text-stone-700">${o.payment_method}</td>
                    <td class="py-3 px-4 font-black font-mono text-emerald-700">${curr}${parseFloat(o.total).toFixed(2)}</td>
                    <td class="py-3 px-4 text-right space-x-1.5">
                        <button onclick="Cash.showOrderDetail(${o.id})" class="px-2.5 py-1 bg-stone-100 hover:bg-stone-200 text-stone-800 rounded-lg text-xs font-bold transition shadow-2xs">
                            👁️ Ver Detalle
                        </button>
                        <button onclick="Cash.deleteOrder(${o.id})" class="px-2 py-1 bg-red-50 hover:bg-red-100 text-red-600 rounded-lg text-xs font-bold transition shadow-2xs" title="Anular comanda">
                            🗑️
                        </button>
                    </td>
                </tr>
            `;
        }).join('');
    },

    renderMovements(movements) {
        const movContainer = document.getElementById('cashMovementsTableBody');
        if (!movContainer) return;

        const curr = App.getCurrency();

        if (movements.length === 0) {
            movContainer.innerHTML = `<tr><td colspan="5" class="text-center py-6 text-stone-400 text-xs">No hay retiros ni ingresos adicionales registrados en este turno.</td></tr>`;
            return;
        }

        movContainer.innerHTML = movements.map(m => `
            <tr class="border-b border-stone-100/80 zebra-row text-xs transition">
                <td class="py-2.5 px-4">
                    <span class="px-2 py-0.5 rounded-full font-bold text-[10.5px] ${m.type === 'INGRESO' ? 'bg-emerald-100 text-emerald-800' : 'bg-red-100 text-red-800'}">
                        ${m.type}
                    </span>
                </td>
                <td class="py-2.5 px-4 font-semibold text-stone-800">${App.escapeHtml(m.reason)}</td>
                <td class="py-2.5 px-4 text-stone-500 font-mono">${App.formatTime(m.created_at)}</td>
                <td class="py-2.5 px-4 font-bold font-mono ${m.type === 'INGRESO' ? 'text-emerald-600' : 'text-red-600'}">
                    ${m.type === 'INGRESO' ? '+' : '-'}${curr}${parseFloat(m.amount).toFixed(2)}
                </td>
                <td class="py-2.5 px-4 text-right">
                    <button onclick="Cash.deleteMovement(${m.id})" class="px-2 py-1 bg-red-50 hover:bg-red-100 text-red-600 rounded-lg text-xs font-bold transition">
                        🗑️ Eliminar
                    </button>
                </td>
            </tr>
        `).join('');
    },

    async loadHistory() {
        if (typeof App !== 'undefined' && App.currentUser && App.currentUser.role === 'CASHIER') {
            const histSec = document.getElementById('cashHistorySection');
            if (histSec) histSec.classList.add('hidden');
            return;
        }
        try {
            const res = await fetch('/api/cash/history');
            const list = await res.json();
            const container = document.getElementById('cashHistoryTableBody');
            if (!container) return;

            const curr = App.getCurrency();

            if (list.length === 0) {
                container.innerHTML = `<tr><td colspan="8" class="text-center py-8 text-stone-400 text-xs">No hay turnos de caja cerrados anteriormente.</td></tr>`;
                return;
            }

            container.innerHTML = list.map(c => {
                const diff = parseFloat(c.difference || 0);
                let diffBadge = '';
                if (diff === 0) {
                    diffBadge = `<span class="text-emerald-600 font-bold font-mono">Cuadrado ($0.00)</span>`;
                } else if (diff > 0) {
                    diffBadge = `<span class="text-blue-600 font-bold font-mono">+${curr}${diff.toFixed(2)} (Sobrante)</span>`;
                } else {
                    diffBadge = `<span class="text-red-600 font-bold font-mono">-${curr}${Math.abs(diff).toFixed(2)} (Faltante)</span>`;
                }

                return `
                    <tr class="border-b border-stone-100 hover:bg-amber-50/50 text-xs transition cursor-pointer" onclick="Cash.showShiftDetail(${c.id})">
                        <td class="py-3 px-4 font-black text-stone-900 font-mono">#${c.id}</td>
                        <td class="py-3 px-4 text-stone-600">${App.formatDateTime(c.opened_at)}</td>
                        <td class="py-3 px-4 text-stone-600">${c.closed_at ? App.formatTime(c.closed_at) : 'En curso'}</td>
                        <td class="py-3 px-4 font-mono font-medium">${curr}${parseFloat(c.initial_amount).toFixed(2)}</td>
                        <td class="py-3 px-4 font-mono font-black text-emerald-700">${curr}${parseFloat(c.total_sales || 0).toFixed(2)} (${c.total_orders || 0} ventas)</td>
                        <td class="py-3 px-4 font-mono font-semibold">${curr}${parseFloat(c.final_cash_amount || 0).toFixed(2)}</td>
                        <td class="py-3 px-4">${diffBadge}</td>
                        <td class="py-3 px-4 text-right space-x-1 whitespace-nowrap">
                            <button onclick="event.stopPropagation(); Cash.showShiftDetail(${c.id})" class="px-2.5 py-1 bg-amber-50 hover:bg-amber-100 text-amber-950 border border-amber-200 rounded-lg text-xs font-black shadow-2xs transition">
                                👁️ Ver Cierre
                            </button>
                            <button onclick="event.stopPropagation(); Cash.deleteShift(${c.id})" class="px-2 py-1 bg-red-50 hover:bg-red-100 text-red-600 border border-red-200 rounded-lg text-xs font-bold transition shadow-2xs" title="Eliminar este arqueo de prueba">
                                🗑️
                            </button>
                        </td>
                    </tr>
                `;
            }).join('');
        } catch (e) {
            console.error('Error cargando historial de caja:', e);
        }
    },

    // --- MODAL: DETALLE EXACTO DE UNA COMANDA / VENTA ---
    async showOrderDetail(orderId) {
        try {
            const res = await fetch(`/api/pos/orders/${orderId}`);
            if (!res.ok) throw new Error('No se pudo obtener el detalle del pedido');
            const order = await res.json();
            this.currentViewingOrder = order;

            const curr = App.getCurrency();

            document.getElementById('detailOrderNumber').innerText = `#${order.order_number || order.id}`;
            const statusMap = { PENDING: 'Pendiente', KITCHEN: 'En Cocina', READY: 'Listo', DELIVERED: 'Entregado', COMPLETED: 'Cobrado', CANCELLED: 'Anulado' };
            document.getElementById('detailOrderStatusBadge').innerText = statusMap[order.status] || order.status;
            document.getElementById('detailOrderDate').innerText = App.formatDateTime(order.created_at);
            
            let typeDesc = order.order_type === 'LOCAL' ? `Mesa ${order.table_number || 'S/N'}` : (order.order_type === 'DELIVERY' ? 'A Domicilio 🛵' : 'Para Llevar');
            document.getElementById('detailOrderType').innerText = typeDesc;
            document.getElementById('detailCustomerName').innerText = order.customer_name || 'Consumidor Final';
            document.getElementById('detailCustomerPhone').innerText = order.customer_phone || 'Sin registrar';
            document.getElementById('detailOrderPayment').innerText = order.payment_method;

            const isFactura = (order.invoice_type || '').toUpperCase() === 'FACTURA';
            const badgeEl = document.getElementById('detailInvoiceTypeBadge');
            if (badgeEl) {
                badgeEl.innerText = isFactura ? 'FACTURA' : 'C. FINAL';
                badgeEl.className = isFactura 
                    ? 'font-black text-[10.5px] bg-blue-100 text-blue-950 border border-blue-200 px-2 py-0.5 rounded-md inline-block'
                    : 'font-bold text-[10.5px] bg-stone-100 text-stone-700 border border-stone-200 px-2 py-0.5 rounded-md inline-block';
            }

            const deliveryBox = document.getElementById('detailDeliveryBox');
            if (order.order_type === 'DELIVERY' || order.customer_address || order.customer_reference) {
                if (deliveryBox) {
                    deliveryBox.classList.remove('hidden');
                    const addrEl = document.getElementById('detailDeliveryAddress');
                    if (addrEl) addrEl.innerText = order.customer_address || 'Sin dirección registrada';
                    const refEl = document.getElementById('detailDeliveryReference');
                    if (refEl) refEl.innerText = order.customer_reference || 'Sin referencia registrada';
                }
            } else {
                if (deliveryBox) deliveryBox.classList.add('hidden');
            }

            // Tabla de items
            const itemsContainer = document.getElementById('detailOrderItemsTableBody');
            itemsContainer.innerHTML = order.items.map(it => {
                const comboInfo = it.flavor_details ? `<span class="block text-[11px] text-amber-800 font-bold bg-amber-50 px-1.5 py-0.5 rounded mt-0.5">${it.flavor_details}</span>` : '';
                const notesInfo = it.notes ? `<span class="block text-[10px] text-stone-400 italic">Nota: ${it.notes}</span>` : '';
                const modsInfo = it.modifiers && it.modifiers.length > 0 
                    ? it.modifiers.map(m => `<span class="inline-block bg-stone-100 text-stone-800 font-bold text-[10px] px-1.5 py-0.2 rounded mr-1">+ ${m.name} (${curr}${parseFloat(m.price).toFixed(2)})</span>`).join('')
                    : '<span class="text-stone-400">Sin extras</span>';

                return `
                    <tr class="border-b border-stone-100 text-xs">
                        <td class="py-2.5 px-3 font-black text-stone-900 font-mono text-center">${it.quantity}</td>
                        <td class="py-2.5 px-3">
                            <span class="font-extrabold text-stone-900">${it.product_name}</span>
                            <span class="text-stone-500 font-semibold text-[11px]">(${it.variant_name || 'Estándar'})</span>
                            ${comboInfo}
                            ${notesInfo}
                        </td>
                        <td class="py-2.5 px-3">${modsInfo}</td>
                        <td class="py-2.5 px-3 text-right font-mono text-stone-600">${curr}${parseFloat(it.unit_price).toFixed(2)}</td>
                        <td class="py-2.5 px-3 text-right font-mono font-black text-stone-900">${curr}${parseFloat(it.total_price).toFixed(2)}</td>
                    </tr>
                `;
            }).join('');

            document.getElementById('detailOrderSubtotal').innerText = `${curr}${parseFloat(order.subtotal).toFixed(2)}`;
            document.getElementById('detailOrderTotal').innerText = `${curr}${parseFloat(order.total).toFixed(2)}`;

            const discRow = document.getElementById('detailOrderDiscountRow');
            if (order.discount > 0) {
                discRow.classList.remove('hidden');
                document.getElementById('detailOrderDiscount').innerText = `-${curr}${parseFloat(order.discount).toFixed(2)}`;
            } else {
                discRow.classList.add('hidden');
            }

            const delRow = document.getElementById('detailOrderDeliveryRow');
            if (order.delivery_fee > 0) {
                delRow.classList.remove('hidden');
                document.getElementById('detailOrderDelivery').innerText = `+${curr}${parseFloat(order.delivery_fee).toFixed(2)}`;
            } else {
                delRow.classList.add('hidden');
            }

            document.getElementById('orderDetailModal').classList.remove('hidden');
            if (window.lucide) lucide.createIcons();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    closeOrderDetailModal() {
        document.getElementById('orderDetailModal')?.classList.add('hidden');
        this.currentViewingOrder = null;
    },

    // --- MODAL: DETALLE DE CIERRE DE CAJA ANTERIOR ---
    async showShiftDetail(registerId) {
        try {
            const res = await fetch(`/api/cash/registers/${registerId}/details`);
            if (!res.ok) throw new Error('No se pudo obtener el detalle del turno');
            const data = await res.json();
            this.currentViewingShift = data;

            const reg = data.register;
            const curr = App.getCurrency();

            document.getElementById('shiftDetailNumber').innerText = `#${reg.id}`;
            document.getElementById('shiftDetailDates').innerText = `Apertura: ${App.formatDateTime(reg.opened_at)} | Cierre: ${reg.closed_at ? App.formatDateTime(reg.closed_at) : 'En curso'}`;

            document.getElementById('shiftDetailInitial').innerText = `${curr}${parseFloat(reg.initial_amount || 0).toFixed(2)}`;
            
            let cashSales = 0;
            let cardSales = 0;
            let transfSales = 0;
            let totalSales = 0;
            data.sales_by_method.forEach(s => {
                const amt = parseFloat(s.total_amount || 0);
                if (s.payment_method === 'EFECTIVO') cashSales += amt;
                else if (s.payment_method === 'TARJETA') cardSales += amt;
                else if (s.payment_method === 'TRANSFERENCIA') transfSales += amt;
                else cashSales += amt; // Otros / Mixto
                totalSales += amt;
            });

            if (document.getElementById('shiftDetailTotalSales')) document.getElementById('shiftDetailTotalSales').innerText = `${curr}${totalSales.toFixed(2)}`;
            if (document.getElementById('shiftDetailCashSales')) document.getElementById('shiftDetailCashSales').innerText = `${curr}${cashSales.toFixed(2)}`;
            if (document.getElementById('shiftDetailCardSales')) document.getElementById('shiftDetailCardSales').innerText = `${curr}${cardSales.toFixed(2)}`;
            if (document.getElementById('shiftDetailTransfSales')) document.getElementById('shiftDetailTransfSales').innerText = `${curr}${transfSales.toFixed(2)}`;

            let totalIngresos = 0;
            let totalEgresos = 0;
            const movements = data.movements || [];
            movements.forEach(m => {
                const amt = parseFloat(m.amount || 0);
                if (m.type === 'INGRESO') totalIngresos += amt;
                else if (m.type === 'EGRESO') totalEgresos += amt;
            });

            const ingresosEl = document.getElementById('shiftDetailIngresos');
            const egresosEl = document.getElementById('shiftDetailEgresos');
            if (ingresosEl) ingresosEl.innerText = `+${curr}${totalIngresos.toFixed(2)}`;
            if (egresosEl) egresosEl.innerText = `-${curr}${totalEgresos.toFixed(2)}`;

            document.getElementById('shiftDetailExpected').innerText = `${curr}${parseFloat(reg.expected_cash_amount || 0).toFixed(2)}`;
            document.getElementById('shiftDetailCounted').innerText = `${curr}${parseFloat(reg.final_cash_amount || 0).toFixed(2)}`;

            const diff = parseFloat(reg.difference || 0);
            const diffEl = document.getElementById('shiftDetailDifference');
            if (diff === 0) {
                diffEl.innerText = `$0.00 (Cuadrado)`;
                diffEl.className = 'font-black text-emerald-600 text-sm';
            } else if (diff > 0) {
                diffEl.innerText = `+${curr}${diff.toFixed(2)} (Sobrante)`;
                diffEl.className = 'font-black text-blue-600 text-sm';
            } else {
                diffEl.innerText = `-${curr}${Math.abs(diff).toFixed(2)} (Faltante)`;
                diffEl.className = 'font-black text-red-600 text-sm';
            }

            // Renderizar tabla de pedidos de este turno
            const ordersContainer = document.getElementById('shiftDetailOrdersTableBody');
            if (data.orders.length === 0) {
                ordersContainer.innerHTML = `<tr><td colspan="8" class="text-center py-6 text-stone-400 text-xs">No se registraron ventas en este turno.</td></tr>`;
            } else {
                ordersContainer.innerHTML = data.orders.map(o => {
                    let typeBadge = o.order_type === 'LOCAL' ? `Mesa ${o.table_number || 'S/N'}` : (o.order_type === 'DELIVERY' ? 'A Domicilio 🛵' : 'Para Llevar');

                    const isDelivery = o.order_type === 'DELIVERY';
                    const hasDeliveryInfo = Boolean(o.customer_address || o.customer_reference);
                    const isFactura = (o.invoice_type || '').toUpperCase() === 'FACTURA';
                    const custDisplay = (o.customer_name && o.customer_name !== 'CONSUMIDOR FINAL') 
                        ? o.customer_name 
                        : (isDelivery ? 'Cliente A Domicilio' : 'Consumidor Final');

                    const invoiceBadge = isFactura 
                        ? '<span class="text-[9px] font-black bg-blue-100 text-blue-950 px-1.5 py-0.2 rounded border border-blue-200">FACTURA</span>' 
                        : '<span class="text-[9px] font-bold bg-stone-100 text-stone-600 px-1.5 py-0.2 rounded">C. FINAL</span>';

                    const customerHtml = `
                        <div class="space-y-0.5">
                            <div class="flex items-center gap-1.5 flex-wrap">
                                <span class="font-extrabold text-stone-900">${custDisplay}</span>
                                ${invoiceBadge}
                            </div>
                            ${o.customer_phone ? `<div class="text-[10.5px] text-stone-500 font-mono font-bold">📞 ${o.customer_phone}</div>` : ''}
                            ${(isDelivery || hasDeliveryInfo) && o.customer_address ? `
                                <div class="text-[11px] text-blue-950 font-medium leading-tight max-w-xs bg-blue-50/70 p-1.5 rounded-lg border border-blue-200/60 mt-0.5 whitespace-normal">
                                    📍 <span class="font-bold">${o.customer_address}</span>
                                    ${o.customer_reference ? `<span class="block text-[10px] text-blue-800 font-normal italic mt-0.5">Ref: ${o.customer_reference}</span>` : ''}
                                </div>
                            ` : ''}
                        </div>
                    `;

                    return `
                        <tr class="border-b border-stone-100 hover:bg-stone-50 text-xs">
                            <td class="py-2.5 px-3 font-mono font-bold text-stone-900">#${o.order_number || o.id}</td>
                            <td class="py-2.5 px-3 text-stone-500 font-mono">${App.formatTime(o.created_at)}</td>
                            <td class="py-2.5 px-3 font-semibold text-stone-800">${typeBadge}</td>
                            <td class="py-2.5 px-3">${customerHtml}</td>
                            <td class="py-2.5 px-3 text-stone-600 max-w-xs truncate" title="${o.items_summary || ''}">${o.items_summary || 'Venta'}</td>
                            <td class="py-2.5 px-3 font-mono font-bold text-stone-700">${o.payment_method}</td>
                            <td class="py-2.5 px-3 font-mono font-black text-emerald-700">${curr}${parseFloat(o.total).toFixed(2)}</td>
                            <td class="py-2.5 px-3 text-right">
                                <button onclick="Cash.showOrderDetail(${o.id})" class="px-2.5 py-1 bg-stone-100 hover:bg-amber-500 hover:text-stone-950 rounded-lg text-xs font-bold transition">
                                    👁️ Ver
                                </button>
                            </td>
                        </tr>
                    `;
                }).join('');
            }

            // Renderizar tabla de movimientos de caja (entradas y salidas) de este turno
            const movsContainer = document.getElementById('shiftDetailMovementsTableBody');
            const movsCountEl = document.getElementById('shiftDetailMovementsCount');
            if (movsCountEl) {
                movsCountEl.innerText = `${movements.length} movimiento(s)`;
            }

            if (movsContainer) {
                if (movements.length === 0) {
                    movsContainer.innerHTML = `<tr><td colspan="4" class="text-center py-5 text-stone-400 text-xs font-medium">Sin movimientos de entrada o salida adicionales registrados en este turno.</td></tr>`;
                } else {
                    movsContainer.innerHTML = movements.map(m => {
                        const isIngreso = m.type === 'INGRESO';
                        const badgeClass = isIngreso
                            ? 'bg-emerald-100 text-emerald-900 border border-emerald-300'
                            : 'bg-rose-100 text-rose-900 border border-rose-300';
                        const icon = isIngreso ? '📥 INGRESO' : '📤 EGRESO';
                        const amountColor = isIngreso ? 'text-emerald-700' : 'text-rose-700';
                        const sign = isIngreso ? '+' : '-';

                        return `
                            <tr class="border-b border-stone-100 hover:bg-stone-50 text-xs">
                                <td class="py-2.5 px-3 text-stone-500 font-mono font-medium">${App.formatTime(m.created_at)}</td>
                                <td class="py-2.5 px-3">
                                    <span class="text-[10px] font-black uppercase px-2 py-0.5 rounded-md ${badgeClass}">
                                        ${icon}
                                    </span>
                                </td>
                                <td class="py-2.5 px-3 font-mono font-black ${amountColor}">
                                    ${sign}${curr}${parseFloat(m.amount || 0).toFixed(2)}
                                </td>
                                <td class="py-2.5 px-3 font-medium text-stone-800">
                                    ${m.reason || 'Sin motivo especificado'}
                                </td>
                            </tr>
                        `;
                    }).join('');
                }
            }

            document.getElementById('shiftDetailModal').classList.remove('hidden');
            if (window.lucide) lucide.createIcons();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    closeShiftDetailModal() {
        document.getElementById('shiftDetailModal')?.classList.add('hidden');
        this.currentViewingShift = null;
    },

    // --- ELIMINAR ARQUEO / CIERRE DE CAJA (MODO PRUEBAS) ---
    async deleteShift(shiftId) {
        if (!(await App.confirmDialog('Esta acción eliminará el registro de arqueo y todas las órdenes/movimientos registrados en ese turno.', { title: `¿Eliminar el Arqueo / Turno #${shiftId}?`, danger: true, confirmText: 'Sí, eliminar' }))) {
            return;
        }

        const adminPin = await App.promptDialog('Por seguridad, ingresa el PIN de Administrador para eliminar el arqueo.', { title: 'PIN de Administrador', inputType: 'password', placeholder: '••••', confirmText: 'Autorizar' });
        if (!adminPin) return;

        try {
            const res = await fetch(`/api/cash/registers/${shiftId}`, {
                method: 'DELETE',
                headers: { 'X-Admin-Pin': adminPin.trim() }
            });
            if (!res.ok) {
                const errData = await res.json().catch(() => ({}));
                throw new Error(errData.detail || 'No se pudo eliminar el arqueo de caja');
            }

            this.closeShiftDetailModal();
            App.showToast(`Arqueo #${shiftId} eliminado exitosamente`, 'success');
            await this.loadStatus();
            await this.loadHistory();
            await App.checkCashRegisterStatus();
            if (window.Reports) Reports.loadData();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async deleteShiftFromModal() {
        if (!this.currentViewingShift || !this.currentViewingShift.register) return;
        await this.deleteShift(this.currentViewingShift.register.id);
    },

    // --- ANULAR / ELIMINAR VENTA ---
    async deleteOrder(orderId) {
        if (!(await App.confirmDialog('Esta acción revertirá el cobro y la sacará de la cocina e historial.', { title: `¿Anular y eliminar la comanda #${orderId}?`, danger: true, confirmText: 'Sí, anular' }))) {
            return;
        }

        try {
            const res = await fetch(`/api/pos/orders/${orderId}`, { method: 'DELETE' });
            if (!res.ok) throw new Error('No se pudo eliminar la comanda');

            this.closeOrderDetailModal();
            // Recargar vistas
            await this.loadStatus();
            await this.loadHistory();
            if (window.Reports && typeof Reports.loadData === 'function') Reports.loadData();
            await App.checkCashRegisterStatus();

            App.showToast(`Comanda #${orderId} eliminada exitosamente`, 'success');
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async deleteOrderFromModal() {
        if (!this.currentViewingOrder) return;
        await this.deleteOrder(this.currentViewingOrder.id);
    },

    async reprintOrderFromModal() {
        if (!this.currentViewingOrder) return;
        let order = this.currentViewingOrder;
        if ((!order.items || order.items.length === 0) && order.id) {
            try {
                const res = await fetch(`/api/pos/orders/${order.id}`);
                if (res.ok) {
                    order = await res.json();
                    this.currentViewingOrder = order;
                }
            } catch (e) {
                console.error('Error al recargar orden para reimpresión:', e);
            }
        }
        if (window.POS) {
            await POS.showReceiptModal(order);
        }
    },

    // --- ELIMINAR MOVIMIENTO DE CAJA ---
    async deleteMovement(movementId) {
        if (!(await App.confirmDialog('El movimiento se quitará del balance del turno.', { title: '¿Eliminar este movimiento de caja?', danger: true, confirmText: 'Eliminar' }))) return;

        try {
            const res = await fetch(`/api/cash/movements/${movementId}`, { method: 'DELETE' });
            if (!res.ok) throw new Error('No se pudo eliminar el movimiento');

            App.showToast('Movimiento eliminado', 'success');
            await this.loadStatus();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    // --- Modal Apertura de Caja ---
    openModalOpenCash() {
        document.getElementById('openCashInitialAmountInput').value = '50.00';
        document.getElementById('openCashNotesInput').value = '';
        document.getElementById('modalOpenCash').classList.remove('hidden');
    },

    closeModalOpenCash() {
        document.getElementById('modalOpenCash')?.classList.add('hidden');
    },

    async submitOpenCash() {
        const amt = parseFloat(document.getElementById('openCashInitialAmountInput').value) || 0;
        const notes = document.getElementById('openCashNotesInput').value;

        try {
            const res = await fetch('/api/cash/open', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ initial_amount: amt, notes: notes })
            });

            if (!res.ok) {
                const err = await res.json();
                throw new Error(err.detail || 'Error abriendo caja');
            }

            this.closeModalOpenCash();
            App.showToast('¡Caja abierta exitosamente!', 'success');
            await App.checkCashRegisterStatus();
            await this.loadStatus();
            await this.loadHistory();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    // --- Modal Movimiento de Caja (Ingreso / Egreso) ---
    openModalMovement(type = 'EGRESO') {
        this.selectedMovementType = type;
        document.getElementById('cashMovementTypeSelect').value = type;
        document.getElementById('cashMovementAmountInput').value = '';
        document.getElementById('cashMovementReasonInput').value = '';
        document.getElementById('modalCashMovement').classList.remove('hidden');
    },

    closeModalMovement() {
        document.getElementById('modalCashMovement')?.classList.add('hidden');
    },

    async submitMovement() {
        const type = document.getElementById('cashMovementTypeSelect').value;
        const amount = parseFloat(document.getElementById('cashMovementAmountInput').value) || 0;
        const reason = document.getElementById('cashMovementReasonInput').value.trim();

        if (amount <= 0) {
            App.showToast('Ingresa un monto válido mayor a 0', 'warning');
            return;
        }
        if (!reason) {
            App.showToast('Describe el motivo del movimiento', 'warning');
            return;
        }

        try {
            const res = await fetch('/api/cash/movement', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ type: type, amount: amount, reason: reason })
            });

            if (!res.ok) throw new Error('Error al registrar movimiento');

            this.closeModalMovement();
            App.showToast(`Movimiento de ${type} registrado`, 'success');
            await App.checkCashRegisterStatus();
            await this.loadStatus();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    // --- Modal Cierre de Caja y Arqueo ---
    openModalCloseCash() {
        if (!this.current || !this.current.is_open) {
            App.showToast('No hay ninguna caja abierta', 'warning');
            return;
        }

        const expected = this.current.data.expected_cash;
        const curr = App.getCurrency();
        document.getElementById('closeCashExpectedDisplay').innerText = `${curr}${expected.toFixed(2)}`;
        document.getElementById('closeCashCountedInput').value = expected.toFixed(2);
        this.calculateCloseDifference();
        document.getElementById('modalCloseCash').classList.remove('hidden');
    },

    closeModalCloseCash() {
        document.getElementById('modalCloseCash')?.classList.add('hidden');
    },

    calculateCloseDifference() {
        if (!this.current || !this.current.data) return;
        const expected = this.current.data.expected_cash;
        const counted = parseFloat(document.getElementById('closeCashCountedInput').value) || 0;
        const diff = counted - expected;

        const diffEl = document.getElementById('closeCashDiffDisplay');
        const curr = App.getCurrency();

        if (diff === 0) {
            diffEl.innerHTML = `<span class="text-emerald-600 font-bold">Cuadrado exacto ($0.00)</span>`;
        } else if (diff > 0) {
            diffEl.innerHTML = `<span class="text-blue-600 font-bold">+${curr}${diff.toFixed(2)} (Sobrante en caja)</span>`;
        } else {
            diffEl.innerHTML = `<span class="text-red-600 font-bold">-${curr}${Math.abs(diff).toFixed(2)} (Faltante en caja)</span>`;
        }
    },

    async submitCloseCash() {
        const counted = parseFloat(document.getElementById('closeCashCountedInput').value) || 0;
        const notes = document.getElementById('closeCashNotesInput').value;
        const pendingCnt = this.current?.data?.pending_orders_count || 0;
        const pendingTot = parseFloat(this.current?.data?.pending_orders_total || 0);
        const curr = App.getCurrency();

        const warnMsg = pendingCnt > 0
            ? `⚠️ Atención: Existen ${pendingCnt} cuenta(s) abierta(s) sin cobrar por un total de ${curr}${pendingTot.toFixed(2)}.\n\nSi cierras el turno ahora, esas cuentas quedarán pendientes para el siguiente turno. ¿Deseas cerrar de todas formas?`
            : 'Se generará el arqueo final y no podrás registrar más ventas en este turno.';

        if (!(await App.confirmDialog(warnMsg, { title: '¿Cerrar el turno de caja actual?', danger: pendingCnt > 0, confirmText: 'Cerrar turno' }))) return;

        try {
            const res = await fetch('/api/cash/close', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ final_cash_amount: counted, notes: notes })
            });

            if (!res.ok) throw new Error('Error al cerrar caja');

            const data = await res.json();
            this.closeModalCloseCash();
            App.showToast('¡Turno de caja cerrado exitosamente!', 'success');
            await App.checkCashRegisterStatus();
            await this.loadStatus();
            await this.loadHistory();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    }
};

window.Cash = Cash;
