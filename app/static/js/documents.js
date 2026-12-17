// Documents.js - Control del Archivo Digital de Comprobantes y Comandas en PDF

const Documents = {
    docTypeFilter: '',
    searchTerm: '',
    dateFrom: '',
    dateTo: '',
    quickDate: '',

    init() {
        this.setupEventListeners();
    },

    setupEventListeners() {
        const searchInput = document.getElementById('docsSearchInput');
        if (searchInput) {
            let debounce;
            searchInput.addEventListener('input', (e) => {
                clearTimeout(debounce);
                debounce = setTimeout(() => {
                    this.searchTerm = e.target.value.trim();
                    this.loadDocuments();
                }, 300);
            });
        }
    },

    setFilter(type) {
        this.docTypeFilter = type;
        document.querySelectorAll('[data-doc-filter]').forEach(btn => {
            const isMatch = btn.getAttribute('data-doc-filter') === type;
            const base = 'px-3.5 py-1.5 rounded-xl text-xs transition flex items-center gap-1.5 whitespace-nowrap active:scale-95';
            if (isMatch) {
                btn.className = `${base} font-black bg-amber-500 text-stone-950 shadow-md shadow-amber-500/20`;
            } else {
                btn.className = `${base} font-bold bg-white text-stone-600 hover:bg-stone-100 border border-stone-200`;
            }
        });
        this.loadDocuments();
    },

    // ---- Filtro por fecha ----
    _isoDate(d) {
        const pad = (n) => String(n).padStart(2, '0');
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    },

    setQuickDate(kind) {
        const today = new Date();
        let from = new Date(today), to = new Date(today);
        if (kind === 'yesterday') {
            from.setDate(today.getDate() - 1);
            to = new Date(from);
        } else if (kind === 'week') {
            from.setDate(today.getDate() - 6);
        } else if (kind === 'month') {
            from = new Date(today.getFullYear(), today.getMonth(), 1);
        }
        this.quickDate = kind;
        this.dateFrom = this._isoDate(from);
        this.dateTo = this._isoDate(to);
        this._syncDateUI();
        this.loadDocuments();
    },

    applyDateRange() {
        this.dateFrom = document.getElementById('docsDateFrom')?.value || '';
        this.dateTo = document.getElementById('docsDateTo')?.value || '';
        // Con una sola fecha se muestra ese día
        if (this.dateFrom && !this.dateTo) this.dateTo = this.dateFrom;
        if (this.dateTo && !this.dateFrom) this.dateFrom = this.dateTo;
        this.quickDate = '';
        this._syncDateUI();
        this.loadDocuments();
    },

    clearDates() {
        this.dateFrom = '';
        this.dateTo = '';
        this.quickDate = '';
        this._syncDateUI();
        this.loadDocuments();
    },

    _syncDateUI() {
        const fromEl = document.getElementById('docsDateFrom');
        const toEl = document.getElementById('docsDateTo');
        if (fromEl) fromEl.value = this.dateFrom;
        if (toEl) toEl.value = this.dateTo;
        document.getElementById('docsDateClearBtn')?.classList.toggle('hidden', !this.dateFrom);
        document.querySelectorAll('[data-doc-date]').forEach(btn => {
            const active = btn.getAttribute('data-doc-date') === this.quickDate;
            btn.className = `px-3 py-1.5 rounded-xl text-xs transition active:scale-95 ${active
                ? 'font-black bg-stone-900 text-white'
                : 'font-bold bg-white text-stone-600 hover:bg-stone-100 border border-stone-200'}`;
        });
    },

    _sriBadge(doc) {
        const st = doc.sri_status || 'NO_ENVIADO';
        const detailsBtn = (cls, icon, text, title) => `<div class="mt-1"><button onclick="Documents.showSriDetails(${doc.order_id})" class="px-2 py-0.5 rounded-full ${cls} text-[9.5px] font-black inline-flex items-center gap-1 transition" title="${title}"><i data-lucide="${icon}" class="w-3 h-3"></i> ${text}</button></div>`;
        if (st === 'AUTORIZADO') {
            return `<div class="mt-1"><span class="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 border border-emerald-300 text-[9.5px] font-black inline-flex items-center gap-1"><i data-lucide="check-circle" class="w-3 h-3 text-emerald-600"></i> SRI AUTORIZADO</span></div>`;
        }
        if (st === 'DEVUELTA') return detailsBtn('bg-red-100 hover:bg-red-200 text-red-900 border border-red-300', 'alert-circle', 'SRI DEVUELTA (Ver)', 'Clic para ver el motivo del rechazo');
        if (st === 'NO_AUTORIZADO') return detailsBtn('bg-red-100 hover:bg-red-200 text-red-900 border border-red-300', 'x-circle', 'SRI NO AUTORIZADO (Ver)', 'Clic para ver el motivo');
        if (st === 'ERROR' || st === 'ERROR_FIRMA' || st === 'PENDIENTE_FIRMA') return detailsBtn('bg-red-100 hover:bg-red-200 text-red-900 border border-red-300', 'alert-triangle', 'ERROR AL EMITIR (Ver)', 'Clic para ver el detalle');
        if (st === 'PENDIENTE' || st === 'RECIBIDA') return detailsBtn('bg-amber-100 hover:bg-amber-200 text-amber-900 border border-amber-300', 'clock', 'SRI EN PROCESO (Ver)', 'El SRI aún no confirma la autorización');
        return `<div class="mt-1"><span class="px-2 py-0.5 rounded-full bg-stone-100 text-stone-700 border border-stone-300 text-[9.5px] font-black inline-flex items-center gap-1" title="Aún no se transmite al SRI"><i data-lucide="cloud-off" class="w-3 h-3 text-stone-500"></i> SRI NO ENVIADO</span></div>`;
    },

    async loadDocuments() {
        const isAdmin = typeof App !== 'undefined' && App.currentUser && App.currentUser.role === 'ADMIN';
        document.getElementById('docsAuditBtn')?.classList.toggle('hidden', !isAdmin);
        const container = document.getElementById('docsTableBody');
        const emptyState = document.getElementById('docsEmptyState');
        const countBadge = document.getElementById('docsCountBadge');
        if (!container) return;

        try {
            const params = new URLSearchParams({ limit: (this.dateFrom ? 1000 : 100) });
            if (this.docTypeFilter === 'SRI_PENDING') params.set('sri_pending', 'true');
            else if (this.docTypeFilter) params.set('doc_type', this.docTypeFilter);
            if (this.searchTerm) params.set('search', this.searchTerm);
            if (this.dateFrom) params.set('date_from', this.dateFrom);
            if (this.dateTo) params.set('date_to', this.dateTo);

            const res = await fetch(`/api/documents?${params}`);
            const docs = await res.json();
            if (!res.ok) throw new Error(docs.detail || 'Error cargando documentos');
            this.docs = docs;

            if (countBadge) countBadge.innerText = `${docs.length} documentos`;

            if (docs.length === 0) {
                container.innerHTML = '';
                if (emptyState) emptyState.classList.remove('hidden');
                return;
            }

            if (emptyState) emptyState.classList.add('hidden');

            const currency = App.getCurrency();

            container.innerHTML = docs.map(doc => {
                const isSale = doc.doc_type === 'VENTA';
                const isComanda = doc.doc_type === 'COMANDA';
                const isFactura = isSale && (doc.invoice_type || '').toUpperCase() === 'FACTURA';
                const isAuthorized = doc.sri_status === 'AUTORIZADO';

                let typeBadge = '';
                if (isComanda) {
                    typeBadge = `<span class="px-2.5 py-1 rounded-full bg-amber-100 text-amber-900 border border-amber-300 text-[10px] font-black inline-flex items-center gap-1"><i data-lucide="chef-hat" class="w-3.5 h-3.5 text-amber-700"></i> Comanda Cocina</span>`;
                } else if (isFactura) {
                    typeBadge = `<span class="px-2.5 py-1 rounded-full bg-blue-100 text-blue-900 border border-blue-200 text-[10px] font-black inline-flex items-center gap-1"><i data-lucide="file-check" class="w-3.5 h-3.5 text-blue-600"></i> Factura SRI</span>`;
                } else {
                    typeBadge = `<span class="px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-900 border border-emerald-200 text-[10px] font-black inline-flex items-center gap-1"><i data-lucide="receipt" class="w-3.5 h-3.5 text-emerald-600"></i> Cons. Final</span>`;
                }

                // Insignia de Estado SRI (para todos los comprobantes de venta)
                const sriBadge = isSale ? this._sriBadge(doc) : '';

                const orderTypeBadge = doc.order_type === 'LOCAL'
                    ? `<span class="font-bold text-stone-700">Mesa ${App.escapeHtml(doc.table_number || '1')}</span>`
                    : (doc.order_type === 'DELIVERY' ? `<span class="font-bold text-purple-700">Delivery</span>` : `<span class="font-bold text-stone-700">Llevar</span>`);

                const sizeKB = (doc.file_size / 1024).toFixed(1);

                const safeCustName = App.escapeHtml(doc.customer_name || '');
                const safeCustIdent = App.escapeHtml(doc.customer_identification || '');
                const safeFilename = App.escapeHtml(doc.filename || '');

                return `
                    <tr class="zebra-row transition border-b border-stone-100/80">
                        <td class="px-3.5 py-3 w-32 whitespace-nowrap align-middle">
                            <span class="font-mono text-xs font-bold text-stone-600 block">${doc.created_at ? doc.created_at.slice(0, 16) : '--'}</span>
                        </td>
                        <td class="px-3.5 py-3 w-36 whitespace-nowrap align-middle">
                            ${typeBadge}
                            ${sriBadge}
                        </td>
                        <td class="px-3.5 py-3 w-40 align-middle">
                            <div class="flex items-center gap-1.5">
                                <span class="font-mono font-black text-xs text-amber-950 bg-amber-100 px-1.5 py-0.5 rounded-md border border-amber-200">#${doc.order_number}</span>
                                ${orderTypeBadge}
                            </div>
                            ${doc.customer_name && doc.customer_name !== 'CONSUMIDOR FINAL' ? `
                                <div class="text-[10.5px] font-bold text-stone-800 mt-0.5 truncate max-w-[150px]" title="${safeCustName}">${safeCustName}</div>
                            ` : ''}
                            ${doc.customer_identification && doc.customer_identification !== '9999999999999' ? `
                                <div class="text-[9.5px] font-mono text-stone-400">CI/RUC: ${safeCustIdent}</div>
                            ` : ''}
                        </td>
                        <td class="px-3.5 py-3 align-middle">
                            <div class="flex items-center gap-1.5 font-mono text-xs text-stone-800 font-bold truncate max-w-[260px]" title="${safeFilename}">
                                <i data-lucide="${isComanda ? 'chef-hat' : 'file-text'}" class="w-3.5 h-3.5 ${isComanda ? 'text-amber-600' : 'text-red-500'} flex-shrink-0"></i>
                                <span class="truncate">${safeFilename}</span>
                                <span class="text-[9px] text-stone-400 font-normal">(${sizeKB} KB)</span>
                            </div>
                            ${isSale && doc.sri_access_key ? `
                                <div class="text-[9px] font-mono text-stone-400 truncate max-w-[260px] mt-0.5" title="${App.escapeHtml(doc.sri_access_key)}">Clave: ${App.escapeHtml(doc.sri_access_key)}</div>
                            ` : ''}
                        </td>
                        <td class="px-3.5 py-3 w-20 whitespace-nowrap text-right align-middle">
                            <span class="font-mono font-black text-xs text-stone-900">${currency}${parseFloat(doc.total || 0).toFixed(2)}</span>
                        </td>
                        <td class="px-3.5 py-3 w-28 whitespace-nowrap text-right align-middle">
                            <div class="flex items-center justify-end gap-1 flex-nowrap">
                                <a href="/api/documents/${doc.id}/view" target="_blank" class="p-1.5 rounded-lg bg-stone-100 hover:bg-stone-200 text-stone-700 hover:text-stone-950 transition shadow-2xs" title="${isSale ? 'Ver / imprimir ticket térmico' : 'Ver comanda'}">
                                    <i data-lucide="eye" class="w-4 h-4"></i>
                                </a>
                                <a href="/api/documents/${doc.id}/download" download class="p-1.5 rounded-lg bg-stone-100 hover:bg-stone-200 text-stone-700 hover:text-stone-950 transition shadow-2xs" title="Descargar PDF">
                                    <i data-lucide="download" class="w-4 h-4"></i>
                                </a>
                                ${isSale && isAuthorized ? `
                                    <a href="/api/documents/orders/${doc.order_id}/ride" target="_blank" class="px-2 py-1 rounded-lg bg-red-50 hover:bg-red-100 text-red-800 border border-red-200 font-black text-[10px] inline-flex items-center gap-1 transition shadow-2xs" title="Ver RIDE (factura A4 oficial)">
                                        <i data-lucide="file-text" class="w-3.5 h-3.5 text-red-600"></i> RIDE
                                    </a>
                                    <a href="/api/sri/orders/${doc.order_id}/xml" download class="p-1.5 rounded-lg bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200 transition shadow-2xs" title="Descargar XML autorizado">
                                        <i data-lucide="file-code" class="w-4 h-4 text-blue-600"></i>
                                    </a>
                                    <button onclick="Documents.sendEmail(${doc.order_id})" class="p-1.5 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200 transition shadow-2xs" title="Enviar por correo (RIDE + XML)">
                                        <i data-lucide="mail" class="w-4 h-4 text-emerald-600"></i>
                                    </button>
                                ` : ''}
                                ${isSale && !isAuthorized ? `
                                    <button onclick="Documents.retrySri(${doc.order_id}, this)" class="px-2 py-1 rounded-lg bg-amber-500 hover:bg-amber-600 text-stone-950 font-black text-[10px] inline-flex items-center gap-1 transition shadow-2xs whitespace-nowrap disabled:opacity-60 disabled:cursor-wait" title="Consultar y volver a transmitir el comprobante al SRI">
                                        <i data-lucide="send" class="w-3 h-3"></i> <span>Reenviar SRI</span>
                                    </button>
                                ` : ''}
                            </div>
                        </td>
                    </tr>
                `;
            }).join('');

            if (window.lucide) lucide.createIcons();
        } catch (err) {
            console.error('Error cargando documentos:', err);
            App.showToast(err.message || 'Error cargando documentos', 'error');
        }
    },

    async sendEmail(orderId) {
        const doc = (this.docs || []).find(d => d.order_id === orderId) || {};
        const email = await App.promptDialog('Se enviará el RIDE (PDF) y el XML autorizado. Ingresa o confirma el correo del cliente.', { title: 'Enviar factura por correo', inputType: 'email', defaultValue: doc.customer_email || '', placeholder: 'cliente@correo.com', confirmText: 'Enviar' });
        if (!email || !email.trim()) return;

        try {
            App.showToast(`Enviando factura a ${email.trim()}...`, 'info');
            const res = await fetch(`/api/email/orders/${orderId}/send`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ to_email: email.trim() })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || data.error || 'Error al enviar correo');

            App.showToast(`¡Factura enviada exitosamente a ${email.trim()}!`, 'success');
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    showSriDetails(orderId) {
        const doc = (this.docs || []).find(d => d.order_id === orderId);
        if (!doc) return;
        const msg = doc.sri_error_message || 'Sin detalle del SRI';
        App.alertDialog(`• Estado: ${doc.sri_status || 'DESCONOCIDO'}\n• Clave de Acceso: ${doc.sri_access_key || 'No generada'}\n• Detalle: ${msg}\n\nUsa «Reenviar SRI» para consultar y volver a transmitirlo.`, { title: 'Respuesta oficial del SRI' });
    },

    async retrySri(orderId, btn = null) {
        const label = btn?.querySelector('span');
        if (btn) btn.disabled = true;
        if (label) label.textContent = 'Enviando...';
        try {
            const res = await fetch(`/api/sri/orders/${orderId}/emit`, { method: 'POST' });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || 'No se pudo transmitir al SRI');

            if (data.status === 'AUTORIZADO') {
                App.showToast('¡Comprobante AUTORIZADO por el SRI! Ya puedes imprimirlo y enviarlo por correo.', 'success');
            } else if (data.status === 'EN_CURSO') {
                App.showToast(data.error || 'Este comprobante ya se está enviando al SRI', 'info');
            } else if (data.status === 'PENDIENTE') {
                await App.alertDialog(data.error || data.message || 'El SRI aún no confirma la autorización.', { title: 'SRI en proceso' });
            } else {
                await App.alertDialog(`• Estado: ${data.status}\n• Detalle: ${data.error || data.message || 'Sin detalle'}`, { title: 'El SRI no autorizó el comprobante' });
            }
        } catch (e) {
            App.showToast(`Error al conectar con SRI: ${e.message}`, 'error');
        } finally {
            this.loadDocuments();
        }
    },

    // ---- Auditoría de facturas duplicadas en el SRI (solo administrador) ----
    async openDuplicateAudit() {
        const overlay = document.createElement('div');
        overlay.className = 'fixed inset-0 z-[10000] modal-overlay flex items-center justify-center p-4';
        overlay.setAttribute('role', 'dialog');
        overlay.setAttribute('aria-modal', 'true');
        const today = this._isoDate(new Date());
        const monthStart = today.slice(0, 8) + '01';
        overlay.innerHTML = `
            <div class="dialog-panel bg-white rounded-3xl shadow-2xl w-full max-w-5xl max-h-[90vh] flex flex-col border border-stone-200">
                <div class="p-5 border-b border-stone-100 flex items-start justify-between gap-3">
                    <div>
                        <h3 class="font-black text-stone-900 text-base font-brand flex items-center gap-2"><i data-lucide="shield-alert" class="w-5 h-5 text-red-600"></i> Auditoría de facturas duplicadas en el SRI</h3>
                        <p class="text-xs text-stone-500 mt-1">Lista las claves de acceso que el sistema preparó o transmitió y que hoy no pertenecen a ninguna venta. Si el SRI las tiene <b>AUTORIZADAS</b>, son facturas duplicadas que debes anular en el portal del SRI. La consulta es solo de lectura: no envía nada.</p>
                    </div>
                    <button class="aud-close text-stone-400 hover:text-stone-900 text-lg" aria-label="Cerrar">✕</button>
                </div>
                <div class="px-5 py-3 flex flex-wrap items-center gap-2 border-b border-stone-100 bg-stone-50">
                    <label class="text-[11px] font-bold text-stone-500">Desde</label>
                    <input type="date" class="aud-from px-2.5 py-1.5 rounded-xl text-xs border border-stone-200" value="${this.dateFrom || monthStart}">
                    <label class="text-[11px] font-bold text-stone-500">Hasta</label>
                    <input type="date" class="aud-to px-2.5 py-1.5 rounded-xl text-xs border border-stone-200" value="${this.dateTo || today}">
                    <button class="aud-run px-3.5 py-1.5 rounded-xl text-xs font-bold bg-white border border-stone-300 hover:bg-stone-100">Buscar</button>
                    <button class="aud-check px-3.5 py-1.5 rounded-xl text-xs font-black bg-red-600 hover:bg-red-700 text-white disabled:opacity-60">Buscar y consultar en el SRI</button>
                    <span class="aud-summary text-xs font-bold text-stone-600 ml-auto"></span>
                </div>
                <div class="overflow-auto flex-1">
                    <table class="w-full text-left text-xs">
                        <thead class="sticky top-0 bg-white">
                            <tr class="border-b border-stone-200 text-stone-500 font-extrabold uppercase text-[10px] tracking-wider">
                                <th class="px-3 py-2.5">Preparado</th><th class="px-3 py-2.5">N° Factura</th><th class="px-3 py-2.5">Comprador</th>
                                <th class="px-3 py-2.5 text-right">Total</th><th class="px-3 py-2.5 text-right">IVA</th>
                                <th class="px-3 py-2.5">Venta en el sistema</th><th class="px-3 py-2.5">Estado en el SRI</th><th class="px-3 py-2.5">Clave de acceso</th>
                            </tr>
                        </thead>
                        <tbody class="aud-body"><tr><td colspan="8" class="px-4 py-8 text-center text-stone-400">Elige el periodo y presiona Buscar.</td></tr></tbody>
                    </table>
                </div>
            </div>`;
        document.body.appendChild(overlay);
        if (window.lucide) lucide.createIcons();

        const close = () => { window.removeEventListener('keydown', onKey, true); overlay.remove(); };
        const onKey = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); close(); } };
        window.addEventListener('keydown', onKey, true);
        overlay.querySelector('.aud-close').addEventListener('click', close);
        overlay.addEventListener('mousedown', (e) => { if (e.target === overlay) close(); });

        const esc = (v) => App.escapeHtml(String(v ?? ''));
        const curr = App.getCurrency();
        const tone = { AUTORIZADO: 'bg-red-100 text-red-900 border-red-300', EN_PROCESO: 'bg-amber-100 text-amber-900 border-amber-300', SIN_RESPUESTA: 'bg-amber-100 text-amber-900 border-amber-300' };
        const label = { AUTORIZADO: 'AUTORIZADO · DUPLICADO', NO_AUTORIZADO: 'No autorizado', NO_EXISTE_EN_SRI: 'No existe en el SRI', NO_TRANSMITIDO: 'No se transmitió', EN_PROCESO: 'En proceso en el SRI', SIN_RESPUESTA: 'SRI sin respuesta' };

        const run = async (checkSri) => {
            const body = overlay.querySelector('.aud-body');
            const btn = overlay.querySelector('.aud-check');
            const params = new URLSearchParams({ check_sri: checkSri ? 'true' : 'false' });
            const from = overlay.querySelector('.aud-from').value, to = overlay.querySelector('.aud-to').value;
            if (from) params.set('date_from', from);
            if (to) params.set('date_to', to);
            body.innerHTML = `<tr><td colspan="8" class="px-4 py-8 text-center text-stone-400">${checkSri ? 'Consultando cada clave en el SRI (puede tardar)...' : 'Buscando...'}</td></tr>`;
            btn.disabled = true;
            try {
                const res = await fetch(`/api/sri/audit/duplicates?${params}`);
                const data = await res.json();
                if (!res.ok) throw new Error(data.detail || 'No se pudo completar la auditoría');
                overlay.querySelector('.aud-summary').innerHTML = data.checked_sri
                    ? `${data.count} claves sin venta · <span class="text-red-700">${data.authorized_duplicates} duplicadas autorizadas (${curr}${data.authorized_duplicates_total.toFixed(2)}, IVA ${curr}${data.authorized_duplicates_iva.toFixed(2)})</span>`
                    : `${data.count} claves sin venta vigente (consulta el SRI para confirmar cuáles están autorizadas)`;
                if (!data.items.length) {
                    body.innerHTML = '<tr><td colspan="8" class="px-4 py-8 text-center text-emerald-700 font-bold">No se encontraron claves de acceso sin venta en este periodo.</td></tr>';
                    return;
                }
                body.innerHTML = data.items.map(r => `
                    <tr class="border-b border-stone-100 ${r.sri_estado === 'AUTORIZADO' ? 'bg-red-50/60' : ''}">
                        <td class="px-3 py-2 font-mono whitespace-nowrap">${esc((r.sent_at || '').slice(0, 19))}</td>
                        <td class="px-3 py-2 font-mono font-bold whitespace-nowrap">${esc(r.secuencial)}${r.ambiente === 'PRUEBAS' ? ' <span class="text-[9px] text-stone-400">PRUEBAS</span>' : ''}</td>
                        <td class="px-3 py-2">${esc(r.comprador || '—')}<div class="text-[10px] text-stone-400 font-mono">${esc(r.comprador_id)}</div></td>
                        <td class="px-3 py-2 text-right font-mono font-bold">${curr}${r.total.toFixed(2)}</td>
                        <td class="px-3 py-2 text-right font-mono">${curr}${r.iva.toFixed(2)}</td>
                        <td class="px-3 py-2">${r.venta_numero ? `#${esc(r.venta_numero)}${r.venta_clave_vigente ? `<div class="text-[10px] text-stone-400 font-mono" title="Clave vigente de la venta">vigente: …${esc(r.venta_clave_vigente.slice(24, 39))}</div>` : ''}` : '<span class="text-stone-400">Sin venta</span>'}</td>
                        <td class="px-3 py-2">${r.sri_estado ? `<span class="px-2 py-0.5 rounded-full border text-[10px] font-black ${tone[r.sri_estado] || 'bg-stone-100 text-stone-700 border-stone-300'}">${esc(label[r.sri_estado] || r.sri_estado)}</span>` : '<span class="text-stone-400">Sin consultar</span>'}</td>
                        <td class="px-3 py-2 font-mono text-[10px] text-stone-500 select-all">${esc(r.access_key)}</td>
                    </tr>`).join('');
            } catch (e) {
                body.innerHTML = `<tr><td colspan="8" class="px-4 py-8 text-center text-red-600">${esc(e.message)}</td></tr>`;
            } finally {
                btn.disabled = false;
            }
        };
        overlay.querySelector('.aud-run').addEventListener('click', () => run(false));
        overlay.querySelector('.aud-check').addEventListener('click', () => run(true));
        run(false);
    },

    // Atajo desde el cobro: comprobantes de hoy sin autorizar
    showPendingToday() {
        this.docTypeFilter = 'SRI_PENDING';
        this.setQuickDate('today');
        this.setFilter('SRI_PENDING');
    },

    refresh() {
        this.loadDocuments();
    }
};

window.Documents = Documents;
