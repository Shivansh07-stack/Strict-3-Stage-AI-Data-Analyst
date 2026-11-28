document.addEventListener('DOMContentLoaded', () => {
    const fileInput = document.getElementById('file-input');
    const fileName = document.getElementById('file-name');
    const analyzeBtn = document.getElementById('analyze-btn');
    const exportPdfBtn = document.getElementById('export-pdf-btn');
    const loading = document.getElementById('loading');
    const loadingText = document.getElementById('loading-text');
    const results = document.getElementById('results');
    const kpiGrid = document.getElementById('kpi-grid');
    const reportContent = document.getElementById('report-content');
    const jsonContent = document.getElementById('json-content');
    const factsBadge = document.getElementById('facts-badge');
    const validationStatus = document.getElementById('validation-status');
    const errorMessage = document.getElementById('error-message');
    const luxPanel = document.getElementById('lux-panel');

    let lastAnalysisData = null;

    const DARK_VEGA_CONFIG = {
        background: 'transparent',
        axis: {
            labelColor: '#8b949e',
            titleColor: '#e6edf3',
            gridColor: '#21262d',
            domainColor: '#30363d',
            tickColor: '#30363d',
        },
        legend: {
            labelColor: '#e6edf3',
            titleColor: '#e6edf3',
        },
        title: { color: '#e6edf3' },
        view: { stroke: '#30363d' },
    };

    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length > 0) {
            fileName.textContent = e.target.files[0].name;
            analyzeBtn.disabled = false;
        } else {
            fileName.textContent = 'Choose a CSV file';
            analyzeBtn.disabled = true;
        }
    });

    analyzeBtn.addEventListener('click', async () => {
        const file = fileInput.files[0];
        if (!file) return;

        const formData = new FormData();
        formData.append('file', file);

        errorMessage.classList.add('hidden');
        results.classList.add('hidden');
        loading.classList.remove('hidden');
        analyzeBtn.disabled = true;
        exportPdfBtn.disabled = true;

        let loadingState = 0;
        const states = [
            'Profiling dataset & building evidence registry...',
            'Computing statistical summary & dashboard metrics...',
            'Generating evidence-backed narrative claims...',
            'Validating grounding & finalizing dashboard...'
        ];

        const interval = setInterval(() => {
            loadingState = Math.min(loadingState + 1, states.length - 1);
            loadingText.textContent = states[loadingState];
        }, 3000);

        try {
            const response = await fetch('/api/analyze', {
                method: 'POST',
                body: formData
            });

            clearInterval(interval);
            loading.classList.add('hidden');
            analyzeBtn.disabled = false;

            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.error || 'Failed to analyze file');
            }

            lastAnalysisData = data;
            results.classList.remove('hidden');
            exportPdfBtn.disabled = false;

            // KPI Strip
            renderKPIs(data);

            // JSON & Facts badge
            jsonContent.textContent = JSON.stringify(data.stats, null, 2);
            const factsCount = data.facts_count ?? (data.stats?.facts?.length || 0);
            factsBadge.textContent = `${factsCount} Verified Facts`;

            // Validation Status
            const verifiedCount = Array.isArray(data.verified_claims) ? data.verified_claims.length : 0;
            if (data.is_valid) {
                validationStatus.textContent = `✓ 100% Grounded (${verifiedCount} verified)`;
                validationStatus.className = 'status-badge valid';
            } else {
                validationStatus.textContent = `⚠ ${data.flags.length} Rejected Claim(s)`;
                validationStatus.className = 'status-badge invalid';
            }

            // Render Markdown
            reportContent.innerHTML = marked.parse(data.report_validated);

            // Render Interactive Dashboard
            renderInteractiveDashboard(data.stats);

            // Lux Widget Custom Rendering
            if (data.lux_charts && Object.keys(data.lux_charts).length > 0) {
                luxPanel.style.display = 'block';
                const tabsContainer = document.getElementById('lux-tabs');
                const gridContainer = document.getElementById('lux-charts-grid');
                tabsContainer.innerHTML = '';
                gridContainer.innerHTML = '';

                let isFirst = true;
                for (const [category, charts] of Object.entries(data.lux_charts)) {
                    if (charts.length === 0) continue;

                    const btn = document.createElement('button');
                    btn.className = `lux-tab-btn ${isFirst ? 'active' : ''}`;
                    btn.textContent = `${category} (${charts.length})`;
                    btn.onclick = () => renderLuxCategory(category, charts, btn);
                    tabsContainer.appendChild(btn);

                    if (isFirst) {
                        renderLuxCategory(category, charts, btn);
                        isFirst = false;
                    }
                }
            } else {
                luxPanel.style.display = 'none';
            }
        } catch (error) {
            clearInterval(interval);
            loading.classList.add('hidden');
            analyzeBtn.disabled = false;
            errorMessage.textContent = error.message;
            errorMessage.classList.remove('hidden');
        }
    });

    // PDF Export Handler
    exportPdfBtn.addEventListener('click', async () => {
        if (!lastAnalysisData) return;
        const originalText = exportPdfBtn.textContent;
        exportPdfBtn.disabled = true;
        exportPdfBtn.textContent = 'Exporting...';

        try {
            const response = await fetch('/api/export/pdf', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    dataset_name: lastAnalysisData.dataset_name || 'dataset.csv',
                    stats: lastAnalysisData.stats,
                    verified_claims: lastAnalysisData.verified_claims || [],
                    flags: lastAnalysisData.flags || [],
                    is_valid: lastAnalysisData.is_valid,
                    report_validated: lastAnalysisData.report_validated,
                }),
            });

            if (!response.ok) {
                const err = await response.json().catch(() => ({}));
                throw new Error(err.error || 'Failed to export PDF report');
            }

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const anchor = document.createElement('a');
            const stem = (lastAnalysisData.dataset_name || 'analysis').replace(/\.csv$/i, '');
            anchor.href = url;
            anchor.download = `${stem}_report.pdf`;
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
            window.URL.revokeObjectURL(url);
        } catch (error) {
            errorMessage.textContent = error.message;
            errorMessage.classList.remove('hidden');
        } finally {
            exportPdfBtn.disabled = false;
            exportPdfBtn.textContent = originalText;
        }
    });

    function renderKPIs(data) {
        const kpis = data.stats?.dashboard?.kpis || {};
        const shape = data.stats?.dataset_shape || {};
        const cards = [
            {
                label: 'Rows',
                value: Number(kpis.rows ?? shape.rows ?? 0).toLocaleString(),
                sub: 'Total observations',
            },
            {
                label: 'Columns',
                value: Number(kpis.columns ?? shape.columns ?? 0).toLocaleString(),
                sub: `${kpis.numeric_columns ?? 0} numeric / ${kpis.categorical_columns ?? 0} cat`,
            },
            {
                label: 'Missing Cells',
                value: `${kpis.overall_missing_percent ?? 0}%`,
                sub: `${Number(kpis.total_missing_cells ?? 0).toLocaleString()} empty cells`,
            },
            {
                label: 'Correlations',
                value: kpis.interesting_correlations ?? (data.stats?.correlations?.length || 0),
                sub: 'FDR-significant pairs',
            },
            {
                label: 'Outliers',
                value: Number(kpis.total_univariate_outliers ?? 0).toLocaleString(),
                sub: `${kpis.multivariate_outliers ?? 0} multivariate`,
            },
            {
                label: 'Evidence Facts',
                value: kpis.facts_count ?? (data.stats?.facts?.length || 0),
                sub: data.is_valid ? '100% grounded' : `${data.flags?.length || 0} flagged`,
            },
        ];

        kpiGrid.innerHTML = '';
        cards.forEach((c) => {
            const card = document.createElement('div');
            card.className = 'kpi-card';

            const lbl = document.createElement('div');
            lbl.className = 'kpi-label';
            lbl.textContent = c.label;

            const val = document.createElement('div');
            val.className = 'kpi-value';
            val.textContent = String(c.value);

            const sub = document.createElement('div');
            sub.className = 'kpi-sub';
            sub.textContent = c.sub;

            card.append(lbl, val, sub);
            kpiGrid.appendChild(card);
        });
    }

    function embedDarkVega(selector, spec) {
        const finalSpec = {
            ...spec,
            width: 'container',
            config: DARK_VEGA_CONFIG,
        };
        return vegaEmbed(selector, finalSpec, {
            actions: { export: true, source: false, compiled: false, editor: false },
        }).catch(console.error);
    }

    function setEmptyMessage(targetId, msg) {
        const el = document.getElementById(targetId);
        el.innerHTML = '';
        const div = document.createElement('div');
        div.className = 'dash-empty';
        div.textContent = msg;
        el.appendChild(div);
    }

    function populateSelect(selectEl, options, defaultVal) {
        selectEl.innerHTML = '';
        options.forEach((opt) => {
            const el = document.createElement('option');
            el.value = opt.value;
            el.textContent = opt.label;
            if (defaultVal !== undefined && opt.value === defaultVal) {
                el.selected = true;
            }
            selectEl.appendChild(el);
        });
    }

    function renderInteractiveDashboard(stats) {
        const dash = stats?.dashboard;
        const dashPanel = document.getElementById('dashboard-panel');
        if (!dash) {
            dashPanel.style.display = 'none';
            return;
        }
        dashPanel.style.display = 'flex';

        const tabButtons = document.querySelectorAll('.dash-tab-btn');
        const tabContents = document.querySelectorAll('.dash-tab-content');
        const temporalBtn = document.getElementById('temporal-tab-btn');

        if (dash.time_series && dash.time_series.points?.length > 1) {
            temporalBtn.classList.remove('hidden');
        } else {
            temporalBtn.classList.add('hidden');
        }

        function activateTab(tabName) {
            tabButtons.forEach((b) => b.classList.toggle('active', b.dataset.tab === tabName));
            tabContents.forEach((c) => c.classList.toggle('hidden', c.id !== `tab-${tabName}`));

            if (tabName === 'overview') {
                renderMissingChart(dash);
                renderColumnExplorerChart(stats, dash);
            } else if (tabName === 'correlations') {
                renderHeatmap(dash);
                renderScatterChart(stats, dash);
            } else if (tabName === 'outliers') {
                renderOutliersChart(stats, dash);
            } else if (tabName === 'temporal') {
                renderTemporalChart(dash);
            }
        }

        tabButtons.forEach((btn) => {
            btn.onclick = () => activateTab(btn.dataset.tab);
        });

        // Setup Column Explorer Select
        const allCols = Object.keys(stats.columns || {});
        const colSelect = document.getElementById('col-explorer-select');
        populateSelect(
            colSelect,
            allCols.map((c) => ({ value: c, label: c })),
            allCols[0]
        );
        colSelect.onchange = () => renderColumnExplorerChart(stats, dash);

        // Setup Scatter Controls
        const numCols = dash.numeric_columns || [];
        const xSelect = document.getElementById('scatter-x-select');
        const ySelect = document.getElementById('scatter-y-select');
        const colorSelect = document.getElementById('scatter-color-select');
        const topPair = stats.correlations?.[0];

        populateSelect(
            xSelect,
            numCols.map((c) => ({ value: c, label: c })),
            topPair ? topPair.col1 : numCols[0]
        );
        populateSelect(
            ySelect,
            numCols.map((c) => ({ value: c, label: c })),
            topPair ? topPair.col2 : (numCols[1] || numCols[0])
        );
        const colorOptions = [{ value: '', label: 'None' }].concat(
            (dash.group_columns || []).map((c) => ({ value: c, label: c }))
        );
        populateSelect(colorSelect, colorOptions, '');

        xSelect.onchange = () => renderScatterChart(stats, dash);
        ySelect.onchange = () => renderScatterChart(stats, dash);
        colorSelect.onchange = () => renderScatterChart(stats, dash);

        // Setup Temporal Controls
        if (dash.time_series) {
            const tsSelect = document.getElementById('temporal-col-select');
            populateSelect(
                tsSelect,
                (dash.time_series.numeric_columns || []).map((c) => ({ value: c, label: c })),
                dash.time_series.numeric_columns?.[0]
            );
            tsSelect.onchange = () => renderTemporalChart(dash);
        }

        activateTab('overview');
    }

    function renderMissingChart(dash) {
        const missingData = dash.missing_by_column || [];
        if (missingData.length === 0) {
            setEmptyMessage('dash-missing-chart', 'No columns available.');
            return;
        }
        embedDarkVega('#dash-missing-chart', {
            $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
            height: 270,
            data: { values: missingData.slice(0, 15) },
            mark: { type: 'bar', cornerRadiusEnd: 4 },
            encoding: {
                y: { field: 'column', type: 'nominal', sort: '-x', title: null },
                x: {
                    field: 'missing_percent',
                    type: 'quantitative',
                    title: 'Missing (%)',
                    scale: { domain: [0, 100] },
                },
                color: {
                    condition: { test: 'datum.missing_percent > 0', value: '#f85149' },
                    value: '#2ea043',
                },
                tooltip: [
                    { field: 'column', title: 'Column' },
                    { field: 'missing_count', title: 'Missing Count' },
                    { field: 'missing_percent', title: 'Missing (%)', format: '.2f' },
                ],
            },
        });
    }

    function renderColumnExplorerChart(stats, dash) {
        const col = document.getElementById('col-explorer-select').value;
        const info = stats.columns?.[col];
        const metricsStrip = document.getElementById('col-explorer-metrics');
        metricsStrip.innerHTML = '';

        if (!info) {
            setEmptyMessage('dash-col-chart', 'Select a column to inspect.');
            return;
        }

        const pills = [`dtype: ${info.dtype}`, `unique: ${info.unique_count}`];
        if (info.mean !== undefined) {
            pills.push(`mean: ${info.mean}`, `median: ${info.median}`, `std: ${info.std}`);
            if (info.is_normal !== undefined) {
                pills.push(info.is_normal ? 'normal: yes' : 'normal: no');
            }
        } else if (info.mode !== undefined) {
            pills.push(`mode: ${info.mode}`);
        }

        pills.forEach((text) => {
            const span = document.createElement('span');
            span.className = 'mini-pill';
            span.textContent = text;
            metricsStrip.appendChild(span);
        });

        const dist = dash.distributions?.[col];
        if (dist?.histogram?.length) {
            embedDarkVega('#dash-col-chart', {
                $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
                height: 240,
                data: { values: dist.histogram },
                mark: { type: 'bar', color: '#2f81f7', cornerRadiusTopLeft: 3, cornerRadiusTopRight: 3 },
                encoding: {
                    x: { field: 'bin_label', type: 'ordinal', sort: null, title: col, axis: { labelAngle: -30 } },
                    y: { field: 'count', type: 'quantitative', title: 'Count' },
                    tooltip: [
                        { field: 'bin_label', title: 'Range' },
                        { field: 'count', title: 'Count' },
                    ],
                },
            });
            return;
        }

        const catData = dash.categorical_breakdowns?.[col];
        if (catData?.length) {
            embedDarkVega('#dash-col-chart', {
                $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
                height: 240,
                data: { values: catData },
                mark: { type: 'bar', color: '#a371f7', cornerRadiusEnd: 4 },
                encoding: {
                    y: { field: 'category', type: 'nominal', sort: '-x', title: null },
                    x: { field: 'count', type: 'quantitative', title: 'Frequency' },
                    tooltip: [
                        { field: 'category', title: 'Category' },
                        { field: 'count', title: 'Count' },
                    ],
                },
            });
            return;
        }

        setEmptyMessage('dash-col-chart', 'No distribution data available for this column.');
    }

    function renderHeatmap(dash) {
        const matrix = dash.correlation_matrix || [];
        if (matrix.length === 0) {
            setEmptyMessage('dash-heatmap-chart', 'Need at least 2 numeric columns for a correlation matrix.');
            return;
        }
        embedDarkVega('#dash-heatmap-chart', {
            $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
            height: 300,
            data: { values: matrix },
            mark: 'rect',
            encoding: {
                x: { field: 'x', type: 'nominal', title: null, axis: { labelAngle: -30 } },
                y: { field: 'y', type: 'nominal', title: null },
                color: {
                    field: 'pearson_r',
                    type: 'quantitative',
                    scale: { domain: [-1, 0, 1], range: ['#f85149', '#161b22', '#2f81f7'] },
                    title: 'Pearson r',
                },
                tooltip: [
                    { field: 'x', title: 'X' },
                    { field: 'y', title: 'Y' },
                    { field: 'pearson_r', title: 'Pearson r', format: '.4f' },
                ],
            },
        });
    }

    function renderScatterChart(stats, dash) {
        const samples = dash.scatter_sample || [];
        const xCol = document.getElementById('scatter-x-select').value;
        const yCol = document.getElementById('scatter-y-select').value;
        const colorCol = document.getElementById('scatter-color-select').value;
        const pillWrap = document.getElementById('scatter-stats-pill');
        pillWrap.innerHTML = '';

        if (!samples.length || !xCol || !yCol) {
            setEmptyMessage('dash-scatter-chart', 'Need at least 2 numeric columns for scatter analysis.');
            return;
        }

        const matchedCorr = (stats.correlations || []).find(
            (c) => (c.col1 === xCol && c.col2 === yCol) || (c.col1 === yCol && c.col2 === xCol)
        );
        if (matchedCorr) {
            const p1 = document.createElement('span');
            p1.className = 'mini-pill';
            p1.textContent = `Pearson r: ${matchedCorr.pearson_r} (FDR p=${matchedCorr.pearson_p_corrected})`;
            const p2 = document.createElement('span');
            p2.className = 'mini-pill';
            p2.textContent = `Spearman r: ${matchedCorr.spearman_r}`;
            pillWrap.append(p1, p2);
        } else {
            const p = document.createElement('span');
            p.className = 'mini-pill';
            p.textContent = `Showing up to ${samples.length} sampled observations (drag to pan, scroll to zoom)`;
            pillWrap.appendChild(p);
        }

        const encoding = {
            x: { field: xCol, type: 'quantitative', scale: { zero: false } },
            y: { field: yCol, type: 'quantitative', scale: { zero: false } },
            tooltip: [
                { field: xCol, type: 'quantitative' },
                { field: yCol, type: 'quantitative' },
            ],
        };
        if (colorCol) {
            encoding.color = { field: colorCol, type: 'nominal', title: colorCol };
            encoding.tooltip.push({ field: colorCol, type: 'nominal' });
        } else {
            encoding.color = { value: '#2f81f7' };
        }

        embedDarkVega('#dash-scatter-chart', {
            $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
            height: 270,
            data: { values: samples },
            params: [{ name: 'grid', select: 'interval', bind: 'scales' }],
            mark: { type: 'circle', size: 55, opacity: 0.78 },
            encoding,
        });
    }

    function renderOutliersChart(stats, dash) {
        const outliersObj = stats.outliers || {};
        const outlierRows = Object.entries(outliersObj).map(([col, vals]) => ({
            column: col,
            count: vals.count,
            percentage: vals.percentage,
        }));

        if (outlierRows.length === 0) {
            setEmptyMessage('dash-outliers-chart', 'No univariate IQR outliers detected.');
        } else {
            embedDarkVega('#dash-outliers-chart', {
                $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
                height: 270,
                data: { values: outlierRows },
                mark: { type: 'bar', color: '#d29922', cornerRadiusEnd: 4 },
                encoding: {
                    y: { field: 'column', type: 'nominal', sort: '-x', title: null },
                    x: { field: 'percentage', type: 'quantitative', title: 'Outliers (%)' },
                    tooltip: [
                        { field: 'column', title: 'Column' },
                        { field: 'count', title: 'Outlier Count' },
                        { field: 'percentage', title: 'Outlier (%)', format: '.2f' },
                    ],
                },
            });
        }

        const tableWrap = document.getElementById('outliers-summary-table');
        tableWrap.innerHTML = '';
        const distEntries = Object.entries(dash.distributions || {});
        if (distEntries.length === 0) {
            const msg = document.createElement('div');
            msg.className = 'dash-empty';
            msg.textContent = 'No numeric columns available.';
            tableWrap.appendChild(msg);
            return;
        }

        const table = document.createElement('table');
        table.className = 'dash-table';
        const thead = document.createElement('thead');
        const headRow = document.createElement('tr');
        ['Column', 'Min', 'Q1', 'Median', 'Q3', 'Max', 'Outliers'].forEach((h) => {
            const th = document.createElement('th');
            th.textContent = h;
            headRow.appendChild(th);
        });
        thead.appendChild(headRow);
        table.appendChild(thead);

        const tbody = document.createElement('tbody');
        distEntries.forEach(([col, dist]) => {
            const b = dist.boxplot;
            const tr = document.createElement('tr');
            [
                col,
                b.min,
                b.q1,
                b.median,
                b.q3,
                b.max,
                `${b.outlier_count} (${b.outlier_percent}%)`,
            ].forEach((val) => {
                const td = document.createElement('td');
                td.textContent = String(val);
                tr.appendChild(td);
            });
            tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        tableWrap.appendChild(table);
    }

    function renderTemporalChart(dash) {
        const ts = dash.time_series;
        const metricCol = document.getElementById('temporal-col-select').value;
        if (!ts || !ts.points?.length || !metricCol) {
            setEmptyMessage('dash-temporal-chart', 'No temporal series available.');
            return;
        }
        embedDarkVega('#dash-temporal-chart', {
            $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
            height: 300,
            data: { values: ts.points },
            params: [{ name: 'grid', select: 'interval', bind: 'scales' }],
            mark: { type: 'line', point: true, color: '#2f81f7', strokeWidth: 2 },
            encoding: {
                x: { field: 'timestamp', type: 'temporal', title: ts.time_column },
                y: { field: metricCol, type: 'quantitative', title: metricCol, scale: { zero: false } },
                tooltip: [
                    { field: 'timestamp', type: 'temporal', title: ts.time_column },
                    { field: metricCol, type: 'quantitative', title: metricCol },
                ],
            },
        });
    }

    function renderLuxCategory(category, charts, btnElement) {
        document.querySelectorAll('.lux-tab-btn').forEach(btn => btn.classList.remove('active'));
        btnElement.classList.add('active');

        const gridContainer = document.getElementById('lux-charts-grid');
        gridContainer.innerHTML = '';

        charts.forEach((spec, index) => {
            const chartDiv = document.createElement('div');
            chartDiv.className = 'lux-chart-container';
            const chartId = `vega-target-${category.replace(/\s+/g, '-')}-${index}`;
            chartDiv.id = chartId;
            gridContainer.appendChild(chartDiv);

            chartDiv.addEventListener('click', () => {
                const modal = document.getElementById('chart-modal');
                modal.classList.remove('hidden');

                const modalSpec = JSON.parse(JSON.stringify(spec));
                modalSpec.width = 700;
                if (modalSpec.height) {
                    modalSpec.height = 400;
                }

                vegaEmbed('#modal-chart-target', modalSpec, {
                    actions: { export: true, source: true, compiled: false, editor: true }
                }).catch(console.error);
            });

            vegaEmbed(`#${chartId}`, spec, {
                actions: { export: true, source: false, compiled: false, editor: false }
            }).catch(console.error);
        });
    }

    // Modal Close Logic
    const modal = document.getElementById('chart-modal');
    const closeModal = document.getElementById('close-modal');

    closeModal.addEventListener('click', () => {
        modal.classList.add('hidden');
        document.getElementById('modal-chart-target').innerHTML = '';
    });

    modal.addEventListener('click', (e) => {
        if (e.target === modal) {
            modal.classList.add('hidden');
            document.getElementById('modal-chart-target').innerHTML = '';
        }
    });
});
