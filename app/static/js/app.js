// App.js - Control Global y Navegación de Mi Restaurante

const App = {
    activeTab: 'home',
    settings: {},
    currentShift: null,
    audioBeep: null,
    pendingTimingOrder: { type: 'LOCAL', tableNumber: '1' },
    tablesStatus: [],
    pendingOrders: [],
    selectedOccupiedTable: null,

    escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    },

    async init() {
        this.initClock();
        this.initAudio();
        await this.loadInitialVersion();
        await this.loadSettings();
        await this.checkCashRegisterStatus();
        this.initUserSession();
        this.setupNavigation();
        this.updateHomeStats();
        this.loadTablesStatus();

        // Refrescar estado de mesas periódicamente en segundo plano
        setInterval(() => {
            if (this.activeTab === 'home' || this.activeTab === 'pos') {
                this.loadTablesStatus();
            }
        }, 20000);
        
        // Cargar vista inicial
        if (window.POS) POS.init();
        if (window.Cash) Cash.init();
        if (window.Reports) Reports.init();
        if (window.Documents) Documents.init();
        if (window.Customers) Customers.init();
        if (window.SettingsMgr) SettingsMgr.init();

        // Inicializar iconos de Lucide
        if (window.lucide) lucide.createIcons();

        // Comprobar actualizaciones en segundo plano
        setTimeout(() => this.checkForUpdates(false), 1500);
        this.setupLoginScreen();
    },

    async loadInitialVersion() {
        try {
            const res = await fetch('/api/updater/status');
            if (res.ok) {
                const data = await res.json();
                const currentBadge = document.getElementById('appVersionBadge');
                const channelBadge = document.getElementById('appChannelBadge');
                const settingsCurrentVer = document.getElementById('settingsCurrentVersionDisplay');
                const settingsRepoLink = document.getElementById('settingsRepoLink');
                const settingsChannelBadge = document.getElementById('settingsChannelBadge');

                if (currentBadge && data.version) currentBadge.innerText = `v${data.version}`;
                if (settingsCurrentVer && data.version) settingsCurrentVer.innerText = `v${data.version}`;

                if (data.is_beta) {
                    if (channelBadge) channelBadge.classList.remove('hidden');
                    if (settingsChannelBadge) {
                        settingsChannelBadge.innerText = 'BETA';
                        settingsChannelBadge.className = 'px-1.5 py-0.5 rounded-md text-[9px] font-black uppercase bg-amber-500 text-stone-950 flex-shrink-0';
                    }
                } else {
                    if (channelBadge) channelBadge.classList.add('hidden');
                    if (settingsChannelBadge) {
                        settingsChannelBadge.innerText = 'OFICIAL';
                        settingsChannelBadge.className = 'px-1.5 py-0.5 rounded-md text-[9px] font-black uppercase bg-stone-200 text-stone-700 flex-shrink-0';
                    }
                }

                if (settingsRepoLink && data.repo) {
                    settingsRepoLink.innerText = data.repo;
                    settingsRepoLink.href = data.releases_page || `https://github.com/${data.repo}/releases`;
                }
            }
        } catch (e) {
            console.log('Error cargando versión inicial:', e);
        }
    },

    initClock() {
        const timeEl = document.getElementById('liveClockTime');
        const dateEl = document.getElementById('liveClockDate');
        const update = () => {
            const now = new Date();
            if (timeEl) timeEl.innerText = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            if (dateEl) dateEl.innerText = now.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
        };
        update();
        setInterval(update, 1000);
    },

    formatDateTime(dtStr) {
        if (!dtStr) return '--:--';
        const clean = String(dtStr).replace('T', ' ').split('.')[0];
        const parts = clean.split(' ');
        if (parts.length >= 2) {
            const dateParts = parts[0].split('-');
            const timeParts = parts[1].split(':');
            let hours = parseInt(timeParts[0], 10);
            const minutes = timeParts[1];
            const ampm = hours >= 12 ? 'PM' : 'AM';
            hours = hours % 12 || 12;
            const formattedDate = dateParts.length === 3 ? `${dateParts[2]}/${dateParts[1]}/${dateParts[0]}` : parts[0];
            return `${formattedDate} ${hours}:${minutes} ${ampm}`;
        }
        return clean;
    },

    formatTime(dtStr) {
        if (!dtStr) return '--:--';
        const clean = String(dtStr).replace('T', ' ').split('.')[0];
        const parts = clean.split(' ');
        if (parts.length >= 2) {
            const timeParts = parts[1].split(':');
            let hours = parseInt(timeParts[0], 10);
            const minutes = timeParts[1];
            const ampm = hours >= 12 ? 'PM' : 'AM';
            hours = hours % 12 || 12;
            return `${hours}:${minutes} ${ampm}`;
        }
        return clean;
    },

    initAudio() {
        this.playBeep = () => {
            try {
                const ctx = new (window.AudioContext || window.webkitAudioContext)();
                const osc = ctx.createOscillator();
                const gain = ctx.createGain();
                osc.type = 'sine';
                osc.frequency.setValueAtTime(587.33, ctx.currentTime); // D5
                osc.frequency.setValueAtTime(880, ctx.currentTime + 0.12); // A5
                gain.gain.setValueAtTime(0.3, ctx.currentTime);
                gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.35);
                osc.connect(gain);
                gain.connect(ctx.destination);
                osc.start();
                osc.stop(ctx.currentTime + 0.35);
            } catch (e) {
                console.log('Audio no disponible:', e);
            }
        };
    },

    async loadSettings() {
        try {
            const res = await fetch('/api/settings');
            this.settings = await res.json();
            
            // El nombre comercial de la pizzería en el header siempre es "MI RESTAURANTE"
            const bNameEl = document.getElementById('headerBusinessName');
            if (bNameEl) {
                bNameEl.innerText = 'MI RESTAURANTE';
            }
        } catch (err) {
            console.error('Error cargando configuración:', err);
        }
    },

    getCurrency() {
        return this.settings.currency_symbol || '$';
    },

    getTaxRate() {
        return parseFloat(this.settings.tax_rate || '15.0');
    },

    async checkCashRegisterStatus() {
        try {
            const res = await fetch('/api/cash/current');
            const data = await res.json();
            const badge = document.getElementById('cashStatusBadge');
            
            if (data.is_open) {
                this.currentShift = data.data;
                if (badge) {
                    badge.className = 'px-3 py-1.5 rounded-full text-xs font-semibold bg-emerald-950 text-emerald-300 border border-emerald-700/80 flex items-center gap-1.5 cursor-pointer shadow-xs whitespace-nowrap hover:border-emerald-500 transition';
                    badge.title = `Turno abierto #${data.data.register.id} · Efectivo esperado en caja: $${data.data.expected_cash.toFixed(2)}`;
                    badge.innerHTML = `<span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span> <span class="hidden xl:inline">Caja #${data.data.register.id} ·</span> <span class="font-mono font-black">$${data.data.expected_cash.toFixed(2)}</span>`;
                    badge.onclick = () => App.switchTab('cash');
                }
            } else {
                this.currentShift = null;
                if (badge) {
                    badge.className = 'px-3 py-1.5 rounded-full text-xs font-semibold bg-amber-950 text-amber-300 border border-amber-700/80 flex items-center gap-1.5 cursor-pointer shadow-xs whitespace-nowrap hover:border-amber-500 transition';
                    badge.title = 'Caja cerrada: haz clic para abrir un turno';
                    badge.innerHTML = `<span class="w-2 h-2 rounded-full bg-amber-400"></span> Caja Cerrada <span class="hidden xl:inline">(Abrir)</span>`;
                    badge.onclick = () => {
                        App.switchTab('cash');
                        if (window.Cash) Cash.openModalOpenCash();
                    };
                }
            }
            this.updateHomeStats();
        } catch (err) {
            console.error('Error verificando caja:', err);
        }
    },

    async updateHomeStats() {
        try {
            // Actualizar estado de Caja en Inicio
            const cText = document.getElementById('homeCashTextDisplay');
            const cCardBadge = document.getElementById('homeCardCashBadge');
            const cCard = document.getElementById('homeCashCardStatus');

            if (this.currentShift && this.currentShift.register) {
                if (cText) {
                    cText.className = 'font-mono text-sm font-black text-emerald-400';
                    cText.innerText = `Abierta (#${this.currentShift.register.id})`;
                }
                if (cCardBadge) {
                    cCardBadge.className = 'text-[10px] font-extrabold uppercase px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-900';
                    cCardBadge.innerText = 'Turno Abierto';
                }
                if (cCard) {
                    cCard.onclick = () => App.switchTab('cash');
                    cCard.className = 'bg-stone-900/90 border border-stone-800 p-3.5 rounded-2xl flex items-center gap-3 shadow-inner cursor-pointer hover:border-emerald-500/50 transition';
                }
            } else {
                if (cText) {
                    cText.className = 'font-mono text-sm font-black text-amber-400';
                    cText.innerText = 'Caja Cerrada';
                }
                if (cCardBadge) {
                    cCardBadge.className = 'text-[10px] font-extrabold uppercase px-2.5 py-1 rounded-full bg-amber-100 text-amber-900';
                    cCardBadge.innerText = 'Cerrada';
                }
                if (cCard) {
                    cCard.onclick = () => {
                        App.switchTab('cash');
                        if (window.Cash) Cash.openModalOpenCash();
                    };
                    cCard.className = 'bg-stone-900/90 border border-stone-800 p-3.5 rounded-2xl flex items-center gap-3 shadow-inner cursor-pointer hover:border-amber-500/50 transition';
                }
            }
        } catch (e) {
            console.log('Error actualizando stats de home:', e);
        }
    },

    async loadTablesStatus() {
        try {
            const [tablesRes, pendingRes] = await Promise.all([
                fetch('/api/pos/tables/status'),
                fetch('/api/pos/orders/pending')
            ]);
            if (tablesRes.ok) {
                this.tablesStatus = await tablesRes.json();
                this.renderHomeTables();
                if (window.POS && typeof POS.updateTableButtonsStatus === 'function') {
                    POS.updateTableButtonsStatus();
                }
            }
            if (pendingRes.ok) {
                this.pendingOrders = await pendingRes.json();
                this.renderHomePendingOrders();
            }
        } catch (err) {
            console.error('Error cargando estado de mesas y órdenes pendientes:', err);
        }
    },

    renderHomeTables() {
        if (!this.tablesStatus || !this.tablesStatus.length) return;
        const curr = this.getCurrency();
        this.tablesStatus.forEach(t => {
            const btn = document.getElementById(`homeTableBtn_${t.table_number}`);
            const stSpan = document.getElementById(`homeTableStatus_${t.table_number}`);
            if (!btn || !stSpan) return;

            if (t.is_occupied) {
                btn.className = 'table-home-btn py-2.5 px-1 rounded-xl bg-amber-50 hover:bg-amber-100 text-stone-900 border-2 border-amber-500 font-black text-xs transition shadow-sm active:scale-95 flex flex-col items-center relative overflow-hidden cursor-pointer';
                btn.onclick = () => App.openTableActionModal(t);
                stSpan.className = 'text-[10px] font-mono font-black leading-tight text-amber-900';
                stSpan.innerText = `${curr}${t.total.toFixed(2)}`;
                let badge = btn.querySelector('.occupied-indicator');
                if (!badge) {
                    badge = document.createElement('span');
                    badge.className = 'occupied-indicator text-[8px] font-black uppercase tracking-wider text-amber-900 bg-amber-200/90 px-1 py-0.2 rounded-md mt-0.5 animate-pulse';
                    badge.innerText = 'Ocupada';
                    btn.appendChild(badge);
                }
            } else {
                btn.className = 'table-home-btn py-2.5 px-1 rounded-xl bg-white hover:bg-amber-500 hover:text-stone-950 text-stone-800 border border-amber-300 font-black text-xs transition shadow-2xs active:scale-95 flex flex-col items-center cursor-pointer';
                btn.onclick = () => App.startNewOrder('LOCAL', String(t.table_number));
                stSpan.className = 'text-[11px] font-mono font-black leading-tight text-emerald-600';
                stSpan.innerText = 'Libre';
                const badge = btn.querySelector('.occupied-indicator');
                if (badge) badge.remove();
            }
        });
    },

    renderHomePendingOrders() {
        const countBadge = document.getElementById('homePendingOrdersCountBadge');
        const posBadge = document.getElementById('posPendingOrdersBadge');
        const count = this.pendingOrders ? this.pendingOrders.length : 0;

        if (countBadge) countBadge.innerText = `${count} ${count === 1 ? 'activa' : 'activas'}`;
        if (posBadge) posBadge.innerText = `${count}`;

        const container = document.getElementById('homePendingOrdersContainer');
        if (!container) return;

        if (!this.pendingOrders || this.pendingOrders.length === 0) {
            container.innerHTML = `
                <div class="col-span-full py-8 text-center text-stone-400 text-xs bg-stone-50 rounded-2xl border border-dashed border-stone-200">
                    <i data-lucide="check-circle-2" class="w-8 h-8 mx-auto mb-2 text-emerald-500 opacity-60"></i>
                    <p class="font-bold text-stone-600">No hay cuentas abiertas pendientes de cobro.</p>
                    <p class="text-[11px] text-stone-400 mt-0.5">Las órdenes con pago al salir aparecerán aquí para cobrarlas cuando los comensales se retiren.</p>
                </div>
            `;
            if (window.lucide) lucide.createIcons();
            return;
        }

        const curr = this.getCurrency();
        container.innerHTML = this.pendingOrders.map(o => {
            const isLocal = o.order_type === 'LOCAL';
            const tableLabel = isLocal && o.table_number ? `Mesa ${o.table_number}` : (o.order_type === 'TAKEOUT' ? 'Para Llevar' : 'Delivery');
            const typeBg = isLocal ? 'bg-amber-500 text-stone-950' : (o.order_type === 'TAKEOUT' ? 'bg-orange-500 text-white' : 'bg-purple-600 text-white');
            const elapsed = o.elapsed_minutes || 0;
            const timeStr = elapsed < 60 ? `Hace ${elapsed} min` : `Hace ${Math.floor(elapsed / 60)}h ${elapsed % 60}m`;
            const summary = o.items_summary || `${o.items_count || 0} productos`;

            return `
                <div onclick="POS.addItemsToOpenOrder(${o.id})" class="p-4 rounded-2xl border border-stone-200 bg-stone-50/60 hover:bg-white hover:border-amber-400 hover:shadow-md transition-all flex flex-col justify-between space-y-3 shadow-2xs group cursor-pointer" title="Hacer clic para abrir pedido #${o.order_number}">
                    <div class="flex items-center justify-between">
                        <div class="flex items-center gap-2">
                            <span class="px-2.5 py-1 rounded-xl text-xs font-black ${typeBg} shadow-xs">
                                ${tableLabel}
                            </span>
                            <span class="font-mono font-bold text-xs text-stone-500">#ORD-${String(o.order_number).padStart(5, '0')}</span>
                        </div>
                        <span class="text-[10px] font-bold text-stone-500 bg-stone-200/80 px-2 py-0.5 rounded-full flex items-center gap-1">
                            <i data-lucide="clock" class="w-3 h-3"></i> ${timeStr}
                        </span>
                    </div>

                    <div class="space-y-1">
                        <p class="text-xs text-stone-700 font-medium line-clamp-2 leading-relaxed" title="${summary}">
                            ${summary}
                        </p>
                        ${o.notes ? `<p class="text-[10.5px] text-stone-400 italic truncate">Nota: ${o.notes}</p>` : ''}
                    </div>

                    <div class="pt-2 border-t border-stone-200 flex items-center justify-between">
                        <div>
                            <span class="text-[9.5px] font-bold text-stone-400 uppercase block">Total Por Cobrar:</span>
                            <span class="text-base font-black font-mono text-stone-900">${curr}${parseFloat(o.total).toFixed(2)}</span>
                        </div>
                        <div class="flex items-center gap-1.5" onclick="event.stopPropagation()">
                            <button type="button" onclick="event.stopPropagation(); App.deleteOpenOrder(${o.id}, '${o.order_number}', '${tableLabel.replace(/'/g, "\\'")}')" class="p-2 rounded-xl bg-red-50 hover:bg-red-100 text-red-600 hover:text-red-700 transition flex items-center justify-center border border-red-200" title="Anular y eliminar comanda">
                                <i data-lucide="trash-2" class="w-4 h-4"></i>
                            </button>
                            <button type="button" onclick="event.stopPropagation(); POS.addItemsToOpenOrder(${o.id})" class="px-3 py-2 rounded-xl bg-amber-100 hover:bg-amber-200 text-amber-900 font-bold text-xs transition flex items-center gap-1.5" title="Agregar más productos a la comanda">
                                <i data-lucide="plus-circle" class="w-4 h-4 text-amber-700"></i>
                                <span>Adicionar</span>
                            </button>
                            <button type="button" onclick="event.stopPropagation(); POS.openPayPendingOrderModal(${o.id})" class="px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-black text-xs shadow-md shadow-emerald-600/20 transition flex items-center gap-1.5 active:scale-95" title="Cobrar cuenta de mesa">
                                <i data-lucide="wallet" class="w-4 h-4"></i>
                                <span>Cobrar</span>
                            </button>
                        </div>
                    </div>
                </div>
            `;
        }).join('');

        if (window.lucide) lucide.createIcons();
    },

    startNewOrder(type = 'LOCAL', tableNumber = null) {
        this.switchTab('pos');
        if (window.POS) {
            if (typeof POS.startNewOrder === 'function') {
                POS.startNewOrder(type, tableNumber);
            } else {
                POS.setPaymentMode('AL_SALIR');
                POS.setOrderType(type);
                if (type === 'LOCAL' && tableNumber) POS.setTableQuick(tableNumber);
            }
        }
        setTimeout(() => {
            const searchInput = document.getElementById('posSearchInput');
            if (searchInput) searchInput.focus();
        }, 150);
    },

    openOrderTimingModal(type = 'LOCAL', tableNumber = '1') {
        this.pendingTimingOrder = { type, tableNumber };
        const subtitle = document.getElementById('orderTimingSubtitle');
        if (subtitle) {
            const targetText = type === 'LOCAL' && tableNumber ? `Mesa ${tableNumber} • Salón` : (type === 'TAKEOUT' ? 'Para Llevar' : 'Delivery');
            subtitle.innerText = `${targetText} • Selecciona la modalidad de cobro:`;
        }
        
        // Adaptar descripción de "Cobrar al final" (AL_SALIR)
        const alSalirBtn = document.querySelector('button[onclick="App.confirmOrderTiming(\'AL_SALIR\')"]');
        if (alSalirBtn) {
            const descEl = alSalirBtn.querySelector('p');
            if (descEl) {
                if (type === 'LOCAL') {
                    descEl.innerText = "Para comensales en salón. La comanda se envía a cocina y la cuenta queda abierta hasta que el cliente se retire.";
                } else if (type === 'TAKEOUT') {
                    descEl.innerText = "Para pedidos por recoger. La comanda se prepara y el cliente paga al momento de retirar.";
                } else if (type === 'DELIVERY') {
                    descEl.innerText = "Para pedidos a domicilio. La comanda se prepara y el cobro se realiza al entregar.";
                }
            }
        }
        
        document.getElementById('orderTimingModal')?.classList.remove('hidden');
        if (window.lucide) lucide.createIcons();
    },

    closeOrderTimingModal() {
        document.getElementById('orderTimingModal')?.classList.add('hidden');
    },

    confirmOrderTiming(timing) {
        this.closeOrderTimingModal();
        const type = this.pendingTimingOrder.type || 'LOCAL';
        const table = this.pendingTimingOrder.tableNumber || null;

        this.switchTab('pos');
        if (window.POS) {
            if (typeof POS.startNewOrder === 'function') {
                POS.startNewOrder(type, table);
            } else {
                POS.setOrderType(type);
                if (type === 'LOCAL' && table) POS.setTableQuick(table);
            }
            POS.setPaymentMode(timing); // 'INMEDIATO' o 'AL_SALIR'
        }
        setTimeout(() => {
            const searchInput = document.getElementById('posSearchInput');
            if (searchInput) searchInput.focus();
        }, 150);
    },

    openTableActionModal(tableObj) {
        this.selectedOccupiedTable = tableObj;
        const titleEl = document.getElementById('tableActionTitle');
        const badgeEl = document.getElementById('tableActionTimeBadge');
        const subEl = document.getElementById('tableActionSubtitle');
        const totalEl = document.getElementById('tableActionTotalDisplay');
        const summaryEl = document.getElementById('tableActionSummaryDisplay');

        const curr = this.getCurrency();
        if (titleEl) titleEl.innerText = `Mesa ${tableObj.table_number} (Ocupada)`;
        if (badgeEl) badgeEl.innerText = `Hace ${tableObj.elapsed_minutes || 0} min`;
        if (subEl) subEl.innerText = `Comanda #${tableObj.order_number} • Cliente: ${tableObj.customer_name || 'CONSUMIDOR FINAL'}`;
        if (totalEl) totalEl.innerText = `${curr}${tableObj.total.toFixed(2)}`;
        if (summaryEl) summaryEl.innerText = tableObj.items_summary || 'Pizzas y bebidas en preparación/mesa';

        document.getElementById('tableActionModal')?.classList.remove('hidden');
        if (window.lucide) lucide.createIcons();
    },

    closeTableActionModal() {
        document.getElementById('tableActionModal')?.classList.add('hidden');
        this.selectedOccupiedTable = null;
    },

    tableActionPay() {
        if (!this.selectedOccupiedTable) return;
        const orderId = this.selectedOccupiedTable.order_id;
        this.closeTableActionModal();
        if (window.POS) POS.openPayPendingOrderModal(orderId);
    },

    tableActionAddItems() {
        if (!this.selectedOccupiedTable) return;
        const orderId = this.selectedOccupiedTable.order_id;
        this.closeTableActionModal();
        if (window.POS) POS.addItemsToOpenOrder(orderId);
    },

    tableActionDeleteOrder() {
        if (!this.selectedOccupiedTable) return;
        const table = this.selectedOccupiedTable;
        this.closeTableActionModal();
        this.deleteOpenOrder(table.order_id, table.order_number, `Mesa ${table.table_number}`);
    },

    async deleteOpenOrder(orderId, orderNum, label = '') {
        const confirmMsg = `¿Estás seguro de que deseas anular y eliminar la comanda #${orderNum}${label ? ' (' + label + ')' : ''}?\n\nEsta acción liberará la cuenta permanentemente y no se puede deshacer.`;
        if (!(await this.confirmDialog(confirmMsg, { title: 'Eliminar comanda', danger: true, confirmText: 'Sí, eliminar' }))) return;

        try {
            const res = await fetch(`/api/pos/orders/${orderId}`, { method: 'DELETE' });
            if (!res.ok) {
                const err = await res.json().catch(() => ({}));
                throw new Error(err.detail || 'Error al eliminar la comanda');
            }
            this.showToast(`Comanda #${orderNum} eliminada y liberada con éxito`, 'success');
            await this.loadTablesStatus();
            if (window.POS) {
                if (POS.activeOpenOrderId === orderId) {
                    POS.activeOpenOrderId = null;
                    POS.activeOpenOrder = null;
                    POS.cart = [];
                    POS.renderCart();
                }
                POS.loadOpenOrdersForTakeoutDelivery();
            }
        } catch (err) {
            console.error('Error eliminando comanda:', err);
            this.showToast(err.message || 'Error al eliminar comanda', 'error');
        }
    },

    setupNavigation() {
        document.querySelectorAll('[data-tab-target]').forEach(btn => {
            btn.addEventListener('click', () => {
                const target = btn.getAttribute('data-tab-target');
                this.switchTab(target);
            });
        });

        // Insignia de caja accesible por teclado (Enter / Espacio)
        const cashBadge = document.getElementById('cashStatusBadge');
        if (cashBadge) {
            cashBadge.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    cashBadge.click();
                }
            });
        }

        // Soporte de Enter / Escape en PIN de Administrador
        const pinInput = document.getElementById('adminPinInput');
        if (pinInput) {
            pinInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    this.submitAdminPin();
                } else if (e.key === 'Escape') {
                    e.preventDefault();
                    this.closeAdminPinModal();
                }
            });
        }
    },

    pendingAdminCallback: null,

    isAdminUnlocked() {
        return sessionStorage.getItem('admin_pin_unlocked') === '1';
    },

    openAdminPinModal(callback = null) {
        this.pendingAdminCallback = callback;
        const modal = document.getElementById('adminPinModal');
        const input = document.getElementById('adminPinInput');
        const err = document.getElementById('adminPinError');
        if (input) input.value = '';
        if (err) err.classList.add('hidden');
        if (modal) modal.classList.remove('hidden');
        setTimeout(() => input?.focus(), 100);
        if (window.lucide) lucide.createIcons();
    },

    closeAdminPinModal() {
        const modal = document.getElementById('adminPinModal');
        if (modal) modal.classList.add('hidden');
        this.pendingAdminCallback = null;
    },

    appendAdminPin(digit) {
        const input = document.getElementById('adminPinInput');
        if (!input) return;
        if (input.value.length < 8) {
            input.value += digit;
        }
        const err = document.getElementById('adminPinError');
        if (err) err.classList.add('hidden');
        
        // Auto-submit al completar 4 dígitos si no es más largo
        if (input.value.length === 4) {
            this.submitAdminPin();
        }
    },

    clearAdminPin() {
        const input = document.getElementById('adminPinInput');
        if (input) input.value = '';
        const err = document.getElementById('adminPinError');
        if (err) err.classList.add('hidden');
    },

    backspaceAdminPin() {
        const input = document.getElementById('adminPinInput');
        if (input && input.value.length > 0) {
            input.value = input.value.slice(0, -1);
        }
        const err = document.getElementById('adminPinError');
        if (err) err.classList.add('hidden');
    },

    async submitAdminPin() {
        const input = document.getElementById('adminPinInput');
        const err = document.getElementById('adminPinError');
        const pin = input ? input.value.trim() : '';

        if (!pin) {
            if (err) {
                err.innerText = 'Por favor ingresa el PIN';
                err.classList.remove('hidden');
            }
            return;
        }

        try {
            const res = await fetch('/api/auth/verify-admin-pin', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ pin: pin })
            });

            if (!res.ok) {
                const data = await res.json();
                throw new Error(data.detail || 'PIN incorrecto');
            }

            // Desbloqueo exitoso
            sessionStorage.setItem('admin_pin_unlocked', '1');
            const cb = this.pendingAdminCallback;
            this.pendingAdminCallback = null;
            const modal = document.getElementById('adminPinModal');
            if (modal) modal.classList.add('hidden');
            this.showToast('Acceso de Administrador desbloqueado', 'success');

            if (cb) {
                cb();
            } else {
                this.switchTab('settings');
            }
        } catch (e) {
            if (err) {
                err.innerText = e.message;
                err.classList.remove('hidden');
            }
            if (input) {
                input.value = '';
                input.focus();
            }
            this.showToast(e.message, 'error');
        }
    },

    lockAdmin() {
        sessionStorage.removeItem('admin_pin_unlocked');
        this.showToast('🔒 Sesión de Administrador bloqueada', 'info');
        this.switchTab('pos');
    },

    switchTab(tabId) {
        // Si no hay sesión iniciada, obligar a pasar por la pantalla de login
        if (!this.currentUser) {
            this.showLoginScreen();
            return;
        }

        // Bloquear acceso a Ajustes, Reportes y Comprobantes si el usuario es CAJERO
        // Comprobantes queda abierto al cajero para revisar la autorización del SRI y reenviar facturas
        const isProtectedTab = (tabId === 'settings' || tabId === 'reports' || tabId === 'customers');
        const isUserAdmin = this.currentUser && this.currentUser.role === 'ADMIN';

        if (isProtectedTab && !isUserAdmin) {
            this.showToast('Acceso restringido: Módulo exclusivo para Administradores', 'error');
            return;
        }

        this.activeTab = tabId;

        // Actualizar botones de navegación
        document.querySelectorAll('[data-tab-target]').forEach(btn => {
            const isCurrent = btn.getAttribute('data-tab-target') === tabId;
            btn.classList.toggle('is-active', isCurrent);
            if (isCurrent) btn.setAttribute('aria-current', 'page');
            else btn.removeAttribute('aria-current');
        });

        // Actualizar contenidos de pestaña
        document.querySelectorAll('.tab-content').forEach(content => {
            if (content.id === `tab-${tabId}`) {
                content.classList.remove('hidden');
            } else {
                content.classList.add('hidden');
            }
        });

        // Eventos al cambiar de pestaña
        if (tabId === 'home') {
            this.updateHomeStats();
            this.loadTablesStatus();
        }
        if (tabId === 'pos') {
            this.loadTablesStatus();
            if (window.POS) POS.refresh();
        }
        if (tabId === 'cash' && window.Cash) Cash.refresh();
        if (tabId === 'reports' && window.Reports) Reports.refresh();
        if (tabId === 'documents' && window.Documents) Documents.refresh();
        if (tabId === 'customers' && window.Customers) Customers.refresh();
        if (tabId === 'settings' && window.SettingsMgr) SettingsMgr.refresh();

        if (window.lucide) lucide.createIcons();
    },

    // --- GESTIÓN DE CONTROL DE ACCESO Y LOGIN SCREEN (ADMIN Y CAJERO) ---
    currentUser: null,
    selectedLoginProfile: 'cajero',

    initUserSession() {
        try {
            const session = sessionStorage.getItem('pizzapos_active_session');
            if (session) {
                this.currentUser = JSON.parse(session);
                const loginScreen = document.getElementById('loginScreen');
                if (loginScreen) loginScreen.classList.add('hidden');
            } else {
                this.currentUser = null;
                this.showLoginScreen();
            }
        } catch (e) {
            this.currentUser = null;
            this.showLoginScreen();
        }
        this.updateUserUI();
    },

    showLoginScreen() {
        const loginScreen = document.getElementById('loginScreen');
        if (loginScreen) {
            loginScreen.classList.remove('hidden');
            this.selectLoginProfile(this.selectedLoginProfile || 'cajero');
        }
    },

    selectLoginProfile(profile) {
        this.selectedLoginProfile = profile;
        const cajeroCard = document.getElementById('loginProfileCard_cajero');
        const adminCard = document.getElementById('loginProfileCard_admin');
        const labelEl = document.getElementById('loginSelectedUserLabel');
        const pinInput = document.getElementById('loginPinInput');
        const errEl = document.getElementById('loginErrorMessage');

        if (profile === 'admin') {
            if (adminCard) {
                adminCard.className = 'login-profile-card p-3.5 rounded-2xl border-2 border-amber-500/80 bg-amber-500/15 cursor-pointer transition flex flex-col items-center text-center space-y-2 active:scale-98 shadow-md shadow-amber-500/10';
                const iconBox = adminCard.querySelector('div');
                if (iconBox) iconBox.className = 'w-11 h-11 rounded-xl bg-amber-500 text-stone-950 flex items-center justify-center font-black shadow-md shadow-amber-500/20';
                const nameSpan = adminCard.querySelector('span:first-child');
                if (nameSpan) nameSpan.className = 'font-black text-sm text-white block';
            }
            if (cajeroCard) {
                cajeroCard.className = 'login-profile-card p-3.5 rounded-2xl border border-stone-800 bg-stone-800/40 hover:border-stone-700 cursor-pointer transition flex flex-col items-center text-center space-y-2 active:scale-98';
                const iconBox = cajeroCard.querySelector('div');
                if (iconBox) iconBox.className = 'w-11 h-11 rounded-xl bg-stone-800 text-stone-400 flex items-center justify-center font-black';
                const nameSpan = cajeroCard.querySelector('span:first-child');
                if (nameSpan) nameSpan.className = 'font-black text-sm text-stone-300 block';
            }
            if (labelEl) labelEl.innerText = 'Ingresa el PIN de Administrador:';
        } else {
            if (cajeroCard) {
                cajeroCard.className = 'login-profile-card p-3.5 rounded-2xl border-2 border-emerald-500/80 bg-emerald-500/15 cursor-pointer transition flex flex-col items-center text-center space-y-2 active:scale-98 shadow-md shadow-emerald-500/10';
                const iconBox = cajeroCard.querySelector('div');
                if (iconBox) iconBox.className = 'w-11 h-11 rounded-xl bg-emerald-500 text-stone-950 flex items-center justify-center font-black shadow-md shadow-emerald-500/20';
                const nameSpan = cajeroCard.querySelector('span:first-child');
                if (nameSpan) nameSpan.className = 'font-black text-sm text-white block';
            }
            if (adminCard) {
                adminCard.className = 'login-profile-card p-3.5 rounded-2xl border border-stone-800 bg-stone-800/40 hover:border-stone-700 cursor-pointer transition flex flex-col items-center text-center space-y-2 active:scale-98';
                const iconBox = adminCard.querySelector('div');
                if (iconBox) iconBox.className = 'w-11 h-11 rounded-xl bg-stone-800 text-stone-400 flex items-center justify-center font-black';
                const nameSpan = adminCard.querySelector('span:first-child');
                if (nameSpan) nameSpan.className = 'font-black text-sm text-stone-300 block';
            }
            if (labelEl) labelEl.innerText = 'Ingresa el PIN de Cajero:';
        }

        if (pinInput) {
            pinInput.value = '';
            setTimeout(() => pinInput.focus(), 60);
        }
        if (errEl) errEl.classList.add('hidden');
        if (window.lucide) lucide.createIcons();
    },

    appendLoginPin(digit) {
        const pinInput = document.getElementById('loginPinInput');
        if (!pinInput) return;
        if (pinInput.value.length < 8) {
            pinInput.value += digit;
            const errEl = document.getElementById('loginErrorMessage');
            if (errEl) errEl.classList.add('hidden');
            // Envío automático al 4.º dígito (PIN más común). PINs de 5 a 8 dígitos se confirman con Enter / flecha.
            if (pinInput.value.length === 4) {
                this.submitLoginPin({ auto: true });
            }
        }
    },

    clearLoginPin() {
        const pinInput = document.getElementById('loginPinInput');
        if (pinInput) pinInput.value = '';
        const errEl = document.getElementById('loginErrorMessage');
        if (errEl) errEl.classList.add('hidden');
    },

    async submitLoginPin({ auto = false } = {}) {
        const pinInput = document.getElementById('loginPinInput');
        const errEl = document.getElementById('loginErrorMessage');
        const pin = pinInput ? pinInput.value.trim() : '';
        const profile = this.selectedLoginProfile || 'cajero';

        // Evitar envíos duplicados (ej. 4.º dígito + Enter casi simultáneos)
        if (this._loginInFlight === pin) return;

        if (!pin) {
            if (errEl) {
                const span = errEl.querySelector('span');
                if (span) span.innerText = 'Por favor ingresa el PIN';
                errEl.classList.remove('hidden');
            }
            return;
        }

        this._loginInFlight = pin;
        try {
            const res = await fetch('/api/auth/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username: profile, pin: pin })
            });

            if (!res.ok) {
                const data = await res.json().catch(() => ({}));
                throw new Error(data.detail || 'PIN incorrecto para este perfil');
            }

            const data = await res.json();
            this.currentUser = data.user;
            sessionStorage.setItem('pizzapos_active_session', JSON.stringify(data.user));
            localStorage.setItem('pizzapos_current_user', JSON.stringify(data.user));

            if (data.user.role === 'ADMIN') {
                sessionStorage.setItem('admin_pin_unlocked', '1');
            } else {
                sessionStorage.removeItem('admin_pin_unlocked');
            }

            // Ocultar loginScreen
            const loginScreen = document.getElementById('loginScreen');
            if (loginScreen) loginScreen.classList.add('hidden');

            this.updateUserUI();
            this.switchTab('home');
            this.showToast(`¡Sesión iniciada: ${data.user.full_name}!`, 'success');

        } catch (e) {
            // Si el usuario siguió escribiendo (PIN de más de 4 dígitos), no interrumpir ni borrar lo ingresado
            const stillSamePin = pinInput && pinInput.value.trim() === pin;
            if (auto && !stillSamePin) return;

            if (errEl) {
                const span = errEl.querySelector('span');
                if (span) span.innerText = e.message;
                errEl.classList.remove('hidden');
            }
            if (pinInput) {
                // En envío automático se conserva el PIN para poder seguir escribiendo dígitos
                if (!auto) pinInput.value = '';
                pinInput.focus();
            }
            const card = document.querySelector('#loginScreen > div.relative');
            if (card) {
                card.classList.remove('shake-x');
                void card.offsetWidth;
                card.classList.add('shake-x');
            }
        } finally {
            this._loginInFlight = null;
        }
    },

    setupLoginScreen() {
        window.addEventListener('keydown', (e) => {
            const loginScreen = document.getElementById('loginScreen');
            if (loginScreen && !loginScreen.classList.contains('hidden')) {
                if (e.key >= '0' && e.key <= '9') {
                    e.preventDefault();
                    this.appendLoginPin(e.key);
                } else if (e.key === 'Backspace') {
                    e.preventDefault();
                    const pinInput = document.getElementById('loginPinInput');
                    if (pinInput) pinInput.value = pinInput.value.slice(0, -1);
                } else if (e.key === 'Escape' || e.key === 'c' || e.key === 'C') {
                    e.preventDefault();
                    this.clearLoginPin();
                } else if (e.key === 'Enter') {
                    e.preventDefault();
                    this.submitLoginPin();
                }
            }
        });
    },

    logout() {
        this.currentUser = null;
        sessionStorage.removeItem('pizzapos_active_session');
        sessionStorage.removeItem('admin_pin_unlocked');
        this.showLoginScreen();
        this.updateUserUI();
        this.showToast('Sesión cerrada correctamente', 'info');
    },

    updateUserUI() {
        const nameEl = document.getElementById('headerUserName');
        const roleEl = document.getElementById('headerUserRole');
        const avatarEl = document.getElementById('headerUserAvatar');

        if (!this.currentUser) {
            if (nameEl) nameEl.innerText = 'Sin Sesión';
            if (roleEl) {
                roleEl.innerText = 'BLOQUEADO';
                roleEl.className = 'text-[9px] font-extrabold text-stone-500 uppercase tracking-wider block';
            }
            if (avatarEl) avatarEl.innerHTML = '<i data-lucide="lock" class="w-3.5 h-3.5"></i>';
            if (window.lucide) lucide.createIcons();
            return;
        }

        const isAdm = this.currentUser.role === 'ADMIN';

        if (nameEl) nameEl.innerText = this.currentUser.full_name;
        if (roleEl) {
            roleEl.innerText = isAdm ? 'ADMIN' : 'CAJERO';
            roleEl.className = isAdm 
                ? 'text-[9px] font-extrabold text-amber-400 uppercase tracking-wider block'
                : 'text-[9px] font-extrabold text-emerald-400 uppercase tracking-wider block';
        }
        if (avatarEl) {
            avatarEl.innerHTML = isAdm 
                ? '<i data-lucide="shield-check" class="w-3.5 h-3.5"></i>' 
                : '<i data-lucide="user-check" class="w-3.5 h-3.5"></i>';
        }

        // Restricciones de navegación para CAJERO
        // 1. Ocultar botones de navegación protegidos (Reportes, Documentos, Ajustes)
        const protectedNavs = ['reports', 'customers', 'settings'];
        protectedNavs.forEach(tab => {
            const btn = document.querySelector(`[data-tab-target="${tab}"]`);
            if (btn) {
                if (isAdm) {
                    btn.classList.remove('hidden');
                } else {
                    btn.classList.add('hidden');
                }
            }
        });

        // 2. Ocultar tarjetas de módulos no permitidos en la pantalla Inicio
        const reportsCard = document.getElementById('homeCardReports');
        const docsCard = document.getElementById('homeCardCustomers');
        const settingsCard = document.getElementById('homeCardSettings');
        if (reportsCard) {
            if (isAdm) reportsCard.classList.remove('hidden');
            else reportsCard.classList.add('hidden');
        }
        if (docsCard) {
            if (isAdm) docsCard.classList.remove('hidden');
            else docsCard.classList.add('hidden');
        }
        if (settingsCard) {
            if (isAdm) settingsCard.classList.remove('hidden');
            else settingsCard.classList.add('hidden');
        }

        // 3. En Caja & Turno: ocultar historial de cierres de caja anteriores para Cajero
        const cashHistory = document.getElementById('cashHistorySection');
        if (cashHistory) {
            if (isAdm) cashHistory.classList.remove('hidden');
            else cashHistory.classList.add('hidden');
        }

        // 4. Si el cajero estaba en una pestaña no permitida, regresarlo a Inicio
        if (!isAdm && protectedNavs.includes(this.activeTab)) {
            this.switchTab('home');
        }

        if (window.lucide) lucide.createIcons();
    },

    showToast(message, type = 'success') {
        const container = document.getElementById('toastContainer');
        if (!container) return;

        const toast = document.createElement('div');
        const colors = {
            success: 'bg-emerald-600 text-white shadow-emerald-950/40 border border-emerald-500',
            error: 'bg-red-600 text-white shadow-red-950/40 border border-red-500',
            warning: 'bg-amber-500 text-stone-950 shadow-amber-950/30 border border-amber-400 font-extrabold',
            info: 'bg-stone-900 text-amber-400 shadow-black/50 border border-stone-700'
        };

        const icons = {
            success: 'check-circle-2',
            error: 'alert-circle',
            warning: 'alert-triangle',
            info: 'info'
        };

        toast.className = `pointer-events-auto flex items-center gap-2.5 px-4 py-3 rounded-2xl shadow-2xl text-xs font-black transition-all duration-300 transform -translate-y-3 opacity-0 cursor-pointer ${colors[type] || colors.success}`;
        toast.setAttribute('role', type === 'error' ? 'alert' : 'status');
        toast.title = 'Clic para cerrar';
        toast.innerHTML = `<i data-lucide="${icons[type] || 'info'}" class="w-4 h-4 flex-shrink-0"></i> <span class="leading-tight flex-1">${this.escapeHtml(message)}</span>`;

        // Limitar a 4 avisos visibles para que no se apilen sobre la pantalla
        while (container.children.length >= 4) container.firstElementChild.remove();
        container.appendChild(toast);
        if (window.lucide) lucide.createIcons();

        setTimeout(() => {
            toast.classList.remove('-translate-y-3', 'opacity-0');
        }, 10);

        const dismiss = () => {
            toast.classList.add('opacity-0', '-translate-y-3');
            setTimeout(() => toast.remove(), 300);
        };
        toast.addEventListener('click', dismiss);
        setTimeout(dismiss, type === 'error' || type === 'warning' ? 5500 : 3200);
    },

    // --- DIÁLOGOS PROPIOS (reemplazan confirm / prompt / alert nativos del navegador) ---
    // Devuelven Promesas: confirmDialog -> boolean, promptDialog -> string | null, alertDialog -> void
    _openDialog({ title, message, mode = 'confirm', danger = false, confirmText, cancelText = 'Cancelar', inputType = 'text', defaultValue = '', placeholder = '' }) {
        return new Promise((resolve) => {
            const overlay = document.createElement('div');
            overlay.className = 'fixed inset-0 z-[10001] modal-overlay flex items-center justify-center p-4';
            overlay.setAttribute('role', 'dialog');
            overlay.setAttribute('aria-modal', 'true');

            const accent = danger
                ? { icon: 'alert-triangle', iconBox: 'bg-red-100 text-red-600', btn: 'bg-red-600 hover:bg-red-700 text-white shadow-red-600/20' }
                : { icon: mode === 'alert' ? 'info' : 'help-circle', iconBox: 'bg-amber-100 text-amber-700', btn: 'bg-amber-500 hover:bg-amber-600 text-stone-950 shadow-amber-500/20' };
            if (mode === 'prompt' && inputType === 'password') accent.icon = 'key-round';

            overlay.innerHTML = `
                <div class="dialog-panel bg-white rounded-3xl shadow-2xl w-full max-w-md p-6 space-y-4 border border-stone-200">
                    <div class="flex items-start gap-3">
                        <div class="w-10 h-10 rounded-2xl flex items-center justify-center flex-shrink-0 ${accent.iconBox}">
                            <i data-lucide="${accent.icon}" class="w-5 h-5"></i>
                        </div>
                        <div class="min-w-0 flex-1">
                            <h3 class="dlg-title font-black text-stone-900 text-base font-brand leading-tight"></h3>
                            <p class="dlg-msg text-sm text-stone-600 mt-1.5 whitespace-pre-line leading-relaxed [overflow-wrap:anywhere]"></p>
                        </div>
                    </div>
                    ${mode === 'prompt' ? `<input class="dlg-input w-full px-4 py-2.5 rounded-xl border-2 border-stone-200 focus:border-amber-500 focus:outline-none text-sm font-bold ${inputType === 'password' ? 'font-mono tracking-[0.3em] text-center text-lg' : ''}" autocomplete="off">` : ''}
                    <div class="flex justify-end gap-2 pt-1">
                        ${mode !== 'alert' ? `<button type="button" class="dlg-cancel px-4 py-2.5 rounded-xl text-sm font-bold bg-stone-100 hover:bg-stone-200 text-stone-700 transition"></button>` : ''}
                        <button type="button" class="dlg-ok px-5 py-2.5 rounded-xl text-sm font-black shadow-md transition ${accent.btn}"></button>
                    </div>
                </div>`;

            // Texto asignado con textContent para no interpretar HTML
            overlay.querySelector('.dlg-title').textContent = title || (mode === 'prompt' ? 'Ingresa un dato' : mode === 'alert' ? 'Información' : 'Confirmar acción');
            overlay.querySelector('.dlg-msg').textContent = message || '';
            overlay.querySelector('.dlg-ok').textContent = confirmText || (mode === 'alert' ? 'Entendido' : danger ? 'Sí, continuar' : 'Aceptar');
            const cancelBtn = overlay.querySelector('.dlg-cancel');
            if (cancelBtn) cancelBtn.textContent = cancelText;
            const input = overlay.querySelector('.dlg-input');
            if (input) {
                input.type = inputType;
                input.value = defaultValue || '';
                input.placeholder = placeholder || '';
                if (inputType === 'password') input.inputMode = 'numeric';
            }

            const previousFocus = document.activeElement;
            const close = (result) => {
                window.removeEventListener('keydown', onKey, true);
                overlay.remove();
                if (previousFocus && previousFocus.focus) previousFocus.focus();
                resolve(result);
            };
            const accept = () => close(mode === 'prompt' ? input.value : mode === 'confirm' ? true : undefined);
            const cancel = () => close(mode === 'prompt' ? null : mode === 'confirm' ? false : undefined);

            // Captura de teclado: Enter acepta, Escape cancela, y no se propaga a los atajos del POS
            const onKey = (e) => {
                if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); cancel(); }
                else if (e.key === 'Enter') { e.preventDefault(); e.stopImmediatePropagation(); if (cancelBtn && document.activeElement === cancelBtn) cancel(); else accept(); }
                else if (e.key === 'Tab') {
                    const focusables = [...overlay.querySelectorAll('input, button')];
                    const idx = focusables.indexOf(document.activeElement);
                    e.preventDefault();
                    focusables[(idx + (e.shiftKey ? -1 : 1) + focusables.length) % focusables.length].focus();
                }
                else e.stopImmediatePropagation();
            };
            window.addEventListener('keydown', onKey, true);

            overlay.querySelector('.dlg-ok').addEventListener('click', accept);
            if (cancelBtn) cancelBtn.addEventListener('click', cancel);
            overlay.addEventListener('mousedown', (e) => { if (e.target === overlay) cancel(); });

            document.body.appendChild(overlay);
            if (window.lucide) lucide.createIcons();
            setTimeout(() => (input || (danger && cancelBtn) || overlay.querySelector('.dlg-ok')).focus(), 20);
        });
    },

    confirmDialog(message, opts = {}) {
        return this._openDialog({ ...opts, message, mode: 'confirm' });
    },

    promptDialog(message, opts = {}) {
        return this._openDialog({ ...opts, message, mode: 'prompt' });
    },

    alertDialog(message, opts = {}) {
        return this._openDialog({ ...opts, message, mode: 'alert' });
    },

    async shutdownSystem() {
        if (!(await this.confirmDialog('Al apagarlo, se cerrará el servidor en segundo plano de forma segura.', { title: '¿Apagar el sistema?', danger: true, confirmText: 'Apagar' }))) {
            return;
        }

        try {
            await fetch('/api/settings/shutdown', { method: 'POST' });
            document.body.innerHTML = `
                <div class="h-screen w-screen bg-stone-950 flex flex-col items-center justify-center text-white p-6 font-sans select-none">
                    <div class="w-20 h-20 rounded-3xl bg-amber-500/10 border border-amber-500/30 flex items-center justify-center text-amber-500 mb-5 shadow-2xl">
                        <i data-lucide="power" class="w-10 h-10"></i>
                    </div>
                    <h2 class="text-3xl font-black font-brand text-amber-400">Sistema Apagado</h2>
                    <p class="text-stone-400 text-sm mt-2 text-center max-w-sm leading-relaxed">
                        El servidor se ha detenido de forma segura. Ya puedes cerrar esta pestaña del navegador.
                    </p>
                    <p class="text-xs text-stone-600 mt-8 font-mono">Mi Restaurante - ¡Hasta la próxima jornada!</p>
                </div>
            `;
            if (window.lucide) lucide.createIcons();
        } catch (e) {
            console.error('Error apagando servidor:', e);
        }
    },

    // --- MÓDULO DE ACTUALIZACIONES (GITHUB RELEASES) ---
    latestUpdateInfo: null,

    async checkForUpdates(manual = false) {
        try {
            const res = await fetch('/api/updater/check');
            if (!res.ok) throw new Error('Error al conectar con el servicio de actualizaciones');
            const data = await res.json();
            this.latestUpdateInfo = data;

            // Actualizar etiquetas en la interfaz
            const currentBadge = document.getElementById('appVersionBadge');
            const channelBadge = document.getElementById('appChannelBadge');
            const settingsCurrentVer = document.getElementById('settingsCurrentVersionDisplay');
            const settingsRepoLink = document.getElementById('settingsRepoLink');
            const settingsChannelBadge = document.getElementById('settingsChannelBadge');

            if (currentBadge) currentBadge.innerText = `v${data.current_version || '2.2.0'}`;
            if (settingsCurrentVer) settingsCurrentVer.innerText = `v${data.current_version || '2.2.0'}`;

            if (data.is_beta) {
                if (channelBadge) channelBadge.classList.remove('hidden');
                if (settingsChannelBadge) {
                    settingsChannelBadge.innerText = 'BETA';
                    settingsChannelBadge.className = 'px-1.5 py-0.5 rounded-md text-[9px] font-black uppercase bg-amber-500 text-stone-950 flex-shrink-0';
                }
            } else {
                if (channelBadge) channelBadge.classList.add('hidden');
                if (settingsChannelBadge) {
                    settingsChannelBadge.innerText = 'OFICIAL';
                    settingsChannelBadge.className = 'px-1.5 py-0.5 rounded-md text-[9px] font-black uppercase bg-stone-200 text-stone-700 flex-shrink-0';
                }
            }

            if (settingsRepoLink && data.repo) {
                settingsRepoLink.innerText = data.repo;
                settingsRepoLink.href = data.repo_url || `https://github.com/${data.repo}/releases`;
            }

            const headerUpdateBtn = document.getElementById('headerUpdateBtn');
            const headerBadgeText = document.getElementById('headerUpdateBadgeText');
            const settingsStatusText = document.getElementById('settingsUpdateStatusText');
            const settingsBadge = document.getElementById('settingsUpdateBadge');

            if (data.has_update) {
                if (headerUpdateBtn) {
                    headerUpdateBtn.classList.remove('hidden');
                    if (headerBadgeText) headerBadgeText.innerText = `Actualización v${data.latest_version}`;
                }
                if (settingsStatusText) settingsStatusText.innerText = `¡Nueva v${data.latest_version} disponible!`;
                if (settingsBadge) {
                    settingsBadge.className = 'px-2 py-0.5 rounded-full text-[10px] font-black bg-amber-500 text-stone-950 shadow-xs animate-bounce cursor-pointer';
                    settingsBadge.innerText = '⚡ Actualizar';
                    settingsBadge.onclick = () => this.openUpdateModal();
                }

                if (manual) {
                    this.openUpdateModal();
                } else {
                    this.showToast(`🚀 ¡Nueva versión v${data.latest_version} disponible en GitHub!`, 'info');
                }
            } else {
                if (headerUpdateBtn) headerUpdateBtn.classList.add('hidden');
                if (settingsStatusText) settingsStatusText.innerText = data.message || 'Sistema al día';
                if (settingsBadge) {
                    settingsBadge.className = 'px-2 py-0.5 rounded-full text-[10px] font-black bg-emerald-100 text-emerald-800 border border-emerald-200';
                    settingsBadge.innerText = '✓ Actualizado';
                    settingsBadge.onclick = null;
                }

                if (manual) {
                    this.showToast(data.message || `El sistema ya se encuentra en la versión más reciente (v${data.current_version}).`, 'success');
                }
            }
        } catch (e) {
            console.error('Error comprobando actualizaciones:', e);
            if (manual) {
                this.showToast('No se pudo comprobar actualizaciones en este momento. Revisa tu conexión a internet.', 'warning');
            }
        }
    },

    openUpdateModal() {
        const modal = document.getElementById('updateModal');
        if (!modal) return;

        const info = this.latestUpdateInfo || { current_version: '2.0.0', latest_version: '2.1.0', release_notes: 'Mejoras y correcciones.', asset_size: 1048576 };
        
        const curEl = document.getElementById('updateCurrentVer');
        const newEl = document.getElementById('updateNewVer');
        const notesEl = document.getElementById('updateReleaseNotes');
        const sizeEl = document.getElementById('updatePatchSize');
        const progressBox = document.getElementById('updateProgressBox');
        const applyBtn = document.getElementById('updateApplyBtn');
        const cancelBtn = document.getElementById('updateCancelBtn');
        const closeBtn = document.getElementById('updateModalCloseBtn');

        if (curEl) curEl.innerText = `v${info.current_version || '2.0.0'}`;
        if (newEl) newEl.innerText = `v${info.latest_version || '2.1.0'}`;
        if (notesEl) notesEl.innerText = info.release_notes || 'Mejoras en el sistema y correcciones generales.';
        
        const sizeMb = info.asset_size ? (info.asset_size / (1024 * 1024)).toFixed(2) : '1.2';
        if (sizeEl) sizeEl.innerText = `${sizeMb} MB`;

        if (progressBox) progressBox.classList.add('hidden');
        if (applyBtn) {
            applyBtn.disabled = false;
            applyBtn.classList.remove('opacity-50', 'pointer-events-none');
            applyBtn.innerHTML = `<i data-lucide="download-cloud" class="w-4 h-4"></i> <span>Descargar & Aplicar Parche</span>`;
        }
        if (cancelBtn) cancelBtn.classList.remove('hidden');
        if (closeBtn) closeBtn.classList.remove('hidden');

        modal.classList.remove('hidden');
        if (window.lucide) lucide.createIcons();
    },

    closeUpdateModal() {
        const modal = document.getElementById('updateModal');
        if (modal) modal.classList.add('hidden');
    },

    async applyUpdate() {
        const applyBtn = document.getElementById('updateApplyBtn');
        const cancelBtn = document.getElementById('updateCancelBtn');
        const closeBtn = document.getElementById('updateModalCloseBtn');
        const progressBox = document.getElementById('updateProgressBox');
        const progressBar = document.getElementById('updateProgressBar');
        const progressStatus = document.getElementById('updateProgressStatus');

        if (applyBtn) {
            applyBtn.disabled = true;
            applyBtn.classList.add('opacity-50', 'pointer-events-none');
            applyBtn.innerHTML = `<i data-lucide="loader-2" class="w-4 h-4 animate-spin"></i> <span>Actualizando...</span>`;
        }
        if (cancelBtn) cancelBtn.classList.add('hidden');
        if (closeBtn) closeBtn.classList.add('hidden');
        if (progressBox) progressBox.classList.remove('hidden');

        if (progressBar) progressBar.style.width = '25%';
        if (progressStatus) progressStatus.innerText = '1/3 Creando respaldo preventivo de la base de datos...';

        try {
            await new Promise(r => setTimeout(r, 600));
            if (progressBar) progressBar.style.width = '55%';
            if (progressStatus) progressStatus.innerText = '2/3 Descargando paquete de actualización desde GitHub...';

            const downloadUrl = this.latestUpdateInfo ? this.latestUpdateInfo.download_url : null;
            const targetVersion = this.latestUpdateInfo ? this.latestUpdateInfo.latest_version : '2.0.6';
            const res = await fetch('/api/updater/apply', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ 
                    download_url: downloadUrl,
                    version: targetVersion
                })
            });

            if (!res.ok) {
                const errData = await res.json();
                throw new Error(errData.detail || 'Error aplicando actualización');
            }

            const resData = await res.json();

            if (progressBar) progressBar.style.width = '90%';
            if (progressStatus) progressStatus.innerText = '3/3 Aplicando archivos y actualizando esquemas...';

            await new Promise(r => setTimeout(r, 800));
            if (progressBar) progressBar.style.width = '100%';
            if (progressStatus) {
                progressStatus.className = 'text-[12px] font-bold text-center text-emerald-600 leading-relaxed';
                progressStatus.innerHTML = '✓ ¡Parche aplicado con éxito!<br><span class="text-stone-600 font-normal text-[11px]">Por favor cierre el sistema y vuelva a abrirlo para disfrutar de las mejoras.</span>';
            }

            if (applyBtn) applyBtn.classList.add('hidden');
            if (cancelBtn) {
                cancelBtn.classList.remove('hidden');
                cancelBtn.innerText = 'Listo / Cerrar';
            }
            if (closeBtn) closeBtn.classList.remove('hidden');

            this.showToast('¡Parche aplicado! Cierre y vuelva a abrir el programa para cargar los cambios.', 'success', 6000);
            if (window.lucide) lucide.createIcons();

        } catch (e) {
            console.error('Error durante la actualización:', e);
            if (progressStatus) {
                progressStatus.className = 'text-[11px] font-bold text-center text-red-600';
                progressStatus.innerText = `Error: ${e.message}`;
            }
            if (applyBtn) {
                applyBtn.disabled = false;
                applyBtn.classList.remove('opacity-50', 'pointer-events-none');
                applyBtn.innerHTML = `<i data-lucide="refresh-cw" class="w-4 h-4"></i> <span>Reintentar Actualización</span>`;
            }
            if (cancelBtn) cancelBtn.classList.remove('hidden');
            if (closeBtn) closeBtn.classList.remove('hidden');
            this.showToast(`Error al actualizar: ${e.message}`, 'error');
            if (window.lucide) lucide.createIcons();
        }
    }
};

window.App = App;
window.addEventListener('DOMContentLoaded', () => App.init());
