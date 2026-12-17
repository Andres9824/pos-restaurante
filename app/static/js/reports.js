// Reports.js - Dashboard de Estadísticas y Exportación para PizzaPOS Pro

const Reports = {
    rangeType: 'today',
    customStart: null,   // AAAA-MM-DD (fecha exacta o inicio del rango)
    customEnd: null,     // AAAA-MM-DD (fin del rango)
    customMonth: null,   // AAAA-MM (consolidado mensual)
    isSingleDay: true,
    chartTimeline: null,
    chartPayment: null,
    chartChannels: null,
    chartSizes: null,

    async init() {
        await this.loadData();
    },

    async refresh() {
        await this.loadData();
    },

    setRange(range, load = true) {
        this.rangeType = range;
        if (range !== 'custom') {
            this.customStart = this.customEnd = this.customMonth = null;
        }
        document.querySelectorAll('[data-report-range]').forEach(b => {
            if (b.getAttribute('data-report-range') === range) {
                b.className = 'px-3.5 py-1.5 rounded-xl text-xs font-black bg-amber-500 text-stone-950 shadow-xs transition-all';
            } else {
                b.className = 'px-3.5 py-1.5 rounded-xl text-xs font-bold text-stone-600 hover:text-stone-900 transition-all';
            }
        });
        if (load) this.loadData();
    },

    // Parámetros del periodo seleccionado (rápido, fecha exacta / rango o mes)
    _periodQuery() {
        const params = new URLSearchParams({ range_type: this.rangeType });
        if (this.customMonth) params.set('month', this.customMonth);
        else if (this.customStart) {
            params.set('start', this.customStart);
            params.set('end', this.customEnd || this.customStart);
        }
        return params.toString();
    },

    applyCustomRange() {
        const start = document.getElementById('reportStartDate')?.value;
        const end = document.getElementById('reportEndDate')?.value;
        if (!start && !end) {
            App.showToast('Elige al menos la fecha «Desde»', 'warning');
            return;
        }
        this.setRange('custom', false);
        this.customStart = start || end;
        this.customEnd = end || start;
        this.loadData();
    },

    viewMonth() {
        const month = document.getElementById('reportMonthInput')?.value;
        if (!month) {
            App.showToast('Elige un mes', 'warning');
            return;
        }
        this.setRange('custom', false);
        this.customMonth = month;
        this.loadData();
    },

    downloadMonthlyExcel() {
        const month = document.getElementById('reportMonthInput')?.value;
        if (!month) {
            App.showToast('Elige el mes del reporte consolidado', 'warning');
            document.getElementById('reportMonthInput')?.focus();
            return;
        }
        App.showToast('Generando reporte consolidado del mes...', 'info');
        window.location.href = `/api/reports/export-excel?month=${encodeURIComponent(month)}`;
    },

    async loadData() {
        try {
            const res = await fetch(`/api/reports/dashboard?${this._periodQuery()}`);
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'No se pudo cargar el reporte');
            this.isSingleDay = !!data.is_single_day;
            const labelEl = document.getElementById('reportRangeLabel');
            if (labelEl) labelEl.innerText = data.range_label || '';

            // Valores por defecto de los selectores de fecha
            const monthInput = document.getElementById('reportMonthInput');
            if (monthInput && !monthInput.value) monthInput.value = new Date().toISOString().slice(0, 7);

            this.renderKPIs(data.kpis);
            this.renderInsights(data.insights, data.kpis);
            this.renderCharts(data);
            this.renderPizzaSizes(data.pizza_sizes || []);
            if (window.lucide) lucide.createIcons();
        } catch (err) {
            console.error('Error cargando reportes:', err);
            App.showToast(err.message || 'Error cargando reportes', 'error');
        }
    },

    renderKPIs(kpis) {
        const curr = App.getCurrency();
        document.getElementById('kpiTotalSales').innerText = `${curr}${kpis.total_sales.toFixed(2)}`;
        document.getElementById('kpiTotalOrders').innerText = kpis.total_orders;
        document.getElementById('kpiAvgTicket').innerText = `${curr}${kpis.avg_ticket.toFixed(2)}`;
        document.getElementById('kpiTotalPizzas').innerText = `${kpis.total_pizzas} unids`;
    },

    renderInsights(insights, kpis) {
        const curr = App.getCurrency();
        const peakEl = document.getElementById('insightPeakHour');
        const chanEl = document.getElementById('insightTopChannel');
        const pizzaEl = document.getElementById('insightTopPizza');

        // 1. Ritmo de Ventas (Hora Pico vs Mejor Día)
        if (peakEl) {
            if (this.isSingleDay) {
                if (insights && insights.peak_hour && insights.peak_hour.amount > 0) {
                    peakEl.innerHTML = `Pico a las <span class="text-amber-700 font-mono font-black">${insights.peak_hour.hour}</span> (${curr}${insights.peak_hour.amount.toFixed(2)} • ${insights.peak_hour.orders} órdenes)`;
                } else {
                    peakEl.innerText = 'Sin pico de demanda registrado hoy';
                }
            } else {
                if (insights && insights.best_day && insights.best_day.amount > 0) {
                    peakEl.innerHTML = `Mejor día: <span class="text-amber-700 font-mono font-black">${insights.best_day.date}</span> (${curr}${insights.best_day.amount.toFixed(2)})`;
                } else {
                    peakEl.innerText = 'Sin historial suficiente';
                }
            }
        }

        // 2. Canal Predominante
        if (chanEl) {
            if (insights && insights.top_channel && insights.top_channel.total_amount > 0) {
                chanEl.innerHTML = `<span class="text-blue-700 font-black">${insights.top_channel.label}</span> (${insights.top_channel.percentage}% de ingresos)`;
            } else {
                chanEl.innerText = 'Sin pedidos suficientes';
            }
        }

        // 3. Pizza Estrella
        if (pizzaEl) {
            if (insights && insights.top_pizza && insights.top_pizza.qty > 0) {
                pizzaEl.innerHTML = `<span class="text-orange-700 font-black truncate">${insights.top_pizza.name}</span> (${insights.top_pizza.qty} unids)`;
            } else {
                pizzaEl.innerText = 'Sin pizzas preparadas en este rango';
            }
        }
    },

    renderCharts(data) {
        const curr = App.getCurrency();

        // 1. Gráfico Dinámico: Ritmo de Ventas por Hora (Hoy) vs Evolución Diaria (7D/Mes/Todo)
        this.renderTimelineChart(data);

        // 2. Canales de Atención (Donut + Tarjetas de Desglose)
        this.renderChannels(data);

        // 3. Leaderboard Top 5 Pizzas Más Solicitadas
        this.renderTopPizzasLeaderboard(data.top_pizzas, data.kpis.total_pizzas);

        // 4. Métodos de Pago & Cuadre
        this.renderPaymentMethods(data);
    },

    renderTimelineChart(data) {
        const curr = App.getCurrency();
        const canvas = document.getElementById('chartSalesTimeline');
        if (!canvas) return;
        const ctx = canvas.getContext('2d');
        if (this.chartTimeline) this.chartTimeline.destroy();

        const titleEl = document.getElementById('timelineChartTitle');
        const subEl = document.getElementById('timelineChartSubtitle');
        const badgeEl = document.getElementById('timelineChartBadge');

        const commonTooltipOptions = {
            backgroundColor: '#0c0a09',
            titleColor: '#f59e0b',
            bodyColor: '#ffffff',
            borderColor: '#292524',
            borderWidth: 1,
            padding: 10,
            cornerRadius: 12,
            boxPadding: 4,
            titleFont: { size: 11, weight: 'bold' },
            bodyFont: { size: 11, weight: 'bold' }
        };

        if (this.isSingleDay) {
            // Modo de un solo día: Curva y barras de demanda por hora
            if (titleEl) titleEl.innerHTML = '<span class="w-2.5 h-2.5 rounded-full bg-amber-500 animate-pulse"></span> Ritmo de Ventas por Hora';
            if (subEl) subEl.innerText = 'Actividad operativa e ingresos desglosados en el día';
            if (badgeEl) badgeEl.innerText = `Horas Pico • ${data.range_label || 'Hoy'}`;

            const hourData = data.sales_by_hour || [];
            const labels = hourData.map(h => h.sale_hour);
            const values = hourData.map(h => Number(h.total_amount || 0));
            const orders = hourData.map(h => Number(h.order_count || 0));

            // Degradado estilizado para las barras
            const gradient = ctx.createLinearGradient(0, 0, 0, 260);
            gradient.addColorStop(0, '#f59e0b'); // amber-500
            gradient.addColorStop(1, '#ea580c'); // orange-600

            this.chartTimeline = new Chart(ctx, {
                type: 'bar',
                data: {
                    labels: labels.length ? labels : ['12:00', '13:00', '19:00', '20:00', '21:00'],
                    datasets: [{
                        label: 'Ventas por Hora',
                        data: values.length ? values : [0, 0, 0, 0, 0],
                        backgroundColor: gradient,
                        hoverBackgroundColor: '#d97706',
                        borderRadius: 8,
                        borderSkipped: false,
                        barPercentage: 0.7,
                        categoryPercentage: 0.8
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    layout: { padding: { top: 10, right: 10, bottom: 5, left: 5 } },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            ...commonTooltipOptions,
                            callbacks: {
                                label: function(context) {
                                    const val = Number(context.parsed.y || 0);
                                    const idx = context.dataIndex;
                                    const ordCount = orders[idx] || 0;
                                    return ` Ventas: ${curr}${val.toFixed(2)} (${ordCount} ${ordCount === 1 ? 'pedido' : 'pedidos'})`;
                                }
                            }
                        }
                    },
                    scales: {
                        y: {
                            beginAtZero: true,
                            suggestedMax: 10, // evita ejes con etiquetas repetidas ($1, $1, $0...) cuando no hay ventas
                            grid: { color: '#f5f5f4', drawBorder: false },
                            ticks: {
                                precision: 0,
                                font: { size: 10, weight: '600' },
                                color: '#78716c',
                                callback: (v) => curr + Number(v).toFixed(0)
                            }
                        },
                        x: {
                            grid: { display: false, drawBorder: false },
                            ticks: { font: { size: 10, weight: '600' }, color: '#78716c' }
                        }
                    }
                }
            });

        } else {
            // Modo "7 Días / Mes / Todo": Gráfico de línea suave de evolución diaria
            if (titleEl) titleEl.innerHTML = '<span class="w-2.5 h-2.5 rounded-full bg-amber-500"></span> Evolución Diaria de Ventas';
            if (subEl) subEl.innerText = 'Tendencia acumulada en el período seleccionado';
            if (badgeEl) badgeEl.innerText = data.range_label || 'Periodo';

            const dateData = data.sales_by_date || [];
            const labels = dateData.map(d => d.sale_date);
            const values = dateData.map(d => Number(d.total_amount || 0));

            const gradient = ctx.createLinearGradient(0, 0, 0, 260);
            gradient.addColorStop(0, 'rgba(245, 158, 11, 0.35)');
            gradient.addColorStop(1, 'rgba(245, 158, 11, 0.00)');

            this.chartTimeline = new Chart(ctx, {
                type: 'line',
                data: {
                    labels: labels.length ? labels : ['Sin ventas registradas'],
                    datasets: [{
                        label: 'Ventas Diarias',
                        data: values.length ? values : [0],
                        borderColor: '#d97706',
                        backgroundColor: gradient,
                        borderWidth: 2.5,
                        fill: true,
                        tension: 0.35,
                        pointBackgroundColor: '#b45309',
                        pointBorderColor: '#ffffff',
                        pointBorderWidth: 2,
                        pointRadius: 4.5,
                        pointHoverRadius: 7
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    layout: { padding: { top: 10, right: 10, bottom: 5, left: 5 } },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            ...commonTooltipOptions,
                            callbacks: {
                                label: function(context) {
                                    const val = Number(context.parsed.y || 0);
                                    return ` Ventas: ${curr}${val.toFixed(2)}`;
                                }
                            }
                        }
                    },
                    scales: {
                        y: {
                            beginAtZero: true,
                            suggestedMax: 10, // evita ejes con etiquetas repetidas ($1, $1, $0...) cuando no hay ventas
                            grid: { color: '#f5f5f4', drawBorder: false },
                            ticks: {
                                precision: 0,
                                font: { size: 10, weight: '600' },
                                color: '#78716c',
                                callback: (v) => curr + Number(v).toFixed(0)
                            }
                        },
                        x: {
                            grid: { display: false, drawBorder: false },
                            ticks: { font: { size: 10, weight: '600' }, color: '#78716c' }
                        }
                    }
                }
            });
        }
    },

    renderChannels(data) {
        const curr = App.getCurrency();
        const canvas = document.getElementById('chartOrderChannels');
        const container = document.getElementById('channelsDetailList');
        if (!canvas || !container) return;

        if (this.chartChannels) this.chartChannels.destroy();
        const ctx = canvas.getContext('2d');

        const channels = data.sales_by_type_detail || [];
        const totalSales = Number(data.kpis.total_sales || 0);

        const colorMap = {
            'DELIVERY': '#8b5cf6', // morado vibrante
            'LOCAL': '#f59e0b',    // ámbar cálido
            'TAKEOUT': '#10b981'   // verde esmeralda
        };
        const defaultColors = ['#8b5cf6', '#f59e0b', '#10b981'];

        const labels = channels.map(c => c.label);
        const values = channels.map(c => Number(c.total_amount || 0));
        const bgColors = channels.map((c, i) => colorMap[c.order_type] || defaultColors[i % defaultColors.length]);

        this.chartChannels = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: labels.length ? labels : ['Sin ventas'],
                datasets: [{
                    data: values.length && values.some(v => v > 0) ? values : [1],
                    backgroundColor: values.some(v => v > 0) ? bgColors : ['#e7e5e4'],
                    borderWidth: 2.5,
                    borderColor: '#ffffff'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '72%',
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: '#0c0a09',
                        titleColor: '#f59e0b',
                        bodyColor: '#ffffff',
                        borderColor: '#292524',
                        borderWidth: 1,
                        padding: 9,
                        cornerRadius: 10,
                        callbacks: {
                            label: function(context) {
                                const val = Number(context.raw || 0);
                                return ` ${context.label}: ${curr}${val.toFixed(2)}`;
                            }
                        }
                    }
                }
            }
        });

        // Renderizar las 3 tarjetas de desglose de canales
        if (channels.length === 0) {
            container.innerHTML = `
                <div class="text-center py-4 text-stone-400 text-xs font-bold">
                    No hay pedidos registrados en este rango
                </div>
            `;
            return;
        }

        container.innerHTML = channels.map(c => {
            const color = colorMap[c.order_type] || '#78716c';
            const icon = c.order_type === 'DELIVERY' ? 'bike' : (c.order_type === 'LOCAL' ? 'utensils' : 'shopping-bag');
            return `
                <div class="p-2.5 rounded-2xl border border-stone-100 bg-stone-50/60 hover:bg-stone-50 transition flex items-center justify-between gap-3">
                    <div class="flex items-center gap-2.5 min-w-0">
                        <div class="w-8 h-8 rounded-xl flex items-center justify-center flex-shrink-0 text-white shadow-2xs" style="background-color: ${color}">
                            <i data-lucide="${icon}" class="w-4 h-4"></i>
                        </div>
                        <div class="truncate">
                            <span class="font-extrabold text-stone-900 text-xs block leading-tight truncate">${c.label}</span>
                            <span class="text-[10.5px] text-stone-400 font-semibold block">${c.order_count} ${c.order_count === 1 ? 'orden' : 'órdenes'}</span>
                        </div>
                    </div>
                    <div class="text-right flex-shrink-0">
                        <span class="font-mono font-black text-xs text-stone-900 block leading-tight">${curr}${c.total_amount.toFixed(2)}</span>
                        <span class="text-[10.5px] font-extrabold font-mono text-stone-500">${c.percentage}%</span>
                    </div>
                </div>
            `;
        }).join('');
    },

    renderTopPizzasLeaderboard(topPizzas, totalPizzas) {
        const curr = App.getCurrency();
        const container = document.getElementById('topPizzasLeaderboard');
        if (!container) return;

        if (!topPizzas || topPizzas.length === 0) {
            container.innerHTML = `
                <div class="text-center py-8 text-stone-400 text-xs font-bold space-y-1">
                    <i data-lucide="pizza" class="w-8 h-8 mx-auto text-stone-300"></i>
                    <p>No se han horneado pizzas en este periodo</p>
                </div>
            `;
            return;
        }

        const maxQty = Math.max(...topPizzas.map(p => Number(p.total_qty || 0)), 1);
        const medals = ['🥇', '🥈', '🥉', '4.', '5.'];
        const badgeClasses = [
            'bg-amber-100 text-amber-900 border border-amber-300 font-black',
            'bg-stone-200 text-stone-800 border border-stone-300 font-black',
            'bg-orange-100 text-orange-900 border border-orange-300 font-black',
            'bg-stone-100 text-stone-600 border border-stone-200 font-bold',
            'bg-stone-100 text-stone-600 border border-stone-200 font-bold'
        ];

        container.innerHTML = topPizzas.map((p, index) => {
            const qty = Number(p.total_qty || 0);
            const revenue = Number(p.total_revenue || 0);
            const percentWidth = Math.min(100, Math.max(10, Math.round((qty / maxQty) * 100)));
            const medal = medals[index] || `${index + 1}.`;
            const badgeClass = badgeClasses[index] || 'bg-stone-100 text-stone-600';

            return `
                <div class="p-2.5 rounded-2xl bg-stone-50/70 hover:bg-stone-50 border border-stone-100 transition space-y-1.5">
                    <div class="flex items-center justify-between gap-2">
                        <div class="flex items-center gap-2 min-w-0">
                            <span class="w-6 h-6 rounded-lg text-xs flex items-center justify-center flex-shrink-0 ${badgeClass}">${medal}</span>
                            <span class="font-extrabold text-stone-900 text-xs truncate" title="${p.product_name}">${p.product_name}</span>
                        </div>
                        <div class="flex items-center gap-3 flex-shrink-0 text-right">
                            <span class="text-[11px] font-extrabold text-stone-600 font-mono bg-white px-2 py-0.5 rounded-md border border-stone-200">${qty} unids</span>
                            <span class="font-mono font-black text-xs text-stone-900">${curr}${revenue.toFixed(2)}</span>
                        </div>
                    </div>
                    <!-- Barra de progreso relativa -->
                    <div class="w-full bg-stone-200/80 rounded-full h-1.5 overflow-hidden">
                        <div class="bg-gradient-to-r from-amber-500 to-orange-500 h-full rounded-full transition-all duration-500" style="width: ${percentWidth}%"></div>
                    </div>
                </div>
            `;
        }).join('');
    },

    renderPaymentMethods(data) {
        const curr = App.getCurrency();
        const canvas = document.getElementById('chartPaymentMethods');
        const container = document.getElementById('paymentMethodsDetailList');
        if (!canvas || !container) return;

        if (this.chartPayment) this.chartPayment.destroy();
        const ctx = canvas.getContext('2d');

        const payments = data.sales_by_payment || [];
        const totalSales = Number(data.kpis.total_sales || 0);

        const colorMap = {
            'EFECTIVO': '#10b981',      // esmeralda
            'TARJETA': '#3b82f6',       // azul
            'TRANSFERENCIA': '#8b5cf6', // morado
            'MIXTO': '#f59e0b'          // ámbar
        };
        const defaultColors = ['#10b981', '#3b82f6', '#8b5cf6', '#f59e0b', '#ec4899'];

        const labels = payments.map(p => p.payment_method);
        const values = payments.map(p => Number(p.total_amount || 0));
        const bgColors = payments.map((p, i) => colorMap[p.payment_method] || defaultColors[i % defaultColors.length]);

        this.chartPayment = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: labels.length ? labels : ['Sin cobros'],
                datasets: [{
                    data: values.length && values.some(v => v > 0) ? values : [1],
                    backgroundColor: values.some(v => v > 0) ? bgColors : ['#e7e5e4'],
                    borderWidth: 2.5,
                    borderColor: '#ffffff'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '70%',
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: '#0c0a09',
                        titleColor: '#f59e0b',
                        bodyColor: '#ffffff',
                        borderColor: '#292524',
                        borderWidth: 1,
                        padding: 9,
                        cornerRadius: 10,
                        callbacks: {
                            label: function(context) {
                                const val = Number(context.raw || 0);
                                return ` ${context.label}: ${curr}${val.toFixed(2)}`;
                            }
                        }
                    }
                }
            }
        });

        // Detalle en tarjetas compactas
        if (payments.length === 0) {
            container.innerHTML = `
                <div class="text-center py-4 text-stone-400 text-xs font-bold">
                    Sin cobros registrados en este rango
                </div>
            `;
            return;
        }

        container.innerHTML = payments.map(p => {
            const amt = Number(p.total_amount || 0);
            const pct = totalSales > 0 ? ((amt / totalSales) * 100).toFixed(1) : 0.0;
            const color = colorMap[p.payment_method] || '#78716c';

            return `
                <div class="p-2.5 rounded-2xl bg-stone-50/70 border border-stone-100 flex items-center justify-between gap-2">
                    <div class="flex items-center gap-2 min-w-0">
                        <span class="w-3 h-3 rounded-full flex-shrink-0 shadow-2xs" style="background-color: ${color}"></span>
                        <div class="truncate">
                            <span class="font-extrabold text-xs text-stone-900 block leading-tight">${p.payment_method}</span>
                            <span class="text-[10px] text-stone-400 font-semibold block">${p.order_count} ${p.order_count === 1 ? 'comprobante' : 'comprobantes'}</span>
                        </div>
                    </div>
                    <div class="text-right flex-shrink-0">
                        <span class="font-mono font-black text-xs text-stone-900 block leading-tight">${curr}${amt.toFixed(2)}</span>
                        <span class="text-[10.5px] font-extrabold font-mono text-stone-500">${pct}%</span>
                    </div>
                </div>
            `;
        }).join('');
    },

    renderPizzaSizes(sizes) {
        const canvas = document.getElementById('chartPizzaSizes');
        const list = document.getElementById('pizzaSizesDetailList');
        const badge = document.getElementById('pizzaSizesTotalBadge');
        if (!canvas || !list) return;
        if (this.chartSizes) this.chartSizes.destroy();

        const total = sizes.reduce((s, x) => s + x.total_qty, 0);
        const boxes = sizes.reduce((s, x) => s + x.takeaway_qty, 0);
        if (badge) badge.innerText = `${total} pizzas • ${boxes} en caja`;

        const shortLabel = (s) => s.replace(/\s*\(.*\)/, '');
        this.chartSizes = new Chart(canvas.getContext('2d'), {
            type: 'bar',
            data: {
                labels: sizes.map(s => s.size),
                datasets: [
                    { label: 'Llevar + Delivery (cajas)', data: sizes.map(s => s.takeaway_qty), backgroundColor: '#d97706', borderRadius: 6, maxBarThickness: 46 },
                    { label: 'Salón', data: sizes.map(s => s.local_qty), backgroundColor: '#fcd34d', borderRadius: 6, maxBarThickness: 46 }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'bottom', labels: { boxWidth: 12, font: { size: 11, weight: '600' } } },
                    tooltip: { backgroundColor: '#0c0a09', titleColor: '#f59e0b', bodyColor: '#ffffff', padding: 9, cornerRadius: 10 }
                },
                scales: {
                    x: { stacked: true, grid: { display: false }, ticks: { font: { size: 11, weight: '700' }, color: '#57534e' } },
                    y: { stacked: true, beginAtZero: true, suggestedMax: 5, ticks: { precision: 0, font: { size: 10 }, color: '#78716c' }, grid: { color: '#f5f5f4' } }
                }
            }
        });

        list.innerHTML = sizes.map(s => `
            <div class="p-3 rounded-2xl bg-amber-50/60 border border-amber-100">
                <span class="text-[10.5px] font-black uppercase tracking-wide text-amber-800 block">${shortLabel(s.size)}</span>
                <span class="text-xl font-black font-mono text-stone-900 block leading-tight">${s.total_qty}</span>
                <span class="text-[10.5px] font-bold text-stone-500 block">${s.takeaway_qty} en caja • ${s.local_qty} salón</span>
            </div>
        `).join('');
    },

    downloadExcel() {
        App.showToast('Generando archivo Excel (.xlsx)...', 'info');
        window.location.href = `/api/reports/export-excel?${this._periodQuery()}`;
    }
};

window.Reports = Reports;
