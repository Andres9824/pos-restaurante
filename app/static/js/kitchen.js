// Kitchen.js - Monitor de Cocina (KDS) para Mi Restaurante

const Kitchen = {
    orders: [],
    pollTimer: null,
    lastOrdersCount: 0,

    init() {
        this.loadOrders();
        if (this.pollTimer) clearInterval(this.pollTimer);
        this.pollTimer = setInterval(() => {
            if (App.activeTab === 'kitchen') {
                this.loadOrders();
            }
        }, 8000);
    },

    async refresh() {
        await this.loadOrders();
    },

    async loadOrders() {
        try {
            const res = await fetch('/api/kitchen/orders');
            const data = await res.json();
            
            if (data.length > this.lastOrdersCount && this.lastOrdersCount > 0) {
                App.playBeep();
                App.showToast('🍕 ¡Nueva orden para cocina!', 'info');
            }
            this.lastOrdersCount = data.length;
            this.orders = data;
            this.renderBoard();
        } catch (err) {
            console.error('Error cargando pedidos de cocina:', err);
        }
    },

    renderBoard() {
        const colPending = document.getElementById('kdsColPending');
        const colCooking = document.getElementById('kdsColCooking');
        const colReady = document.getElementById('kdsColReady');

        const countPending = document.getElementById('kdsCountPending');
        const countCooking = document.getElementById('kdsCountCooking');
        const countReady = document.getElementById('kdsCountReady');

        if (!colPending || !colCooking || !colReady) return;

        const pendingList = this.orders.filter(o => o.status === 'PENDING');
        const cookingList = this.orders.filter(o => o.status === 'KITCHEN');
        const readyList = this.orders.filter(o => o.status === 'READY');

        if (countPending) countPending.innerText = pendingList.length;
        if (countCooking) countCooking.innerText = cookingList.length;
        if (countReady) countReady.innerText = readyList.length;

        colPending.innerHTML = pendingList.length ? pendingList.map(o => this.renderOrderCard(o)).join('') : this.renderEmptyCol('Sin comandas en cola');
        colCooking.innerHTML = cookingList.length ? cookingList.map(o => this.renderOrderCard(o)).join('') : this.renderEmptyCol('Estación de cocción disponible');
        colReady.innerHTML = readyList.length ? readyList.map(o => this.renderOrderCard(o)).join('') : this.renderEmptyCol('Sin pizzas por entregar');

        if (window.lucide) lucide.createIcons();
    },

    renderEmptyCol(msg) {
        return `
            <div class="h-44 flex flex-col items-center justify-center text-stone-500 border-2 border-dashed border-stone-800 rounded-2xl">
                <i data-lucide="chef-hat" class="w-8 h-8 opacity-20 mb-1.5 text-amber-500"></i>
                <p class="text-xs font-bold">${msg}</p>
            </div>
        `;
    },

    renderOrderCard(order) {
        const mins = order.elapsed_minutes || 0;
        let timerColor = 'bg-emerald-950 text-emerald-300 border-emerald-700/80';
        let isUrgent = false;

        if (mins >= 18) {
            timerColor = 'bg-red-950 text-red-300 border-red-700 timer-pulse-red';
            isUrgent = true;
        } else if (mins >= 10) {
            timerColor = 'bg-amber-950 text-amber-300 border-amber-700';
        }

        let typeBadge = '';
        if (order.order_type === 'LOCAL') {
            typeBadge = `<span class="bg-amber-500/20 text-amber-400 font-black px-2.5 py-0.5 rounded-lg text-[11px] border border-amber-500/40">Mesa ${order.table_number || '1'}</span>`;
        } else if (order.order_type === 'DELIVERY') {
            typeBadge = `<span class="bg-purple-500/20 text-purple-300 font-black px-2.5 py-0.5 rounded-lg text-[11px] border border-purple-500/40">Delivery 🛵</span>`;
        } else {
            typeBadge = `<span class="bg-orange-500/20 text-orange-300 font-black px-2.5 py-0.5 rounded-lg text-[11px] border border-orange-500/40">Llevar 🛍️</span>`;
        }

        let actionBtn = '';
        if (order.status === 'PENDING') {
            actionBtn = `
                <button onclick="Kitchen.updateStatus(${order.id}, 'KITCHEN')" class="w-full py-2.5 bg-gradient-to-r from-amber-500 to-orange-600 hover:from-amber-600 hover:to-orange-700 text-stone-950 rounded-xl font-black text-xs flex items-center justify-center gap-1.5 shadow-md shadow-orange-950 transition">
                    <i data-lucide="chef-hat" class="w-4 h-4 text-stone-950"></i> En Preparación
                </button>
            `;
        } else if (order.status === 'KITCHEN') {
            actionBtn = `
                <button onclick="Kitchen.updateStatus(${order.id}, 'READY')" class="w-full py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl font-black text-xs flex items-center justify-center gap-1.5 shadow-md shadow-emerald-950 transition">
                    <i data-lucide="check" class="w-4 h-4"></i> Listo para Servir
                </button>
            `;
        } else if (order.status === 'READY') {
            actionBtn = `
                <button onclick="Kitchen.updateStatus(${order.id}, 'DELIVERED')" class="w-full py-2.5 bg-stone-700 hover:bg-stone-600 text-white rounded-xl font-black text-xs flex items-center justify-center gap-1.5 shadow-md transition">
                    <i data-lucide="package-check" class="w-4 h-4 text-amber-400"></i> Despachar & Entregar
                </button>
            `;
        }

        const itemsHtml = order.items.map(it => {
            let itemName = it.product_name;
            if (it.flavor_details && it.flavor_details !== it.product_name) {
                itemName = `<span class="text-amber-300 font-black">🍕 ${it.flavor_details}</span>`;
            } else if (it.is_half_and_half) {
                itemName = `<span class="text-amber-400 font-black">1/2 ${it.product_name}</span> + <span class="text-orange-400 font-black">1/2 ${it.half_product_name}</span>`;
            }
            if (it.variant_name) {
                itemName += ` <span class="text-[10.5px] font-bold text-amber-200 bg-stone-800 px-2 py-0.5 rounded border border-stone-700">${it.variant_name}</span>`;
            }

            let modsHtml = '';
            if (it.modifiers && it.modifiers.length > 0) {
                modsHtml = it.modifiers.map(m => `<span class="text-[10px] bg-amber-950 text-amber-300 px-2 py-0.5 rounded-md font-semibold border border-amber-800/60">+${m.name}</span>`).join(' ');
            }

            return `
                <div class="py-2 border-b border-stone-800/80 last:border-b-0">
                    <div class="flex items-start justify-between gap-1">
                        <div class="text-xs font-extrabold text-stone-100">
                            <span class="inline-block w-5 h-5 rounded-full bg-amber-500 text-stone-950 text-center leading-5 font-mono text-[11px] font-black mr-1">${it.quantity}x</span>
                            ${itemName}
                        </div>
                    </div>
                    ${modsHtml ? `<div class="mt-1.5 pl-6 flex flex-wrap gap-1">${modsHtml}</div>` : ''}
                    ${it.notes ? `<div class="mt-1.5 pl-6 text-[11px] font-bold text-amber-400 italic">📝 "${it.notes}"</div>` : ''}
                </div>
            `;
        }).join('');

        return `
            <div class="bg-stone-900/95 rounded-2xl border border-stone-800 p-4 shadow-lg mb-3 flex flex-col justify-between transition hover:border-stone-700 ${isUrgent ? 'border-red-600 bg-red-950/20' : ''}">
                <div>
                    <div class="flex items-center justify-between gap-2 mb-2.5 pb-2.5 border-b border-stone-800">
                        <div class="flex items-center gap-2">
                            <span class="text-lg font-black text-amber-400 font-mono">#${order.order_number}</span>
                            ${typeBadge}
                        </div>
                        <span class="px-2.5 py-0.5 rounded-full text-[11px] font-black border flex items-center gap-1 font-mono ${timerColor}">
                            <i data-lucide="clock" class="w-3 h-3"></i> ${mins} min
                        </span>
                    </div>

                    ${order.customer_name ? `
                        <div class="text-[11px] text-stone-400 mb-2 truncate">
                            <i data-lucide="user" class="w-3 h-3 inline text-amber-500"></i> ${order.customer_name}
                        </div>
                    ` : ''}

                    <div class="my-2 bg-stone-950/80 rounded-xl p-3 border border-stone-800/80">
                        ${itemsHtml}
                    </div>

                    ${order.notes ? `
                        <div class="text-[11px] text-amber-200 bg-amber-950/50 p-2.5 rounded-xl border border-amber-800/60 mb-2.5 font-medium">
                            📝 <b>Nota:</b> ${order.notes}
                        </div>
                    ` : ''}
                </div>

                <div class="mt-3 pt-2.5 border-t border-stone-800 flex items-center gap-2">
                    ${actionBtn}
                    <button onclick="Kitchen.printTicket(${order.id})" class="p-2.5 bg-stone-800 hover:bg-stone-700 text-stone-300 rounded-xl text-xs" title="Reimprimir Comanda de Cocina">
                        <i data-lucide="printer" class="w-4 h-4"></i>
                    </button>
                </div>
            </div>
        `;
    },

    async updateStatus(orderId, newStatus) {
        try {
            const res = await fetch(`/api/kitchen/orders/${orderId}/status`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ status: newStatus })
            });

            if (!res.ok) throw new Error('Error al actualizar comanda');
            
            App.showToast(`Estado actualizado: ${newStatus}`, 'success');
            await this.loadOrders();
        } catch (err) {
            console.error('Error actualizando estado:', err);
            App.showToast('Error al actualizar comanda', 'error');
        }
    },

    async printTicket(orderId) {
        try {
            const res = await fetch(`/api/pos/orders/${orderId}`);
            const order = await res.json();
            POS.openReceiptModal(order);
            POS.printKitchen();
        } catch (e) {
            console.error('Error imprimiendo ticket:', e);
        }
    }
};

window.Kitchen = Kitchen;
