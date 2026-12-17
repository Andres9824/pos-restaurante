// Inventory.js - Control de Insumos y Stock para PizzaPOS Pro

const Inventory = {
    items: [],
    movements: [],
    selectedCategory: 'all',
    searchTerm: '',

    async init() {
        await this.loadData();
    },

    async refresh() {
        await this.loadData();
    },

    async loadData() {
        try {
            const [invRes, movRes] = await Promise.all([
                fetch('/api/inventory'),
                fetch('/api/inventory/movements')
            ]);
            this.items = await invRes.json();
            this.movements = await movRes.json();
            this.renderTable();
            this.renderMovements();
        } catch (err) {
            console.error('Error cargando inventario:', err);
        }
    },

    filterCategory(cat) {
        this.selectedCategory = cat;
        document.querySelectorAll('[data-inv-filter]').forEach(b => {
            if (b.getAttribute('data-inv-filter') === cat) {
                b.className = 'px-3 py-1.5 rounded-full text-xs font-bold bg-red-600 text-white shadow-xs';
            } else {
                b.className = 'px-3 py-1.5 rounded-full text-xs font-semibold bg-gray-100 text-gray-700 hover:bg-gray-200';
            }
        });
        this.renderTable();
    },

    renderTable() {
        const container = document.getElementById('inventoryTableBody');
        if (!container) return;

        let filtered = this.items;
        if (this.selectedCategory !== 'all') {
            filtered = filtered.filter(i => i.category === this.selectedCategory);
        }
        if (this.searchTerm) {
            filtered = filtered.filter(i => i.name.toLowerCase().includes(this.searchTerm.toLowerCase()));
        }

        const curr = App.getCurrency();

        if (filtered.length === 0) {
            container.innerHTML = `<tr><td colspan="6" class="text-center py-8 text-gray-400 text-xs">No se encontraron artículos en inventario.</td></tr>`;
            return;
        }

        container.innerHTML = filtered.map(item => {
            const isLow = item.is_low_stock;
            return `
                <tr class="border-b border-gray-100 hover:bg-gray-50 text-xs">
                    <td class="py-3 px-3.5">
                        <div class="font-bold text-gray-900">${item.name}</div>
                        <div class="text-[10.5px] text-gray-400">Unidad: ${item.unit}</div>
                    </td>
                    <td class="py-3 px-3.5">
                        <span class="px-2 py-0.5 rounded-full text-[10.5px] font-bold bg-gray-100 text-gray-700">
                            ${item.category}
                        </span>
                    </td>
                    <td class="py-3 px-3.5">
                        <div class="flex items-center gap-2">
                            <span class="font-extrabold font-mono text-sm ${isLow ? 'text-red-600' : 'text-gray-900'}">${parseFloat(item.current_stock).toFixed(1)} ${item.unit}</span>
                            ${isLow ? '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-red-100 text-red-700 animate-pulse">⚠️ Bajo Stock</span>' : ''}
                        </div>
                        <div class="text-[10.5px] text-gray-400">Mínimo sugerido: ${parseFloat(item.min_stock).toFixed(1)}</div>
                    </td>
                    <td class="py-3 px-3.5 font-mono text-gray-600">
                        ${curr}${parseFloat(item.cost_price).toFixed(2)}
                    </td>
                    <td class="py-3 px-3.5 text-right space-x-1">
                        <button onclick="Inventory.openAdjustModal(${item.id}, '${item.name.replace(/'/g, "\\'")}', ${item.current_stock}, '${item.unit}', 'ENTRADA')" class="px-2.5 py-1 bg-emerald-50 hover:bg-emerald-100 text-emerald-700 rounded-lg text-xs font-bold transition">
                            + Entrada
                        </button>
                        <button onclick="Inventory.openAdjustModal(${item.id}, '${item.name.replace(/'/g, "\\'")}', ${item.current_stock}, '${item.unit}', 'SALIDA')" class="px-2.5 py-1 bg-red-50 hover:bg-red-100 text-red-700 rounded-lg text-xs font-bold transition">
                            - Salida
                        </button>
                    </td>
                </tr>
            `;
        }).join('');

        if (window.lucide) lucide.createIcons();
    },

    renderMovements() {
        const container = document.getElementById('inventoryMovementsBody');
        if (!container) return;

        if (this.movements.length === 0) {
            container.innerHTML = `<tr><td colspan="4" class="text-center py-4 text-gray-400 text-xs">No hay movimientos recientes.</td></tr>`;
            return;
        }

        container.innerHTML = this.movements.slice(0, 15).map(m => `
            <tr class="border-b border-gray-100 text-xs hover:bg-gray-50">
                <td class="py-2.5 px-3 font-semibold text-gray-800">${m.item_name}</td>
                <td class="py-2.5 px-3">
                    <span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${m.movement_type === 'ENTRADA' ? 'bg-emerald-100 text-emerald-800' : 'bg-red-100 text-red-800'}">
                        ${m.movement_type}
                    </span>
                </td>
                <td class="py-2.5 px-3 font-mono font-bold">${m.movement_type === 'ENTRADA' ? '+' : '-'}${parseFloat(m.quantity).toFixed(1)} ${m.unit}</td>
                <td class="py-2.5 px-3 text-gray-500 text-[11px]">${m.reason || '-'}</td>
            </tr>
        `).join('');
    },

    // --- Modal de Ajuste / Entrada / Salida ---
    openAdjustModal(itemId, itemName, currentStock, unit, type = 'ENTRADA') {
        this.selectedAdjustItemId = itemId;
        document.getElementById('adjustItemTitle').innerText = `${itemName} (Stock actual: ${currentStock} ${unit})`;
        document.getElementById('adjustMovementType').value = type;
        document.getElementById('adjustQuantityInput').value = '1';
        document.getElementById('adjustReasonInput').value = '';
        document.getElementById('modalAdjustStock').classList.remove('hidden');
    },

    closeAdjustModal() {
        document.getElementById('modalAdjustStock')?.classList.add('hidden');
    },

    async submitAdjust() {
        const type = document.getElementById('adjustMovementType').value;
        const qty = parseFloat(document.getElementById('adjustQuantityInput').value) || 0;
        const reason = document.getElementById('adjustReasonInput').value.trim();

        if (qty <= 0) {
            App.showToast('Ingresa una cantidad válida mayor a 0', 'warning');
            return;
        }

        try {
            const res = await fetch('/api/inventory/adjust', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    inventory_item_id: this.selectedAdjustItemId,
                    movement_type: type,
                    quantity: qty,
                    reason: reason
                })
            });

            if (!res.ok) throw new Error('Error al registrar ajuste');

            this.closeAdjustModal();
            App.showToast(`Stock actualizado exitosamente`, 'success');
            await this.loadData();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    },

    // --- Modal Nuevo Insumo ---
    openNewItemModal() {
        document.getElementById('newItemNameInput').value = '';
        document.getElementById('newItemCategorySelect').value = 'INGREDIENTE';
        document.getElementById('newItemUnitSelect').value = 'KG';
        document.getElementById('newItemStockInput').value = '10';
        document.getElementById('newItemMinStockInput').value = '3';
        document.getElementById('newItemCostInput').value = '0.00';
        document.getElementById('modalNewInventoryItem').classList.remove('hidden');
    },

    closeNewItemModal() {
        document.getElementById('modalNewInventoryItem')?.classList.add('hidden');
    },

    async submitNewItem() {
        const name = document.getElementById('newItemNameInput').value.trim();
        const cat = document.getElementById('newItemCategorySelect').value;
        const unit = document.getElementById('newItemUnitSelect').value;
        const stock = parseFloat(document.getElementById('newItemStockInput').value) || 0;
        const minStock = parseFloat(document.getElementById('newItemMinStockInput').value) || 0;
        const cost = parseFloat(document.getElementById('newItemCostInput').value) || 0;

        if (!name) {
            App.showToast('Ingresa el nombre del insumo o producto', 'warning');
            return;
        }

        try {
            const res = await fetch('/api/inventory', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    name: name,
                    category: cat,
                    unit: unit,
                    current_stock: stock,
                    min_stock: minStock,
                    cost_price: cost
                })
            });

            if (!res.ok) throw new Error('Error al guardar artículo');

            this.closeNewItemModal();
            App.showToast(`Insumo guardado`, 'success');
            await this.loadData();
        } catch (e) {
            App.showToast(e.message, 'error');
        }
    }
};

window.Inventory = Inventory;
