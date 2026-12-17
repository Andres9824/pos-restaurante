// Settings.js - Configuración del Negocio y Menú para PizzaPOS Pro

const SettingsMgr = {
    productsList: [],
    modifiersList: [],
    editingProductId: null,
    editingModifierId: null,

    async init() {
        await this.loadSettingsForm();
        await this.loadSriConfig();
        await this.loadEmailConfig();
        await this.loadBackups();
        await this.loadMenuData();
    },

    async refresh() {
        await this.loadSettingsForm();
        await this.loadSriConfig();
        await this.loadEmailConfig();
        await this.loadBackups();
        await this.loadMenuData();
        App.checkForUpdates(false);
    },

    async loadSettingsForm() {
        await App.loadSettings();
        const s = App.settings;
        
        document.getElementById('setBusinessName').value = s.business_name || '';
        document.getElementById('setBusinessRuc').value = s.business_ruc || '';
        document.getElementById('setBusinessPhone').value = s.business_phone || '';
        document.getElementById('setBusinessAddress').value = s.business_address || '';
        if (document.getElementById('setBusinessMatrizAddress')) document.getElementById('setBusinessMatrizAddress').value = s.business_matriz_address || '';
        document.getElementById('setBusinessSlogan').value = s.business_slogan || '';
        document.getElementById('setTaxRate').value = s.tax_rate || '15.0';
        document.getElementById('setCurrencySymbol').value = s.currency_symbol || '$';
        document.getElementById('setDeliveryFee').value = s.delivery_default_fee || '2.00';
        document.getElementById('setReceiptFooter').value = s.receipt_footer || '';
    },

    async loadSriConfig() {
        try {
            const res = await fetch('/api/sri/config');
            if (!res.ok) return;
            const data = await res.json();

            if (document.getElementById('setSriEnabled') && data.sri_enabled !== undefined) document.getElementById('setSriEnabled').value = data.sri_enabled;
            if (document.getElementById('setSriEnvironment') && data.sri_environment !== undefined) document.getElementById('setSriEnvironment').value = data.sri_environment;
            if (document.getElementById('setSriRegime') && data.sri_regime !== undefined) document.getElementById('setSriRegime').value = (data.sri_regime || 'GENERAL');
            if (document.getElementById('setSriEstablishment') && data.sri_establishment !== undefined) document.getElementById('setSriEstablishment').value = data.sri_establishment;
            if (document.getElementById('setSriEmissionPoint') && data.sri_emission_point !== undefined) document.getElementById('setSriEmissionPoint').value = data.sri_emission_point;
            if (document.getElementById('setSriSequential') && data.sri_sequential !== undefined) document.getElementById('setSriSequential').value = data.sri_sequential;
            if (document.getElementById('setSriObligadoContabilidad') && data.sri_obligado_contabilidad !== undefined) document.getElementById('setSriObligadoContabilidad').value = data.sri_obligado_contabilidad;

            const badge = document.getElementById('sriStatusBadge');
            if (badge) {
                if (data.sri_enabled === '1') {
                    const isProd = data.sri_environment === '2';
                    badge.className = isProd 
                        ? 'px-3 py-1 rounded-full bg-emerald-100 text-emerald-900 text-xs font-black border border-emerald-300'
                        : 'px-3 py-1 rounded-full bg-amber-100 text-amber-900 text-xs font-black border border-amber-300';
                    badge.innerText = isProd ? 'SRI Producción Activo' : 'SRI Pruebas Activo';
                } else {
                    badge.className = 'px-3 py-1 rounded-full bg-stone-100 text-stone-600 text-xs font-bold border border-stone-200';
                    badge.innerText = 'SRI Desactivado';
                }
            }

            if (document.getElementById('setSriSignaturePassword')) {
                document.getElementById('setSriSignaturePassword').placeholder = data.has_signature_password ? '•••••••••••••••• (Guardada)' : 'Clave de tu firma electrónica';
            }

            const sigLabel = document.getElementById('sriCurrentSignatureLabel');
            if (sigLabel) {
                if (data.has_signature_file) {
                    sigLabel.className = 'text-[10px] text-emerald-600 font-mono mt-1 block font-bold';
                    sigLabel.innerText = `✓ Archivo cargado: ${data.sri_signature_filename}`;
                } else {
                    sigLabel.className = 'text-[10px] text-stone-400 font-mono mt-1 block';
                    sigLabel.innerText = 'Ninguna firma cargada';
                }
            }
        } catch (e) {
            console.error('Error cargando config SRI:', e);
        }
    },

    async saveSriConfig() {
        const payload = {
            sri_enabled: document.getElementById('setSriEnabled')?.value || '0',
            sri_environment: document.getElementById('setSriEnvironment')?.value || '1',
            sri_regime: document.getElementById('setSriRegime')?.value || 'GENERAL',
            sri_establishment: document.getElementById('setSriEstablishment')?.value.trim() || '001',
            sri_emission_point: document.getElementById('setSriEmissionPoint')?.value.trim() || '001',
            sri_sequential: document.getElementById('setSriSequential')?.value.trim() || '1',
            sri_obligado_contabilidad: document.getElementById('setSriObligadoContabilidad')?.value || 'NO'
        };

        const pwd = document.getElementById('setSriSignaturePassword')?.value.trim();
        if (pwd) {
            payload.sri_signature_password = pwd;
        }

        try {
            const res = await fetch('/api/sri/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (!res.ok) throw new Error('Error al guardar configuración SRI');

            App.showToast('¡Configuración SRI guardada exitosamente!', 'success');
            await App.loadSettings();
            await this.loadSriConfig();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async loadEmailConfig() {
        try {
            const res = await fetch('/api/email/config');
            if (!res.ok) return;
            const data = await res.json();

            if (document.getElementById('setEmailEnabled') && data.smtp_enabled !== undefined) document.getElementById('setEmailEnabled').value = data.smtp_enabled;
            if (document.getElementById('setEmailUser') && data.smtp_user !== undefined) document.getElementById('setEmailUser').value = data.smtp_user;
            if (document.getElementById('setEmailFromName') && data.smtp_from_name !== undefined) document.getElementById('setEmailFromName').value = data.smtp_from_name;
            if (document.getElementById('setEmailHost') && data.smtp_host !== undefined) document.getElementById('setEmailHost').value = data.smtp_host;
            if (document.getElementById('setEmailPort') && data.smtp_port !== undefined) document.getElementById('setEmailPort').value = data.smtp_port;
            if (document.getElementById('setEmailAutoSend') && data.smtp_auto_send !== undefined) document.getElementById('setEmailAutoSend').value = data.smtp_auto_send;

            if (document.getElementById('setEmailPassword')) {
                document.getElementById('setEmailPassword').placeholder = data.has_password ? '•••••••••••••••• (Guardada)' : 'Contraseña de aplicación de 16 letras';
            }

            const badge = document.getElementById('smtpStatusBadge');
            if (badge) {
                if (data.smtp_enabled === '1' && data.has_password) {
                    badge.className = 'px-3 py-1 rounded-full bg-emerald-100 text-emerald-900 text-xs font-black border border-emerald-300';
                    badge.innerText = 'Gmail Activo';
                } else if (data.smtp_enabled === '1' && !data.has_password) {
                    badge.className = 'px-3 py-1 rounded-full bg-amber-100 text-amber-900 text-xs font-black border border-amber-300';
                    badge.innerText = 'Falta Contraseña App';
                } else {
                    badge.className = 'px-3 py-1 rounded-full bg-stone-100 text-stone-600 text-xs font-bold border border-stone-200';
                    badge.innerText = 'Correo Desactivado';
                }
            }
        } catch (e) {
            console.error('Error cargando config Email:', e);
        }
    },

    async saveEmailConfig() {
        const payload = {
            smtp_enabled: document.getElementById('setEmailEnabled')?.value || '1',
            smtp_user: document.getElementById('setEmailUser')?.value.trim() || '',
            smtp_from_name: document.getElementById('setEmailFromName')?.value.trim() || 'Mi Restaurante',
            smtp_host: document.getElementById('setEmailHost')?.value.trim() || 'smtp.gmail.com',
            smtp_port: document.getElementById('setEmailPort')?.value.trim() || '587',
            smtp_auto_send: document.getElementById('setEmailAutoSend')?.value || '1'
        };

        const pwd = document.getElementById('setEmailPassword')?.value.trim();
        if (pwd) {
            payload.smtp_password = pwd;
        }

        try {
            const res = await fetch('/api/email/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (!res.ok) throw new Error('Error al guardar configuración de correo');

            App.showToast('¡Configuración de correo guardada exitosamente!', 'success');
            await this.loadEmailConfig();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async sendTestEmail() {
        const targetEmail = document.getElementById('setTestEmailInput')?.value.trim();
        if (!targetEmail) {
            App.showToast('Por favor escribe un correo destinatario para la prueba.', 'warning');
            document.getElementById('setTestEmailInput')?.focus();
            return;
        }

        const btn = document.getElementById('btnSendTestEmail');
        const origHtml = btn ? btn.innerHTML : '';
        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<i data-lucide="loader-2" class="w-3.5 h-3.5 animate-spin"></i> Enviando...';
        }

        const payload = {
            to_email: targetEmail,
            smtp_user: document.getElementById('setEmailUser')?.value.trim(),
            smtp_password: document.getElementById('setEmailPassword')?.value.trim(),
            smtp_host: document.getElementById('setEmailHost')?.value.trim() || 'smtp.gmail.com',
            smtp_port: document.getElementById('setEmailPort')?.value.trim() || '587',
            smtp_from_name: document.getElementById('setEmailFromName')?.value.trim()
        };

        try {
            const res = await fetch('/api/email/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || data.error || 'Error al conectar con Gmail');

            App.showToast(`¡Correo de prueba enviado con éxito a ${targetEmail}!`, 'success');
            await this.loadEmailConfig();
        } catch (e) {
            App.showToast(e.message, 'error');
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = origHtml;
                lucide.createIcons();
            }
        }
    },

    async uploadSriSignature() {
        const fileInput = document.getElementById('sriSignatureFileInput');
        if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
            App.showToast('Selecciona un archivo .p12 o .pfx primero', 'warning');
            return false;
        }

        const formData = new FormData();
        formData.append('file', fileInput.files[0]);

        try {
            App.showToast('Subiendo archivo de firma...', 'info');
            const res = await fetch('/api/sri/upload-signature', {
                method: 'POST',
                body: formData
            });

            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error subiendo firma');

            App.showToast('¡Firma electrónica cargada exitosamente!', 'success');
            await this.loadSriConfig();
            return true;
        } catch (e) {
            App.showToast(e.message, 'error');
            return false;
        }
    },

    async verifySriSignature() {
        const fileInput = document.getElementById('sriSignatureFileInput');
        const pass = document.getElementById('setSriSignaturePassword')?.value.trim();

        if (!pass) {
            App.showToast('Ingresa la contraseña de la firma para testear', 'warning');
            return;
        }

        // Si el usuario seleccionó un archivo nuevo pero no le dio al botón "Subir", auto-subirlo primero
        if (fileInput && fileInput.files && fileInput.files.length > 0) {
            const uploaded = await this.uploadSriSignature();
            if (!uploaded) return;
        }

        const validLabel = document.getElementById('sriSignatureValidityLabel');

        try {
            if (validLabel) validLabel.innerText = 'Validando certificado con clave privada...';
            const res = await fetch('/api/sri/verify-signature', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ password: pass })
            });

            const data = await res.json();
            if (!res.ok || !data.valid) {
                const errMsg = data.error || data.detail || 'Contraseña incorrecta o archivo de firma dañado';
                if (validLabel) {
                    validLabel.className = 'text-[10px] text-red-600 font-bold block mt-1';
                    validLabel.innerText = `❌ ${errMsg}`;
                }
                App.showToast(errMsg, 'error');
                return;
            }

            if (validLabel) {
                validLabel.className = 'text-[10px] text-emerald-700 font-bold block mt-1';
                validLabel.innerHTML = `✓ Certificado Válido • Vence: <b>${data.not_after}</b><br><span class="font-normal text-stone-500">${data.issuer.split(',')[0]}</span>`;
            }
            App.showToast('¡Certificado y contraseña verificados!', 'success');
        } catch (e) {
            if (validLabel) {
                validLabel.className = 'text-[10px] text-red-600 block mt-1';
                validLabel.innerText = e.message;
            }
            App.showToast(e.message, 'error');
        }
    },

    async saveBusinessSettings() {
        const payload = {
            business_name: document.getElementById('setBusinessName').value.trim(),
            business_ruc: document.getElementById('setBusinessRuc').value.trim(),
            business_phone: document.getElementById('setBusinessPhone').value.trim(),
            business_address: document.getElementById('setBusinessAddress').value.trim(),
            business_matriz_address: document.getElementById('setBusinessMatrizAddress')?.value.trim() || '',
            business_slogan: document.getElementById('setBusinessSlogan').value.trim(),
            tax_rate: document.getElementById('setTaxRate').value.trim(),
            currency_symbol: document.getElementById('setCurrencySymbol').value.trim(),
            delivery_default_fee: document.getElementById('setDeliveryFee').value.trim(),
            receipt_footer: document.getElementById('setReceiptFooter').value.trim()
        };

        try {
            const res = await fetch('/api/settings', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (!res.ok) throw new Error('Error al guardar configuración');

            App.showToast('¡Configuración guardada exitosamente!', 'success');
            await App.loadSettings();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async changeAdminPin() {
        const cur = document.getElementById('setAdminCurrentPin')?.value.trim();
        const newP = document.getElementById('setAdminNewPin')?.value.trim();
        const confP = document.getElementById('setAdminConfirmPin')?.value.trim();

        if (!cur) {
            App.showToast('Ingresa tu PIN actual', 'warning');
            document.getElementById('setAdminCurrentPin')?.focus();
            return;
        }
        if (!newP || newP.length < 4 || newP.length > 8) {
            App.showToast('El nuevo PIN debe tener entre 4 y 8 dígitos', 'warning');
            document.getElementById('setAdminNewPin')?.focus();
            return;
        }
        if (newP !== confP) {
            App.showToast('El nuevo PIN y la confirmación no coinciden', 'error');
            document.getElementById('setAdminConfirmPin')?.focus();
            return;
        }

        try {
            const res = await fetch('/api/auth/change-admin-pin', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    current_pin: cur,
                    new_pin: newP
                })
            });

            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al cambiar PIN');

            App.showToast('¡PIN de Administrador actualizado con éxito!', 'success');
            if (document.getElementById('setAdminCurrentPin')) document.getElementById('setAdminCurrentPin').value = '';
            if (document.getElementById('setAdminNewPin')) document.getElementById('setAdminNewPin').value = '';
            if (document.getElementById('setAdminConfirmPin')) document.getElementById('setAdminConfirmPin').value = '';
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async changeCashierPin() {
        const newP = document.getElementById('setCashierNewPin')?.value.trim();
        const confP = document.getElementById('setCashierConfirmPin')?.value.trim();

        if (!newP || newP.length < 4 || newP.length > 8 || !/^\d+$/.test(newP)) {
            App.showToast('El nuevo PIN debe tener entre 4 y 8 dígitos numéricos', 'warning');
            document.getElementById('setCashierNewPin')?.focus();
            return;
        }
        if (newP !== confP) {
            App.showToast('El nuevo PIN y la confirmación no coinciden', 'error');
            document.getElementById('setCashierConfirmPin')?.focus();
            return;
        }

        const adminPin = await App.promptDialog('Por seguridad, ingresa el PIN de Administrador para autorizar el cambio.', { title: 'PIN de Administrador', inputType: 'password', placeholder: '••••', confirmText: 'Autorizar' });
        if (!adminPin) return;

        try {
            const res = await fetch('/api/auth/change-cashier-pin', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    new_pin: newP,
                    admin_pin: adminPin.trim()
                })
            });

            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error al cambiar PIN de cajero');

            App.showToast('¡PIN de Cajero actualizado con éxito!', 'success');
            if (document.getElementById('setCashierNewPin')) document.getElementById('setCashierNewPin').value = '';
            if (document.getElementById('setCashierConfirmPin')) document.getElementById('setCashierConfirmPin').value = '';
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    lockAdmin() {
        App.lockAdmin();
    },

    async resetAllSales() {
        if (!(await App.confirmDialog('Se eliminará TODO el historial de ventas, caja y archivos PDF. Las ventas quedarán en 0. Esta acción no se puede deshacer.', { title: '¿Borrar todo el historial?', danger: true, confirmText: 'Sí, borrar todo' }))) return;
        
        const pin = await App.promptDialog('Por seguridad, ingresa el PIN de Administrador para autorizar el borrado.', { title: 'PIN de Administrador', inputType: 'password', placeholder: '••••', confirmText: 'Autorizar' });
        if (!pin) return;

        try {
            const verifyRes = await fetch('/api/auth/verify-admin-pin', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ pin: pin.trim() })
            });
            if (!verifyRes.ok) {
                const errData = await verifyRes.json();
                throw new Error(errData.detail || 'PIN de Administrador incorrecto');
            }

            const res = await fetch('/api/pos/reset-sales', {
                method: 'POST',
                headers: { 'X-Admin-Pin': pin.trim() }
            });
            if (!res.ok) throw new Error('Error al resetear ventas');
            App.showToast('¡Registro de ventas y PDFs vaciados por completo!', 'success');
            await App.checkCashRegisterStatus();
            if (window.Reports) Reports.refresh();
            if (window.Cash) Cash.refresh();
            if (window.Documents) Documents.loadDocuments();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async resetDailySales() {
        if (!(await App.confirmDialog('Se eliminarán las ventas y PDFs registrados hoy.', { title: '¿Borrar las ventas de hoy?', danger: true, confirmText: 'Sí, borrar' }))) return;

        const pin = await App.promptDialog('Por seguridad, ingresa el PIN de Administrador.', { title: 'PIN de Administrador', inputType: 'password', placeholder: '••••', confirmText: 'Autorizar' });
        if (!pin) return;

        try {
            const verifyRes = await fetch('/api/auth/verify-admin-pin', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ pin: pin.trim() })
            });
            if (!verifyRes.ok) {
                const errData = await verifyRes.json();
                throw new Error(errData.detail || 'PIN de Administrador incorrecto');
            }

            const res = await fetch('/api/pos/reset-daily-sales', {
                method: 'POST',
                headers: { 'X-Admin-Pin': pin.trim() }
            });
            if (!res.ok) throw new Error('Error al resetear ventas del día');
            App.showToast('Ventas y PDFs del día reseteados', 'success');
            await App.checkCashRegisterStatus();
            if (window.Reports) Reports.refresh();
            if (window.Cash) Cash.refresh();
            if (window.Documents) Documents.loadDocuments();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async loadMenuData() {
        try {
            const [prodsRes, modsRes] = await Promise.all([
                fetch('/api/products'),
                fetch('/api/modifiers')
            ]);
            this.productsList = await prodsRes.json();
            this.modifiersList = await modsRes.json();
            this.renderProductsTable();
            this.renderModifiersTable();
        } catch (e) {
            console.error('Error cargando menú en config:', e);
        }
    },

    renderProductsTable() {
        const container = document.getElementById('menuProductsTableBody');
        if (!container) return;

        const curr = App.getCurrency();

        container.innerHTML = this.productsList.map(p => `
            <tr class="border-b border-gray-100 text-xs hover:bg-gray-50">
                <td class="py-2.5 px-3 font-bold text-gray-900">${p.name}</td>
                <td class="py-2.5 px-3 font-semibold text-gray-600">${p.category_name}</td>
                <td class="py-2.5 px-3">
                    <span class="px-2 py-0.5 rounded text-[10.5px] font-bold ${p.is_pizza ? 'bg-red-100 text-red-700' : 'bg-gray-100 text-gray-700'}">
                        ${p.is_pizza ? 'Pizza' : 'Producto'}
                    </span>
                </td>
                <td class="py-2.5 px-3 text-gray-600 font-mono">
                    ${p.variants.map(v => `${v.size_name}: ${curr}${v.price.toFixed(2)}`).join(' | ')}
                </td>
                <td class="py-2.5 px-3 text-right space-x-1">
                    <button onclick="SettingsMgr.openEditProductModal(${p.id})" class="px-2 py-1 bg-gray-100 hover:bg-gray-200 text-gray-700 rounded text-xs font-semibold">Editar</button>
                    <button onclick="SettingsMgr.deleteProduct(${p.id})" class="px-2 py-1 bg-red-50 hover:bg-red-100 text-red-600 rounded text-xs font-semibold">Eliminar</button>
                </td>
            </tr>
        `).join('');
    },

    renderModifiersTable() {
        const container = document.getElementById('menuModifiersTableBody');
        if (!container) return;

        const curr = App.getCurrency();

        container.innerHTML = this.modifiersList.map(m => {
            const persBadge = (m.price_personal !== undefined && m.price_personal !== null)
                ? `<span class="font-bold text-emerald-800 bg-emerald-50 px-1.5 py-0.5 rounded mr-1">Pers: ${curr}${Number(m.price_personal).toFixed(2)}</span>`
                : `<span class="font-bold text-stone-400 bg-stone-100 px-1.5 py-0.5 rounded mr-1 line-through" title="No disponible para Personal">Pers</span>`;
            
            const medBadge = (m.price_mediana !== undefined && m.price_mediana !== null)
                ? `<span class="font-bold text-emerald-800 bg-emerald-50 px-1.5 py-0.5 rounded mr-1">Med: ${curr}${Number(m.price_mediana).toFixed(2)}</span>`
                : `<span class="font-bold text-stone-400 bg-stone-100 px-1.5 py-0.5 rounded mr-1 line-through" title="No disponible para Mediana">Med</span>`;

            const famBadge = (m.price_familiar !== undefined && m.price_familiar !== null)
                ? `<span class="font-bold text-emerald-800 bg-emerald-50 px-1.5 py-0.5 rounded mr-1">Fam: ${curr}${Number(m.price_familiar).toFixed(2)}</span>`
                : `<span class="font-bold text-stone-400 bg-stone-100 px-1.5 py-0.5 rounded mr-1 line-through" title="No disponible para Familiar">Fam</span>`;

            const gigBadge = (m.price_gigante !== undefined && m.price_gigante !== null)
                ? `<span class="font-black text-amber-900 bg-amber-100 px-1.5 py-0.5 rounded border border-amber-300">Gig: ${curr}${Number(m.price_gigante).toFixed(2)}</span>`
                : `<span class="font-bold text-stone-400 bg-stone-100 px-1.5 py-0.5 rounded line-through" title="No disponible para Gigante">Gig</span>`;

            return `
            <tr class="border-b border-stone-100 text-xs hover:bg-stone-50">
                <td class="py-3 px-3 font-bold text-stone-900">${m.name}</td>
                <td class="py-3 px-3">
                    <span class="px-2 py-0.5 rounded-md font-bold text-[10.5px] bg-stone-100 text-stone-700">${m.category || 'TOPPING'}</span>
                </td>
                <td class="py-3 px-3 font-mono text-[11px] text-stone-700">
                    ${persBadge}
                    ${medBadge}
                    ${famBadge}
                    ${gigBadge}
                </td>
                <td class="py-3 px-3 text-right space-x-1 whitespace-nowrap">
                    <button onclick="SettingsMgr.openEditModifierModal(${m.id})" class="px-2.5 py-1 bg-stone-100 hover:bg-stone-200 text-stone-800 rounded-lg text-xs font-bold transition shadow-2xs">Editar</button>
                    <button onclick="SettingsMgr.deleteModifier(${m.id})" class="px-2 py-1 bg-red-50 hover:bg-red-100 text-red-600 rounded-lg text-xs font-bold transition shadow-2xs" title="Eliminar">🗑️</button>
                </td>
            </tr>
            `;
        }).join('');
    },

    openNewProductModal() {
        this.editingProductId = null;
        document.getElementById('modalProductTitle').innerText = 'Nuevo Producto / Pizza';
        document.getElementById('prodNameInput').value = '';
        document.getElementById('prodDescInput').value = '';
        document.getElementById('prodIsPizzaCheckbox').checked = true;
        
        // Cargar categorias en select
        const catSelect = document.getElementById('prodCategorySelect');
        catSelect.innerHTML = POS.categories.map(c => `<option value="${c.id}">${c.name}</option>`).join('');

        // Variantes default para pizza según menú oficial Mi Restaurante
        this.renderVariantInputs([
            { size_name: 'Personal (20 cm)', portions: 4, price: 3.50 },
            { size_name: 'Mediana (28 cm)', portions: 8, price: 9.00 },
            { size_name: 'Familiar (35 cm)', portions: 12, price: 16.00 },
            { size_name: 'Gigante (40 cm)', portions: 16, price: 22.00 }
        ]);

        document.getElementById('modalProductForm').classList.remove('hidden');
    },

    openEditProductModal(productId) {
        const p = this.productsList.find(x => x.id === productId);
        if (!p) return;

        this.editingProductId = productId;
        document.getElementById('modalProductTitle').innerText = `Editar: ${p.name}`;
        document.getElementById('prodNameInput').value = p.name;
        document.getElementById('prodDescInput').value = p.description || '';
        document.getElementById('prodIsPizzaCheckbox').checked = Boolean(p.is_pizza);

        const catSelect = document.getElementById('prodCategorySelect');
        catSelect.innerHTML = POS.categories.map(c => `<option value="${c.id}" ${c.id === p.category_id ? 'selected' : ''}>${c.name}</option>`).join('');

        this.renderVariantInputs(p.variants);
        document.getElementById('modalProductForm').classList.remove('hidden');
    },

    closeProductModal() {
        document.getElementById('modalProductForm')?.classList.add('hidden');
    },

    renderVariantInputs(variants) {
        const container = document.getElementById('productVariantsRowsContainer');
        if (!container) return;

        container.innerHTML = variants.map((v, idx) => `
            <div class="flex items-center gap-2 mb-2 variant-row" data-idx="${idx}">
                <input type="hidden" class="var-id" value="${v.id || ''}">
                <input type="text" placeholder="Tamaño / Nombre" value="${v.size_name}" class="var-name flex-1 text-xs px-2.5 py-1.5 border border-gray-200 rounded-lg">
                <input type="number" placeholder="Porciones" value="${v.portions || 1}" class="var-portions w-16 text-xs px-2 py-1.5 border border-gray-200 rounded-lg">
                <input type="number" step="0.01" placeholder="Precio" value="${v.price}" class="var-price w-20 text-xs px-2 py-1.5 border border-gray-200 rounded-lg font-mono">
                <button type="button" onclick="this.closest('.variant-row').remove()" class="p-1 text-red-500 hover:text-red-700">✕</button>
            </div>
        `).join('');
    },

    addVariantRow() {
        const container = document.getElementById('productVariantsRowsContainer');
        const div = document.createElement('div');
        div.className = 'flex items-center gap-2 mb-2 variant-row';
        div.innerHTML = `
            <input type="hidden" class="var-id" value="">
            <input type="text" placeholder="Tamaño / Nombre" value="Estándar" class="var-name flex-1 text-xs px-2.5 py-1.5 border border-gray-200 rounded-lg">
            <input type="number" placeholder="Porciones" value="1" class="var-portions w-16 text-xs px-2 py-1.5 border border-gray-200 rounded-lg">
            <input type="number" step="0.01" placeholder="Precio" value="5.00" class="var-price w-20 text-xs px-2 py-1.5 border border-gray-200 rounded-lg font-mono">
            <button type="button" onclick="this.closest('.variant-row').remove()" class="p-1 text-red-500 hover:text-red-700">✕</button>
        `;
        container.appendChild(div);
    },

    async submitProduct() {
        const name = document.getElementById('prodNameInput').value.trim();
        const desc = document.getElementById('prodDescInput').value.trim();
        const catId = parseInt(document.getElementById('prodCategorySelect').value);
        const isPizza = document.getElementById('prodIsPizzaCheckbox').checked;

        if (!name) {
            App.showToast('Ingresa el nombre del producto', 'warning');
            return;
        }

        const variantRows = document.querySelectorAll('.variant-row');
        const variants = [];
        variantRows.forEach(row => {
            const idVal = row.querySelector('.var-id').value;
            const sizeName = row.querySelector('.var-name').value.trim();
            const portions = parseInt(row.querySelector('.var-portions').value) || 1;
            const price = parseFloat(row.querySelector('.var-price').value) || 0.0;

            if (sizeName && price >= 0) {
                variants.push({
                    id: idVal ? parseInt(idVal) : null,
                    size_name: sizeName,
                    portions: portions,
                    price: price
                });
            }
        });

        if (variants.length === 0) {
            App.showToast('Debes ingresar al menos un tamaño con su precio', 'warning');
            return;
        }

        try {
            const res = await fetch('/api/products', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    id: this.editingProductId,
                    category_id: catId,
                    name: name,
                    description: desc,
                    is_pizza: isPizza,
                    variants: variants
                })
            });

            if (!res.ok) throw new Error('Error al guardar producto');

            this.closeProductModal();
            App.showToast('¡Producto guardado exitosamente!', 'success');
            await this.loadMenuData();
            await POS.loadData();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async deleteProduct(productId) {
        if (!(await App.confirmDialog('El producto dejará de aparecer en el catálogo del POS.', { title: '¿Eliminar este producto del menú?', danger: true, confirmText: 'Eliminar' }))) return;
        try {
            await fetch(`/api/products/${productId}`, { method: 'DELETE' });
            App.showToast('Producto eliminado', 'info');
            await this.loadMenuData();
            await POS.loadData();
        } catch (e) {
            App.showToast('Error eliminando producto', 'error');
        }
    },

    // --- Modificadores ---
    disabledModifierSizes: {},

    removeModifierSize(sizeKey) {
        this.disabledModifierSizes[sizeKey] = true;
        const card = document.getElementById(`modSizeCard_${sizeKey}`);
        const inputBox = document.getElementById(`modSizeInputBox_${sizeKey}`);
        const disabledBox = document.getElementById(`modSizeDisabledBox_${sizeKey}`);
        
        if (inputBox) inputBox.classList.add('hidden');
        if (disabledBox) disabledBox.classList.remove('hidden');
        if (card) {
            card.classList.add('opacity-60', 'bg-stone-100', 'border-dashed');
            card.classList.remove('bg-white', 'bg-stone-50', 'bg-amber-500/10', 'border-amber-300');
        }
        if (window.lucide) lucide.createIcons();
    },

    restoreModifierSize(sizeKey, defaultVal = null) {
        delete this.disabledModifierSizes[sizeKey];
        const card = document.getElementById(`modSizeCard_${sizeKey}`);
        const inputBox = document.getElementById(`modSizeInputBox_${sizeKey}`);
        const disabledBox = document.getElementById(`modSizeDisabledBox_${sizeKey}`);
        const input = document.getElementById(`modPrice${sizeKey.charAt(0).toUpperCase() + sizeKey.slice(1)}Input`);
        
        if (inputBox) inputBox.classList.remove('hidden');
        if (disabledBox) disabledBox.classList.add('hidden');
        if (input && defaultVal !== null && defaultVal !== undefined && defaultVal !== '') {
            input.value = Number(defaultVal).toFixed(2);
        } else if (input && (!input.value || isNaN(parseFloat(input.value)))) {
            const defMap = { personal: '0.75', mediana: '1.50', familiar: '2.25', gigante: '3.00' };
            input.value = defMap[sizeKey] || '1.50';
        }
        if (card) {
            card.classList.remove('opacity-60', 'bg-stone-100', 'border-dashed');
            if (sizeKey === 'gigante') {
                card.classList.add('bg-amber-500/10', 'border-amber-300');
            } else {
                card.classList.add('bg-stone-50', 'border-stone-200');
            }
        }
        if (window.lucide) lucide.createIcons();
    },

    openNewModifierModal() {
        this.editingModifierId = null;
        this.disabledModifierSizes = {};
        document.getElementById('modalModifierTitle').innerText = 'Nuevo Ingrediente Extra / Borde';
        document.getElementById('modNameInput').value = '';
        document.getElementById('modCategorySelect').value = 'TOPPING';
        
        const defMap = { personal: 0.75, mediana: 1.50, familiar: 2.25, gigante: 3.00 };
        ['personal', 'mediana', 'familiar', 'gigante'].forEach(s => {
            this.restoreModifierSize(s, defMap[s]);
        });
        
        document.getElementById('modalModifierForm').classList.remove('hidden');
        if (window.lucide) lucide.createIcons();
    },

    openEditModifierModal(modId) {
        const m = this.modifiersList.find(x => x.id === modId);
        if (!m) return;
        this.editingModifierId = modId;
        this.disabledModifierSizes = {};
        document.getElementById('modalModifierTitle').innerText = `Editar: ${m.name}`;
        document.getElementById('modNameInput').value = m.name;
        document.getElementById('modCategorySelect').value = m.category || 'TOPPING';
        
        const sizes = [
            { key: 'personal', val: m.price_personal },
            { key: 'mediana', val: m.price_mediana },
            { key: 'familiar', val: m.price_familiar },
            { key: 'gigante', val: m.price_gigante }
        ];

        sizes.forEach(({ key, val }) => {
            if (val === null || val === undefined || val === '') {
                this.removeModifierSize(key);
            } else {
                this.restoreModifierSize(key, val);
            }
        });

        document.getElementById('modalModifierForm').classList.remove('hidden');
        if (window.lucide) lucide.createIcons();
    },

    closeModifierModal() {
        document.getElementById('modalModifierForm')?.classList.add('hidden');
    },

    async submitModifier() {
        const name = document.getElementById('modNameInput').value.trim();
        const cat = document.getElementById('modCategorySelect').value;

        if (!name) {
            App.showToast('Ingresa el nombre del ingrediente extra', 'warning');
            return;
        }

        const pPers = this.disabledModifierSizes['personal'] ? null : (parseFloat(document.getElementById('modPricePersonalInput').value) || 0.0);
        const pMed = this.disabledModifierSizes['mediana'] ? null : (parseFloat(document.getElementById('modPriceMedianaInput').value) || 0.0);
        const pFam = this.disabledModifierSizes['familiar'] ? null : (parseFloat(document.getElementById('modPriceFamiliarInput').value) || 0.0);
        const pGig = this.disabledModifierSizes['gigante'] ? null : (parseFloat(document.getElementById('modPriceGiganteInput').value) || 0.0);

        if (pPers === null && pMed === null && pFam === null && pGig === null) {
            App.showToast('Debes habilitar al menos un tamaño para este ingrediente extra', 'warning');
            return;
        }

        const fallbackPrice = pMed !== null ? pMed : (pPers !== null ? pPers : (pFam !== null ? pFam : pGig));

        try {
            const res = await fetch('/api/modifiers', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    id: this.editingModifierId,
                    name: name,
                    category: cat,
                    price_personal: pPers,
                    price_mediana: pMed,
                    price_familiar: pFam,
                    price_gigante: pGig,
                    price: fallbackPrice
                })
            });

            if (!res.ok) throw new Error('Error al guardar ingrediente extra');

            this.closeModifierModal();
            App.showToast('¡Ingrediente extra guardado exitosamente!', 'success');
            await this.loadMenuData();
            await POS.loadData();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async deleteModifier(modId) {
        if (!(await App.confirmDialog('El ingrediente extra dejará de estar disponible al armar pizzas.', { title: '¿Eliminar este ingrediente extra?', danger: true, confirmText: 'Eliminar' }))) return;
        try {
            await fetch(`/api/modifiers/${modId}`, { method: 'DELETE' });
            App.showToast('Ingrediente extra eliminado', 'info');
            await this.loadMenuData();
            await POS.loadData();
        } catch (e) {
            App.showToast('Error eliminando modificador', 'error');
        }
    },

    async loadBackups() {
        const tbody = document.getElementById('backupsTableBody');
        if (!tbody) return;

        try {
            const res = await fetch('/api/settings/backups');
            if (!res.ok) {
                const errData = await res.json().catch(() => ({}));
                throw new Error(errData.detail || `Error HTTP ${res.status}: Reinicia el servidor para cargar las nuevas rutas.`);
            }
            const backups = await res.json();

            if (!backups || backups.length === 0) {
                tbody.innerHTML = `
                    <tr>
                        <td colspan="4" class="text-center py-6 text-stone-400 font-medium">
                            <i data-lucide="database" class="w-6 h-6 mx-auto mb-1 opacity-40"></i>
                            Aún no se han generado copias de seguridad. Haz clic en "Crear Respaldo Ahora" o realiza un Cierre de Caja.
                        </td>
                    </tr>
                `;
                if (window.lucide) lucide.createIcons();
                return;
            }

            tbody.innerHTML = backups.map(b => {
                const isShiftClose = b.reason.includes('cierre_caja') || b.reason.includes('cierre_turno');
                const badgeClass = isShiftClose ? 'bg-emerald-100 text-emerald-900 border-emerald-300' : 'bg-sky-100 text-sky-900 border-sky-300';
                const badgeLabel = isShiftClose ? '🔄 Cierre de Turno' : (b.reason === 'apagado_sistema' ? '🔌 Apagado Servidor' : '👤 Respaldo Manual');

                return `
                    <tr class="border-b border-stone-100 hover:bg-stone-50 transition">
                        <td class="py-2.5 px-3 font-mono font-bold text-stone-800">${b.created_at}</td>
                        <td class="py-2.5 px-3">
                            <span class="px-2 py-0.5 rounded-full text-[10px] font-black border ${badgeClass}">
                                ${badgeLabel}
                            </span>
                            <span class="text-[10px] text-stone-400 block font-mono mt-0.5">${b.filename}</span>
                        </td>
                        <td class="py-2.5 px-3 font-mono text-stone-600 font-semibold">${b.size_kb} KB</td>
                        <td class="py-2.5 px-3 text-right">
                            <div class="flex items-center justify-end gap-1.5">
                                <a href="/api/settings/backups/download/${encodeURIComponent(b.filename)}" download="${b.filename}" class="px-2.5 py-1.5 bg-stone-900 hover:bg-black text-amber-400 rounded-lg text-xs font-bold transition flex items-center gap-1 shadow-2xs" title="Descargar archivo .db para guardar en USB">
                                    <i data-lucide="download" class="w-3.5 h-3.5"></i> Descargar
                                </a>
                                <button type="button" onclick="SettingsMgr.restoreBackup('${b.filename}')" class="px-2.5 py-1.5 bg-red-50 hover:bg-red-100 text-red-700 border border-red-200 rounded-lg text-xs font-bold transition flex items-center gap-1" title="Restaurar base de datos a este punto">
                                    <i data-lucide="rotate-ccw" class="w-3.5 h-3.5"></i> Restaurar
                                </button>
                            </div>
                        </td>
                    </tr>
                `;
            }).join('');

            if (window.lucide) lucide.createIcons();
        } catch (e) {
            tbody.innerHTML = `<tr><td colspan="4" class="text-center py-4 text-red-500 font-bold">Error cargando respaldos: ${e.message}</td></tr>`;
        }
    },

    async createManualBackup() {
        try {
            App.showToast('Generando copia de seguridad en caliente...', 'info');
            const res = await fetch('/api/settings/backups/create', { method: 'POST' });
            if (!res.ok) throw new Error('Error al crear respaldo');
            const data = await res.json();
            App.showToast(`¡Respaldo creado con éxito! (${data.size_kb} KB)`, 'success');
            await this.loadBackups();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    async restoreBackup(filename) {
        if (!(await App.confirmDialog(`Los datos actuales serán reemplazados por los de la copia "${filename}". Antes se creará automáticamente un respaldo de seguridad.`, { title: '¿Restaurar la base de datos?', danger: true, confirmText: 'Restaurar' }))) {
            return;
        }

        const pin = await App.promptDialog('Ingresa el PIN de Administrador para confirmar la restauración.', { title: 'PIN de Administrador', inputType: 'password', placeholder: '••••', confirmText: 'Autorizar' });
        if (!pin) return;

        try {
            App.showToast('Restaurando base de datos...', 'info');
            const res = await fetch('/api/settings/backups/restore', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    filename: filename,
                    admin_pin: pin.trim()
                })
            });

            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Error restaurando base de datos');

            App.showToast(data.message || 'Base de datos restaurada exitosamente', 'success');
            await this.refresh();
            await App.loadSettings();
            await App.checkCashRegisterStatus();
            if (window.POS) POS.loadData();
            if (window.Reports) Reports.refresh();
            if (window.Documents) Documents.loadDocuments();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    }
};

window.SettingsMgr = SettingsMgr;
