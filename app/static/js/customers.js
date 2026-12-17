// Customers.js - Directorio de Clientes (solo Administrador)

const Customers = {
    list: [],
    search: '',
    sort: 'recent',
    editingId: null,

    init() {
        const searchInput = document.getElementById('customersSearchInput');
        if (searchInput) {
            let debounce;
            searchInput.addEventListener('input', (e) => {
                clearTimeout(debounce);
                debounce = setTimeout(() => {
                    this.search = e.target.value.trim();
                    this.load();
                }, 250);
            });
        }
        const sortSelect = document.getElementById('customersSortSelect');
        if (sortSelect) {
            sortSelect.addEventListener('change', (e) => {
                this.sort = e.target.value;
                this.load();
            });
        }
        // Escape cierra los modales de clientes
        window.addEventListener('keydown', (e) => {
            if (e.key !== 'Escape') return;
            if (!document.getElementById('customerEditorModal')?.classList.contains('hidden')) this.closeEditor();
            else if (!document.getElementById('customerHistoryModal')?.classList.contains('hidden')) this.closeHistory();
        });
    },

    refresh() {
        this.load();
    },

    async load() {
        const body = document.getElementById('customersTableBody');
        const empty = document.getElementById('customersEmptyState');
        if (!body) return;
        try {
            const params = new URLSearchParams({ sort: this.sort });
            if (this.search) params.set('search', this.search);
            const res = await fetch(`/api/customers?${params}`);
            const data = await res.json();
            this.list = data.customers || [];

            const sum = data.summary || {};
            const setText = (id, v) => { const el = document.getElementById(id); if (el) el.innerText = v ?? 0; };
            setText('custSummaryTotal', sum.total || 0);
            setText('custSummaryIdent', sum.with_ident || 0);
            setText('custSummaryEmail', sum.with_email || 0);

            if (this.list.length === 0) {
                body.innerHTML = '';
                empty?.classList.remove('hidden');
                return;
            }
            empty?.classList.add('hidden');

            const esc = (v) => App.escapeHtml(String(v ?? ''));
            const curr = App.getCurrency();
            body.innerHTML = this.list.map((c, i) => {
                const ident = c.identification || '';
                const identType = ident.length === 13 ? 'RUC' : (ident.length === 10 ? 'CI' : '');
                return `
                    <tr class="zebra-row border-b border-stone-100/80">
                        <td class="px-3.5 py-3 align-middle">
                            <span class="font-black text-stone-900 block">${esc(c.name)}</span>
                            ${c.email ? `<span class="text-[10.5px] text-stone-500">${esc(c.email)}</span>` : '<span class="text-[10.5px] text-stone-300">Sin correo</span>'}
                        </td>
                        <td class="px-3.5 py-3 align-middle whitespace-nowrap">
                            ${ident ? `<span class="font-mono font-bold text-stone-800">${esc(ident)}</span> <span class="text-[9px] font-black text-stone-400">${identType}</span>` : '<span class="text-stone-300">—</span>'}
                        </td>
                        <td class="px-3.5 py-3 align-middle font-mono whitespace-nowrap">${c.phone ? esc(c.phone) : '<span class="text-stone-300">—</span>'}</td>
                        <td class="px-3.5 py-3 align-middle text-right font-mono font-bold">${c.orders_count || 0}</td>
                        <td class="px-3.5 py-3 align-middle text-right font-mono font-black text-stone-900">${curr}${parseFloat(c.total_spent || 0).toFixed(2)}</td>
                        <td class="px-3.5 py-3 align-middle font-mono text-stone-600 whitespace-nowrap">${c.last_order_at ? esc(String(c.last_order_at).slice(0, 10)) : '—'}</td>
                        <td class="px-3.5 py-3 align-middle">
                            <div class="flex items-center justify-end gap-1">
                                <button onclick="Customers.openHistory(${i})" title="Historial de compras" aria-label="Historial de compras" class="p-1.5 rounded-lg bg-stone-100 hover:bg-stone-200 text-stone-700"><i data-lucide="history" class="w-4 h-4"></i></button>
                                <button onclick="Customers.openEditor(${i})" title="Editar cliente" aria-label="Editar cliente" class="p-1.5 rounded-lg bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200"><i data-lucide="pencil" class="w-4 h-4"></i></button>
                                <button onclick="Customers.remove(${i})" title="Eliminar cliente" aria-label="Eliminar cliente" class="p-1.5 rounded-lg bg-red-50 hover:bg-red-100 text-red-700 border border-red-200"><i data-lucide="trash-2" class="w-4 h-4"></i></button>
                            </div>
                        </td>
                    </tr>
                `;
            }).join('');
            if (window.lucide) lucide.createIcons();
        } catch (e) {
            console.error('Error cargando clientes:', e);
            App.showToast('No se pudieron cargar los clientes', 'error');
        }
    },

    _showModal(id) {
        const m = document.getElementById(id);
        if (!m) return;
        m.classList.remove('hidden');
        m.classList.add('flex');
        if (window.lucide) lucide.createIcons();
    },

    _hideModal(id) {
        const m = document.getElementById(id);
        if (!m) return;
        m.classList.add('hidden');
        m.classList.remove('flex');
    },

    openEditor(index = null) {
        const c = index !== null ? this.list[index] : null;
        this.editingId = c ? c.id : null;
        document.getElementById('customerEditorTitle').innerText = c ? `Editar cliente` : 'Nuevo cliente';
        const fields = { custEdIdent: 'identification', custEdName: 'name', custEdPhone: 'phone', custEdEmail: 'email', custEdAddress: 'address', custEdReference: 'reference', custEdNotes: 'notes' };
        Object.entries(fields).forEach(([id, key]) => {
            const el = document.getElementById(id);
            if (el) el.value = c ? (c[key] || '') : '';
        });
        this._showModal('customerEditorModal');
        setTimeout(() => document.getElementById(c ? 'custEdName' : 'custEdIdent')?.focus(), 40);
    },

    closeEditor() {
        this._hideModal('customerEditorModal');
        this.editingId = null;
    },

    async saveEditor() {
        const val = (id) => (document.getElementById(id)?.value || '').trim();
        const payload = {
            identification: val('custEdIdent').replace(/\D/g, ''),
            name: val('custEdName'),
            phone: val('custEdPhone'),
            email: val('custEdEmail'),
            address: val('custEdAddress'),
            reference: val('custEdReference'),
            notes: val('custEdNotes')
        };
        if (!payload.name) {
            App.showToast('El nombre del cliente es obligatorio', 'warning');
            document.getElementById('custEdName')?.focus();
            return;
        }
        if (payload.identification && ![10, 13].includes(payload.identification.length)) {
            App.showToast('La Cédula debe tener 10 dígitos y el RUC 13', 'warning');
            document.getElementById('custEdIdent')?.focus();
            return;
        }
        if (payload.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(payload.email)) {
            App.showToast('El correo electrónico no parece válido', 'warning');
            document.getElementById('custEdEmail')?.focus();
            return;
        }

        const btn = document.getElementById('customerEditorSaveBtn');
        if (btn) btn.disabled = true;
        try {
            const res = await fetch(this.editingId ? `/api/customers/${this.editingId}` : '/api/customers', {
                method: this.editingId ? 'PUT' : 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || 'No se pudo guardar el cliente');
            App.showToast(this.editingId ? 'Cliente actualizado' : 'Cliente guardado', 'success');
            this.closeEditor();
            this.load();
        } catch (e) {
            App.showToast(e.message, 'error');
        } finally {
            if (btn) btn.disabled = false;
        }
    },

    async remove(index) {
        const c = this.list[index];
        if (!c) return;
        const ok = await App.confirmDialog('Se quitará del directorio. Sus ventas y facturas emitidas se conservan.', {
            title: `¿Eliminar a ${c.name}?`, danger: true, confirmText: 'Eliminar'
        });
        if (!ok) return;
        try {
            const res = await fetch(`/api/customers/${c.id}`, { method: 'DELETE' });
            if (!res.ok) throw new Error('No se pudo eliminar el cliente');
            App.showToast('Cliente eliminado', 'success');
            this.load();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async openHistory(index) {
        const c = this.list[index];
        if (!c) return;
        document.getElementById('customerHistoryTitle').innerText = c.name;
        document.getElementById('customerHistorySubtitle').innerText = [c.identification, c.phone, c.email].filter(Boolean).join(' • ');
        const body = document.getElementById('customerHistoryBody');
        body.innerHTML = '<tr><td colspan="6" class="px-4 py-6 text-center text-stone-400">Cargando...</td></tr>';
        this._showModal('customerHistoryModal');
        try {
            const res = await fetch(`/api/customers/${c.id}/orders`);
            const orders = await res.json();
            const curr = App.getCurrency();
            const esc = (v) => App.escapeHtml(String(v ?? ''));
            if (!orders.length) {
                body.innerHTML = '<tr><td colspan="6" class="px-4 py-8 text-center text-stone-400 font-bold">Sin compras registradas</td></tr>';
                return;
            }
            const sriTone = { AUTORIZADO: 'text-emerald-700', DEVUELTA: 'text-red-700', NO_AUTORIZADO: 'text-red-700', PENDIENTE: 'text-amber-700' };
            body.innerHTML = orders.map(o => `
                <tr class="border-b border-stone-100">
                    <td class="px-4 py-2.5 font-mono">${esc(String(o.created_at || '').slice(0, 16))}</td>
                    <td class="px-4 py-2.5 font-mono font-bold">#${esc(o.order_number)}</td>
                    <td class="px-4 py-2.5">${o.invoice_type === 'FACTURA' ? 'Factura' : 'Cons. Final'}</td>
                    <td class="px-4 py-2.5">${o.payment_status === 'PENDING' ? '<span class="text-amber-700 font-bold">Por cobrar</span>' : esc(o.payment_method)}</td>
                    <td class="px-4 py-2.5 font-bold ${sriTone[o.sri_status] || 'text-stone-500'}">${esc(o.sri_status || '—')}</td>
                    <td class="px-4 py-2.5 text-right font-mono font-black">${curr}${parseFloat(o.total || 0).toFixed(2)}</td>
                </tr>
            `).join('');
        } catch (e) {
            body.innerHTML = '<tr><td colspan="6" class="px-4 py-6 text-center text-red-600">Error cargando historial</td></tr>';
        }
    },

    closeHistory() {
        this._hideModal('customerHistoryModal');
    }
};

window.Customers = Customers;
