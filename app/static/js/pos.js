// POS.js - Punto de Venta para Mi Restaurante
// Soporta combinaciones de hasta 4 sabores (100%, 50%, 33.3%, 25%), edición manual de precios, IVA incluido y 4 mesas.

const POS = {
    products: [],
    categories: [],
    modifiers: [],
    activeCategory: 'all',
    searchTerm: '',
    cart: [],
    orderType: 'LOCAL', // 'LOCAL', 'TAKEOUT', 'DELIVERY'
    tableNumber: '1',
    customer: { id: null, name: '', phone: '', address: '', reference: '' },
    deliveryFee: 2.00,
    discount: 0.0,
    selectedPaymentMethod: 'EFECTIVO',
    currentOrderForPrint: null,
    returnToHomeAfterReceipt: false,
    paymentMode: 'AL_SALIR', // 'AL_SALIR' por defecto para cobro al final
    activeOpenOrderId: null,
    activeOpenOrder: null,
    payingPendingOrderId: null,
    splitBillMode: 'FULL', // 'FULL' o 'SPLIT'
    splitSelectedItems: new Set(),

    // Estado del personalizador de pizza (hasta 4 sabores)
    customizer: {
        baseProduct: null,
        selectedSizeName: 'Personal (20 cm)', // 'Personal (20 cm)', 'Mediana (28 cm)', 'Familiar (35 cm)'
        numFlavors: 1, // 1, 2, 3 o 4 sabores
        flavors: [], // Array de productos seleccionados [prod1, prod2, prod3, prod4]
        selectedModifiers: [], // Extras seleccionados
        notes: '',
        quantity: 1,
        calculatedUnitPrice: 0.0
    },

    async init() {
        await this.loadData();
        this.setupEventListeners();
        this.renderCategories();
        this.renderProducts();
        this.renderCart();
        this.updatePaymentModeUI();
        this.updateTableButtonsStatus();
        this.loadOpenOrdersForTakeoutDelivery();
    },

    async refresh() {
        await this.loadData();
        this.renderCategories();
        this.renderProducts();
        this.renderCart();
        this.updatePaymentModeUI();
        this.updateTableButtonsStatus();
        this.loadOpenOrdersForTakeoutDelivery();
    },

    async loadTodayOrders() {
        await this.refresh();
    },

    async loadData() {
        try {
            const [catsRes, prodsRes, modsRes] = await Promise.all([
                fetch('/api/categories'),
                fetch('/api/products'),
                fetch('/api/modifiers')
            ]);
            this.categories = await catsRes.json();
            this.products = await prodsRes.json();
            this.modifiers = await modsRes.json();
            
            if (App.settings.delivery_default_fee) {
                this.deliveryFee = parseFloat(App.settings.delivery_default_fee);
            }
        } catch (err) {
            console.error('Error cargando catálogo POS:', err);
            App.showToast('Error cargando menú del POS', 'error');
        }
    },

    setupEventListeners() {
        // Buscador de productos
        const searchInput = document.getElementById('posSearchInput');
        if (searchInput) {
            searchInput.addEventListener('input', (e) => {
                this.searchTerm = e.target.value.toLowerCase().trim();
                this.renderProducts();
            });
        }

        // Tipo de pedido
        document.querySelectorAll('[data-order-type]').forEach(btn => {
            btn.addEventListener('click', () => {
                const type = btn.getAttribute('data-order-type');
                this.setOrderType(type);
            });
        });

        // Cliente por teléfono
        const phoneInput = document.getElementById('custPhoneInput');
        if (phoneInput) {
            let debounceTimer;
            phoneInput.addEventListener('input', (e) => {
                clearTimeout(debounceTimer);
                const q = e.target.value.trim();
                this.customer.phone = q;
                if (q.length >= 3) {
                    debounceTimer = setTimeout(() => this.searchCustomer(q), 300);
                } else {
                    document.getElementById('customerSuggestions')?.classList.add('hidden');
                }
            });
        }

        const nameInput = document.getElementById('custNameInput');
        if (nameInput) nameInput.addEventListener('input', (e) => { this.customer.name = e.target.value; });

        const addrInput = document.getElementById('custAddressInput');
        if (addrInput) addrInput.addEventListener('input', (e) => { this.customer.address = e.target.value; });

        const refInput = document.getElementById('custRefInput');
        if (refInput) refInput.addEventListener('input', (e) => { this.customer.reference = e.target.value; });

        const tableInput = document.getElementById('posTableNumberInput');
        if (tableInput) tableInput.addEventListener('input', (e) => { this.tableNumber = e.target.value; });

        const feeInput = document.getElementById('posDeliveryFeeInput');
        if (feeInput) feeInput.addEventListener('input', (e) => { 
            this.deliveryFee = parseFloat(e.target.value) || 0.0;
            this.renderCart();
        });

        // Atajos de Teclado Rápidos (Confirmar con Enter / F2 / Escape)
        document.addEventListener('keydown', (e) => {
            // 1. Si el modal de Pago está visible y presionan Enter o Escape
            const paymentModal = document.getElementById('paymentModal');
            if (paymentModal && !paymentModal.classList.contains('hidden')) {
                if (e.key === 'Enter') {
                    if (e.target && e.target.tagName === 'TEXTAREA') return;
                    e.preventDefault();
                    e.stopPropagation();
                    this.processOrder();
                    return;
                }
                if (e.key === 'Escape') {
                    e.preventDefault();
                    e.stopPropagation();
                    this.closePaymentModal();
                    return;
                }
                return;
            }

            // 2. Si el modal de Comprobante / Recibo térmico está visible
            const receiptModal = document.getElementById('receiptModal');
            if (receiptModal && !receiptModal.classList.contains('hidden')) {
                if (e.key === 'Enter' || e.key === 'Escape') {
                    e.preventDefault();
                    e.stopPropagation();
                    POS.closeReceiptModal();
                    return;
                }
                return;
            }

            // 3. Si el modal de Personalizador de Pizza está visible
            const pizzaModal = document.getElementById('pizzaCustomizerModal');
            if (pizzaModal && !pizzaModal.classList.contains('hidden')) {
                if (e.key === 'Enter') {
                    if (e.target && e.target.tagName === 'TEXTAREA') return;
                    e.preventDefault();
                    e.stopPropagation();
                    this.addCustomPizzaToCart();
                    return;
                }
                if (e.key === 'Escape') {
                    e.preventDefault();
                    e.stopPropagation();
                    this.closeCustomizerModal();
                    return;
                }
                return;
            }

            // 4. Si el modal de PIN de Administrador u otro modal está abierto
            const adminPinModal = document.getElementById('adminPinModal');
            if (adminPinModal && !adminPinModal.classList.contains('hidden')) {
                return;
            }

            // 5. Si está en la pestaña POS y NO hay modal activo:
            const posTab = document.getElementById('tab-pos');
            const isPosVisible = posTab && !posTab.classList.contains('hidden');
            if (isPosVisible || (typeof App !== 'undefined' && App.activeTab === 'pos')) {
                if (e.key === 'Enter' || e.key === 'F2') {
                    // Detener cualquier acción por defecto y desenfocar
                    e.preventDefault();
                    e.stopPropagation();

                    if (document.activeElement && typeof document.activeElement.blur === 'function') {
                        document.activeElement.blur();
                    }

                    if (this.cart && this.cart.length > 0) {
                        this.submitCurrentOrder();
                    } else {
                        App.showToast('Agrega productos al carrito antes de continuar', 'warning');
                    }
                    return;
                }
            }
        });

        // Prevenir retención de foco al hacer click en productos del menú o mesas
        const productsGrid = document.getElementById('posProductsGrid');
        if (productsGrid) {
            productsGrid.addEventListener('click', () => {
                setTimeout(() => {
                    if (document.activeElement && typeof document.activeElement.blur === 'function') {
                        document.activeElement.blur();
                    }
                }, 10);
            });
        }
    },

    resetCartAndOrder() {
        this.cart = [];
        this.activeOpenOrderId = null;
        this.activeOpenOrder = null;
        this.payingPendingOrderId = null;
        this.customer = { id: null, name: '', phone: '', address: '', reference: '' };
        this.discount = 0.0;
        this.deliveryFee = (this.orderType === 'DELIVERY') ? 2.0 : 0.0;
        this.currentOrderForPrint = null;
        this.clearAllCustomerAndOrderInputs();
        this.renderCart();
        this.updateActiveAccountBanner();
    },

    clearAllCustomerAndOrderInputs() {
        const takeoutInput = document.getElementById('custTakeoutNameInput');
        if (takeoutInput) takeoutInput.value = '';
        const phoneInput = document.getElementById('custPhoneInput');
        if (phoneInput) phoneInput.value = '';
        const nameInput = document.getElementById('custNameInput');
        if (nameInput) nameInput.value = '';
        const addressInput = document.getElementById('custAddressInput');
        if (addressInput) addressInput.value = '';
        const refInput = document.getElementById('custRefInput');
        if (refInput) refInput.value = '';
        const feeInput = document.getElementById('posDeliveryFeeInput');
        if (feeInput) feeInput.value = '2.00';
        const takeoutSelect = document.getElementById('posTakeoutOrdersSelect');
        if (takeoutSelect) takeoutSelect.value = '';
        const deliverySelect = document.getElementById('posDeliveryOrdersSelect');
        if (deliverySelect) deliverySelect.value = '';
        const searchInput = document.getElementById('posSearchInput');
        if (searchInput) searchInput.value = '';
    },

    startNewOrder(type = 'LOCAL', tableNumber = null) {
        // 1. Resetear obligatoriamente TODO el estado del carrito y orden previa
        this.resetCartAndOrder();

        // 2. Establecer modalidad
        this.orderType = type || 'LOCAL';
        this.paymentMode = 'AL_SALIR';

        // 3. Mesa en Salón
        if (this.orderType === 'LOCAL') {
            const tables = (typeof App !== 'undefined' && App.tablesStatus) ? App.tablesStatus : [];
            let targetTable = tableNumber;
            // Si la mesa no se especificó o está ocupada, buscar la primera mesa libre
            if (!targetTable || (tables.length > 0 && tables.some(t => String(t.table_number) === String(targetTable) && t.is_occupied))) {
                const freeTable = tables.find(t => !t.is_occupied);
                targetTable = freeTable ? String(freeTable.table_number) : (targetTable || '1');
            }
            this.tableNumber = String(targetTable);
            const input = document.getElementById('posTableNumberInput');
            if (input) input.value = this.tableNumber;
        }

        // 4. Actualizar botones de modalidad
        this.setOrderType(this.orderType, false);

        // 5. Cargar órdenes abiertas para el selector (sin seleccionar ninguna)
        if (this.orderType !== 'LOCAL') {
            this.loadOpenOrdersForTakeoutDelivery();
        } else {
            this.updateTableButtonsStatus();
        }

        // 6. Asegurar carrito vacío
        this.renderCart();
        this.updateActiveAccountBanner();
    },

    setOrderType(type, autoLoad = false, preserveOpenOrder = false) {
        if (!preserveOpenOrder && this.orderType !== type) {
            this.activeOpenOrderId = null;
            this.activeOpenOrder = null;
            this.cart = [];
            this.clearAllCustomerAndOrderInputs();
        }
        this.orderType = type;
        document.querySelectorAll('[data-order-type]').forEach(btn => {
            const isMatch = btn.getAttribute('data-order-type') === type;
            if (isMatch) {
                btn.className = 'flex-1 py-1 px-1.5 text-[11px] font-extrabold rounded-lg bg-amber-500 text-stone-950 shadow-xs flex items-center justify-center gap-1 transition-all';
            } else {
                btn.className = 'flex-1 py-1 px-1.5 text-[11px] font-semibold rounded-lg text-stone-700 hover:bg-stone-100 flex items-center justify-center gap-1 transition-all';
            }
        });

        const tableBox = document.getElementById('posTableBox');
        const deliveryBox = document.getElementById('posDeliveryBox');
        const takeoutBox = document.getElementById('posTakeoutBox');

        if (type === 'LOCAL') {
            if (tableBox) tableBox.classList.remove('hidden');
            if (deliveryBox) deliveryBox.classList.add('hidden');
            if (takeoutBox) takeoutBox.classList.add('hidden');
            this.updateTableButtonsStatus();
            if (autoLoad) {
                this.checkAndLoadCurrentTableOrder();
            }
        } else if (type === 'DELIVERY') {
            if (tableBox) tableBox.classList.add('hidden');
            if (deliveryBox) deliveryBox.classList.remove('hidden');
            if (takeoutBox) takeoutBox.classList.add('hidden');
            this.loadOpenOrdersForTakeoutDelivery();
        } else {
            // TAKEOUT
            if (tableBox) tableBox.classList.add('hidden');
            if (deliveryBox) deliveryBox.classList.add('hidden');
            if (takeoutBox) takeoutBox.classList.remove('hidden');
            this.loadOpenOrdersForTakeoutDelivery();
        }

        this.renderCart();
        this.updateActiveAccountBanner();
        if (window.lucide) lucide.createIcons();
    },

    async setTableQuick(tableNum) {
        this.tableNumber = String(tableNum);
        const input = document.getElementById('posTableNumberInput');
        if (input) input.value = this.tableNumber;

        const tables = (typeof App !== 'undefined' && App.tablesStatus) ? App.tablesStatus : [];
        const tableInfo = tables.find(t => String(t.table_number) === String(tableNum));

        if (tableInfo && tableInfo.is_occupied && tableInfo.order_id) {
            await this.loadActiveTableOrder(tableInfo.order_id);
        } else {
            this.activeOpenOrderId = null;
            this.activeOpenOrder = null;
            this.cart = [];
            this.renderCart();
            this.updateActiveAccountBanner();
            App.showToast(`Mesa ${tableNum} seleccionada (Libre)`, 'info');
        }
        this.updateTableButtonsStatus();
    },

    async loadActiveTableOrder(orderId) {
        try {
            const res = await fetch(`/api/pos/orders/${orderId}`);
            if (!res.ok) throw new Error('Error al cargar comanda');
            const order = await res.json();
            this.activeOpenOrderId = order.id;
            this.activeOpenOrder = order;
            this.paymentMode = 'AL_SALIR';
            this.setOrderType(order.order_type || 'LOCAL', false, true);
            this.cart = [];
            this.renderCart();
            this.updateActiveAccountBanner();
            App.showToast(`Mesa ${this.tableNumber}: Comanda #${order.order_number} cargada`, 'info');
        } catch (err) {
            console.error('Error cargando comanda de mesa:', err);
            App.showToast('No se pudo cargar la comanda de la mesa', 'error');
        }
    },

    async checkAndLoadCurrentTableOrder() {
        const tables = (typeof App !== 'undefined' && App.tablesStatus) ? App.tablesStatus : [];
        const tableInfo = tables.find(t => String(t.table_number) === String(this.tableNumber));
        if (tableInfo && tableInfo.is_occupied && tableInfo.order_id) {
            if (this.activeOpenOrderId !== tableInfo.order_id) {
                await this.loadActiveTableOrder(tableInfo.order_id);
            }
        } else {
            if (this.activeOpenOrderId) {
                this.activeOpenOrderId = null;
                this.activeOpenOrder = null;
                this.renderCart();
                this.updateActiveAccountBanner();
            }
        }
    },

    updateTableButtonsStatus() {
        const tables = (typeof App !== 'undefined' && App.tablesStatus) ? App.tablesStatus : [];
        const occupiedMap = {};
        tables.forEach(t => {
            if (t.is_occupied) {
                occupiedMap[String(t.table_number)] = t;
            }
        });

        document.querySelectorAll('.table-btn').forEach(btn => {
            const tbl = btn.getAttribute('data-table');
            const isSelected = String(this.tableNumber) === String(tbl);
            const occupied = occupiedMap[tbl];
            const isOccupied = !!occupied;

            btn.classList.remove('hidden');
            btn.style.display = '';

            const statusSpan = btn.querySelector('.table-btn-status');

            if (isOccupied) {
                const totalStr = `$${parseFloat(occupied.total || 0).toFixed(2)}`;
                if (isSelected) {
                    btn.className = 'table-btn py-1 px-0.5 bg-amber-500 text-stone-950 text-[11px] font-black rounded-lg border border-amber-600 shadow-2xs flex flex-col items-center justify-center leading-tight transition-all';
                    if (statusSpan) {
                        statusSpan.innerText = totalStr;
                        statusSpan.className = 'table-btn-status text-[9px] font-black text-stone-950 font-mono';
                    }
                } else {
                    btn.className = 'table-btn py-1 px-0.5 bg-amber-50 hover:bg-amber-100 text-amber-950 text-[11px] font-extrabold rounded-lg border border-amber-400 shadow-2xs flex flex-col items-center justify-center leading-tight transition-all';
                    if (statusSpan) {
                        statusSpan.innerText = totalStr;
                        statusSpan.className = 'table-btn-status text-[9px] font-extrabold text-amber-800 font-mono';
                    }
                }
                btn.title = `Mesa ${tbl} (Ocupada • ${totalStr})`;
            } else {
                if (isSelected) {
                    btn.className = 'table-btn py-1 px-0.5 bg-amber-500 text-stone-950 text-[11px] font-black rounded-lg border border-amber-600 shadow-2xs flex flex-col items-center justify-center leading-tight transition-all';
                    if (statusSpan) {
                        statusSpan.innerText = 'Libre';
                        statusSpan.className = 'table-btn-status text-[9px] font-bold text-stone-900';
                    }
                } else {
                    btn.className = 'table-btn py-1 px-0.5 bg-white hover:bg-stone-100 text-stone-700 text-[11px] font-bold rounded-lg border border-stone-200 flex flex-col items-center justify-center leading-tight transition-all';
                    if (statusSpan) {
                        statusSpan.innerText = 'Libre';
                        statusSpan.className = 'table-btn-status text-[9px] font-bold text-stone-400';
                    }
                }
                btn.title = `Mesa ${tbl} (Libre)`;
            }
        });
    },

    async loadOpenOrdersForTakeoutDelivery() {
        try {
            const res = await fetch('/api/pos/orders/pending');
            if (!res.ok) return;
            const orders = await res.json();

            const takeoutOrders = orders.filter(o => o.order_type === 'TAKEOUT');
            const deliveryOrders = orders.filter(o => o.order_type === 'DELIVERY');

            this.renderOpenOrdersStrip('TAKEOUT', takeoutOrders);
            this.renderOpenOrdersStrip('DELIVERY', deliveryOrders);
        } catch (err) {
            console.error('Error cargando órdenes abiertas para llevar/delivery:', err);
        }
    },

    renderOpenOrdersDropdown(type, orders) {
        const selectId = type === 'TAKEOUT' ? 'posTakeoutOrdersSelect' : 'posDeliveryOrdersSelect';
        const badgeId = type === 'TAKEOUT' ? 'posTakeoutOrdersCountBadge' : 'posDeliveryOrdersCountBadge';
        const select = document.getElementById(selectId);
        const badge = document.getElementById(badgeId);

        const count = orders ? orders.length : 0;
        if (badge) {
            badge.innerText = `${count} abierta${count === 1 ? '' : 's'}`;
        }

        if (!select) return;

        const currency = App.getCurrency();
        let optionsHtml = `<option value="">➕ Nueva Orden (en blanco)</option>`;

        if (orders && orders.length > 0) {
            orders.forEach(o => {
                const mins = o.elapsed_minutes || 0;
                const timeStr = mins > 0 ? `${mins}m` : 'ahora';
                const nameDisplay = (o.customer_name || 'Cliente').replace(/\s*\(Para Llevar\)/i, '');
                const totalStr = `${currency}${parseFloat(o.total || 0).toFixed(2)}`;
                const label = `#${o.order_number} - ${nameDisplay} (${totalStr} • ${timeStr})`;

                optionsHtml += `<option value="${o.id}">📋 ${label}</option>`;
            });
        }

        select.innerHTML = optionsHtml;
        if (this.activeOpenOrderId && orders && orders.some(o => o.id === this.activeOpenOrderId)) {
            select.value = String(this.activeOpenOrderId);
        } else {
            select.value = "";
        }
    },

    renderOpenOrdersStrip(type, orders) {
        this.renderOpenOrdersDropdown(type, orders);
    },

    onOpenOrderSelectChange(type, value) {
        if (!value) {
            this.startNewTakeoutDeliveryOrder(type);
        } else {
            this.selectOpenTakeoutDeliveryOrder(parseInt(value, 10));
        }
    },

    async selectOpenTakeoutDeliveryOrder(orderId) {
        try {
            const res = await fetch(`/api/pos/orders/${orderId}`);
            if (!res.ok) throw new Error('Error consultando pedido');
            const order = await res.json();

            this.activeOpenOrderId = order.id;
            this.activeOpenOrder = order;
            this.paymentMode = 'AL_SALIR';
            this.setOrderType(order.order_type || 'TAKEOUT', false, true);
            this.cart = [];

            if (order.order_type === 'TAKEOUT') {
                const takeoutInput = document.getElementById('custTakeoutNameInput');
                if (takeoutInput) takeoutInput.value = (order.customer_name || '').replace(/\s*\(Para Llevar\)/i, '');
            } else if (order.order_type === 'DELIVERY') {
                if (document.getElementById('custPhoneInput')) document.getElementById('custPhoneInput').value = order.customer_phone || '';
                if (document.getElementById('custNameInput')) document.getElementById('custNameInput').value = order.customer_name || '';
                if (document.getElementById('custAddressInput')) document.getElementById('custAddressInput').value = order.customer_address || '';
                if (document.getElementById('custRefInput')) document.getElementById('custRefInput').value = order.customer_reference || '';
                if (document.getElementById('posDeliveryFeeInput')) document.getElementById('posDeliveryFeeInput').value = parseFloat(order.delivery_fee || 2.0).toFixed(2);
                this.deliveryFee = parseFloat(order.delivery_fee || 2.0);
            }

            this.renderCart();
            this.updateActiveAccountBanner();
            this.loadOpenOrdersForTakeoutDelivery();
            App.showToast(`Orden #${order.order_number} cargada`, 'info');
        } catch (err) {
            console.error('Error seleccionando orden abierta:', err);
            App.showToast('No se pudo cargar la orden', 'error');
        }
    },

    startNewTakeoutDeliveryOrder(type) {
        this.resetCartAndOrder();
        this.orderType = type || 'TAKEOUT';
        this.setOrderType(this.orderType, false);

        if (type === 'TAKEOUT') {
            const takeoutInput = document.getElementById('custTakeoutNameInput');
            if (takeoutInput) {
                takeoutInput.value = '';
                takeoutInput.focus();
            }
        } else if (type === 'DELIVERY') {
            const phoneInput = document.getElementById('custPhoneInput');
            if (phoneInput) {
                phoneInput.value = '';
                phoneInput.focus();
            }
        }

        this.renderCart();
        this.updateActiveAccountBanner();
        this.loadOpenOrdersForTakeoutDelivery();
        App.showToast(`Nueva orden para ${type === 'TAKEOUT' ? 'llevar' : 'delivery'} iniciada (en blanco)`, 'info');
    },

    updateActiveAccountBanner() {
        const titleEl = document.getElementById('posActiveAccountTitle');
        const subEl = document.getElementById('posActiveAccountSubtitle');
        const badgeEl = document.getElementById('posActiveAccountBadge');
        const iconEl = document.getElementById('posAccountStatusIcon');
        if (!titleEl) return;

        const currency = App.getCurrency();

        if (this.orderType === 'LOCAL') {
            if (this.activeOpenOrder) {
                titleEl.innerText = `Mesa ${this.tableNumber} • Comanda #${this.activeOpenOrder.order_number}`;
                const mins = this.activeOpenOrder.elapsed_minutes || 0;
                if (subEl) subEl.innerText = `Total comanda: ${currency}${parseFloat(this.activeOpenOrder.total || 0).toFixed(2)}${mins > 0 ? ` • Hace ${mins} min` : ''}`;
                if (badgeEl) {
                    badgeEl.className = 'px-2 py-0.5 rounded-full text-[10px] font-black bg-amber-100 text-amber-900 border border-amber-300 flex-shrink-0';
                    badgeEl.innerText = 'Ocupada';
                }
                if (iconEl) {
                    iconEl.className = 'w-6 h-6 rounded-lg bg-amber-500 text-stone-950 flex items-center justify-center font-bold flex-shrink-0 shadow-2xs';
                }
            } else {
                titleEl.innerText = `Mesa ${this.tableNumber} • Nueva Comanda`;
                if (subEl) subEl.innerText = 'Cuenta abierta • Cobro al final';
                if (badgeEl) {
                    badgeEl.className = 'px-2 py-0.5 rounded-full text-[10px] font-black bg-emerald-100 text-emerald-800 border border-emerald-300 flex-shrink-0';
                    badgeEl.innerText = 'Libre';
                }
                if (iconEl) {
                    iconEl.className = 'w-6 h-6 rounded-lg bg-emerald-500 text-stone-950 flex items-center justify-center font-bold flex-shrink-0 shadow-2xs';
                }
            }
        } else if (this.orderType === 'TAKEOUT') {
            if (this.activeOpenOrder) {
                titleEl.innerText = `Para Llevar • Orden #${this.activeOpenOrder.order_number}`;
                const cName = (this.activeOpenOrder.customer_name || 'Cliente').replace(/\s*\(Para Llevar\)/i, '');
                if (subEl) subEl.innerText = `${cName} • Total: ${currency}${parseFloat(this.activeOpenOrder.total || 0).toFixed(2)}`;
                if (badgeEl) {
                    badgeEl.className = 'px-2 py-0.5 rounded-full text-[10px] font-black bg-amber-100 text-amber-900 border border-amber-300 flex-shrink-0';
                    badgeEl.innerText = 'En Espera';
                }
            } else {
                titleEl.innerText = 'Para Llevar • Nueva Orden';
                if (subEl) subEl.innerText = 'Cuenta abierta • Cobro al retirar';
                if (badgeEl) {
                    badgeEl.className = 'px-2 py-0.5 rounded-full text-[10px] font-black bg-amber-100 text-amber-800 border border-amber-300 flex-shrink-0';
                    badgeEl.innerText = 'Nuevo';
                }
            }
        } else if (this.orderType === 'DELIVERY') {
            if (this.activeOpenOrder) {
                titleEl.innerText = `Delivery • Orden #${this.activeOpenOrder.order_number}`;
                if (subEl) subEl.innerText = `${this.activeOpenOrder.customer_name || 'Cliente'} • Total: ${currency}${parseFloat(this.activeOpenOrder.total || 0).toFixed(2)}`;
                if (badgeEl) {
                    badgeEl.className = 'px-2 py-0.5 rounded-full text-[10px] font-black bg-purple-100 text-purple-900 border border-purple-300 flex-shrink-0';
                    badgeEl.innerText = 'En Camino';
                }
            } else {
                titleEl.innerText = 'Delivery • Nueva Orden';
                if (subEl) subEl.innerText = 'Cuenta abierta • Cobro al entregar';
                if (badgeEl) {
                    badgeEl.className = 'px-2 py-0.5 rounded-full text-[10px] font-black bg-purple-100 text-purple-800 border border-purple-300 flex-shrink-0';
                    badgeEl.innerText = 'Nuevo';
                }
            }
        }
        if (window.lucide) lucide.createIcons();
    },

    setPaymentMode(mode) {
        this.paymentMode = (mode === 'AL_SALIR') ? 'AL_SALIR' : 'INMEDIATO';
        this.updatePaymentModeUI();
    },

    togglePaymentMode() {
        if (this.activeOpenOrderId) {
            App.showToast('Estás en una orden abierta', 'info');
            return;
        }
        this.paymentMode = this.paymentMode === 'AL_SALIR' ? 'INMEDIATO' : 'AL_SALIR';
        this.updatePaymentModeUI();
    },

    setCheckoutLoading(isLoading, text = '') {
        const genBtn = document.getElementById('posGenerateTicketBtn');
        const payBtn = document.getElementById('posPayOrderBtn');
        const genText = document.getElementById('posGenerateTicketBtnText');
        if (genBtn) genBtn.disabled = isLoading;
        if (payBtn) payBtn.disabled = isLoading;
        if (genText && isLoading && text) {
            genText.innerText = text;
        }
    },

    updatePaymentModeUI() {
        this.updateActiveAccountBanner();
    },

    async searchCustomer(q) {
        try {
            const res = await fetch(`/api/customers/search?q=${encodeURIComponent(q)}`);
            const list = await res.json();
            const box = document.getElementById('customerSuggestions');
            if (!box) return;

            if (list.length === 0) {
                box.classList.add('hidden');
                return;
            }

            box.innerHTML = list.map(c => `
                <div class="px-3.5 py-2.5 hover:bg-amber-50 cursor-pointer border-b border-gray-100 text-xs transition" onclick="POS.selectCustomer(${JSON.stringify(c).replace(/"/g, '&quot;')})">
                    <p class="font-bold text-gray-900">${c.name} <span class="font-normal text-amber-700">(${c.phone})</span></p>
                    <p class="text-gray-500 truncate mt-0.5">${c.address || 'Sin dirección registrada'}</p>
                </div>
            `).join('');
            box.classList.remove('hidden');
        } catch (e) {
            console.error('Error buscando cliente:', e);
        }
    },

    selectCustomer(cust) {
        this.customer = { ...cust };
        document.getElementById('custPhoneInput').value = cust.phone || '';
        document.getElementById('custNameInput').value = cust.name || '';
        document.getElementById('custAddressInput').value = cust.address || '';
        document.getElementById('custRefInput').value = cust.reference || '';
        document.getElementById('customerSuggestions')?.classList.add('hidden');
        App.showToast(`Cliente "${cust.name}" seleccionado`, 'info');
    },

    renderCategories() {
        const container = document.getElementById('posCategoriesContainer');
        if (!container) return;

        let html = `
            <button onclick="POS.filterCategory('all')" class="px-3.5 py-2 rounded-xl text-xs font-black whitespace-nowrap transition-all flex items-center gap-1.5 ${this.activeCategory === 'all' ? 'bg-amber-500 text-stone-950 shadow-md shadow-amber-500/20' : 'bg-white border border-stone-200 text-stone-700 hover:bg-stone-100'}">
                <i data-lucide="layout-grid" class="w-4 h-4"></i> Todo el Menú
            </button>
        `;

        // 4 clasificadores oficiales: Combos (1), Clásicas (2), Especialidad (3), Bebidas (4)
        const sortedCats = [...this.categories].sort((a, b) => (a.display_order || 0) - (b.display_order || 0));
        sortedCats.forEach(cat => {
            const isSel = this.activeCategory === cat.id;
            let iconName = 'package';
            if (cat.name.includes('Clásica') || cat.name.includes('Clasica')) iconName = 'pizza';
            else if (cat.name.includes('Especial')) iconName = 'flame';
            else if (cat.name.includes('Bebida')) iconName = 'cup-soda';

            html += `
                <button onclick="POS.filterCategory(${cat.id})" class="px-3.5 py-2 rounded-xl text-xs font-black whitespace-nowrap transition-all flex items-center gap-1.5 ${isSel ? 'bg-amber-500 text-stone-950 shadow-md shadow-amber-500/20' : 'bg-white border border-stone-200 text-stone-700 hover:bg-stone-100'}">
                    <i data-lucide="${iconName}" class="w-3.5 h-3.5 ${isSel ? 'text-stone-950' : 'text-amber-600'}"></i> ${cat.name}
                </button>
            `;
        });

        container.innerHTML = html;
        if (window.lucide) lucide.createIcons();
    },

    filterCategory(catId) {
        this.activeCategory = catId;
        this.renderCategories();
        this.renderProducts();
    },

    renderProducts() {
        const container = document.getElementById('posProductsGrid');
        if (!container) return;

        let filtered = this.products;
        if (this.activeCategory !== 'all') {
            filtered = filtered.filter(p => p.category_id === this.activeCategory);
        }

        if (this.searchTerm) {
            const term = this.searchTerm.toLowerCase();
            filtered = filtered.filter(p => (p.name && p.name.toLowerCase().includes(term)) || (p.description && p.description.toLowerCase().includes(term)));
        }

        if (filtered.length === 0) {
            container.innerHTML = `
                <div class="col-span-full py-20 text-center text-stone-400">
                    <i data-lucide="search-x" class="w-12 h-12 mx-auto mb-2 opacity-40"></i>
                    <p class="text-base font-bold text-stone-700">No encontramos productos en esta sección</p>
                </div>
            `;
            if (window.lucide) lucide.createIcons();
            return;
        }

        const currency = App.getCurrency();

        if (this.activeCategory === 'all') {
            // Orden estricto oficial: Combos -> Clásicas -> Especialidad -> Bebidas
            const canonicalOrder = ['Combos', 'Clásicas', 'Especialidad', 'Bebidas'];
            let html = '';

            const groups = [];
            canonicalOrder.forEach(catName => {
                const prods = filtered.filter(p => (p.category_name || '').toLowerCase() === catName.toLowerCase());
                if (prods.length > 0) {
                    groups.push({ name: catName, products: prods });
                }
            });

            // Si existen productos en otras categorías
            const groupedIds = new Set(groups.flatMap(g => g.products.map(p => p.id)));
            const others = filtered.filter(p => !groupedIds.has(p.id));
            if (others.length > 0) {
                groups.push({ name: 'Otros Productos', products: others });
            }

            groups.forEach(group => {
                let catIcon = 'package';
                let catDesc = 'Combos y promociones de la casa';
                if (group.name === 'Clásicas') {
                    catIcon = 'pizza';
                    catDesc = 'Combinaciones clásicas e irresistibles de la casa';
                } else if (group.name === 'Especialidad') {
                    catIcon = 'flame';
                    catDesc = 'Recetas especiales con 4 proteínas, carnes, vegetarianas y dulces';
                } else if (group.name === 'Bebidas') {
                    catIcon = 'cup-soda';
                    catDesc = 'Limonadas, cervezas, gaseosas, jugos y cafetería';
                }

                html += `
                    <div class="col-span-full pt-4 pb-1 first:pt-1">
                        <div class="flex items-center gap-2 pb-1.5 border-b-2 border-amber-500/30">
                            <div class="w-7 h-7 rounded-xl bg-amber-500/20 text-amber-700 border border-amber-500/40 flex items-center justify-center font-black shadow-2xs flex-shrink-0">
                                <i data-lucide="${catIcon}" class="w-4 h-4"></i>
                            </div>
                            <div class="min-w-0">
                                <h3 class="font-black text-xs sm:text-sm font-brand text-stone-900 tracking-wider uppercase">${group.name}</h3>
                                <p class="text-[10px] text-stone-500 hidden sm:block truncate">${catDesc}</p>
                            </div>
                            <span class="ml-auto text-[10px] font-mono font-bold bg-amber-50 text-amber-900 border border-amber-200 px-2.5 py-0.5 rounded-full flex-shrink-0">
                                ${group.products.length} ${group.products.length === 1 ? 'producto' : 'productos'}
                            </span>
                        </div>
                    </div>
                `;

                html += group.products.map(p => this.renderProductCard(p, currency)).join('');
            });

            container.innerHTML = html;
        } else {
            container.innerHTML = filtered.map(p => this.renderProductCard(p, currency)).join('');
        }

        if (window.lucide) lucide.createIcons();
    },

    renderProductCard(p, currency) {
        const numMatch = p.name.match(/^(\d+)\.\s*(.*)$/);
        const itemNum = numMatch ? numMatch[1] : '';
        const cleanDishName = numMatch ? numMatch[2] : p.name;

        // --- CASO 1: PIZZAS (4 Columnas Equilibrado para Cajera) ---
        if (p.is_pizza) {
            const quickSizesHtml = p.variants.map(v => {
                let sizeShort = 'Personal';
                let sizeDim = '20cm';
                if (v.size_name.includes('20') || v.size_name.toLowerCase().includes('personal') || v.size_name.toLowerCase().includes('pequeña')) {
                    sizeShort = 'Personal';
                    sizeDim = '20cm';
                } else if (v.size_name.includes('28') || v.size_name.toLowerCase().includes('mediana')) {
                    sizeShort = 'Mediana';
                    sizeDim = '28cm';
                } else if (v.size_name.includes('35') || v.size_name.toLowerCase().includes('familiar')) {
                    sizeShort = 'Familiar';
                    sizeDim = '35cm';
                } else if (v.size_name.includes('40') || v.size_name.toLowerCase().includes('gigante')) {
                    sizeShort = 'Gigante';
                    sizeDim = '40cm';
                } else {
                    sizeShort = v.size_name.split(' ')[0];
                    sizeDim = '';
                }

                return `
                    <button type="button" tabindex="-1" onclick="event.stopPropagation(); POS.addSimplePizza(POS.products.find(x=>x.id===${p.id}), '${v.size_name}')" title="${sizeShort} (${sizeDim})" class="flex-1 min-w-0 flex flex-col items-center justify-center py-1.5 px-1 rounded-xl bg-stone-50 hover:bg-amber-500 hover:text-stone-950 text-stone-800 border border-stone-200 hover:border-amber-500 transition-all duration-150 group/btn shadow-2xs active:scale-95 cursor-pointer">
                        <span class="text-[9.5px] font-black uppercase tracking-wider text-stone-500 group-hover/btn:text-stone-950 truncate max-w-full">${sizeShort}</span>
                        <span class="text-[12px] font-black font-mono text-stone-950 group-hover/btn:text-stone-950 my-0.5">${currency}${v.price.toFixed(2)}</span>
                        ${sizeDim ? `<span class="text-[8.5px] font-bold text-stone-400 group-hover/btn:text-stone-800 font-mono">${sizeDim}</span>` : ''}
                    </button>
                `;
            }).join('');

            return `
                <div class="pizza-card bg-white rounded-2xl border border-stone-200/90 p-3.5 flex flex-col justify-between select-none shadow-xs hover:shadow-lg hover:border-amber-500 transition-all duration-200 group cursor-pointer relative overflow-hidden" onclick="POS.openCustomizer(POS.products.find(x=>x.id===${p.id}))">
                    <div>
                        <div class="flex items-center justify-between gap-1 mb-1.5">
                            <span class="text-[9.5px] font-black uppercase tracking-wider px-2 py-0.5 rounded-md bg-stone-100 text-stone-700 border border-stone-200 truncate">
                                🍕 ${p.category_name}
                            </span>
                            ${itemNum ? `
                                <span class="inline-flex items-center justify-center w-6 h-6 rounded-lg bg-amber-500 text-stone-950 font-black text-xs font-mono shadow-2xs flex-shrink-0">
                                    #${itemNum}
                                </span>
                            ` : ''}
                        </div>

                        <h4 class="font-black text-stone-950 text-[15px] sm:text-[16px] leading-snug group-hover:text-amber-700 transition-colors font-brand">
                            ${cleanDishName}
                        </h4>
                        
                        <p class="text-stone-500 text-[11px] mt-1 line-clamp-2 leading-relaxed font-normal min-h-[30px]">
                            ${p.description || 'Deliciosa pizza preparada con masa artesanal e ingredientes frescos.'}
                        </p>
                    </div>

                    <div class="mt-3 pt-2.5 border-t border-stone-100 space-y-2">
                        <div class="flex gap-1 w-full">
                            ${quickSizesHtml}
                        </div>

                        <button type="button" tabindex="-1" onclick="event.stopPropagation(); POS.openCustomizer(POS.products.find(x=>x.id===${p.id}))" class="w-full py-1.5 bg-stone-950 hover:bg-stone-900 text-amber-400 hover:text-amber-300 rounded-xl text-[11px] font-black flex items-center justify-center gap-1.5 transition-all shadow-xs border border-stone-800 active:scale-98 cursor-pointer">
                            <i data-lucide="sparkles" class="w-3.5 h-3.5 text-amber-400"></i>
                            <span>Combinar Sabores • Extras</span>
                        </button>
                    </div>
                </div>
            `;
        }

        // --- CASO 2: COMBOS Y PROMOCIONES ---
        const isCombo = (p.category_name || '').toLowerCase() === 'combos' || (p.name || '').toLowerCase().includes('combo');
        if (isCombo) {
            const defaultVariantName = (p.variants && p.variants[0]) ? p.variants[0].size_name : '';
            const comboVariantsHtml = p.variants.map(v => `
                <button type="button" tabindex="-1" onclick="event.stopPropagation(); POS.addSimplePizza(POS.products.find(x=>x.id===${p.id}), '${v.size_name}')" class="flex-1 min-w-0 py-2 px-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-stone-950 font-black border border-amber-600 shadow-2xs active:scale-95 transition flex flex-col items-center justify-center gap-0.5 cursor-pointer">
                    <span class="text-[10px] font-black uppercase tracking-wider truncate max-w-full">${v.size_name || 'Combo'}</span>
                    <span class="text-[13px] font-mono font-black">${currency}${v.price.toFixed(2)}</span>
                    <span class="text-[9px] font-extrabold flex items-center gap-0.5 opacity-90">+ Agregar</span>
                </button>
            `).join('');

            return `
                <div class="combo-card bg-white rounded-2xl border-2 border-amber-400/80 p-3.5 flex flex-col justify-between select-none shadow-xs hover:shadow-lg hover:border-amber-500 transition-all duration-200 group relative overflow-hidden cursor-pointer" onclick="POS.addSimplePizza(POS.products.find(x=>x.id===${p.id}), '${defaultVariantName}')">
                    <div>
                        <div class="flex items-center justify-between gap-1 mb-1.5">
                            <span class="text-[9.5px] font-black uppercase tracking-wider px-2 py-0.5 rounded-md bg-amber-100 text-amber-950 border border-amber-300 truncate flex items-center gap-1">
                                🎁 ${p.category_name || 'Combos'}
                            </span>
                            ${itemNum ? `
                                <span class="inline-flex items-center justify-center w-6 h-6 rounded-lg bg-stone-950 text-amber-400 font-black text-xs font-mono shadow-2xs flex-shrink-0">
                                    #${itemNum}
                                </span>
                            ` : ''}
                        </div>

                        <h4 class="font-black text-stone-950 text-[15px] sm:text-[16px] leading-snug group-hover:text-amber-800 transition-colors font-brand">
                            ${cleanDishName}
                        </h4>
                        
                        <p class="text-stone-500 text-[11px] mt-1 line-clamp-2 leading-relaxed font-normal min-h-[30px]">
                            ${p.description || 'Promoción especial con pizzas de la casa y acompañamientos.'}
                        </p>
                    </div>

                    <div class="mt-3 pt-2.5 border-t border-amber-200/60">
                        <div class="flex items-center gap-1.5 flex-wrap">
                            ${comboVariantsHtml}
                        </div>
                    </div>
                </div>
            `;
        }

        // --- CASO 3: BEBIDAS / PRODUCTOS GENERALES ---
        const isHot = p.category_name && (p.category_name.includes('Café') || p.category_name.includes('Caliente') || p.category_name.includes('Cafetería'));
        const badgeIcon = isHot ? '☕' : '🥤';
        const badgeBg = isHot ? 'bg-amber-100 text-amber-900 border-amber-300' : 'bg-sky-100 text-sky-900 border-sky-300';

        const drinkVariantsHtml = p.variants.map(v => `
            <button type="button" tabindex="-1" onclick="POS.addSimplePizza(POS.products.find(x=>x.id===${p.id}), '${v.size_name}')" class="flex-1 min-w-0 py-2 px-1 rounded-xl bg-stone-50 hover:bg-amber-500 hover:text-stone-950 text-stone-900 border border-stone-200 hover:border-amber-500 transition-all duration-150 flex flex-col items-center justify-center gap-0.5 shadow-2xs active:scale-95 cursor-pointer">
                <span class="text-[10px] font-black uppercase text-stone-600 truncate max-w-full">${v.size_name}</span>
                <span class="text-[13px] font-black font-mono text-stone-950">${currency}${v.price.toFixed(2)}</span>
                <span class="text-[9.5px] font-extrabold text-amber-700 flex items-center gap-0.5">+ Pedir</span>
            </button>
        `).join('');

        return `
            <div class="drink-card bg-white rounded-2xl border border-stone-200/90 p-3.5 flex flex-col justify-between select-none shadow-xs hover:shadow-lg hover:border-sky-400 transition-all duration-200 group relative overflow-hidden">
                <div>
                    <div class="flex items-center justify-between gap-1 mb-1.5">
                        <span class="text-[9.5px] font-black uppercase tracking-wider px-2 py-0.5 rounded-md border ${badgeBg} truncate">
                            ${badgeIcon} ${p.category_name}
                        </span>
                        ${itemNum ? `
                            <span class="inline-flex items-center justify-center w-6 h-6 rounded-lg bg-stone-900 text-amber-400 font-black text-xs font-mono shadow-2xs flex-shrink-0">
                                #${itemNum}
                            </span>
                        ` : ''}
                    </div>

                    <h4 class="font-black text-stone-950 text-[15px] sm:text-[16px] leading-snug group-hover:text-sky-800 transition-colors font-brand">
                        ${cleanDishName}
                    </h4>
                    
                    <p class="text-stone-500 text-[11px] mt-1 line-clamp-2 leading-relaxed font-normal min-h-[30px]">
                        ${p.description || 'Bebida fresca y deliciosa para acompañar.'}
                    </p>
                </div>

                <div class="mt-3 pt-2.5 border-t border-stone-100">
                    <div class="flex items-center gap-1.5 flex-wrap">
                        ${drinkVariantsHtml}
                    </div>
                </div>
            </div>
        `;
    },

    addSimplePizza(product, sizeName) {
        if (document.activeElement && typeof document.activeElement.blur === 'function') {
            document.activeElement.blur();
        }
        if (!product) return;

        const variant = (product.variants && product.variants.find(v => v.size_name === sizeName)) || (product.variants && product.variants[0]);
        if (!variant) return;

        const isCombo = (product.category_name || '').toLowerCase() === 'combos' || (product.name || '').toLowerCase().includes('combo');

        const existingIndex = !isCombo ? this.cart.findIndex(it => 
            it.product_id === product.id && 
            it.variant_id === variant.id && 
            (!it.modifiers || it.modifiers.length === 0) && 
            !it.notes && 
            it.num_flavors === 1 && 
            !it.is_custom_combo
        ) : -1;

        if (existingIndex !== -1) {
            this.cart[existingIndex].quantity += 1;
            this.cart[existingIndex].total_price = this.cart[existingIndex].quantity * this.cart[existingIndex].unit_price;
        } else {
            const cartItem = {
                product_id: product.id,
                product_name: product.name,
                category_name: product.category_name,
                variant_id: variant.id,
                variant_name: variant.size_name,
                flavor_details: isCombo ? '' : product.name,
                selected_flavor_ids: [],
                combo_mode: 'SINGLE',
                is_combo: isCombo,
                num_flavors: 1,
                is_custom_combo: isCombo,
                quantity: 1,
                unit_price: variant.price,
                total_price: variant.price,
                notes: '',
                modifiers: []
            };
            this.cart.push(cartItem);
        }

        this.renderCart();
        App.showToast(`Agregado: ${product.name} (${variant.size_name})`, 'success');
    },

    // --- PERSONALIZADOR DE PIZZAS (COMBINACIÓN DE SABORES + MODIFICADORES) ---
    openCustomizer(product, initialSizeName = null) {
        if (document.activeElement && typeof document.activeElement.blur === 'function') {
            document.activeElement.blur();
        }
        if (!product) return;

        let defaultSize = initialSizeName;
        if (!defaultSize && product.variants && product.variants.length > 0) {
            defaultSize = product.variants[0].size_name;
        }
        if (!defaultSize) {
            defaultSize = 'Personal (20 cm)';
        }

        this.customizer = {
            baseProduct: product,
            selectedSizeName: defaultSize,
            numFlavors: 1,
            flavors: [product],
            selectedModifiers: [],
            quantity: 1,
            notes: '',
            calculatedUnitPrice: 0.0
        };

        const modal = document.getElementById('pizzaCustomizerModal');
        document.getElementById('customizerPizzaTitle').innerText = product.name;
        document.getElementById('customizerPizzaDesc').innerText = product.description || '';

        this.setNumFlavors(1);
        this.selectCustomizerSize(defaultSize);

        document.getElementById('customizerNotesInput').value = '';
        document.getElementById('customizerQty').innerText = '1';

        modal.classList.remove('hidden');
        if (window.lucide) lucide.createIcons();
    },

    getPizzaProducts() {
        return (this.products || []).filter(p => {
            const cat = (p.category_name || '').toLowerCase();
            const name = (p.name || '').toLowerCase();
            if (cat === 'combos' || cat.includes('combo') || name.includes('combo')) {
                return false;
            }
            if (p.is_pizza === 1 || p.is_pizza === true) return true;
            return cat.includes('pizza') || cat.includes('clásica') || cat.includes('clasica') || cat.includes('especialidad');
        });
    },

    getSecondDefaultFlavor(mainProduct) {
        const pizzas = this.getPizzaProducts();
        return pizzas.find(p => p.id !== mainProduct.id) || mainProduct;
    },
    getThirdDefaultFlavor(mainProduct) {
        const pizzas = this.getPizzaProducts();
        return pizzas.filter(p => p.id !== mainProduct.id)[1] || mainProduct;
    },
    getFourthDefaultFlavor(mainProduct) {
        const pizzas = this.getPizzaProducts();
        return pizzas.filter(p => p.id !== mainProduct.id)[2] || mainProduct;
    },

    renderCustomizerSizeTabs() {
        const container = document.getElementById('customizerSizesContainer');
        if (!container || !this.customizer.baseProduct) return;

        const productVariants = this.customizer.baseProduct.variants || [];
        const sizes = productVariants.length > 0 
            ? productVariants.map(v => v.size_name)
            : ['Personal (20 cm)', 'Mediana (28 cm)', 'Familiar (35 cm)', 'Gigante (40 cm)'];

        container.innerHTML = sizes.map(sName => {
            const isSel = this.customizer.selectedSizeName === sName;
            const v = this.customizer.baseProduct.variants.find(x => x.size_name === sName);
            const price = v ? v.price : 0.0;

            const parts = sName.split('(');
            const mainName = parts[0].trim();
            const dimText = parts[1] ? `(${parts[1]}` : '';

            return `
                <button type="button" onclick="POS.selectCustomizerSize('${sName}')" class="py-2 px-1.5 rounded-xl border text-center transition-all cursor-pointer ${isSel ? 'border-amber-500 bg-amber-500 text-stone-950 font-black shadow-xs ring-1 ring-amber-500/30' : 'border-stone-200 bg-white hover:bg-stone-50 text-stone-700 font-bold'}">
                    <p class="text-xs font-black leading-tight">${mainName}</p>
                    ${dimText ? `<p class="text-[9.5px] opacity-75 font-mono">${dimText}</p>` : ''}
                    <p class="text-xs font-black font-mono mt-0.5 ${isSel ? 'text-stone-950' : 'text-amber-700'}">${App.getCurrency()}${price.toFixed(2)}</p>
                </button>
            `;
        }).join('');
    },

    isModifierAvailableForSize(mod, sizeName) {
        if (!mod) return false;
        const s = (sizeName || '').toLowerCase();
        if (s.includes('20') || s.includes('personal') || s.includes('pequeña')) {
            return mod.price_personal !== undefined && mod.price_personal !== null && mod.price_personal !== '';
        }
        if (s.includes('28') || s.includes('mediana')) {
            return mod.price_mediana !== undefined && mod.price_mediana !== null && mod.price_mediana !== '';
        }
        if (s.includes('35') || s.includes('familiar')) {
            return mod.price_familiar !== undefined && mod.price_familiar !== null && mod.price_familiar !== '';
        }
        if (s.includes('40') || s.includes('gigante') || s.includes('extragrande')) {
            return mod.price_gigante !== undefined && mod.price_gigante !== null && mod.price_gigante !== '';
        }
        return mod.price !== undefined && mod.price !== null && mod.price !== '';
    },

    getModifierPriceForSize(mod, sizeName) {
        if (!mod) return 0.0;
        const s = (sizeName || '').toLowerCase();
        if (s.includes('20') || s.includes('personal') || s.includes('pequeña')) {
            return (mod.price_personal !== undefined && mod.price_personal !== null && mod.price_personal !== '') ? parseFloat(mod.price_personal) : 0.75;
        }
        if (s.includes('28') || s.includes('mediana')) {
            return (mod.price_mediana !== undefined && mod.price_mediana !== null && mod.price_mediana !== '') ? parseFloat(mod.price_mediana) : 1.50;
        }
        if (s.includes('35') || s.includes('familiar')) {
            return (mod.price_familiar !== undefined && mod.price_familiar !== null && mod.price_familiar !== '') ? parseFloat(mod.price_familiar) : 2.25;
        }
        if (s.includes('40') || s.includes('gigante') || s.includes('extragrande')) {
            return (mod.price_gigante !== undefined && mod.price_gigante !== null && mod.price_gigante !== '') ? parseFloat(mod.price_gigante) : 3.00;
        }
        return parseFloat(mod.price || 1.50);
    },

    selectCustomizerSize(sizeName) {
        this.customizer.selectedSizeName = sizeName;

        // Deseleccionar modificadores que no estén disponibles en el nuevo tamaño
        this.customizer.selectedModifiers = (this.customizer.selectedModifiers || []).filter(selMod => {
            const fullMod = (this.modifiers || []).find(m => m.id === selMod.modifier_id || m.name === selMod.name);
            return fullMod ? this.isModifierAvailableForSize(fullMod, sizeName) : true;
        });

        // Actualizar precio de los modificadores activos al nuevo tamaño
        this.customizer.selectedModifiers.forEach(selMod => {
            const fullMod = (this.modifiers || []).find(m => m.id === selMod.modifier_id || m.name === selMod.name);
            if (fullMod) {
                selMod.price = this.getModifierPriceForSize(fullMod, sizeName);
            } else {
                let defaultExtra = 1.50;
                if (sizeName.includes('20') || sizeName.toLowerCase().includes('personal')) defaultExtra = 0.75;
                else if (sizeName.includes('28') || sizeName.toLowerCase().includes('mediana')) defaultExtra = 1.50;
                else if (sizeName.includes('35') || sizeName.toLowerCase().includes('familiar')) defaultExtra = 2.25;
                else if (sizeName.includes('40') || sizeName.toLowerCase().includes('gigante')) defaultExtra = 3.00;
                selMod.price = defaultExtra;
            }
        });

        this.renderCustomizerSizeTabs();
        this.renderCustomizerModifiers();
        this.recalculateCustomizerPrice();
    },

    setNumFlavors(num) {
        this.customizer.numFlavors = num;

        // Garantizar que todos los slots de sabores estén inicializados
        for (let i = 0; i < num; i++) {
            if (!this.customizer.flavors[i]) {
                if (i === 1) this.customizer.flavors[i] = this.getSecondDefaultFlavor(this.customizer.baseProduct);
                else if (i === 2) this.customizer.flavors[i] = this.getThirdDefaultFlavor(this.customizer.baseProduct);
                else if (i === 3) this.customizer.flavors[i] = this.getFourthDefaultFlavor(this.customizer.baseProduct);
                else this.customizer.flavors[i] = this.customizer.baseProduct;
            }
        }

        // Botones de número de sabores
        document.querySelectorAll('[data-combo-num]').forEach(btn => {
            const n = parseInt(btn.getAttribute('data-combo-num'));
            if (n === num) {
                btn.className = 'py-1.5 px-1.5 text-xs font-extrabold rounded-md bg-amber-500 text-stone-950 text-center shadow-xs transition cursor-pointer';
            } else {
                btn.className = 'py-1.5 px-1.5 text-xs font-bold rounded-md bg-white text-stone-700 hover:bg-stone-50 border border-stone-200 text-center transition cursor-pointer';
            }
        });

        this.renderFlavorSelectors();
        this.updateVisualDisc();
        this.recalculateCustomizerPrice();
    },

    renderFlavorSelectors() {
        const container = document.getElementById('flavorSelectorsContainer');
        if (!container) return;

        const num = this.customizer.numFlavors;
        const pizzaList = this.getPizzaProducts();

        let html = '';
        for (let i = 0; i < num; i++) {
            const currentSelected = this.customizer.flavors[i] || this.customizer.baseProduct;
            let percentLabel = '';
            let partLabel = `Parte #${i + 1}`;

            if (num === 1) {
                percentLabel = '100%';
                partLabel = 'Pizza Completa';
            } else if (num === 2) {
                percentLabel = '50% (1/2)';
                partLabel = `Mitad #${i + 1}`;
            } else if (num === 3) {
                percentLabel = i === 0 ? '50% (1/2)' : '25% (1/4)';
                partLabel = i === 0 ? 'Mitad Principal' : `Cuarto #${i}`;
            } else if (num === 4) {
                percentLabel = '25% (1/4)';
                partLabel = `Cuarto #${i + 1}`;
            }

            const spanClass = (num === 1) ? 'sm:col-span-2' : '';
            html += `
                <div class="p-2 bg-stone-50 rounded-xl border border-stone-200 space-y-1 shadow-2xs ${spanClass}">
                    <label class="text-[10.5px] font-black text-stone-700 flex items-center justify-between">
                        <span class="flex items-center gap-1 font-brand">🍕 ${partLabel}</span>
                        <span class="text-amber-900 font-mono font-black bg-amber-200/90 px-1.5 py-0.5 rounded text-[9.5px]">${percentLabel}</span>
                    </label>
                    <select onchange="POS.onFlavorChange(${i}, parseInt(this.value))" class="w-full py-1 px-2 border border-stone-300 rounded-lg text-xs font-bold bg-white text-stone-900 focus:border-amber-500 focus:ring-1 focus:ring-amber-500 outline-none">
                        ${pizzaList.map(p => `
                            <option value="${p.id}" ${p.id === currentSelected.id ? 'selected' : ''}>
                                ${p.name}
                            </option>
                        `).join('')}
                    </select>
                </div>
            `;
        }

        container.innerHTML = html;
    },

    onFlavorChange(index, productId) {
        const prod = this.products.find(p => p.id === productId);
        if (prod) {
            this.customizer.flavors[index] = prod;
            this.updateVisualDisc();
            this.recalculateCustomizerPrice();
        }
    },

    updateVisualDisc() {
        const disc = document.getElementById('pizzaVisualDisc');
        const descEl = document.getElementById('visualFlavorsList');
        if (!disc) return;

        const num = this.customizer.numFlavors;

        if (num === 1) {
            disc.innerHTML = `
                <div class="w-full h-full flex items-center justify-center bg-amber-100 text-stone-900 font-black text-[10px]">
                    100%
                </div>
            `;
        } else if (num === 2) {
            disc.innerHTML = `
                <div class="absolute left-0 top-0 w-1/2 h-full bg-amber-100 border-r-2 border-dashed border-amber-600 flex items-center justify-center">
                    <span class="text-[9px] font-black text-stone-900 rotate-[-90deg]">1/2 (50%)</span>
                </div>
                <div class="absolute right-0 top-0 w-1/2 h-full bg-orange-100 flex items-center justify-center">
                    <span class="text-[9px] font-black text-stone-900 rotate-[90deg]">1/2 (50%)</span>
                </div>
            `;
        } else if (num === 3) {
            disc.innerHTML = `
                <div class="absolute left-0 top-0 w-full h-1/2 bg-amber-100 border-b-2 border-dashed border-amber-600 flex items-center justify-center">
                    <span class="text-[9px] font-black text-stone-900">1/2 (50%)</span>
                </div>
                <div class="absolute left-0 bottom-0 w-1/2 h-1/2 bg-orange-100 border-r-2 border-dashed border-amber-600 flex items-center justify-center">
                    <span class="text-[9px] font-black text-stone-900">1/4 (25%)</span>
                </div>
                <div class="absolute right-0 bottom-0 w-1/2 h-1/2 bg-rose-100 flex items-center justify-center">
                    <span class="text-[9px] font-black text-stone-900">1/4 (25%)</span>
                </div>
            `;
        } else if (num === 4) {
            disc.innerHTML = `
                <div class="grid grid-cols-2 grid-rows-2 w-full h-full">
                    <div class="bg-amber-100 border-r border-b border-dashed border-amber-600 flex items-center justify-center text-[9px] font-black">1/4</div>
                    <div class="bg-orange-100 border-b border-dashed border-amber-600 flex items-center justify-center text-[9px] font-black">1/4</div>
                    <div class="bg-rose-100 border-r border-dashed border-amber-600 flex items-center justify-center text-[9px] font-black">1/4</div>
                    <div class="bg-sky-100 flex items-center justify-center text-[9px] font-black">1/4</div>
                </div>
            `;
        }

        if (descEl) {
            let listHtml = '';
            for (let i = 0; i < num; i++) {
                const p = this.customizer.flavors[i] || this.customizer.baseProduct;
                let portionText = '';
                if (num === 1) portionText = 'Completa (100%)';
                else if (num === 2) portionText = '1/2 (50%)';
                else if (num === 3) portionText = i === 0 ? '1/2 (50%)' : '1/4 (25%)';
                else if (num === 4) portionText = '1/4 (25%)';
                listHtml += `<div class="text-[11px] font-bold text-stone-200 leading-tight">🍕 ${portionText}: ${p.name}</div>`;
            }
            descEl.innerHTML = listHtml;
        }
    },

    // --- MODIFICADORES DINÁMICOS Y EDITABLES POR TAMAÑO ---
    // Personal ($0.75) | Mediana ($1.50) | Familiar ($2.25) | Gigante ($3.00)
    renderCustomizerModifiers() {
        const container = document.getElementById('customizerModifiersContainer');
        if (!container) return;

        const sizeName = this.customizer.selectedSizeName || 'Personal (20 cm)';
        
        let modsList = (this.modifiers && this.modifiers.length > 0) ? this.modifiers : [
            { id: 1, name: 'Extra Queso Mozzarella', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 2, name: 'Extra Champiñones', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 3, name: 'Extra Proteína (Pollo, Carne, Tocino...)', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 }
        ];

        const availableMods = modsList.filter(m => this.isModifierAvailableForSize(m, sizeName));

        if (availableMods.length === 0) {
            container.innerHTML = `
                <div class="py-3 px-2 text-center text-stone-400 font-bold text-xs bg-stone-50 rounded-xl border border-stone-200">
                    No hay extras configurados para este tamaño
                </div>
            `;
            return;
        }

        container.innerHTML = availableMods.map(m => {
            const extraPrice = this.getModifierPriceForSize(m, sizeName);
            const isChecked = this.customizer.selectedModifiers.some(x => x.name === m.name || x.modifier_id === m.id);
            return `
                <label class="flex items-center justify-between p-2 rounded-xl border cursor-pointer select-none text-xs transition gap-2 ${isChecked ? 'border-amber-500 bg-amber-50 font-bold text-amber-950 shadow-2xs ring-1 ring-amber-500/20' : 'border-stone-200 bg-white hover:bg-stone-50 text-stone-700'}">
                    <div class="flex items-center gap-2 min-w-0">
                        <input type="checkbox" onchange="POS.toggleCustomizerModifier(${m.id}, '${m.name.replace(/'/g, "\\'")}', ${extraPrice}, this.checked)" ${isChecked ? 'checked' : ''} class="w-4 h-4 text-amber-600 rounded border-stone-300 focus:ring-amber-500 flex-shrink-0 cursor-pointer">
                        <span class="font-bold text-stone-900 text-xs leading-tight truncate" title="${m.name}">${m.name}</span>
                    </div>
                    <span class="font-black font-mono text-amber-950 bg-amber-100 px-1.5 py-0.5 rounded border border-amber-300 text-[10.5px] flex-shrink-0">+${App.getCurrency()}${extraPrice.toFixed(2)}</span>
                </label>
            `;
        }).join('');
    },

    toggleCustomizerModifier(modId, name, price, isChecked) {
        if (isChecked) {
            if (!this.customizer.selectedModifiers.some(x => x.modifier_id === modId || x.name === name)) {
                this.customizer.selectedModifiers.push({ modifier_id: modId, name: name, price: price });
            }
        } else {
            this.customizer.selectedModifiers = this.customizer.selectedModifiers.filter(x => x.modifier_id !== modId && x.name !== name);
        }
        this.recalculateCustomizerPrice();
    },

    appendCustomizerNote(text) {
        const input = document.getElementById('customizerNotesInput');
        if (!input) return;
        const current = input.value.trim();
        if (!current) {
            input.value = text;
        } else if (!current.toLowerCase().includes(text.toLowerCase())) {
            input.value = `${current}, ${text}`;
        }
        input.focus();
    },

    changeCustomizerQty(delta) {
        this.customizer.quantity = Math.max(1, this.customizer.quantity + delta);
        document.getElementById('customizerQty').innerText = this.customizer.quantity;
        this.recalculateCustomizerPrice();
    },

    // --- CÁLCULO: EL VALOR BASE ES EL MAYOR PRECIO DE LAS PIZZAS SELECCIONADAS ---
    recalculateCustomizerPrice() {
        const sizeName = this.customizer.selectedSizeName || 'Personal (20 cm)';
        const num = this.customizer.numFlavors;

        // Se toma el precio de la pizza con mayor valor entre los sabores elegidos
        let maxPizzaPrice = 0.0;
        for (let i = 0; i < num; i++) {
            const p = this.customizer.flavors[i] || this.customizer.baseProduct;
            if (p && p.variants) {
                const v = p.variants.find(x => x.size_name === sizeName) || p.variants[0];
                const pPrice = v ? parseFloat(v.price) : 0.0;
                if (pPrice > maxPizzaPrice) {
                    maxPizzaPrice = pPrice;
                }
            }
        }

        let pizzaBasePrice = Math.round(maxPizzaPrice * 100) / 100;

        // Sincronizar precio de cada modificador activo según su tamaño correspondiente
        let modsTotal = 0.0;
        this.customizer.selectedModifiers.forEach(selMod => {
            const fullMod = (this.modifiers || []).find(m => m.id === selMod.modifier_id || m.name === selMod.name);
            const mPrice = fullMod ? this.getModifierPriceForSize(fullMod, sizeName) : this.getModifierPriceForSize(selMod, sizeName);
            selMod.price = mPrice;
            modsTotal += mPrice;
        });

        const unitPrice = pizzaBasePrice + modsTotal;
        const total = unitPrice * this.customizer.quantity;

        this.customizer.calculatedUnitPrice = unitPrice;

        const el = document.getElementById('customizerTotalPrice');
        if (el) {
            el.innerText = `${App.getCurrency()}${total.toFixed(2)}`;
        }
    },

    addCustomPizzaToCart() {
        const num = this.customizer.numFlavors;
        const sizeName = this.customizer.selectedSizeName || 'Personal (20 cm)';
        const notes = document.getElementById('customizerNotesInput') ? document.getElementById('customizerNotesInput').value.trim() : '';

        const f0 = this.customizer.flavors[0] || this.customizer.baseProduct;
        const f1 = this.customizer.flavors[1] || this.getSecondDefaultFlavor(this.customizer.baseProduct);
        const f2 = this.customizer.flavors[2] || this.getThirdDefaultFlavor(this.customizer.baseProduct);
        const f3 = this.customizer.flavors[3] || this.getFourthDefaultFlavor(this.customizer.baseProduct);

        // Descripción de combinación exacta
        let comboDesc = '';
        if (num === 1) {
            comboDesc = f0.name;
        } else if (num === 2) {
            comboDesc = `1/2 ${f0.name} + 1/2 ${f1.name}`;
        } else if (num === 3) {
            comboDesc = `1/2 ${f0.name} + 1/4 ${f1.name} + 1/4 ${f2.name}`;
        } else if (num === 4) {
            comboDesc = `1/4 ${f0.name} + 1/4 ${f1.name} + 1/4 ${f2.name} + 1/4 ${f3.name}`;
        }

        const baseVariant = (this.customizer.baseProduct && this.customizer.baseProduct.variants)
            ? (this.customizer.baseProduct.variants.find(v => v.size_name === sizeName) || this.customizer.baseProduct.variants[0])
            : null;

        const cartItem = {
            product_id: this.customizer.baseProduct.id,
            product_name: num === 1 ? this.customizer.baseProduct.name : `Pizza Combinada (${num} Sabores)`,
            variant_id: baseVariant ? baseVariant.id : null,
            variant_name: sizeName,
            flavor_details: comboDesc,
            num_flavors: num,
            is_custom_combo: num > 1,
            quantity: this.customizer.quantity || 1,
            unit_price: this.customizer.calculatedUnitPrice,
            total_price: this.customizer.calculatedUnitPrice * (this.customizer.quantity || 1),
            notes: notes,
            modifiers: [...this.customizer.selectedModifiers]
        };

        this.cart.push(cartItem);
        this.closeCustomizerModal();
        this.renderCart();
        App.showToast(`¡${cartItem.product_name} agregada!`, 'success');
    },

    closeCustomizerModal() {
        document.getElementById('pizzaCustomizerModal').classList.add('hidden');
    },

    isPizzaItem(item) {
        if (!item) return false;
        if (this.isComboItem(item)) return false;
        if (item.flavor_details && item.is_custom_combo) return true;
        const p = (this.products || []).find(prod => prod.id === item.product_id);
        if (p && (p.is_pizza === 1 || p.is_pizza === true || (p.category_name || '').toLowerCase().includes('pizza'))) {
            return true;
        }
        const vName = (item.variant_name || '').toLowerCase();
        if (vName.includes('personal') || vName.includes('mediana') || vName.includes('familiar') || vName.includes('gigante') || vName.includes('20') || vName.includes('28') || vName.includes('35') || vName.includes('40')) {
            return true;
        }
        return false;
    },

    isComboItem(item) {
        if (!item) return false;
        if (item.is_combo) return true;
        const cat = (item.category_name || '').toLowerCase();
        if (cat === 'combos' || cat.includes('combo')) return true;
        const name = (item.product_name || '').toLowerCase();
        if (name.includes('combo')) return true;
        const p = (this.products || []).find(prod => prod.id === item.product_id);
        if (p) {
            const pCat = (p.category_name || '').toLowerCase();
            if (pCat === 'combos' || pCat.includes('combo')) return true;
            if ((p.name || '').toLowerCase().includes('combo')) return true;
        }
        return false;
    },

    getComboAvailablePizzas(comboProductId) {
        return (this.products || []).filter(p => {
            if (comboProductId && p.id === comboProductId) return false;
            const cat = (p.category_name || '').toLowerCase();
            const name = (p.name || '').toLowerCase();
            if (cat === 'combos' || cat.includes('combo') || name.includes('combo')) return false;
            if (p.is_pizza === 1 || p.is_pizza === true) return true;
            return cat.includes('pizza') || cat.includes('clásica') || cat.includes('clasica') || cat.includes('especialidad');
        });
    },

    onComboFlavorSelectChange(idx, pizzaIdVal) {
        if (!pizzaIdVal) return;
        const pizzaId = parseInt(pizzaIdVal, 10);
        this.addComboFlavor(idx, pizzaId);
    },

    addComboFlavor(idx, pizzaId) {
        if (!this.cart[idx]) return;
        const item = this.cart[idx];
        const availablePizzas = this.getComboAvailablePizzas(item.product_id);
        const targetPizza = availablePizzas.find(p => p.id === pizzaId);
        if (!targetPizza) return;

        item.selected_flavor_ids = item.selected_flavor_ids || [];
        item.selected_flavor_ids.push(pizzaId);

        this._updateComboFlavorDetails(item);
        this.renderCart();
        const shortName = this.getPizzaShortFlavorName(targetPizza.name);
        App.showToast(`Sabor agregado: ${shortName}`, 'success', 1500);
    },

    removeComboFlavor(idx, flavorIndex) {
        if (!this.cart[idx]) return;
        const item = this.cart[idx];
        if (!item.selected_flavor_ids || item.selected_flavor_ids.length === 0) return;

        item.selected_flavor_ids.splice(flavorIndex, 1);
        this._updateComboFlavorDetails(item);
        this.renderCart();
        App.showToast('Sabor removido', 'info', 1500);
    },

    clearComboFlavors(idx) {
        if (!this.cart[idx]) return;
        this.cart[idx].selected_flavor_ids = [];
        this.cart[idx].flavor_details = '';
        this.cart[idx].is_custom_combo = false;
        this.renderCart();
        App.showToast('Sabores limpiados', 'info', 1500);
    },

    _updateComboFlavorDetails(item) {
        if (!item.selected_flavor_ids || item.selected_flavor_ids.length === 0) {
            item.flavor_details = '';
            item.is_custom_combo = false;
            return;
        }

        const availablePizzas = this.getComboAvailablePizzas(item.product_id);
        const flavorNames = item.selected_flavor_ids.map(id => {
            const p = availablePizzas.find(x => x.id === id) || (this.products || []).find(x => x.id === id);
            return p ? this.getPizzaShortFlavorName(p.name) : 'Pizza';
        });

        if (flavorNames.length === 1) {
            item.flavor_details = `Pizza: ${flavorNames[0]}`;
        } else {
            // Combos con 2 o más pizzas
            item.flavor_details = flavorNames.map((name, i) => `P${i + 1}: ${name}`).join(' • ');
        }
        item.is_custom_combo = true;
    },

    getPizzaShortFlavorName(fullName) {
        if (!fullName) return '';
        let name = fullName.trim();
        const match = name.match(/^(\d+)\.\s*(.*)$/);
        const num = match ? match[1] + '. ' : '';
        let rest = match ? match[2] : name;
        
        rest = rest.replace(/2 Ingredientes/i, '2 Ing.')
                   .replace(/3 Ingredientes/i, '3 Ing.')
                   .replace(/3 Proteínas/i, '3 Prot.')
                   .replace(/4 Ingredientes \+ 3 Vegetales/i, '4 Ing.+Veg')
                   .replace(/Tropi-Hawayana/i, 'Hawayana')
                   .replace(/Picante - Carnívora/i, 'Carnívora')
                   .replace(/Chocolatosa/i, 'Choco')
                   .replace(/Campirana/i, 'Campirana')
                   .replace(/Vegetariana/i, 'Vegetariana');
        
        if (rest.length > 20) {
            rest = rest.substring(0, 19) + '…';
        }
        return `${num}${rest}`;
    },

    renderCartItemComboFlavorsSection(item, idx) {
        const availablePizzas = this.getComboAvailablePizzas(item.product_id);
        if (!availablePizzas || availablePizzas.length === 0) return '';

        const selectedIds = item.selected_flavor_ids || [];

        // Opciones del desplegable (excluyendo el combo mismo y cualquier combo)
        const optionsHtml = availablePizzas.map(p => {
            const shortName = this.getPizzaShortFlavorName(p.name);
            return `<option value="${p.id}">🍕 ${shortName}</option>`;
        }).join('');

        // Badges de pizzas seleccionadas (cada pizza es de 1 solo sabor)
        const badgesHtml = selectedIds.map((id, fIdx) => {
            const p = availablePizzas.find(x => x.id === id) || (this.products || []).find(x => x.id === id);
            const shortName = p ? this.getPizzaShortFlavorName(p.name) : 'Pizza';
            const pizzaNum = fIdx + 1;
            return `
                <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-black bg-amber-500 text-stone-950 border border-amber-600 shadow-2xs">
                    <span>🍕 Pizza ${pizzaNum}: ${shortName}</span>
                    <button type="button" 
                            onclick="POS.removeComboFlavor(${idx}, ${fIdx})" 
                            class="text-stone-950 hover:text-red-900 ml-1 cursor-pointer font-black text-xs" 
                            title="Quitar esta pizza">✕</button>
                </span>
            `;
        }).join('');

        const nextPizzaNum = selectedIds.length + 1;
        const placeholderText = selectedIds.length === 0 
            ? '➕ Seleccionar Sabor de Pizza...' 
            : `➕ Seleccionar Sabor (Pizza ${nextPizzaNum})...`;

        return `
            <div class="mt-2 pt-1.5 border-t border-stone-200/60">
                <div class="flex items-center justify-between mb-1">
                    <span class="text-[9.5px] font-extrabold text-stone-400 uppercase tracking-wider select-none flex items-center gap-1">
                        <i data-lucide="pizza" class="w-2.5 h-2.5 text-amber-500"></i> Sabores de Pizza:
                    </span>
                    ${selectedIds.length > 0 ? `
                        <div class="flex items-center gap-1.5">
                            <span class="text-[9px] font-bold text-amber-800 font-mono">${selectedIds.length} pizza${selectedIds.length === 1 ? '' : 's'}</span>
                            <button type="button" onclick="POS.clearComboFlavors(${idx})" class="text-[9px] text-stone-400 hover:text-red-600 font-semibold underline cursor-pointer" title="Limpiar todos los sabores">Limpiar</button>
                        </div>
                    ` : ''}
                </div>
                <div class="flex items-center gap-1.5">
                    <select onchange="POS.onComboFlavorSelectChange(${idx}, this.value); this.value='';" 
                            class="w-full text-[10.5px] font-bold py-1 px-2 bg-white text-stone-700 border border-stone-300 rounded-lg focus:ring-1 focus:ring-amber-500 focus:outline-hidden cursor-pointer shadow-2xs truncate">
                        <option value="">${placeholderText}</option>
                        ${optionsHtml}
                    </select>
                </div>
                ${badgesHtml ? `
                    <div class="flex items-center gap-1 flex-wrap mt-1">
                        ${badgesHtml}
                    </div>
                ` : `
                    <div class="mt-1 text-[9px] text-amber-700 italic font-bold">
                        ⚠️ Selecciona el sabor en el desplegable
                    </div>
                `}
            </div>
        `;
    },

    onCartItemExtraSelectChange(idx, modIdVal) {
        if (!modIdVal) return;
        const modId = parseInt(modIdVal, 10);
        this.toggleCartItemExtraDirect(idx, modId);
    },

    removeCartItemModifier(idx, modId, modName) {
        if (!this.cart[idx]) return;
        const item = this.cart[idx];
        if (!item.modifiers) return;

        const existingIdx = item.modifiers.findIndex(x => (modId && (x.modifier_id === modId || x.id === modId)) || (modName && x.name === modName));
        if (existingIdx >= 0) {
            const removed = item.modifiers.splice(existingIdx, 1)[0];
            const newModsTotal = item.modifiers.reduce((sum, m) => sum + parseFloat(m.price || 0), 0);
            item.unit_price = Math.round(((item.base_unit_price || 0) + newModsTotal) * 100) / 100;
            item.total_price = Math.round((item.unit_price * item.quantity) * 100) / 100;
            this.renderCart();
            App.showToast(`Extra removido: ${this.getModifierShortLabel(removed.name)}`, 'info', 1500);
        }
    },

    renderCartItemExtrasDesplegable(item, idx) {
        const sizeName = item.variant_name || 'Mediana (28 cm)';
        let modsList = (this.modifiers && this.modifiers.length > 0) ? this.modifiers.filter(m => m.is_active !== 0) : [
            { id: 1, name: 'Extra Queso Mozzarella', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 2, name: 'Extra Champiñones', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 3, name: 'Extra Proteína (Pollo, Carne, Tocino, Peperoni, Salami o Jamón)', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 }
        ];

        const currentMods = item.modifiers || [];
        const availableMods = modsList.filter(m => this.isModifierAvailableForSize(m, sizeName));

        const optionsHtml = availableMods.map(m => {
            const extraPrice = this.getModifierPriceForSize(m, sizeName);
            const isSelected = currentMods.some(x => x.name === m.name || x.modifier_id === m.id);
            const shortName = this.getModifierShortLabel(m.name);
            return `<option value="${m.id}">${isSelected ? '✓ ' : '+ '}${shortName} (+$${extraPrice.toFixed(2)})${isSelected ? ' [Ya agregado - clic para quitar]' : ''}</option>`;
        }).join('');

        const badgesHtml = currentMods.map(m => {
            const shortName = this.getModifierShortLabel(m.name);
            return `
                <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-black bg-amber-500 text-stone-950 border border-amber-600 shadow-2xs">
                    <i data-lucide="check" class="w-2.5 h-2.5 stroke-[3]"></i>
                    <span>${shortName} (+$${parseFloat(m.price || 0).toFixed(2)})</span>
                    <button type="button" onclick="POS.removeCartItemModifier(${idx}, ${m.modifier_id || m.id || 0}, '${(m.name || '').replace(/'/g, "\\'")}')" class="text-stone-950 hover:text-red-900 ml-0.5 cursor-pointer font-black" title="Quitar este extra">✕</button>
                </span>
            `;
        }).join('');

        return `
            <div class="mt-2 pt-1.5 border-t border-stone-200/60">
                <div class="flex items-center justify-between mb-1">
                    <span class="text-[9.5px] font-extrabold text-stone-400 uppercase tracking-wider select-none flex items-center gap-1">
                        <i data-lucide="sparkles" class="w-2.5 h-2.5 text-amber-500"></i> Extras:
                    </span>
                    ${currentMods.length > 0 ? `
                        <span class="text-[9px] font-bold text-amber-800 font-mono">${currentMods.length} agregado${currentMods.length === 1 ? '' : 's'}</span>
                    ` : ''}
                </div>
                <div class="flex items-center gap-1.5">
                    <select onchange="POS.onCartItemExtraSelectChange(${idx}, this.value); this.value='';" 
                            class="w-full text-[10.5px] font-bold py-1 px-2 bg-white text-stone-700 border border-stone-300 rounded-lg focus:ring-1 focus:ring-amber-500 focus:outline-hidden cursor-pointer shadow-2xs truncate">
                        <option value="">➕ Seleccionar Extra...</option>
                        ${optionsHtml}
                    </select>
                </div>
                ${badgesHtml ? `
                    <div class="flex items-center gap-1 flex-wrap mt-1">
                        ${badgesHtml}
                    </div>
                ` : ''}
            </div>
        `;
    },

    getModifierShortLabel(name) {
        if (!name) return 'Extra';
        let s = name.trim();
        if (s.toLowerCase().startsWith('extra ')) {
            s = s.substring(6).trim();
        }
        if (s.includes('(')) {
            s = s.split('(')[0].trim();
        }
        return s;
    },

    toggleCartItemExtraDirect(idx, modId) {
        if (!this.cart[idx]) return;
        const item = this.cart[idx];
        const sizeName = item.variant_name || 'Mediana (28 cm)';

        let modsList = (this.modifiers && this.modifiers.length > 0) ? this.modifiers.filter(m => m.is_active !== 0) : [
            { id: 1, name: 'Extra Queso Mozzarella', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 2, name: 'Extra Champiñones', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 3, name: 'Extra Proteína (Pollo, Carne, Tocino, Peperoni, Salami o Jamón)', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 }
        ];

        const targetMod = modsList.find(m => m.id === modId);
        if (!targetMod) return;

        if (!this.isModifierAvailableForSize(targetMod, sizeName)) {
            App.showToast(`El extra "${targetMod.name}" no está disponible para ${sizeName}`, 'warning');
            return;
        }

        const extraPrice = this.getModifierPriceForSize(targetMod, sizeName);

        if (!item.modifiers) item.modifiers = [];

        // Asegurar que el precio base de la pizza esté fijado
        const currentModsTotal = item.modifiers.reduce((sum, m) => sum + parseFloat(m.price || 0), 0);
        if (item.base_unit_price === undefined) {
            item.base_unit_price = Math.max(0, item.unit_price - currentModsTotal);
        }

        const existingIdx = item.modifiers.findIndex(x => x.name === targetMod.name || x.modifier_id === targetMod.id);
        const shortName = this.getModifierShortLabel(targetMod.name);

        if (existingIdx >= 0) {
            // Quitar el extra
            item.modifiers.splice(existingIdx, 1);
            App.showToast(`Extra quitado: ${shortName}`, 'info', 2000);
        } else {
            // Agregar el extra
            item.modifiers.push({
                modifier_id: targetMod.id,
                name: targetMod.name,
                price: extraPrice
            });
            App.showToast(`Extra agregado: ${shortName} (+$${extraPrice.toFixed(2)})`, 'success', 2000);
        }

        // Recalcular precios
        const newModsTotal = item.modifiers.reduce((sum, m) => sum + parseFloat(m.price || 0), 0);
        item.unit_price = Math.round((item.base_unit_price + newModsTotal) * 100) / 100;
        item.total_price = Math.round((item.unit_price * item.quantity) * 100) / 100;

        this.renderCart();
    },

    renderCartItemMinimalExtrasChips(item, idx) {
        const sizeName = item.variant_name || 'Mediana (28 cm)';
        let modsList = (this.modifiers && this.modifiers.length > 0) ? this.modifiers.filter(m => m.is_active !== 0) : [
            { id: 1, name: 'Extra Queso Mozzarella', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 2, name: 'Extra Champiñones', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 3, name: 'Extra Proteína (Pollo, Carne, Tocino, Peperoni, Salami o Jamón)', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 }
        ];

        const currentMods = item.modifiers || [];
        const availableMods = modsList.filter(m => this.isModifierAvailableForSize(m, sizeName));

        // 1. Chips de los modificadores estándar
        const chipsHtml = availableMods.map(m => {
            const extraPrice = this.getModifierPriceForSize(m, sizeName);
            const shortName = this.getModifierShortLabel(m.name);
            const isSelected = currentMods.some(x => x.name === m.name || x.modifier_id === m.id);

            if (isSelected) {
                return `
                    <button type="button" 
                            onclick="POS.toggleCartItemExtraDirect(${idx}, ${m.id})" 
                            title="${m.name} (Clic para quitar extra)" 
                            class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-black bg-amber-500 text-stone-950 border border-amber-600 shadow-2xs hover:bg-amber-400 transition active:scale-95 cursor-pointer select-none">
                        <i data-lucide="check" class="w-2.5 h-2.5 stroke-[3]"></i>
                        <span>${shortName}</span>
                        <span class="font-mono text-[9px] font-bold text-stone-900 opacity-90">+$${extraPrice.toFixed(2)}</span>
                    </button>
                `;
            } else {
                return `
                    <button type="button" 
                            onclick="POS.toggleCartItemExtraDirect(${idx}, ${m.id})" 
                            title="Agregar ${m.name} (+$${extraPrice.toFixed(2)})" 
                            class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-white hover:bg-stone-100 text-stone-600 hover:text-stone-900 border border-stone-200 hover:border-stone-300 transition active:scale-95 cursor-pointer select-none">
                        <span class="text-stone-400 font-bold">+</span>
                        <span>${shortName}</span>
                        <span class="font-mono text-[9px] text-stone-400 font-normal">$${extraPrice.toFixed(2)}</span>
                    </button>
                `;
            }
        }).join('');

        // 2. Si hubiera modificadores personalizados que no están en modsList
        const customMods = currentMods.filter(cm => !modsList.some(m => m.id === cm.modifier_id || m.name === cm.name));
        const customHtml = customMods.map(cm => `
            <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-black bg-amber-100 text-amber-950 border border-amber-300">
                <span>${cm.name}</span>
                <span class="font-mono text-[9px] font-bold">+$${parseFloat(cm.price || 0).toFixed(2)}</span>
            </span>
        `).join('');

        return chipsHtml + customHtml;
    },

    // Estado para edición de extras sobre un item del carrito
    cartExtrasState: {
        itemIndex: null,
        basePrice: 0.0,
        sizeName: 'Personal (20 cm)',
        selectedModifiers: []
    },

    openCartItemExtrasModal(index) {
        if (!this.cart[index]) return;
        const item = this.cart[index];
        const sizeName = item.variant_name || 'Mediana (28 cm)';

        // Calcular o recuperar precio base de la pizza sin modificadores
        const currentModsTotal = (item.modifiers || []).reduce((sum, m) => sum + parseFloat(m.price || 0), 0);
        const basePrice = item.base_unit_price !== undefined ? item.base_unit_price : Math.max(0, item.unit_price - currentModsTotal);
        item.base_unit_price = basePrice;

        this.cartExtrasState = {
            itemIndex: index,
            basePrice: basePrice,
            sizeName: sizeName,
            selectedModifiers: (item.modifiers || []).map(m => ({ ...m }))
        };

        const titleEl = document.getElementById('cartItemExtrasPizzaName');
        const badgeEl = document.getElementById('cartItemExtrasSizeBadge');
        if (titleEl) titleEl.innerText = `${item.product_name} ${item.flavor_details ? `(${item.flavor_details})` : ''}`;
        if (badgeEl) badgeEl.innerText = sizeName;

        this.renderCartExtrasList();
        this.updateCartExtrasSummary();

        document.getElementById('cartItemExtrasModal')?.classList.remove('hidden');
        if (window.lucide) lucide.createIcons();
    },

    renderCartExtrasList() {
        const container = document.getElementById('cartItemExtrasListContainer');
        if (!container) return;

        const sizeName = this.cartExtrasState.sizeName;
        let modsList = (this.modifiers && this.modifiers.length > 0) ? this.modifiers.filter(m => m.is_active !== 0) : [
            { id: 1, name: 'Extra Queso Mozzarella', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 2, name: 'Extra Champiñones', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 },
            { id: 3, name: 'Extra Proteína (Pollo, Carne, Tocino, Peperoni, Salami o Jamón)', price_personal: 0.75, price_mediana: 1.50, price_familiar: 2.25, price_gigante: 3.00 }
        ];

        const availableMods = modsList.filter(m => this.isModifierAvailableForSize(m, sizeName));

        if (availableMods.length === 0) {
            container.innerHTML = `
                <div class="py-4 px-2 text-center text-stone-400 font-bold text-xs bg-stone-50 rounded-xl border border-stone-200">
                    No hay extras configurados para este tamaño
                </div>
            `;
            return;
        }

        container.innerHTML = availableMods.map(m => {
            const extraPrice = this.getModifierPriceForSize(m, sizeName);
            const isChecked = this.cartExtrasState.selectedModifiers.some(x => x.name === m.name || x.modifier_id === m.id);

            return `
                <label class="flex items-center justify-between p-3 rounded-2xl border cursor-pointer select-none text-xs transition-all ${isChecked ? 'border-amber-500 bg-amber-50 font-black text-amber-950 shadow-xs' : 'border-stone-200 bg-white hover:bg-stone-50 text-stone-700'}">
                    <div class="flex items-center gap-2.5">
                        <input type="checkbox" onchange="POS.toggleCartItemExtra(${m.id}, '${m.name.replace(/'/g, "\\'")}', ${extraPrice}, this.checked)" ${isChecked ? 'checked' : ''} class="w-4 h-4 text-amber-600 rounded border-stone-300 focus:ring-amber-500">
                        <span class="font-bold text-stone-800">${m.name}</span>
                    </div>
                    <span class="font-black font-mono text-amber-950 bg-amber-100 px-2 py-0.5 rounded-lg border border-amber-300">+${App.getCurrency()}${extraPrice.toFixed(2)}</span>
                </label>
            `;
        }).join('');
    },

    toggleCartItemExtra(modId, name, price, isChecked) {
        if (isChecked) {
            if (!this.cartExtrasState.selectedModifiers.some(x => x.modifier_id === modId || x.name === name)) {
                this.cartExtrasState.selectedModifiers.push({ modifier_id: modId, name: name, price: price });
            }
        } else {
            this.cartExtrasState.selectedModifiers = this.cartExtrasState.selectedModifiers.filter(x => x.modifier_id !== modId && x.name !== name);
        }
        this.renderCartExtrasList();
        this.updateCartExtrasSummary();
    },

    updateCartExtrasSummary() {
        const curr = App.getCurrency();
        const base = this.cartExtrasState.basePrice || 0;
        const extrasTotal = this.cartExtrasState.selectedModifiers.reduce((sum, m) => sum + parseFloat(m.price || 0), 0);
        const newUnitPrice = base + extrasTotal;

        const baseEl = document.getElementById('cartItemExtrasBasePrice');
        const sumEl = document.getElementById('cartItemExtrasSumDisplay');
        const unitEl = document.getElementById('cartItemExtrasNewUnitPrice');

        if (baseEl) baseEl.innerText = `${curr}${base.toFixed(2)}`;
        if (sumEl) sumEl.innerText = `+${curr}${extrasTotal.toFixed(2)}`;
        if (unitEl) unitEl.innerText = `${curr}${newUnitPrice.toFixed(2)}`;
    },

    saveCartItemExtras() {
        const idx = this.cartExtrasState.itemIndex;
        if (idx === null || !this.cart[idx]) return;

        const item = this.cart[idx];
        const base = this.cartExtrasState.basePrice;
        const extrasTotal = this.cartExtrasState.selectedModifiers.reduce((sum, m) => sum + parseFloat(m.price || 0), 0);

        item.base_unit_price = base;
        item.modifiers = [...this.cartExtrasState.selectedModifiers];
        item.unit_price = Math.round((base + extrasTotal) * 100) / 100;
        item.total_price = Math.round((item.unit_price * item.quantity) * 100) / 100;

        this.closeCartItemExtrasModal();
        this.renderCart();
        App.showToast(`Extras actualizados para ${item.product_name}`, 'success');
    },

    closeCartItemExtrasModal() {
        document.getElementById('cartItemExtrasModal')?.classList.add('hidden');
        this.cartExtrasState = {
            itemIndex: null,
            basePrice: 0.0,
            sizeName: '',
            selectedModifiers: []
        };
    },

    // --- CARRITO / COMANDA CON EDICIÓN MANUAL DE PRECIOS E IVA INCLUIDO ---
    renderCart() {
        const container = document.getElementById('posCartItemsContainer');
        const emptyState = document.getElementById('posEmptyCart');
        const generateTicketBtn = document.getElementById('posGenerateTicketBtn');
        const generateTicketBtnText = document.getElementById('posGenerateTicketBtnText');
        const payOrderBtn = document.getElementById('posPayOrderBtn');
        const payOrderBtnText = document.getElementById('posPayOrderBtnText');
        const clearBtn = document.getElementById('posClearCartBtn');
        const headerBadge = document.getElementById('posCartHeaderBadge');

        if (!container) return;

        const existingItems = (this.activeOpenOrder && this.activeOpenOrder.items) ? this.activeOpenOrder.items : [];
        const hasExisting = existingItems.length > 0;
        const hasDraft = this.cart.length > 0;
        const currency = App.getCurrency();

        const totalItemsCount = existingItems.reduce((s, it) => s + (it.quantity || 1), 0) + this.cart.reduce((s, it) => s + (it.quantity || 1), 0);
        if (headerBadge) {
            headerBadge.innerText = `${totalItemsCount} producto${totalItemsCount === 1 ? '' : 's'}`;
        }

        if (!hasExisting && !hasDraft) {
            container.innerHTML = '';
            if (emptyState) emptyState.classList.remove('hidden');
            if (generateTicketBtn) {
                generateTicketBtn.disabled = true;
                if (generateTicketBtnText) generateTicketBtnText.innerText = 'Generar Comanda';
            }
            if (payOrderBtn) {
                payOrderBtn.disabled = true;
                if (payOrderBtnText) payOrderBtnText.innerText = 'Cobrar';
            }
            if (clearBtn) clearBtn.disabled = true;
            this.updateCartSummary(0, 0, 0);
            this.updateActiveAccountBanner();
            return;
        }

        if (emptyState) emptyState.classList.add('hidden');
        if (clearBtn) clearBtn.disabled = false;

        // Configuración de botones duales
        if (generateTicketBtn) {
            if (hasDraft) {
                generateTicketBtn.disabled = false;
                if (generateTicketBtnText) {
                    generateTicketBtnText.innerText = hasExisting ? 'Enviar Adición' : 'Generar Comanda';
                }
            } else if (hasExisting) {
                generateTicketBtn.disabled = false;
                if (generateTicketBtnText) generateTicketBtnText.innerText = 'Reimprimir Comanda';
            } else {
                generateTicketBtn.disabled = true;
                if (generateTicketBtnText) generateTicketBtnText.innerText = 'Generar Comanda';
            }
        }

        if (payOrderBtn) {
            payOrderBtn.disabled = false;
            if (payOrderBtnText) {
                payOrderBtnText.innerText = (hasDraft && hasExisting) ? 'Guardar y Cobrar' : 'Cobrar';
            }
        }

        let html = '';

        // Bloque 1: Ítems ya existentes en comanda (Cocina)
        if (hasExisting) {
            html += `
                <div class="mb-2.5 px-2.5 py-1.5 rounded-xl bg-stone-100 border border-stone-200 flex items-center justify-between text-[10.5px]">
                    <span class="font-black text-stone-700 flex items-center gap-1.5">
                        <i data-lucide="chef-hat" class="w-3.5 h-3.5 text-amber-600"></i> Comanda en Cocina (#${this.activeOpenOrder.order_number})
                    </span>
                    <span class="font-mono font-bold text-stone-500">${existingItems.length} ítem${existingItems.length === 1 ? '' : 's'}</span>
                </div>
            `;

            html += existingItems.map(item => {
                const isPizza = this.isPizzaItem(item);
                const itemTotal = parseFloat(item.total_price || (item.unit_price * item.quantity) || 0);
                return `
                <div class="bg-white rounded-2xl p-2.5 border border-stone-200/90 mb-2 shadow-2xs">
                    <div class="flex items-start justify-between gap-2">
                        <div class="flex-1 min-w-0">
                            <div class="flex items-center gap-1.5 flex-wrap">
                                <span class="font-black text-xs text-stone-900">${item.product_name}</span>
                                ${item.variant_name ? `<span class="text-[10px] font-extrabold bg-stone-100 text-stone-700 px-1.5 py-0.2 rounded border border-stone-200">${item.variant_name}</span>` : ''}
                                <span class="text-[9.5px] font-bold bg-stone-200 text-stone-700 px-1.5 py-0.2 rounded font-mono">En Cocina</span>
                            </div>

                            ${item.flavor_details && item.flavor_details !== item.product_name ? `
                                <p class="text-[10.5px] font-bold text-orange-800 mt-0.5">🍕 ${item.flavor_details}</p>
                            ` : ''}

                            ${item.modifiers && item.modifiers.length > 0 ? `
                                <div class="text-[10px] text-stone-600 mt-1 flex flex-wrap gap-1">
                                    ${item.modifiers.map(m => `<span class="bg-stone-50 text-stone-700 border border-stone-200 px-1.5 py-0.2 rounded">+${m.name}</span>`).join('')}
                                </div>
                            ` : ''}

                            ${item.notes ? `
                                <p class="text-[10px] text-stone-500 italic mt-1 bg-stone-50 px-2 py-0.5 rounded border border-stone-200">
                                    📝 "${item.notes}"
                                </p>
                            ` : ''}
                        </div>
                        <div class="text-right flex-shrink-0 flex items-start gap-1">
                            <div>
                                <span class="text-xs font-mono font-bold text-stone-500 block">${item.quantity}x ${currency}${parseFloat(item.unit_price || 0).toFixed(2)}</span>
                                <span class="font-mono font-black text-xs text-stone-900">${currency}${itemTotal.toFixed(2)}</span>
                            </div>
                            <button type="button" onclick="POS.deleteExistingOrderItem(${item.id}, '${(item.product_name || 'Producto').replace(/'/g, "\\'")}')" class="text-stone-300 hover:text-red-600 p-1 rounded-lg hover:bg-red-50 transition cursor-pointer" title="Eliminar de la comanda">
                                <i data-lucide="trash-2" class="w-3.5 h-3.5"></i>
                            </button>
                        </div>
                    </div>
                </div>
                `;
            }).join('');
        }

        // Bloque 2: Nuevas adiciones en borrador (this.cart)
        if (hasDraft) {
            if (hasExisting) {
                html += `
                    <div class="mt-3 mb-2.5 px-2.5 py-1.5 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-between text-[10.5px]">
                        <span class="font-black text-amber-900 flex items-center gap-1.5">
                            <i data-lucide="plus-circle" class="w-3.5 h-3.5 text-amber-600"></i> Nuevos Ítems por Enviar
                        </span>
                        <span class="font-mono font-bold text-amber-700">${this.cart.length} ítem${this.cart.length === 1 ? '' : 's'}</span>
                    </div>
                `;
            }

            html += this.cart.map((item, idx) => {
                const isPizza = this.isPizzaItem(item);
                const isCombo = this.isComboItem(item);
                return `
                <div class="bg-stone-50 rounded-2xl p-3 border-2 border-amber-400/70 mb-2 relative group hover:border-amber-500 transition shadow-2xs">
                    <div class="flex items-start justify-between gap-2">
                        <div class="flex-1 min-w-0">
                            <div class="flex items-center gap-1.5 flex-wrap">
                                <span class="font-black text-xs text-stone-900 leading-snug">${item.product_name}</span>
                                ${item.variant_name ? `<span class="text-[10.5px] font-extrabold bg-amber-100 text-amber-950 px-2 py-0.2 rounded-md border border-amber-200">${item.variant_name}</span>` : ''}
                                ${isCombo ? `<span class="text-[9.5px] font-black bg-amber-500 text-stone-950 px-1.5 py-0.2 rounded uppercase">Combo</span>` : ''}
                                <span class="text-[9.5px] font-black bg-amber-400 text-stone-950 px-1.5 py-0.2 rounded uppercase">Nuevo</span>
                            </div>

                            ${!isCombo && item.flavor_details && item.is_custom_combo ? `
                                <p class="text-[11px] font-black text-orange-700 mt-1 bg-orange-50 px-2 py-1 rounded-lg border border-orange-200">
                                    🍕 ${item.flavor_details}
                                </p>
                            ` : ''}

                            <!-- Selector de Sabores para Combos (Chips directos como los extras) -->
                            ${isCombo ? this.renderCartItemComboFlavorsSection(item, idx) : ''}

                            <!-- Extras / Toppings como Desplegable para optimizar espacio -->
                            ${(isPizza || isCombo) ? this.renderCartItemExtrasDesplegable(item, idx) : ''}

                            <!-- Observación interactiva para cocina antes de generar comanda -->
                            <div class="mt-2 pt-1.5 border-t border-stone-200/60">
                                <div class="flex items-center gap-1.5">
                                    <span class="text-xs select-none">📝</span>
                                    <input type="text"
                                           placeholder="Observación / nota para cocina..."
                                           value="${(item.notes || '').replace(/"/g, '&quot;')}"
                                           oninput="POS.updateCartItemNote(${idx}, this.value)"
                                           class="w-full text-[11px] font-medium bg-white px-2 py-1 rounded-lg border border-stone-300 text-stone-800 placeholder-stone-400 focus:outline-hidden focus:border-amber-500 focus:ring-1 focus:ring-amber-500 transition shadow-2xs" />
                                </div>
                            </div>
                        </div>

                        <button onclick="POS.removeCartItem(${idx})" class="text-stone-400 hover:text-red-600 p-1 transition" title="Eliminar">
                            <i data-lucide="trash-2" class="w-4 h-4"></i>
                        </button>
                    </div>

                    <!-- Control de Cantidad y Precio Editable Manualmente -->
                    <div class="mt-2.5 pt-2 border-t border-stone-200 flex items-center justify-between gap-2">
                        <div class="flex items-center bg-white rounded-lg border border-stone-200 p-0.5 shadow-2xs">
                            <button onclick="POS.changeItemQty(${idx}, -1)" class="w-6 h-6 rounded flex items-center justify-center text-stone-700 hover:bg-stone-100 font-bold text-xs">-</button>
                            <span class="w-7 text-center font-bold text-xs font-mono text-stone-900">${item.quantity}</span>
                            <button onclick="POS.changeItemQty(${idx}, 1)" class="w-6 h-6 rounded flex items-center justify-center text-stone-700 hover:bg-stone-100 font-bold text-xs">+</button>
                        </div>

                        <!-- Input de Precio Unitario Editable -->
                        <div class="flex items-center gap-1">
                            <span class="text-[10px] text-stone-400 font-bold">P. Unit: $</span>
                            <input type="number" step="0.25" value="${item.unit_price.toFixed(2)}" onchange="POS.updateItemUnitPrice(${idx}, parseFloat(this.value))" class="w-16 px-1.5 py-0.5 text-xs text-right font-mono font-bold border border-stone-300 rounded-md bg-white focus:ring-1 focus:ring-amber-500 focus:outline-hidden" title="Edita el precio manualmente">
                        </div>

                        <span class="font-black text-sm text-stone-900 font-mono">${currency}${item.total_price.toFixed(2)}</span>
                    </div>
                </div>
                `;
            }).join('');
        }

        container.innerHTML = html;

        // CÁLCULO DE TOTALES (EXISTENTE + NUEVO) CON IVA INCLUIDO
        const existingSubtotal = existingItems.reduce((s, it) => s + parseFloat(it.total_price || (it.unit_price * it.quantity) || 0), 0);
        const draftSubtotal = this.cart.reduce((sum, it) => sum + it.total_price, 0);
        const subtotal = existingSubtotal + draftSubtotal;
        const delivery = this.orderType === 'DELIVERY' ? this.deliveryFee : 0.0;
        const total = Math.max(0, subtotal + delivery - this.discount);

        this.updateCartSummary(subtotal, delivery, total);
        this.updateActiveAccountBanner();
        if (window.lucide) lucide.createIcons();
    },

    updateItemUnitPrice(index, newPrice) {
        if (!this.cart[index] || isNaN(newPrice) || newPrice < 0) return;
        this.cart[index].unit_price = newPrice;
        this.cart[index].total_price = newPrice * this.cart[index].quantity;
        this.renderCart();
        App.showToast('Precio actualizado manualmente', 'info');
    },

    updateCartSummary(subtotal, delivery, total) {
        const currency = App.getCurrency();
        
        // Desglose informativo de IVA incluido
        const taxRate = App.getTaxRate();
        const baseImponible = total / (1 + (taxRate / 100));
        const taxIncluded = total - baseImponible;

        if (document.getElementById('posSubtotalDisplay')) {
            document.getElementById('posSubtotalDisplay').innerText = `${currency}${subtotal.toFixed(2)}`;
        }
        if (document.getElementById('posDeliveryFeeDisplay')) {
            document.getElementById('posDeliveryFeeDisplay').innerText = `${currency}${delivery.toFixed(2)}`;
        }
        if (document.getElementById('posTotalDisplay')) {
            document.getElementById('posTotalDisplay').innerText = `${currency}${total.toFixed(2)}`;
        }
        
        const taxInfoEl = document.getElementById('posTaxDisplay');
        if (taxInfoEl) {
            taxInfoEl.innerText = `${currency}${taxIncluded.toFixed(2)} (IVA ${taxRate}% Incluido)`;
        }

        const totalCount = this.cart.reduce((acc, it) => acc + it.quantity, 0);
        const countBadge = document.getElementById('posCartCountBadge');
        if (countBadge) countBadge.innerText = totalCount;
        
        const headerBadge = document.getElementById('posCartHeaderBadge');
        if (headerBadge) {
            headerBadge.innerText = `${totalCount} ${totalCount === 1 ? 'producto' : 'productos'}`;
        }
        this.updatePaymentModeUI();
    },

    changeItemQty(index, delta) {
        if (!this.cart[index]) return;
        this.cart[index].quantity += delta;
        if (this.cart[index].quantity <= 0) {
            this.cart.splice(index, 1);
        } else {
            this.cart[index].total_price = this.cart[index].unit_price * this.cart[index].quantity;
        }
        this.renderCart();
    },

    removeCartItem(index) {
        this.cart.splice(index, 1);
        this.renderCart();
    },

    updateCartItemNote(index, note) {
        if (this.cart[index]) {
            this.cart[index].notes = note;
        }
    },

    async deleteExistingOrderItem(itemId, productName) {
        if (!this.activeOpenOrderId) return;
        
        const confirmDelete = await App.confirmDialog('Se quitará de la comanda enviada a cocina.', { title: `¿Eliminar "${productName || 'este producto'}"?`, danger: true, confirmText: 'Eliminar' });
        if (!confirmDelete) return;

        try {
            const res = await fetch(`/api/pos/orders/${this.activeOpenOrderId}/items/${itemId}`, {
                method: 'DELETE'
            });
            if (!res.ok) {
                const err = await res.json().catch(() => ({}));
                throw new Error(err.detail || 'Error al eliminar producto');
            }
            const data = await res.json();
            if (data.status === 'order_deleted') {
                App.showToast('Producto eliminado. La comanda quedó vacía y fue liberada.', 'info');
                this.activeOpenOrderId = null;
                this.activeOpenOrder = null;
                this.cart = [];
                this.renderCart();
                this.updateActiveAccountBanner();
                if (typeof App !== 'undefined' && typeof App.loadHomeData === 'function') App.loadHomeData();
                if (typeof App !== 'undefined' && typeof App.loadTablesStatus === 'function') App.loadTablesStatus();
                this.updateTableButtonsStatus();
                this.loadOpenOrdersForTakeoutDelivery();
            } else {
                App.showToast('Producto eliminado de la comanda', 'success');
                this.activeOpenOrder = data;
                this.renderCart();
                if (typeof App !== 'undefined' && typeof App.loadHomeData === 'function') App.loadHomeData();
                if (typeof App !== 'undefined' && typeof App.loadTablesStatus === 'function') App.loadTablesStatus();
                this.updateTableButtonsStatus();
                this.loadOpenOrdersForTakeoutDelivery();
            }
        } catch (err) {
            console.error('Error eliminando producto de comanda:', err);
            App.showToast(err.message || 'Error al eliminar producto', 'error');
        }
    },

    async clearCart(skipConfirm = false) {
        const hasExisting = !!this.activeOpenOrderId;
        const hasDraft = this.cart.length > 0;

        if (!hasExisting && !hasDraft) {
            this.resetCartAndOrder();
            App.switchTab('home');
            return;
        }

        if (skipConfirm || await App.confirmDialog('Se descartarán los cambios no enviados de esta orden.', { title: '¿Vaciar el carrito?', danger: true, confirmText: 'Vaciar' })) {
            this.resetCartAndOrder();
            App.showToast('Carrito vaciado', 'info', 1500);
        }
    },

    async cancelAndReturnHome() {
        if (this.cart.length > 0) {
            if (!(await App.confirmDialog('Tienes productos en el carrito que aún no se han enviado.', { title: '¿Descartar y volver al inicio?', danger: true, confirmText: 'Descartar' }))) {
                return;
            }
        }
        this.resetCartAndOrder();
        App.switchTab('home');
    },

    // --- COBRO & PAGO (CONSUMIDOR FINAL / FACTURA) ---
    invoiceType: 'CONSUMIDOR_FINAL',

    _getEffectivePaymentTotal() {
        if (this.payingPendingOrderId && this.splitBillMode === 'SPLIT' && this.currentOrderForPrint) {
            let splitSum = 0.0;
            (this.currentOrderForPrint.items || []).forEach(it => {
                if (this.splitSelectedItems.has(it.id)) {
                    splitSum += parseFloat(it.total_price || (it.unit_price * it.quantity) || 0);
                }
            });
            return splitSum;
        }
        if (this.payingPendingOrderId && this.currentOrderForPrint) {
            return parseFloat(this.currentOrderForPrint.total || 0);
        }
        if (this.cart && this.cart.length > 0) {
            const sub = this.cart.reduce((sum, it) => sum + it.total_price, 0);
            const del = this.orderType === 'DELIVERY' ? this.deliveryFee : 0.0;
            return Math.max(0, sub + del - this.discount);
        }
        return 0.0;
    },

    setInvoiceType(type) {
        const currentTotal = this._getEffectivePaymentTotal();

        if (type === 'CONSUMIDOR_FINAL' && currentTotal > 50.00) {
            App.showToast('Por normativa del SRI (Art. 19), ventas mayores a $50.00 no pueden emitirse a Consumidor Final. Requieren identificación (Cédula o RUC).', 'warning');
            type = 'FACTURA';
        }

        this.invoiceType = type;
        const btnCF = document.getElementById('btnInvoiceCF');
        const btnFac = document.getElementById('btnInvoiceFactura');
        const box = document.getElementById('payInvoiceFieldsBox');

        if (type === 'FACTURA') {
            if (btnFac) btnFac.className = 'py-2.5 px-3 rounded-xl border-2 border-blue-600 bg-blue-50 text-blue-950 font-black text-xs flex items-center justify-center gap-1.5 transition shadow-2xs';
            if (btnCF) btnCF.className = 'py-2.5 px-3 rounded-xl border border-stone-200 bg-white text-stone-700 hover:bg-stone-50 font-bold text-xs flex items-center justify-center gap-1.5 transition shadow-2xs';
            if (box) {
                box.classList.remove('hidden');
                // Si el cliente de delivery ya tenía datos, precargarlos
                const delPhone = (document.getElementById('custPhoneInput')?.value || this.customer.phone || '').trim();
                const delName = (document.getElementById('custNameInput')?.value || this.customer.name || '').trim();
                const delAddress = (document.getElementById('custAddressInput')?.value || this.customer.address || '').trim();
                if (delPhone && !document.getElementById('payInvoicePhoneInput').value) {
                    document.getElementById('payInvoicePhoneInput').value = delPhone;
                }
                if (delName && !document.getElementById('payInvoiceNameInput').value) {
                    document.getElementById('payInvoiceNameInput').value = delName;
                }
                if (delAddress && !document.getElementById('payInvoiceAddressInput').value) {
                    document.getElementById('payInvoiceAddressInput').value = delAddress;
                }
            }
        } else {
            if (btnCF) btnCF.className = 'py-2.5 px-3 rounded-xl border-2 border-emerald-500 bg-emerald-50 text-emerald-950 font-black text-xs flex items-center justify-center gap-1.5 transition shadow-2xs';
            if (btnFac) btnFac.className = 'py-2.5 px-3 rounded-xl border border-stone-200 bg-white text-stone-700 hover:bg-stone-50 font-bold text-xs flex items-center justify-center gap-1.5 transition shadow-2xs';
            if (box) box.classList.add('hidden');
        }
        if (window.lucide) lucide.createIcons();
    },

    _invoiceSearchTimer: null,
    _invoiceSearchSeq: 0,

    _setInvoiceCustomerStatus(text, tone) {
        const el = document.getElementById('invoiceCustomerStatus');
        if (!el) return;
        if (!text) { el.classList.add('hidden'); return; }
        const tones = { ok: 'text-emerald-700', new: 'text-blue-700', warn: 'text-amber-700' };
        el.className = `mt-1 text-[10.5px] font-black ${tones[tone] || 'text-stone-500'}`;
        el.innerText = text;
    },

    searchInvoiceCustomer(q) {
        clearTimeout(this._invoiceSearchTimer);
        this._invoiceSearchTimer = setTimeout(() => this._runInvoiceCustomerSearch(q), 220);
    },

    async _runInvoiceCustomerSearch(q) {
        const box = document.getElementById('invoiceCustomerSuggestions');
        if (!box) return;
        const term = (q || '').trim();
        const digits = term.replace(/\D/g, '');
        const seq = ++this._invoiceSearchSeq;

        if (term.length < 2) {
            box.classList.add('hidden');
            this._setInvoiceCustomerStatus('');
            return;
        }

        try {
            // Cédula (10) o RUC (13) completo: si el cliente ya existe se cargan sus datos automáticamente
            if (digits === term && (digits.length === 10 || digits.length === 13)) {
                const exact = await fetch(`/api/customers/by-identification/${digits}`);
                if (seq !== this._invoiceSearchSeq) return;
                if (exact.ok) {
                    this.selectInvoiceCustomer(await exact.json(), true);
                    return;
                }
                box.classList.add('hidden');
                this._setInvoiceCustomerStatus('Cliente nuevo: completa sus datos y se guardará al cobrar', 'new');
                return;
            }

            const res = await fetch(`/api/customers/search?q=${encodeURIComponent(term)}`);
            const list = await res.json();
            if (seq !== this._invoiceSearchSeq) return;
            this._setInvoiceCustomerStatus('');
            if (list.length === 0) {
                box.classList.add('hidden');
                return;
            }

            this._invoiceSuggestions = list;
            const esc = (v) => App.escapeHtml(String(v || ''));
            box.innerHTML = list.map((c, i) => `
                <div onclick="POS.selectInvoiceCustomer(POS._invoiceSuggestions[${i}])" class="p-2.5 hover:bg-amber-50 cursor-pointer border-b border-stone-100 last:border-0 text-xs">
                    <div class="font-black text-stone-900 flex justify-between gap-2">
                        <span class="truncate">${esc(c.name)}</span>
                        <span class="font-mono text-amber-800 flex-shrink-0">${esc(c.identification || c.phone)}</span>
                    </div>
                    ${c.email ? `<div class="text-[10px] text-stone-500">${esc(c.email)}</div>` : ''}
                    ${c.address ? `<div class="text-[10px] text-stone-500 truncate">${esc(c.address)}</div>` : ''}
                </div>
            `).join('');
            box.classList.remove('hidden');
        } catch (e) {
            console.error('Error buscando clientes:', e);
        }
    },

    selectInvoiceCustomer(c, fromExactMatch = false) {
        this._setInvoiceCustomerStatus(`✓ Cliente registrado: ${c.name || ''}`, 'ok');
        if (!fromExactMatch && document.getElementById('payInvoiceIdentInput')) document.getElementById('payInvoiceIdentInput').value = c.identification || '';
        if (document.getElementById('payInvoiceNameInput')) document.getElementById('payInvoiceNameInput').value = c.name || '';
        if (document.getElementById('payInvoicePhoneInput')) document.getElementById('payInvoicePhoneInput').value = c.phone || '';
        if (document.getElementById('payInvoiceEmailInput')) document.getElementById('payInvoiceEmailInput').value = c.email || '';
        if (document.getElementById('payInvoiceAddressInput')) document.getElementById('payInvoiceAddressInput').value = c.address || '';
        
        const box = document.getElementById('invoiceCustomerSuggestions');
        if (box) box.classList.add('hidden');
    },

    openPaymentModal() {
        if (this.cart.length === 0) {
            App.showToast('Agrega productos al pedido primero', 'warning');
            return;
        }

        // Validación obligatoria para Delivery: teléfono, nombre y dirección requeridos
        if (this.orderType === 'DELIVERY') {
            const phone = (document.getElementById('custPhoneInput')?.value || this.customer.phone || '').trim();
            const name = (document.getElementById('custNameInput')?.value || this.customer.name || '').trim();
            const address = (document.getElementById('custAddressInput')?.value || this.customer.address || '').trim();

            if (!phone) {
                App.showToast('Ingresa el teléfono del cliente para el delivery', 'warning');
                const pInput = document.getElementById('custPhoneInput');
                if (pInput) {
                    pInput.focus();
                    pInput.classList.add('ring-2', 'ring-amber-500');
                    setTimeout(() => pInput.classList.remove('ring-2', 'ring-amber-500'), 2000);
                }
                return;
            }
            if (!name) {
                App.showToast('Ingresa el nombre del cliente para el delivery', 'warning');
                const nInput = document.getElementById('custNameInput');
                if (nInput) {
                    nInput.focus();
                    nInput.classList.add('ring-2', 'ring-amber-500');
                    setTimeout(() => nInput.classList.remove('ring-2', 'ring-amber-500'), 2000);
                }
                return;
            }
            if (!address) {
                App.showToast('Ingresa la dirección de entrega del delivery', 'warning');
                const aInput = document.getElementById('custAddressInput');
                if (aInput) {
                    aInput.focus();
                    aInput.classList.add('ring-2', 'ring-amber-500');
                    setTimeout(() => aInput.classList.remove('ring-2', 'ring-amber-500'), 2000);
                }
                return;
            }
        }

        const subtotal = this.cart.reduce((sum, it) => sum + it.total_price, 0);
        const delivery = this.orderType === 'DELIVERY' ? this.deliveryFee : 0.0;
        const total = Math.max(0, subtotal + delivery - this.discount);

        document.getElementById('payModalTotal').innerText = `${App.getCurrency()}${total.toFixed(2)}`;
        document.getElementById('payCashReceivedInput').value = total.toFixed(2);
        this.calculateChange();

        if (total > 50.00) {
            this.setInvoiceType('FACTURA');
            App.showToast('Por normativa del SRI, consumos mayores a $50.00 requieren Factura con datos del cliente.', 'info');
        } else {
            this.setInvoiceType('CONSUMIDOR_FINAL');
        }
        this.selectPaymentMethod('EFECTIVO');

        const splitContainer = document.getElementById('paySplitBillContainer');
        if (splitContainer) splitContainer.classList.add('hidden');
        this.splitBillMode = 'FULL';
        this.splitSelectedItems.clear();

        document.getElementById('paymentModal').classList.remove('hidden');

        // Auto-enfocar el campo de efectivo recibido para confirmar instantáneamente con Enter
        setTimeout(() => {
            const input = document.getElementById('payCashReceivedInput');
            if (input) {
                input.focus();
                input.select();
            }
        }, 60);
    },

    closePaymentModal() {
        document.getElementById('paymentModal')?.classList.add('hidden');
        this.payingPendingOrderId = null;
        this.splitBillMode = 'FULL';
        this.splitSelectedItems.clear();
    },

    selectPaymentMethod(method) {
        this.selectedPaymentMethod = method;
        document.querySelectorAll('[data-pay-method]').forEach(btn => {
            const isMatch = btn.getAttribute('data-pay-method') === method;
            if (isMatch) {
                btn.className = 'py-3 px-3 rounded-xl border-2 border-amber-500 bg-amber-50 text-amber-950 font-black text-xs flex items-center justify-center gap-1.5 transition shadow-sm';
            } else {
                btn.className = 'py-3 px-3 rounded-xl border border-stone-200 bg-white text-stone-700 hover:bg-stone-50 font-bold text-xs flex items-center justify-center gap-1.5 transition';
            }
        });

        const cashBox = document.getElementById('payCashDetailsBox');
        if (method === 'EFECTIVO' || method === 'MIXTO') {
            cashBox?.classList.remove('hidden');
        } else {
            cashBox?.classList.add('hidden');
        }

        const mixBox = document.getElementById('payMixedBox');
        const receivedLabel = document.getElementById('payCashReceivedLabel');
        if (method === 'MIXTO') {
            mixBox?.classList.remove('hidden');
            if (receivedLabel) receivedLabel.innerText = 'Efectivo Recibido ($):';
            this.resetMixedInputs();
            setTimeout(() => document.getElementById('payMixTransfer')?.focus(), 30);
        } else {
            mixBox?.classList.add('hidden');
            if (receivedLabel) receivedLabel.innerText = 'Monto Recibido ($):';
            const total = this._getEffectivePaymentTotal();
            const input = document.getElementById('payCashReceivedInput');
            if (input && method === 'EFECTIVO') input.value = total.toFixed(2);
            this.calculateChange();
        }
    },

    // --- PAGO MIXTO: montos por forma de pago ---
    mixCashEditedByUser: false,

    resetMixedInputs() {
        this.mixCashEditedByUser = false;
        const total = this._getEffectivePaymentTotal();
        const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
        set('payMixCash', total.toFixed(2));
        set('payMixTransfer', '');
        set('payMixCard', '');
        this.onMixedInput(null);
    },

    _readMixed() {
        const val = (id) => Math.max(0, parseFloat(document.getElementById(id)?.value) || 0);
        return { cash: val('payMixCash'), card: val('payMixCard'), transfer: val('payMixTransfer') };
    },

    onMixedInput(field) {
        const total = this._getEffectivePaymentTotal();
        if (field === 'cash') this.mixCashEditedByUser = true;

        // Mientras el cajero no toque el efectivo, este se completa con lo que falta
        if (field !== 'cash' && !this.mixCashEditedByUser) {
            const m = this._readMixed();
            const rest = Math.max(0, total - m.card - m.transfer);
            const cashEl = document.getElementById('payMixCash');
            if (cashEl) cashEl.value = rest.toFixed(2);
        }

        const m = this._readMixed();
        const sum = m.cash + m.card + m.transfer;
        const diff = Math.round((total - sum) * 100) / 100;
        const statusEl = document.getElementById('payMixStatus');
        const curr = App.getCurrency();
        if (statusEl) {
            if (Math.abs(diff) < 0.01) {
                statusEl.className = 'text-[11px] font-black rounded-xl px-2.5 py-1.5 bg-emerald-50 border border-emerald-200 text-emerald-800';
                statusEl.innerText = `✓ Cuadra: ${curr}${sum.toFixed(2)} de ${curr}${total.toFixed(2)}`;
            } else if (diff > 0) {
                statusEl.className = 'text-[11px] font-black rounded-xl px-2.5 py-1.5 bg-amber-100 border border-amber-300 text-amber-900';
                statusEl.innerText = `Faltan ${curr}${diff.toFixed(2)} para completar ${curr}${total.toFixed(2)}`;
            } else {
                statusEl.className = 'text-[11px] font-black rounded-xl px-2.5 py-1.5 bg-red-50 border border-red-200 text-red-800';
                statusEl.innerText = `Excede por ${curr}${Math.abs(diff).toFixed(2)} (total ${curr}${total.toFixed(2)})`;
            }
        }

        // El efectivo recibido por defecto es la parte en efectivo
        const received = document.getElementById('payCashReceivedInput');
        if (received) received.value = m.cash.toFixed(2);
        this.calculateChange();
    },

    // Valida el desglose mixto contra el total a cobrar. Devuelve null si no cuadra.
    _getMixedPayment(expectedTotal) {
        if (this.selectedPaymentMethod !== 'MIXTO') return { mix_cash: 0, mix_card: 0, mix_transfer: 0 };
        const m = this._readMixed();
        const sum = m.cash + m.card + m.transfer;
        if (Math.abs(sum - expectedTotal) > 0.01) {
            App.showToast(`El pago mixto debe sumar ${App.getCurrency()}${expectedTotal.toFixed(2)} (ingresado ${App.getCurrency()}${sum.toFixed(2)})`, 'warning');
            document.getElementById('payMixTransfer')?.focus();
            return null;
        }
        if ([m.cash, m.card, m.transfer].filter(v => v > 0).length < 2) {
            App.showToast('En pago mixto ingresa al menos dos formas de pago (ej. efectivo + transferencia)', 'warning');
            document.getElementById('payMixTransfer')?.focus();
            return null;
        }
        return { mix_cash: Math.round(m.cash * 100) / 100, mix_card: Math.round(m.card * 100) / 100, mix_transfer: Math.round(m.transfer * 100) / 100 };
    },

    setQuickCash(amount) {
        const total = this.selectedPaymentMethod === 'MIXTO' ? this._readMixed().cash : this._getEffectivePaymentTotal();

        let val = amount === 'EXACT' ? total : parseFloat(amount);
        document.getElementById('payCashReceivedInput').value = val.toFixed(2);
        this.calculateChange();
    },

    calculateChange() {
        // En pago mixto el vuelto se calcula solo sobre la parte en efectivo
        const total = this.selectedPaymentMethod === 'MIXTO' ? this._readMixed().cash : this._getEffectivePaymentTotal();

        const received = parseFloat(document.getElementById('payCashReceivedInput')?.value) || 0.0;
        const change = Math.max(0, received - total);
        const changeEl = document.getElementById('payChangeDue');
        if (changeEl) {
            changeEl.innerText = `${App.getCurrency()}${change.toFixed(2)}`;
        }
    },

    // Un solo cobro a la vez: mientras el SRI responde, Enter o clics repetidos no envían otra venta
    async processOrder() {
        if (this._paymentInFlight) {
            App.showToast('Procesando el cobro, espera la respuesta del SRI...', 'info');
            return;
        }
        this._paymentInFlight = true;
        try {
            await this._processOrderOnce();
        } finally {
            this._paymentInFlight = false;
        }
    },

    async _processOrderOnce() {
        let subtotal, delivery, total;
        if (this.payingPendingOrderId && this.currentOrderForPrint) {
            subtotal = parseFloat(this.currentOrderForPrint.subtotal || 0);
            delivery = parseFloat(this.currentOrderForPrint.delivery_fee || 0);
            total = parseFloat(this.currentOrderForPrint.total || 0);
        } else {
            // Validación obligatoria para Delivery defensiva
            if (this.orderType === 'DELIVERY') {
                const phone = (document.getElementById('custPhoneInput')?.value || this.customer.phone || '').trim();
                const name = (document.getElementById('custNameInput')?.value || this.customer.name || '').trim();
                const address = (document.getElementById('custAddressInput')?.value || this.customer.address || '').trim();

                if (!phone || !name || !address) {
                    App.showToast('Para pedidos de Delivery es obligatorio llenar teléfono, nombre y dirección', 'warning');
                    return;
                }
            }

            subtotal = this.cart.reduce((sum, it) => sum + it.total_price, 0);
            delivery = this.orderType === 'DELIVERY' ? this.deliveryFee : 0.0;
            total = Math.max(0, subtotal + delivery - this.discount);
        }

        const mixedTotalCheck = (this.payingPendingOrderId && this.splitBillMode === 'SPLIT') ? this._getEffectivePaymentTotal() : total;
        const mix = this._getMixedPayment(mixedTotalCheck);
        if (!mix) return;
        const cashPart = this.selectedPaymentMethod === 'MIXTO' ? mix.mix_cash : total;
        const received = parseFloat(document.getElementById('payCashReceivedInput')?.value) || cashPart;
        const change = Math.max(0, received - cashPart);
        const orderNotes = '';

        // Desglose de IVA incluido
        const taxRate = App.getTaxRate();
        const baseImponible = total / (1 + (taxRate / 100));
        const taxAmount = total - baseImponible;

        // Datos del Comprobante (Consumidor Final vs Factura) y Datos de Entrega
        const invType = this.invoiceType || 'CONSUMIDOR_FINAL';

        // Validación oficial SRI: Límite de $50.00 para comprobantes a Consumidor Final (Art. 19)
        const effectiveTotalCheck = (this.payingPendingOrderId && this.splitBillMode === 'SPLIT') ? this._getEffectivePaymentTotal() : total;
        if (invType === 'CONSUMIDOR_FINAL' && effectiveTotalCheck > 50.00) {
            App.showToast('Por normativa del SRI (Art. 19), ventas mayores a $50.00 deben emitirse con datos del cliente (Cédula/RUC).', 'warning');
            this.setInvoiceType('FACTURA');
            const submitBtn = document.getElementById('confirmPaymentBtn');
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.innerText = 'Cobrar e Imprimir';
            }
            return;
        }
        
        // Obtener datos del cliente ingresados en la caja (delivery o directo)
        const deliveryPhone = (document.getElementById('custPhoneInput')?.value || this.customer.phone || '').trim();
        const deliveryName = (document.getElementById('custNameInput')?.value || this.customer.name || '').trim();
        const deliveryAddress = (document.getElementById('custAddressInput')?.value || this.customer.address || '').trim();
        const deliveryRef = (document.getElementById('custRefInput')?.value || this.customer.reference || '').trim();

        let cIdent = '9999999999999';
        let cName = deliveryName || 'CONSUMIDOR FINAL';
        let cEmail = '';
        let cPhone = deliveryPhone;
        let cAddr = deliveryAddress;
        let cRef = deliveryRef;

        if (this.payingPendingOrderId && this.currentOrderForPrint) {
            const orig = this.currentOrderForPrint;
            if (invType !== 'FACTURA' && orig.customer_name && orig.customer_name !== 'CONSUMIDOR FINAL') {
                cName = orig.customer_name;
                cPhone = orig.customer_phone || cPhone;
                cAddr = orig.customer_address || cAddr;
                cRef = orig.customer_reference || cRef;
            }
        }

        if (invType === 'FACTURA') {
            cIdent = (document.getElementById('payInvoiceIdentInput')?.value || '').trim();
            cName = (document.getElementById('payInvoiceNameInput')?.value || deliveryName || '').trim();
            cPhone = (document.getElementById('payInvoicePhoneInput')?.value || deliveryPhone || '').trim();
            cEmail = (document.getElementById('payInvoiceEmailInput')?.value || '').trim();
            cAddr = (document.getElementById('payInvoiceAddressInput')?.value || deliveryAddress || '').trim();
            cRef = deliveryRef;

            if (!cIdent || cIdent === '9999999999999') {
                App.showToast('Para emitir Factura ingresa la Cédula o RUC del cliente.', 'warning');
                document.getElementById('payInvoiceIdentInput')?.focus();
                const submitBtn = document.getElementById('confirmPaymentBtn');
                if (submitBtn) {
                    submitBtn.disabled = false;
                    submitBtn.innerText = 'Cobrar e Imprimir';
                }
                return;
            }
            if (!cName || cName.toUpperCase() === 'CONSUMIDOR FINAL') {
                App.showToast('Ingresa la Razón Social o Nombre del cliente para la Factura.', 'warning');
                document.getElementById('payInvoiceNameInput')?.focus();
                const submitBtn = document.getElementById('confirmPaymentBtn');
                if (submitBtn) {
                    submitBtn.disabled = false;
                    submitBtn.innerText = 'Cobrar e Imprimir';
                }
                return;
            }
        }

        try {
            const submitBtn = document.getElementById('confirmPaymentBtn');
            if (submitBtn) {
                submitBtn.disabled = true;
                submitBtn.innerText = 'Cobrando y autorizando en el SRI...';
            }

            let createdOrder;
            let isPartialSplit = false;

            if (this.payingPendingOrderId && this.splitBillMode === 'SPLIT') {
                if (this.splitSelectedItems.size === 0) {
                    App.showToast('Selecciona al menos un producto para cobrar en la cuenta separada', 'warning');
                    if (submitBtn) {
                        submitBtn.disabled = false;
                        submitBtn.innerText = 'Confirmar & Emitir Ticket';
                    }
                    return;
                }

                let splitTotal = 0.0;
                (this.currentOrderForPrint.items || []).forEach(it => {
                    if (this.splitSelectedItems.has(it.id)) {
                        splitTotal += parseFloat(it.total_price || (it.unit_price * it.quantity) || 0);
                    }
                });

                if (invType === 'CONSUMIDOR_FINAL' && splitTotal > 50.00) {
                    App.showToast('Por normativa del SRI (Art. 19), compras mayores a $50.00 deben emitirse con datos del cliente (Cédula/RUC).', 'warning');
                    this.setInvoiceType('FACTURA');
                    if (submitBtn) {
                        submitBtn.disabled = false;
                        submitBtn.innerText = 'Confirmar & Emitir Ticket';
                    }
                    return;
                }

                const cashPartSplit = this.selectedPaymentMethod === 'MIXTO' ? mix.mix_cash : splitTotal;
                const receivedSplit = parseFloat(document.getElementById('payCashReceivedInput')?.value) || cashPartSplit;
                const changeSplit = Math.max(0, receivedSplit - cashPartSplit);

                const splitPayload = {
                    item_ids: Array.from(this.splitSelectedItems),
                    payment_method: this.selectedPaymentMethod || 'EFECTIVO',
                    cash_received: receivedSplit,
                    change_returned: changeSplit,
                    ...mix,
                    invoice_type: invType,
                    customer_identification: cIdent,
                    customer_name: cName,
                    customer_email: cEmail,
                    customer_phone: cPhone,
                    customer_address: cAddr,
                    customer_reference: cRef,
                    notes: orderNotes
                };

                const res = await fetch(`/api/pos/orders/${this.payingPendingOrderId}/split-pay`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(splitPayload)
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.detail || 'Error al procesar cobro de cuenta separada');
                }

                const splitResult = await res.json();
                createdOrder = splitResult.paid_order;

                if (splitResult.is_full_payment || !splitResult.remaining_order) {
                    this.payingPendingOrderId = null;
                    this.activeOpenOrderId = null;
                    this.activeOpenOrder = null;
                } else {
                    isPartialSplit = true;
                    this.payingPendingOrderId = null;
                    if (this.activeOpenOrderId === splitResult.remaining_order.id) {
                        this.activeOpenOrder = splitResult.remaining_order;
                    }
                }
            } else if (this.payingPendingOrderId) {
                const payPayload = {
                    payment_method: this.selectedPaymentMethod || 'EFECTIVO',
                    cash_received: received,
                    change_returned: change,
                    ...mix,
                    invoice_type: invType,
                    customer_identification: cIdent,
                    customer_name: cName,
                    customer_email: cEmail,
                    customer_phone: cPhone,
                    customer_address: cAddr,
                    customer_reference: cRef,
                    notes: orderNotes
                };

                const res = await fetch(`/api/pos/orders/${this.payingPendingOrderId}/pay`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payPayload)
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.detail || 'Error al liquidar la comanda');
                }

                createdOrder = await res.json();
                this.payingPendingOrderId = null;
                this.activeOpenOrderId = null;
                this.activeOpenOrder = null;
            } else {
                const payload = {
                    order_type: this.orderType,
                    table_number: this.orderType === 'LOCAL' ? this.tableNumber : null,
                    invoice_type: invType,
                    customer_id: this.customer.id,
                    customer_identification: cIdent,
                    customer_name: cName,
                    customer_email: cEmail,
                    customer_phone: cPhone,
                    customer_address: cAddr,
                    customer_reference: cRef,
                    payment_method: this.selectedPaymentMethod || 'EFECTIVO',
                    payment_status: 'PAID',
                    payment_mode: 'INMEDIATO',
                    subtotal: subtotal,
                    tax_amount: taxAmount,
                    discount: this.discount,
                    delivery_fee: delivery,
                    total: total,
                    cash_received: received,
                    change_returned: change,
                    ...mix,
                    notes: orderNotes,
                    items: this.cart.map(it => ({
                        product_id: it.product_id,
                        variant_id: it.variant_id,
                        flavor_details: it.flavor_details,
                        is_custom_combo: it.is_custom_combo,
                        quantity: it.quantity,
                        unit_price: it.unit_price,
                        total_price: it.total_price,
                        notes: it.notes,
                        modifiers: it.modifiers
                    }))
                };

                const res = await fetch('/api/pos/orders', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.detail || 'Error al registrar pedido');
                }

                createdOrder = await res.json();
            }

            this.currentOrderForPrint = createdOrder;

            this.closePaymentModal();
            this.splitBillMode = 'FULL';
            this.splitSelectedItems.clear();

            if (!isPartialSplit) {
                this.cart = [];
                this.customer = { id: null, name: '', phone: '', address: '', reference: '' };
                this.activeOpenOrderId = null;
                this.activeOpenOrder = null;
                if (document.getElementById('custTakeoutNameInput')) document.getElementById('custTakeoutNameInput').value = '';
                if (document.getElementById('custPhoneInput')) document.getElementById('custPhoneInput').value = '';
                if (document.getElementById('custNameInput')) document.getElementById('custNameInput').value = '';
                if (document.getElementById('custAddressInput')) document.getElementById('custAddressInput').value = '';
                if (document.getElementById('custRefInput')) document.getElementById('custRefInput').value = '';
            }
            
            // Limpiar inputs de factura
            if (document.getElementById('payInvoiceIdentInput')) document.getElementById('payInvoiceIdentInput').value = '';
            this._setInvoiceCustomerStatus('');
            if (document.getElementById('payInvoiceNameInput')) document.getElementById('payInvoiceNameInput').value = '';
            if (document.getElementById('payInvoicePhoneInput')) document.getElementById('payInvoicePhoneInput').value = '';
            if (document.getElementById('payInvoiceEmailInput')) document.getElementById('payInvoiceEmailInput').value = '';
            if (document.getElementById('payInvoiceAddressInput')) document.getElementById('payInvoiceAddressInput').value = '';

            this.renderCart();
            this.updateActiveAccountBanner();
            if (typeof App !== 'undefined' && typeof App.loadTablesStatus === 'function') {
                await App.loadTablesStatus();
            }
            if (typeof App !== 'undefined' && typeof App.loadHomeData === 'function') {
                App.loadHomeData();
            }
            this.updateTableButtonsStatus();
            this.loadOpenOrdersForTakeoutDelivery();

            App.playBeep();
            const docLabel = invType === 'FACTURA' ? 'Factura emitida' : 'Ticket emitido';
            App.showToast(`¡Orden #${createdOrder.order_number} (${docLabel}) cobrada con éxito!`, 'success');
            App.checkCashRegisterStatus();

            this.returnToHomeAfterReceipt = !isPartialSplit;
            this.openReceiptModal(createdOrder, false);

        } catch (err) {
            console.error('Error procesando venta:', err);
            App.showToast(err.message || 'Error procesando la venta', 'error');
        } finally {
            const submitBtn = document.getElementById('confirmPaymentBtn');
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.innerText = 'Confirmar & Emitir Ticket';
            }
        }
    },

    async openReceiptModal(order, isKitchenTicket = false) {
        if (!order) return;
        if ((!order.items || order.items.length === 0) && order.id) {
            try {
                const res = await fetch(`/api/pos/orders/${order.id}`);
                if (res.ok) {
                    const fetched = await res.json();
                    if (order.is_addition) {
                        fetched.is_addition = true;
                        fetched.addition_items = order.addition_items;
                    }
                    order = fetched;
                }
            } catch (e) {
                console.error('Error recargando orden para ticket:', e);
            }
        }

        this.currentOrderForPrint = order;
        this.currentTicketMode = isKitchenTicket;
        this.renderThermalTicket(order, isKitchenTicket);

        // Previsualizar en modal para pantalla y preparar el contenedor oculto para impresión
        const printableTicket = document.getElementById('printableTicket');
        if (printableTicket) {
            printableTicket.innerHTML = document.getElementById('thermalPrintContainer')?.innerHTML || '';
        }

        const modal = document.getElementById('receiptModal');
        if (modal) modal.classList.remove('hidden');

        this.renderReceiptSriStatus(order, isKitchenTicket);

        const titleEl = document.getElementById('receiptModalTitle');
        if (titleEl) {
            if (isKitchenTicket === 'ADDITIONAL' || order.is_addition) {
                titleEl.innerText = 'Comanda de Cocina (Adicional)';
            } else if (isKitchenTicket === true || isKitchenTicket === 'KITCHEN') {
                titleEl.innerText = 'Comanda de Cocina';
            } else if (isKitchenTicket === 'PREBILL') {
                titleEl.innerText = 'Pre-Cuenta de Mesa';
            } else {
                titleEl.innerText = 'Comprobante de Venta';
            }
        }

        // Enfocar el botón Listo para confirmar rápidamente con Enter o Espacio
        setTimeout(() => {
            const btn = document.getElementById('receiptListoBtn');
            if (btn) btn.focus();
        }, 120);
    },

    // Aviso de autorización SRI: el ticket térmico solo se imprime si el comprobante está AUTORIZADO
    renderReceiptSriStatus(order, isKitchenTicket = false) {
        const banner = document.getElementById('receiptSriBanner');
        const printBtn = document.getElementById('receiptPrintBtn');
        const setPrint = (enabled, reason = '') => {
            if (!printBtn) return;
            printBtn.disabled = !enabled;
            printBtn.title = enabled ? 'Imprimir ticket térmico' : reason;
        };
        const st = order ? (order.sri_status || 'NO_ENVIADO') : '';
        const isSaleReceipt = order && !isKitchenTicket && order.payment_status !== 'PENDING';

        // Comandas, pre-cuentas o facturación electrónica desactivada: sin aviso
        if (!banner || !isSaleReceipt || !order.sri_enabled) {
            if (banner) { banner.classList.add('hidden'); banner.innerHTML = ''; }
            setPrint(true);
            return;
        }

        const esc = (v) => App.escapeHtml(String(v ?? ''));
        banner.classList.remove('hidden');
        if (st === 'AUTORIZADO') {
            banner.className = 'flex-shrink-0 px-4 py-3 bg-emerald-50 border-b border-emerald-200 flex items-start gap-2.5';
            banner.innerHTML = `
                <i data-lucide="badge-check" class="w-5 h-5 text-emerald-600 flex-shrink-0 mt-0.5"></i>
                <div class="min-w-0">
                    <p class="text-sm font-black text-emerald-900">Autorizado por el SRI</p>
                    <p class="text-[10.5px] text-emerald-800">Ya puedes imprimir el ticket térmico.</p>
                </div>`;
            setPrint(true);
        } else if (st === 'PENDIENTE' || st === 'RECIBIDA') {
            banner.className = 'flex-shrink-0 px-4 py-3 bg-amber-50 border-b border-amber-200 flex items-start gap-2.5';
            banner.innerHTML = `
                <i data-lucide="clock" class="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5"></i>
                <div class="min-w-0 flex-1">
                    <p class="text-sm font-black text-amber-900">El SRI aún no confirma la autorización</p>
                    <p class="text-[10.5px] text-amber-800 [overflow-wrap:anywhere]">${esc(order.sri_error_message || 'El comprobante está en proceso.')}</p>
                    <div class="flex flex-wrap gap-1.5 mt-2">
                        <button id="receiptSriRetryBtn" onclick="POS.retryReceiptSri()" class="px-2.5 py-1 rounded-lg bg-amber-500 hover:bg-amber-600 text-stone-950 text-[11px] font-black disabled:opacity-60 disabled:cursor-wait inline-flex items-center gap-1"><i data-lucide="refresh-cw" class="w-3 h-3"></i> <span>Reintentar envío</span></button>
                        <button onclick="POS.goToPendingDocuments()" class="px-2.5 py-1 rounded-lg bg-white hover:bg-amber-100 border border-amber-300 text-amber-900 text-[11px] font-bold">Ir a Comprobantes</button>
                    </div>
                </div>`;
            setPrint(false, 'Disponible cuando el SRI autorice el comprobante');
        } else {
            banner.className = 'flex-shrink-0 px-4 py-3 bg-red-50 border-b border-red-200 flex items-start gap-2.5';
            banner.innerHTML = `
                <i data-lucide="alert-octagon" class="w-5 h-5 text-red-600 flex-shrink-0 mt-0.5"></i>
                <div class="min-w-0 flex-1">
                    <p class="text-sm font-black text-red-900">Comprobante NO autorizado por el SRI</p>
                    <p class="text-[10.5px] text-red-800 [overflow-wrap:anywhere]">${esc(order.sri_error_message || st)}</p>
                    <div class="flex flex-wrap gap-1.5 mt-2">
                        <button id="receiptSriRetryBtn" onclick="POS.retryReceiptSri()" class="px-2.5 py-1 rounded-lg bg-red-600 hover:bg-red-700 text-white text-[11px] font-black disabled:opacity-60 disabled:cursor-wait inline-flex items-center gap-1"><i data-lucide="refresh-cw" class="w-3 h-3"></i> <span>Reintentar envío</span></button>
                        <button onclick="POS.goToPendingDocuments()" class="px-2.5 py-1 rounded-lg bg-white hover:bg-red-100 border border-red-300 text-red-800 text-[11px] font-bold">Ir a Comprobantes</button>
                    </div>
                </div>`;
            setPrint(false, 'El comprobante no está autorizado por el SRI');
        }
        if (window.lucide) lucide.createIcons();
    },

    // Reintenta la emisión desde el mismo aviso (primero consulta si el SRI ya lo autorizó, luego retransmite)
    async retryReceiptSri() {
        const order = this.currentOrderForPrint;
        if (!order || !order.id || this._sriRetryInFlight) return;
        this._sriRetryInFlight = true;
        const btn = document.getElementById('receiptSriRetryBtn');
        const label = btn?.querySelector('span');
        if (btn) btn.disabled = true;
        if (label) label.textContent = 'Enviando al SRI...';
        try {
            await fetch(`/api/sri/orders/${order.id}/emit`, { method: 'POST' });
            const res = await fetch(`/api/pos/orders/${order.id}`);
            if (res.ok) {
                const fresh = await res.json();
                this.currentOrderForPrint = fresh;
                this.renderThermalTicket(fresh, false);
                const printableTicket = document.getElementById('printableTicket');
                if (printableTicket) printableTicket.innerHTML = document.getElementById('thermalPrintContainer')?.innerHTML || '';
                this.renderReceiptSriStatus(fresh, false);
                if (fresh.sri_status === 'AUTORIZADO') App.showToast('¡Comprobante autorizado por el SRI!', 'success');
                else App.showToast('El SRI todavía no lo autoriza', 'warning');
            }
        } catch (e) {
            App.showToast('No se pudo conectar con el SRI', 'error');
            if (btn) btn.disabled = false;
            if (label) label.textContent = 'Reintentar envío';
        } finally {
            this._sriRetryInFlight = false;
        }
    },

    goToPendingDocuments() {
        this.closeReceiptModal();
        if (typeof App !== 'undefined' && typeof App.switchTab === 'function') App.switchTab('documents');
        if (window.Documents) Documents.showPendingToday();
    },

    async showReceiptModal(order) {
        await this.openReceiptModal(order);
    },

    closeReceiptModal() {
        const modal = document.getElementById('receiptModal');
        if (modal) modal.classList.add('hidden');

        // Resetear carrito y orden activa para que la próxima orden empiece totalmente limpia
        this.resetCartAndOrder();

        const wasSale = this.returnToHomeAfterReceipt;
        this.returnToHomeAfterReceipt = false;

        const currentTab = (typeof App !== 'undefined' && App.activeTab) ? App.activeTab : '';
        const isFromAdminModule = (currentTab === 'cash' || currentTab === 'documents' || currentTab === 'reports' || currentTab === 'settings');

        // Si fue una venta o si no está en un módulo administrativo, regresar a Inicio
        if (wasSale || !isFromAdminModule) {
            if (typeof App !== 'undefined' && typeof App.switchTab === 'function') {
                App.switchTab('home');
            } else if (typeof window !== 'undefined' && window.App && typeof window.App.switchTab === 'function') {
                window.App.switchTab('home');
            }
        }
    },

    _translateOrderType(orderType, tableNumber) {
        if (orderType === 'LOCAL') return tableNumber ? `Sal\u00f3n - Mesa ${tableNumber}` : 'Sal\u00f3n';
        if (orderType === 'TAKEOUT') return 'Para Llevar';
        if (orderType === 'DELIVERY') return 'A Domicilio';
        return orderType;
    },

    renderThermalTicket(order, isKitchenTicket = false) {
        if (!order) return;
        const modalContainer = document.getElementById('printableTicket');
        const printContainer = document.getElementById('thermalPrintContainer');
        if (!modalContainer && !printContainer) return;

        const s = order.settings || App.settings || {};
        const curr = s.currency_symbol || '$';
        const dateStr = new Date(order.created_at).toLocaleString();
        const isFactura = (order.invoice_type || '').toUpperCase() === 'FACTURA';
        const items = Array.isArray(order.items) ? order.items : [];

        let itemsHtml = items.map(it => {
            let itemName = it.product_name;
            if (it.flavor_details && it.flavor_details !== it.product_name) {
                if ((it.product_name || '').toLowerCase().includes('combo') || it.is_combo) {
                    itemName = `${it.product_name} (${it.flavor_details})`;
                } else {
                    itemName = it.flavor_details;
                }
            }
            if (it.variant_name) {
                itemName += ` [${it.variant_name}]`;
            }

            let modsHtml = '';
            if (it.modifiers && it.modifiers.length > 0) {
                modsHtml = it.modifiers.map(m => `<div style="font-size:10px; padding-left:10px;">+ ${m.name} (${curr}${m.price.toFixed(2)})</div>`).join('');
            }

            return `
                <div style="margin-bottom: 5px;">
                    <div style="display:flex; justify-content:space-between; font-weight:700;">
                        <span>${it.quantity}x ${itemName}</span>
                        ${!isKitchenTicket ? `<span>${curr}${it.total_price.toFixed(2)}</span>` : ''}
                    </div>
                    ${modsHtml}
                </div>
            `;
        }).join('');

        const isPrebill = isKitchenTicket === 'PREBILL';
        const isAdditional = isKitchenTicket === 'ADDITIONAL' || Boolean(order.is_addition);
        const isKitchen = isKitchenTicket === true || isKitchenTicket === 'KITCHEN' || isKitchenTicket === 'ADDITIONAL' || isAdditional;

        let ticketHtml = '';

        if (isKitchen) {
            const orderTypeLabel = this._translateOrderType(order.order_type, order.table_number);
            const timeStr = new Date(order.created_at).toLocaleTimeString('es-EC', { hour: '2-digit', minute: '2-digit' });
            const shortDate = new Date(order.created_at).toLocaleDateString('es-EC', { day: '2-digit', month: 'short', year: 'numeric' });
            
            const activeKitchenItems = (isAdditional && order.addition_items && order.addition_items.length > 0) ? order.addition_items : items;

            let kitchenItemsHtml = activeKitchenItems.map(it => {
                let itemName = it.product_name;
                if (it.flavor_details && it.flavor_details !== it.product_name) {
                    if ((it.product_name || '').toLowerCase().includes('combo') || it.is_combo) {
                        itemName = `${it.product_name} (${it.flavor_details})`;
                    } else {
                        itemName = it.flavor_details;
                    }
                }
                let sizeHtml = it.variant_name ? `<div style="font-size:14px; font-weight:900; margin-top:2px;">TAMA\u00d1O: ${it.variant_name.toUpperCase()}</div>` : '';
                
                let modsHtml = '';
                if (it.modifiers && it.modifiers.length > 0) {
                    modsHtml = it.modifiers.map(m => `<div style="font-size:12px; padding-left:8px; font-weight:700;">+ ${m.name}</div>`).join('');
                }
                
                let noteHtml = it.notes ? `<div style="font-size:13px; font-weight:900; margin-top:4px; padding:3px 6px; border:1.5px solid #000; border-radius:3px; color:#000;">NOTA: ${it.notes.toUpperCase()}</div>` : '';
                
                return `
                    <div style="margin-bottom:8px; padding-bottom:8px; border-bottom:1px dashed #999;">
                        <div style="font-size:15px; font-weight:900;">${it.quantity}x ${itemName}</div>
                        ${sizeHtml}
                        ${modsHtml}
                        ${noteHtml}
                    </div>
                `;
            }).join('');
            
            ticketHtml = `
                <div class="ticket-container">
                    <div style="text-align:center; font-size:18px; font-weight:900; letter-spacing:1px; display:flex; align-items:center; justify-content:center; gap:6px; flex-wrap:wrap;">
                        <span>ORDEN #${order.order_number}</span>
                        ${isAdditional ? '<span style="background:#000; color:#fff; padding:2px 8px; border-radius:4px; font-size:13px; font-weight:900; vertical-align:middle;">(ADICIONAL)</span>' : ''}
                    </div>
                    <div style="text-align:center; font-size:12px; font-weight:bold; color:#444; margin-top:2px; margin-bottom:6px;">${timeStr} &bull; ${shortDate}</div>
                    <div style="text-align:center; font-size:26px; font-weight:900; border:2.5px solid #000; padding:6px 0; margin:6px 0; background:#f5f5f5;">
                        ${order.order_type === 'LOCAL' && order.table_number ? `MESA #${order.table_number}` : orderTypeLabel.toUpperCase()}
                    </div>
                    <div class="ticket-double-divider"></div>
                    <div style="font-size:14px;">
                        ${kitchenItemsHtml}
                    </div>
                    ${order.notes ? `<div style="padding:5px 6px; margin-top:6px; font-weight:900; font-size:13px; border:1.5px solid #000; border-radius:3px; color:#000;">NOTA GENERAL: ${order.notes.toUpperCase()}</div>` : ''}
                    <div class="ticket-divider"></div>
                    <div style="text-align:center; font-size:10px; margin-top:6px; font-weight:bold;">
                        ${isAdditional ? '-- PRODUCTOS ADICIONALES ENVIADOS A COCINA --' : '-- ENVIADO A COCINA --'}
                    </div>
                </div>
            `;
        } else if (isPrebill) {
            const taxRate = parseFloat(s.tax_rate || 15);
            const baseImp = order.total / (1 + (taxRate / 100));
            const taxVal = order.total - baseImp;

            ticketHtml = `
                <div class="ticket-container">
                    <div style="text-align:center;">
                        <div style="font-weight:900; font-size:15px; text-transform:uppercase;">${s.business_name || 'MI RESTAURANTE'}</div>
                        <div style="font-size:11px; font-weight:bold; margin-top:3px; background:#f0f0f0; padding:4px; border-radius:4px; border:1px dashed #999;">
                            *** ESTADO DE CUENTA / PRE-CUENTA ***
                        </div>
                        <div style="font-size:9px; color:#555; margin-top:2px; font-style:italic;">
                            (DOCUMENTO INFORMATIVO SIN VALIDEZ TRIBUTARIA)
                        </div>
                        <div style="font-size:10px; margin-top:3px;">${s.business_address || ''}</div>
                        <div style="font-size:10px;">TEL: ${s.business_phone || ''}</div>
                    </div>
                    <div class="ticket-divider"></div>
                    <div style="display:flex; justify-content:space-between; font-weight:bold; font-size:12px;">
                        <span>COMANDA #${order.order_number}</span>
                        <span>${this._translateOrderType(order.order_type, order.table_number)}</span>
                    </div>
                    <div style="font-size:10px; color:#333;">Fecha: ${dateStr}</div>
                    ${order.customer_name ? `<div style="font-size:10px; margin-top:2px;"><b>Cliente:</b> ${order.customer_name}</div>` : ''}
                    <div class="ticket-divider"></div>
                    <div>
                        ${itemsHtml}
                    </div>
                    <div class="ticket-divider"></div>
                    <div style="font-size:11px;">
                        <div style="display:flex; justify-content:space-between;"><span>Subtotal:</span><span>${curr}${order.subtotal.toFixed(2)}</span></div>
                        ${order.delivery_fee > 0 ? `<div style="display:flex; justify-content:space-between;"><span>Envío Delivery:</span><span>${curr}${order.delivery_fee.toFixed(2)}</span></div>` : ''}
                        ${order.discount > 0 ? `<div style="display:flex; justify-content:space-between;"><span>Descuento:</span><span>-${curr}${order.discount.toFixed(2)}</span></div>` : ''}
                        <div class="ticket-divider"></div>
                        <div style="display:flex; justify-content:space-between; font-size:15px; font-weight:900;">
                            <span>TOTAL A PAGAR:</span><span>${curr}${order.total.toFixed(2)}</span>
                        </div>
                        <div style="display:flex; justify-content:space-between; font-size:10px; color:#555; margin-top:2px;">
                            <span>(IVA ${taxRate.toFixed(0)}% Incluido):</span><span>${curr}${taxVal.toFixed(2)}</span>
                        </div>
                    </div>
                    <div class="ticket-double-divider"></div>
                    <div style="text-align:center; font-size:10px; font-weight:bold; color:#444;">
                        Propina no incluida. ¡Gracias por su preferencia!
                    </div>
                </div>
            `;
        } else {
            const taxRate = parseFloat(s.tax_rate || 15);
            const baseImp = order.total / (1 + (taxRate / 100));
            const taxVal = order.total - baseImp;

            // El número sale de la clave de acceso: una venta conserva su establecimiento aunque cambien los ajustes
            const key = String(order.sri_access_key || '');
            const estab = /^\d{49}$/.test(key) ? key.slice(24, 27) : (s.sri_establishment || '001');
            const ptoEmi = /^\d{49}$/.test(key) ? key.slice(27, 30) : (s.sri_emission_point || '001');
            const seq = /^\d{49}$/.test(key) ? key.slice(30, 39) : (order.sri_sequential ? String(order.sri_sequential).padStart(9, '0') : String(order.order_number).padStart(9, '0'));
            const invoiceNumFormatted = `${estab}-${ptoEmi}-${seq}`;
            const docTitle = `FACTURA Nº ${invoiceNumFormatted}`;

            let clientIdent = order.customer_identification || '9999999999999';
            let clientName = order.customer_name || 'CONSUMIDOR FINAL';
            let deliverTo = '';
            if (!isFactura) {
                // Comprobante a Consumidor Final: el SRI exige esa leyenda; el nombre de quien recibe va aparte
                clientIdent = '9999999999999';
                const raw = (clientName || '').replace(/\s*\(Para Llevar\)/i, '').trim();
                if (raw && raw.toUpperCase() !== 'CONSUMIDOR FINAL' && raw.toUpperCase() !== 'CLIENTE' && raw.toUpperCase() !== 'CLIENTE PARA LLEVAR' && !raw.startsWith('Mesa ')) {
                    deliverTo = raw;
                }
                clientName = 'CONSUMIDOR FINAL';
            }

            const payMethodLabel = ['TRANSFERENCIA', 'TARJETA', 'TARJETA_DEBITO'].includes((order.payment_method || '').toUpperCase())
                ? 'OTROS CON UTILIZACION DEL SISTEMA FINANCIERO'
                : 'SIN UTILIZACION DEL SISTEMA FINANCIERO';

            const accessKey = order.sri_access_key || order.sri_authorization_number || '';
            const authNum = order.sri_authorization_number || accessKey || 'EN PROCESO DE AUTORIZACIÓN';
            const authDate = order.sri_authorization_date || dateStr;
            const envLabel = (s.sri_environment === '2') ? 'PRODUCCIÓN' : 'PRUEBAS';

            ticketHtml = `
                <div class="ticket-container">
                    <div style="text-align:center;">
                        <div style="font-weight:900; font-size:14px; text-transform:uppercase;">${s.business_name || 'NOMBRE DEL PROPIETARIO'}</div>
                        ${s.business_commercial_name ? `<div style="font-size:12px; font-weight:900; color:#111;">${s.business_commercial_name}</div>` : ''}
                        ${s.business_slogan ? `<div style="font-size:10px; font-weight:bold; color:#444;">${s.business_slogan}</div>` : ''}
                        <div style="font-size:10px;">RUC: ${s.business_ruc || '0000000000001'}</div>
                        <div style="font-size:9.5px;">Matriz/Sucursal: ${s.business_address || 'Av. Principal 123 y Calle Secundaria'}</div>
                        <div style="font-size:9.5px;">TEL: ${s.business_phone || '0990000000'}</div>
                        <div style="font-size:9px; color:#333;">OBLIGADO A LLEVAR CONTABILIDAD: ${s.sri_obligado_contabilidad || 'NO'}</div>
                        ${s.sri_regime ? `<div style="font-size:9px; color:#333; font-weight:bold;">${s.sri_regime}</div>` : ''}
                    </div>
                    <div class="ticket-divider"></div>
                    <div style="display:flex; justify-content:space-between; font-weight:bold; font-size:12px;">
                        <span>${docTitle}</span>
                        <span>${this._translateOrderType(order.order_type, order.table_number)}</span>
                    </div>
                    <div style="font-size:10px; color:#333;">Fecha: ${dateStr}</div>
                    
                    <!-- Datos Fiscales del Cliente -->
                    <div style="font-size:10px; margin-top:3px; padding:3px 0; border-top:1px dashed #ccc; border-bottom:1px dashed #ccc;">
                        <div><b>RUC / C.I.:</b> ${clientIdent}</div>
                        <div><b>Razón Social / Cliente:</b> ${App.escapeHtml(clientName)}</div>
                        ${deliverTo ? `<div><b>Entregar a:</b> ${App.escapeHtml(deliverTo)}</div>` : ''}
                        ${order.customer_phone ? `<div><b>Teléfono:</b> ${order.customer_phone}</div>` : ''}
                        ${order.customer_email ? `<div><b>Email:</b> ${order.customer_email}</div>` : ''}
                        ${order.customer_address ? `<div><b>Dirección:</b> ${order.customer_address}</div>` : ''}
                        ${order.customer_reference ? `<div><b>Referencia:</b> ${order.customer_reference}</div>` : ''}
                    </div>
                    
                    <div class="ticket-divider"></div>
                    <div>
                        ${itemsHtml}
                    </div>
                    ${order.delivery_fee > 0 ? `
                        <div style="margin-top: 4px; padding-top: 4px; border-top: 1px dotted #ccc; display: flex; justify-content: space-between; font-weight: 700; font-size: 11px;">
                            <span>1x Servicio Entrega (Delivery)</span>
                            <span>${curr}${order.delivery_fee.toFixed(2)}</span>
                        </div>
                    ` : ''}
                    <div class="ticket-divider"></div>
                    <div style="font-size:10.5px;">
                        <div style="display:flex; justify-content:space-between;"><span>Subtotal 0%:</span><span>${curr}0.00</span></div>
                        <div style="display:flex; justify-content:space-between;"><span>Subtotal ${taxRate.toFixed(0)}%:</span><span>${curr}${baseImp.toFixed(2)}</span></div>
                        <div style="display:flex; justify-content:space-between;"><span>Subtotal no objeto IVA:</span><span>${curr}0.00</span></div>
                        <div style="display:flex; justify-content:space-between;"><span>Subtotal Exento IVA:</span><span>${curr}0.00</span></div>
                        <div style="display:flex; justify-content:space-between; font-weight:bold;"><span>SUBTOTAL SIN IMPUESTOS:</span><span>${curr}${baseImp.toFixed(2)}</span></div>
                        ${order.discount > 0 ? `<div style="display:flex; justify-content:space-between;"><span>Descuento:</span><span>${curr}${(order.discount / (1 + (taxRate / 100))).toFixed(2)}</span></div>` : ''}
                        <div style="display:flex; justify-content:space-between;"><span>ICE:</span><span>${curr}0.00</span></div>
                        <div style="display:flex; justify-content:space-between; font-weight:bold;"><span>IVA ${taxRate.toFixed(0)}%:</span><span>${curr}${taxVal.toFixed(2)}</span></div>
                        <div style="display:flex; justify-content:space-between;"><span>Propina:</span><span>${curr}0.00</span></div>
                        <div class="ticket-divider"></div>
                        <div style="display:flex; justify-content:space-between; font-size:15px; font-weight:900;">
                            <span>VALOR TOTAL:</span><span>${curr}${order.total.toFixed(2)}</span>
                        </div>
                        <div style="display:flex; justify-content:space-between; margin-top:4px; font-size:9.5px;">
                            <span>Forma de Pago:</span><span style="font-size:9px; text-align:right;">${payMethodLabel}</span>
                        </div>
                        ${(order.payment_method || '').toUpperCase() === 'MIXTO' ? [['Efectivo', order.mix_cash], ['Transferencia / DeUna', order.mix_transfer], ['Tarjeta', order.mix_card]]
                            .filter(([, v]) => parseFloat(v || 0) > 0)
                            .map(([label, v]) => `<div style="display:flex; justify-content:space-between; font-size:9.5px;"><span>&nbsp;&nbsp;${label}:</span><span>${curr}${parseFloat(v).toFixed(2)}</span></div>`).join('') : ''}
                        ${order.cash_received > 0 ? `
                            <div style="display:flex; justify-content:space-between; font-size:10px;"><span>Efectivo Recibido:</span><span>${curr}${order.cash_received.toFixed(2)}</span></div>
                            <div style="display:flex; justify-content:space-between; font-size:10px;"><span>Cambio:</span><span>${curr}${order.change_returned.toFixed(2)}</span></div>
                        ` : ''}
                    </div>

                    <!-- FOOTER: INFORMACIÓN TRIBUTARIA SRI -->
                    <div class="ticket-double-divider"></div>
                    <div style="border: 1px dashed #000; padding: 6px; margin: 6px 0; font-size: 9px; text-align: left; background: #fafafa;">
                        <div style="font-weight: 900; text-align: center; margin-bottom: 4px; font-size: 10px; letter-spacing: 0.5px;">INFORMACIÓN TRIBUTARIA SRI</div>
                        <div><b>NRO. AUTORIZACIÓN:</b></div>
                        <div style="font-family: monospace; font-size: 8px; word-break: break-all; font-weight: bold; margin-bottom: 3px;">${authNum}</div>
                        <div><b>CLAVE DE ACCESO:</b></div>
                        <div style="font-family: monospace; font-size: 8px; word-break: break-all; margin-bottom: 3px;">${accessKey || authNum}</div>
                        <div style="display: flex; justify-content: space-between; font-size: 8.5px; margin-top: 2px;">
                            <span><b>FECHA AUT:</b> ${authDate}</span>
                            <span><b>AMBIENTE:</b> ${envLabel}</span>
                        </div>
                        <div style="display: flex; justify-content: space-between; font-size: 8.5px;">
                            <span><b>EMISIÓN:</b> NORMAL</span>
                            <span><b>CONTABILIDAD:</b> ${s.sri_obligado_contabilidad || 'NO'}</span>
                        </div>
                        <div style="text-align: center; margin-top: 4px; font-size: 8px; color: #333; border-top: 1px dotted #999; padding-top: 3px;">
                            Consulte la validez de este comprobante en:<br><b>https://sri.gob.ec</b>
                        </div>
                    </div>
                    <div class="ticket-double-divider"></div>
                    <div style="text-align:center; font-size:10px; white-space:pre-line; font-weight: bold; margin-top: 4px;">
                        ${s.receipt_footer || '¡Gracias por su visita!\nSabor de la casa'}
                    </div>
                </div>
            `;
        }

        if (modalContainer) modalContainer.innerHTML = ticketHtml;
        if (printContainer) printContainer.innerHTML = ticketHtml;
    },

    async printThermal() {
        if (!this.currentOrderForPrint) return;
        if (document.getElementById('receiptPrintBtn')?.disabled) {
            App.showToast('El ticket se imprime cuando el SRI autoriza el comprobante', 'warning');
            return;
        }
        let order = this.currentOrderForPrint;
        if ((!order.items || order.items.length === 0) && order.id) {
            try {
                const res = await fetch(`/api/pos/orders/${order.id}`);
                if (res.ok) {
                    order = await res.json();
                    this.currentOrderForPrint = order;
                }
            } catch (e) {
                console.error('Error al recargar orden para imprimir ticket:', e);
            }
        }
        this.renderThermalTicket(order, this.currentTicketMode || false);
        setTimeout(() => window.print(), 100);
    },

    async printKitchen() {
        if (!this.currentOrderForPrint) return;
        let order = this.currentOrderForPrint;
        if ((!order.items || order.items.length === 0) && order.id) {
            try {
                const res = await fetch(`/api/pos/orders/${order.id}`);
                if (res.ok) {
                    order = await res.json();
                    this.currentOrderForPrint = order;
                }
            } catch (e) {
                console.error('Error al recargar orden para comanda:', e);
            }
        }
        const mode = (this.currentTicketMode === 'ADDITIONAL' || order.is_addition) ? 'ADDITIONAL' : true;
        this.renderThermalTicket(order, mode);
        setTimeout(() => window.print(), 100);
    },

    async submitKitchenComanda() {
        const existingItems = (this.activeOpenOrder && this.activeOpenOrder.items) ? this.activeOpenOrder.items : [];
        const hasExisting = existingItems.length > 0;
        const hasDraft = this.cart.length > 0;

        if (!hasDraft && hasExisting) {
            let order = this.activeOpenOrder;
            if ((!order.items || order.items.length === 0) && order.id) {
                try {
                    const res = await fetch(`/api/pos/orders/${order.id}`);
                    if (res.ok) {
                        order = await res.json();
                        this.activeOpenOrder = order;
                    }
                } catch (e) {
                    console.error('Error recargando orden abierta para comanda:', e);
                }
            }
            this.currentOrderForPrint = order;
            this.renderThermalTicket(order, true);
            setTimeout(() => window.print(), 100);
            App.showToast(`Comanda #${order.order_number} enviada a imprimir`, 'info');
            return;
        }

        if (!hasDraft && !hasExisting) {
            App.showToast('Agrega productos al pedido antes de generar comanda', 'warning');
            return;
        }

        if (this.activeOpenOrderId) {
            await this.submitAdditionalItems(this.activeOpenOrderId);
            return;
        }

        await this.submitOpenOrder();
    },

    async submitCheckoutPayment() {
        const existingItems = (this.activeOpenOrder && this.activeOpenOrder.items) ? this.activeOpenOrder.items : [];
        const hasExisting = existingItems.length > 0;
        const hasDraft = this.cart.length > 0;

        if (!hasDraft && !hasExisting) {
            App.showToast('No hay productos para cobrar en esta cuenta', 'warning');
            return;
        }

        // Si hay nuevos ítems sin guardar en una comanda existente, guardarlos primero
        if (hasDraft && this.activeOpenOrderId) {
            try {
                this.setCheckoutLoading(true, 'Guardando adición...');
                const payload = {
                    items: this.cart.map(it => ({
                        product_id: it.product_id,
                        variant_id: it.variant_id,
                        flavor_details: it.flavor_details,
                        is_custom_combo: it.is_custom_combo,
                        quantity: it.quantity,
                        unit_price: it.unit_price,
                        total_price: it.total_price,
                        notes: it.notes,
                        modifiers: it.modifiers
                    })),
                    notes: 'Adición previa al cobro'
                };

                const res = await fetch(`/api/pos/orders/${this.activeOpenOrderId}/items`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });

                if (!res.ok) {
                    const err = await res.json().catch(() => ({}));
                    throw new Error(err.detail || 'Error guardando adición');
                }

                this.cart = [];
            } catch (err) {
                console.error('Error guardando adición previa a cobro:', err);
                App.showToast(err.message || 'Error al guardar adición', 'error');
                this.setCheckoutLoading(false);
                return;
            } finally {
                this.setCheckoutLoading(false);
            }

            await this.openPayPendingOrderModal(this.activeOpenOrderId);
            return;
        }

        // Si hay ítems en borrador pero aún no se ha creado comanda
        if (hasDraft && !this.activeOpenOrderId) {
            this.openPaymentModal();
            return;
        }

        // Si ya hay comanda abierta existente y no hay borradores pendientes
        if (this.activeOpenOrderId) {
            await this.openPayPendingOrderModal(this.activeOpenOrderId);
            return;
        }
    },

    async submitCurrentOrder() {
        const existingItems = (this.activeOpenOrder && this.activeOpenOrder.items) ? this.activeOpenOrder.items : [];
        if (this.cart.length > 0) {
            await this.submitKitchenComanda();
        } else if (existingItems.length > 0) {
            await this.submitCheckoutPayment();
        } else {
            App.showToast('Agrega productos al pedido antes de continuar', 'warning');
        }
    },

    async submitOpenOrder() {
        if (!this.cart || this.cart.length === 0) {
            App.showToast('Agrega productos al pedido primero', 'warning');
            return;
        }

        const subtotal = this.cart.reduce((sum, it) => sum + it.total_price, 0);
        const delivery = this.orderType === 'DELIVERY' ? this.deliveryFee : 0.0;
        const total = Math.max(0, subtotal + delivery - this.discount);
        const taxRate = App.getTaxRate();
        const baseImponible = total / (1 + (taxRate / 100));
        const taxAmount = total - baseImponible;

        const deliveryPhone = (document.getElementById('custPhoneInput')?.value || this.customer.phone || '').trim();
        const deliveryName = (document.getElementById('custNameInput')?.value || this.customer.name || '').trim();
        const deliveryAddress = (document.getElementById('custAddressInput')?.value || this.customer.address || '').trim();
        const deliveryRef = (document.getElementById('custRefInput')?.value || this.customer.reference || '').trim();

        if (this.orderType === 'DELIVERY') {
            if (!deliveryPhone || !deliveryName || !deliveryAddress) {
                App.showToast('Para pedidos de Delivery es obligatorio llenar teléfono, nombre y dirección', 'warning');
                return;
            }
        }

        const takeoutName = (document.getElementById('custTakeoutNameInput')?.value || '').trim();

        const payload = {
            order_type: this.orderType,
            table_number: this.orderType === 'LOCAL' ? this.tableNumber : null,
            invoice_type: 'CONSUMIDOR_FINAL',
            customer_id: this.customer.id,
            customer_identification: '9999999999999',
            customer_name: deliveryName || (this.orderType === 'LOCAL' ? `Mesa ${this.tableNumber}` : (takeoutName ? `${takeoutName} (Para Llevar)` : 'Cliente Para Llevar')),
            customer_email: '',
            customer_phone: deliveryPhone,
            customer_address: deliveryAddress,
            customer_reference: deliveryRef,
            payment_method: 'PENDIENTE',
            payment_status: 'PENDING',
            payment_mode: 'AL_SALIR',
            subtotal: subtotal,
            tax_amount: taxAmount,
            discount: this.discount,
            delivery_fee: delivery,
            total: total,
            cash_received: 0.0,
            change_returned: 0.0,
            notes: '',
            items: this.cart.map(it => ({
                product_id: it.product_id,
                variant_id: it.variant_id,
                flavor_details: it.flavor_details,
                is_custom_combo: it.is_custom_combo,
                quantity: it.quantity,
                unit_price: it.unit_price,
                total_price: it.total_price,
                notes: it.notes,
                modifiers: it.modifiers
            }))
        };

        try {
            this.setCheckoutLoading(true, 'Enviando a cocina...');

            const res = await fetch('/api/pos/orders', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (!res.ok) {
                const errData = await res.json().catch(() => ({}));
                throw new Error(errData.detail || 'Error al registrar pedido con cuenta abierta');
            }

            const createdOrder = await res.json();
            this.currentOrderForPrint = createdOrder;

            this.cart = [];
            this.customer = { id: null, name: '', phone: '', address: '', reference: '' };
            this.activeOpenOrderId = createdOrder.id;
            this.activeOpenOrder = createdOrder;

            if (document.getElementById('custTakeoutNameInput')) document.getElementById('custTakeoutNameInput').value = '';
            if (document.getElementById('custPhoneInput')) document.getElementById('custPhoneInput').value = '';
            if (document.getElementById('custNameInput')) document.getElementById('custNameInput').value = '';
            if (document.getElementById('custAddressInput')) document.getElementById('custAddressInput').value = '';
            if (document.getElementById('custRefInput')) document.getElementById('custRefInput').value = '';

            this.renderCart();
            this.updateActiveAccountBanner();
            if (typeof App !== 'undefined' && typeof App.loadTablesStatus === 'function') {
                await App.loadTablesStatus();
            }
            this.updateTableButtonsStatus();
            this.loadOpenOrdersForTakeoutDelivery();

            App.playBeep();
            App.showToast(`¡Comanda #${createdOrder.order_number} enviada a cocina! Cuenta abierta por cobrar.`, 'success');

            this.returnToHomeAfterReceipt = false;
            this.openReceiptModal(createdOrder, true);

        } catch (err) {
            console.error('Error enviando comanda:', err);
            App.showToast(err.message || 'Error al enviar comanda a cocina', 'error');
        } finally {
            this.setCheckoutLoading(false);
        }
    },

    async submitAdditionalItems(orderId) {
        if (!this.cart || this.cart.length === 0) {
            App.showToast('Agrega productos al carrito antes de confirmar', 'warning');
            return;
        }

        const additionSnapshot = this.cart.map(it => ({
            product_id: it.product_id,
            product_name: it.product_name,
            variant_id: it.variant_id,
            variant_name: it.variant_name,
            flavor_details: it.flavor_details,
            is_custom_combo: it.is_custom_combo,
            quantity: it.quantity,
            unit_price: it.unit_price,
            total_price: it.total_price,
            notes: it.notes,
            modifiers: it.modifiers ? [...it.modifiers] : []
        }));

        const payload = {
            items: this.cart.map(it => ({
                product_id: it.product_id,
                variant_id: it.variant_id,
                flavor_details: it.flavor_details,
                is_custom_combo: it.is_custom_combo,
                quantity: it.quantity,
                unit_price: it.unit_price,
                total_price: it.total_price,
                notes: it.notes,
                modifiers: it.modifiers
            })),
            notes: 'Adición a comanda'
        };

        try {
            this.setCheckoutLoading(true, 'Agregando a comanda...');

            const res = await fetch(`/api/pos/orders/${orderId}/items`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (!res.ok) {
                const errData = await res.json().catch(() => ({}));
                throw new Error(errData.detail || 'Error al adicionar productos');
            }

            const updatedOrder = await res.json();
            updatedOrder.is_addition = true;
            updatedOrder.addition_items = additionSnapshot;

            this.cart = [];
            this.activeOpenOrderId = updatedOrder.id;
            this.activeOpenOrder = updatedOrder;
            this.renderCart();
            this.updateActiveAccountBanner();

            if (typeof App !== 'undefined' && typeof App.loadTablesStatus === 'function') {
                await App.loadTablesStatus();
            }
            this.updateTableButtonsStatus();
            this.loadOpenOrdersForTakeoutDelivery();

            App.playBeep();
            App.showToast(`¡Productos agregados exitosamente a la comanda #${updatedOrder.order_number}!`, 'success');

            this.returnToHomeAfterReceipt = false;
            this.openReceiptModal(updatedOrder, 'ADDITIONAL');

        } catch (err) {
            console.error('Error al agregar items a comanda:', err);
            App.showToast(err.message || 'Error al agregar productos', 'error');
        } finally {
            this.setCheckoutLoading(false);
        }
    },

    async openPayPendingOrderModal(orderId) {
        try {
            const res = await fetch(`/api/pos/orders/${orderId}`);
            if (!res.ok) throw new Error('Error al cargar datos del pedido');
            const order = await res.json();

            this.payingPendingOrderId = orderId;
            this.currentOrderForPrint = order;
            this.splitBillMode = 'FULL';
            this.splitSelectedItems.clear();

            const splitContainer = document.getElementById('paySplitBillContainer');
            if (splitContainer) {
                if (order.items && order.items.length > 1) {
                    splitContainer.classList.remove('hidden');
                    this.setSplitBillMode('FULL');
                } else {
                    splitContainer.classList.add('hidden');
                }
            }

            const total = parseFloat(order.total || 0);
            document.getElementById('payModalTotal').innerText = `${App.getCurrency()}${total.toFixed(2)}`;
            document.getElementById('payCashReceivedInput').value = total.toFixed(2);
            this.calculateChange();

            let invType = (order.invoice_type || 'CONSUMIDOR_FINAL').toUpperCase();
            if (total > 50.00 && invType === 'CONSUMIDOR_FINAL') {
                invType = 'FACTURA';
                App.showToast('Por normativa del SRI, consumos mayores a $50.00 requieren Factura con datos del cliente.', 'info');
            }
            this.setInvoiceType(invType);

            if (invType === 'FACTURA') {
                if (document.getElementById('payInvoiceIdentInput')) document.getElementById('payInvoiceIdentInput').value = order.customer_identification || '';
                if (document.getElementById('payInvoiceNameInput')) document.getElementById('payInvoiceNameInput').value = order.customer_name || '';
                if (document.getElementById('payInvoicePhoneInput')) document.getElementById('payInvoicePhoneInput').value = order.customer_phone || '';
                if (document.getElementById('payInvoiceEmailInput')) document.getElementById('payInvoiceEmailInput').value = order.customer_email || '';
                if (document.getElementById('payInvoiceAddressInput')) document.getElementById('payInvoiceAddressInput').value = order.customer_address || '';
            }

            this.selectPaymentMethod('EFECTIVO');
            document.getElementById('paymentModal')?.classList.remove('hidden');

            setTimeout(() => {
                const input = document.getElementById('payCashReceivedInput');
                if (input) {
                    input.focus();
                    input.select();
                }
            }, 60);

        } catch (err) {
            console.error('Error al abrir cobro de orden abierta:', err);
            App.showToast(err.message || 'Error al preparar cobro', 'error');
        }
    },

    setSplitBillMode(mode) {
        this.splitBillMode = mode;
        const fullBtn = document.getElementById('paySplitModeFullBtn');
        const splitBtn = document.getElementById('paySplitModeSplitBtn');
        const itemsBox = document.getElementById('paySplitItemsBox');

        if (mode === 'SPLIT') {
            if (fullBtn) fullBtn.className = 'px-2.5 py-1 rounded-lg font-bold text-stone-600 hover:text-stone-900 transition cursor-pointer';
            if (splitBtn) splitBtn.className = 'px-2.5 py-1 rounded-lg font-black bg-white text-stone-900 shadow-2xs transition cursor-pointer';
            if (itemsBox) itemsBox.classList.remove('hidden');
            if (this.currentOrderForPrint && this.currentOrderForPrint.items) {
                this.renderSplitItemsList(this.currentOrderForPrint.items);
            }
            this.updateSplitTotal();
        } else {
            if (fullBtn) fullBtn.className = 'px-2.5 py-1 rounded-lg font-black bg-white text-stone-900 shadow-2xs transition cursor-pointer';
            if (splitBtn) splitBtn.className = 'px-2.5 py-1 rounded-lg font-bold text-stone-600 hover:text-stone-900 transition cursor-pointer';
            if (itemsBox) itemsBox.classList.add('hidden');
            
            if (this.currentOrderForPrint) {
                const total = parseFloat(this.currentOrderForPrint.total || 0);
                const totalEl = document.getElementById('payModalTotal');
                if (totalEl) totalEl.innerText = `${App.getCurrency()}${total.toFixed(2)}`;
                const cashInput = document.getElementById('payCashReceivedInput');
                if (cashInput) cashInput.value = total.toFixed(2);
                if (this.selectedPaymentMethod === 'MIXTO') this.resetMixedInputs();
                else this.calculateChange();
            }
        }
    },

    renderSplitItemsList(items) {
        const listEl = document.getElementById('paySplitItemsList');
        if (!listEl) return;
        const curr = App.getCurrency();

        listEl.innerHTML = items.map(it => {
            const isChecked = this.splitSelectedItems.has(it.id);
            const itemPrice = parseFloat(it.total_price || (it.unit_price * it.quantity) || 0);
            let title = it.product_name;
            if (it.flavor_details && it.flavor_details !== it.product_name) {
                title += ` (${it.flavor_details})`;
            }
            if (it.variant_name) {
                title += ` [${it.variant_name}]`;
            }

            return `
                <label class="flex items-center justify-between p-2 rounded-xl border ${isChecked ? 'bg-amber-50/80 border-amber-300' : 'bg-white border-stone-200'} cursor-pointer hover:bg-amber-50/50 transition text-xs">
                    <div class="flex items-center gap-2 min-w-0">
                        <input type="checkbox" ${isChecked ? 'checked' : ''} onchange="POS.toggleSplitItem(${it.id})" class="w-4 h-4 text-amber-600 rounded border-stone-300 focus:ring-amber-500 cursor-pointer">
                        <span class="font-bold text-stone-800 truncate">${it.quantity}x ${title}</span>
                    </div>
                    <span class="font-mono font-black text-stone-900 ml-2 flex-shrink-0">${curr}${itemPrice.toFixed(2)}</span>
                </label>
            `;
        }).join('');
    },

    toggleSplitItem(itemId) {
        if (this.splitSelectedItems.has(itemId)) {
            this.splitSelectedItems.delete(itemId);
        } else {
            this.splitSelectedItems.add(itemId);
        }
        if (this.currentOrderForPrint && this.currentOrderForPrint.items) {
            this.renderSplitItemsList(this.currentOrderForPrint.items);
        }
        this.updateSplitTotal();
    },

    toggleSelectAllSplitItems() {
        if (!this.currentOrderForPrint || !this.currentOrderForPrint.items) return;
        const items = this.currentOrderForPrint.items;
        if (this.splitSelectedItems.size === items.length) {
            this.splitSelectedItems.clear();
        } else {
            this.splitSelectedItems = new Set(items.map(it => it.id));
        }
        this.renderSplitItemsList(items);
        this.updateSplitTotal();
    },

    updateSplitTotal() {
        if (!this.currentOrderForPrint || !this.currentOrderForPrint.items) return;
        const items = this.currentOrderForPrint.items;
        const curr = App.getCurrency();

        let splitTotal = 0.0;
        items.forEach(it => {
            if (this.splitSelectedItems.has(it.id)) {
                splitTotal += parseFloat(it.total_price || (it.unit_price * it.quantity) || 0);
            }
        });

        const splitTotalEl = document.getElementById('paySplitSelectedTotal');
        if (splitTotalEl) splitTotalEl.innerText = `${curr}${splitTotal.toFixed(2)}`;

        const payTotalEl = document.getElementById('payModalTotal');
        if (payTotalEl) payTotalEl.innerText = `${curr}${splitTotal.toFixed(2)}`;

        const cashInput = document.getElementById('payCashReceivedInput');
        if (cashInput) cashInput.value = splitTotal.toFixed(2);
        if (this.selectedPaymentMethod === 'MIXTO') this.resetMixedInputs();
        else this.calculateChange();
        if (splitTotal > 50.00 && this.invoiceType === 'CONSUMIDOR_FINAL') {
            this.setInvoiceType('FACTURA');
        }
    },

    async addItemsToOpenOrder(orderId) {
        try {
            const res = await fetch(`/api/pos/orders/${orderId}`);
            if (!res.ok) throw new Error('Error al consultar datos de la comanda');
            const order = await res.json();

            this.activeOpenOrderId = order.id;
            this.activeOpenOrder = order;
            this.paymentMode = 'AL_SALIR';
            this.cart = [];

            if (typeof App !== 'undefined' && typeof App.switchTab === 'function') {
                App.switchTab('pos');
            }

            this.setOrderType(order.order_type || 'LOCAL', false, true);
            if (order.table_number) {
                this.tableNumber = String(order.table_number);
                const input = document.getElementById('posTableNumberInput');
                if (input) input.value = this.tableNumber;
                this.updateTableButtonsStatus();
            }
            if (order.order_type === 'TAKEOUT') {
                const takeoutInput = document.getElementById('custTakeoutNameInput');
                if (takeoutInput) takeoutInput.value = (order.customer_name || '').replace(/\s*\(Para Llevar\)/i, '');
            } else if (order.order_type === 'DELIVERY') {
                if (document.getElementById('custPhoneInput')) document.getElementById('custPhoneInput').value = order.customer_phone || '';
                if (document.getElementById('custNameInput')) document.getElementById('custNameInput').value = order.customer_name || '';
                if (document.getElementById('custAddressInput')) document.getElementById('custAddressInput').value = order.customer_address || '';
                if (document.getElementById('custRefInput')) document.getElementById('custRefInput').value = order.customer_reference || '';
                if (document.getElementById('posDeliveryFeeInput')) document.getElementById('posDeliveryFeeInput').value = parseFloat(order.delivery_fee || 2.0).toFixed(2);
                this.deliveryFee = parseFloat(order.delivery_fee || 2.0);
            }
            this.setCheckoutLoading(false);
            this.renderCart();
            this.updateActiveAccountBanner();
            this.loadOpenOrdersForTakeoutDelivery();

            App.showToast(`Adicionando a Orden #${order.order_number} (${this._translateOrderType(order.order_type, order.table_number)}). Agrega productos y presiona "Agregar a Comanda".`, 'info');
        } catch (err) {
            console.error('Error al preparar adición a comanda:', err);
            App.showToast(err.message || 'Error al preparar comanda', 'error');
        }
    },

    async printPreBill(orderId) {
        try {
            const res = await fetch(`/api/pos/orders/${orderId}/prebill`);
            if (!res.ok) throw new Error('Error al obtener pre-cuenta');
            const order = await res.json();
            this.currentOrderForPrint = order;
            this.renderThermalTicket(order, 'PREBILL');
            const modal = document.getElementById('receiptModal');
            if (modal) modal.classList.remove('hidden');
            setTimeout(() => {
                const btn = document.getElementById('receiptListoBtn');
                if (btn) btn.focus();
            }, 120);
        } catch (err) {
            console.error('Error obteniendo pre-cuenta:', err);
            App.showToast(err.message || 'Error al obtener pre-cuenta', 'error');
        }
    },

    async openPendingOrdersModal() {
        const modal = document.getElementById('pendingOrdersModal');
        const container = document.getElementById('pendingOrdersModalList');
        const totalBadge = document.getElementById('pendingOrdersModalTotalBadge');
        if (!modal || !container) return;

        modal.classList.remove('hidden');
        container.innerHTML = `
            <div class="py-12 text-center text-stone-400 text-xs">
                <i data-lucide="loader-2" class="w-6 h-6 mx-auto mb-2 animate-spin text-amber-500"></i>
                <p>Cargando cuentas abiertas...</p>
            </div>
        `;
        if (window.lucide) lucide.createIcons();

        try {
            const res = await fetch('/api/pos/orders/pending');
            if (!res.ok) throw new Error('Error al cargar órdenes');
            const orders = await res.json();
            const curr = App.getCurrency();

            let totalSum = 0;
            if (orders.length === 0) {
                container.innerHTML = `
                    <div class="py-12 text-center text-stone-400 text-xs bg-stone-50 rounded-2xl border border-dashed border-stone-200">
                        <i data-lucide="check-circle-2" class="w-8 h-8 mx-auto mb-2 text-emerald-500 opacity-70"></i>
                        <p class="font-bold text-stone-700 text-sm">No hay cuentas abiertas por cobrar</p>
                        <p class="text-stone-400 text-[11px] mt-1">Todas las órdenes han sido liquidadas o cobradas en caja.</p>
                    </div>
                `;
                if (totalBadge) totalBadge.innerText = `Total por cobrar: ${curr}0.00`;
                if (window.lucide) lucide.createIcons();
                return;
            }

            container.innerHTML = orders.map(o => {
                const isLocal = o.order_type === 'LOCAL';
                const tableLabel = isLocal && o.table_number ? `Mesa ${o.table_number}` : (o.order_type === 'TAKEOUT' ? 'Para Llevar' : 'Delivery');
                const typeBg = isLocal ? 'bg-amber-500 text-stone-950' : (o.order_type === 'TAKEOUT' ? 'bg-orange-500 text-white' : 'bg-purple-600 text-white');
                const elapsed = o.elapsed_minutes || 0;
                const timeStr = elapsed < 60 ? `Hace ${elapsed} min` : `Hace ${Math.floor(elapsed / 60)}h ${elapsed % 60}m`;
                const summary = o.items_summary || `${o.items_count || 0} productos`;
                totalSum += parseFloat(o.total || 0);

                return `
                    <div onclick="POS.closePendingOrdersModal(); POS.addItemsToOpenOrder(${o.id});" class="p-4 rounded-2xl border border-stone-200 bg-stone-50/70 hover:bg-white hover:border-amber-400 hover:shadow-md transition flex flex-col justify-between space-y-3 shadow-2xs cursor-pointer" title="Hacer clic para abrir pedido #${o.order_number}">
                        <div class="flex items-center justify-between">
                            <div class="flex items-center gap-2">
                                <span class="px-2.5 py-1 rounded-xl text-xs font-black ${typeBg} shadow-xs">
                                    ${tableLabel}
                                </span>
                                <span class="font-mono font-bold text-xs text-stone-600">#ORD-${String(o.order_number).padStart(5, '0')}</span>
                                <span class="text-xs font-medium text-stone-600">• ${o.customer_name || 'CONSUMIDOR FINAL'}</span>
                            </div>
                            <span class="text-[10px] font-bold text-stone-500 bg-stone-200/80 px-2 py-0.5 rounded-full flex items-center gap-1">
                                <i data-lucide="clock" class="w-3 h-3"></i> ${timeStr}
                            </span>
                        </div>

                        <p class="text-xs text-stone-700 font-medium line-clamp-2 leading-relaxed">
                            ${summary}
                        </p>

                        <div class="pt-2 border-t border-stone-200 flex items-center justify-between">
                            <div>
                                <span class="text-[9.5px] font-bold text-stone-400 uppercase block">Total Por Cobrar:</span>
                                <span class="text-base font-black font-mono text-stone-950">${curr}${parseFloat(o.total).toFixed(2)}</span>
                            </div>
                            <div class="flex items-center gap-1.5" onclick="event.stopPropagation()">
                                <button type="button" onclick="event.stopPropagation(); POS.closePendingOrdersModal(); POS.addItemsToOpenOrder(${o.id});" class="px-3 py-2 rounded-xl bg-amber-100 hover:bg-amber-200 text-amber-900 font-bold text-xs transition flex items-center gap-1" title="Agregar más productos">
                                    <i data-lucide="plus" class="w-3.5 h-3.5"></i>
                                    <span>Adicionar</span>
                                </button>
                                <button type="button" onclick="event.stopPropagation(); POS.closePendingOrdersModal(); POS.openPayPendingOrderModal(${o.id});" class="px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-black text-xs shadow-md shadow-emerald-600/20 transition flex items-center gap-1.5 active:scale-95" title="Cobrar cuenta">
                                    <i data-lucide="wallet" class="w-3.5 h-3.5"></i>
                                    <span>Cobrar</span>
                                </button>
                            </div>
                        </div>
                    </div>
                `;
            }).join('');

            if (totalBadge) totalBadge.innerText = `Total por cobrar: ${curr}${totalSum.toFixed(2)}`;
            if (window.lucide) lucide.createIcons();

        } catch (err) {
            console.error('Error cargando cuentas abiertas en modal:', err);
            container.innerHTML = `<div class="py-8 text-center text-red-500 text-xs">Error cargando información: ${err.message}</div>`;
        }
    },

    closePendingOrdersModal() {
        const modal = document.getElementById('pendingOrdersModal');
        if (modal) modal.classList.add('hidden');
    }
};

window.POS = POS;
