document.addEventListener('DOMContentLoaded', () => {
    const fileInput = document.getElementById('file-input');
    const fileName = document.getElementById('file-name');
    const analyzeBtn = document.getElementById('analyze-btn');
    const loading = document.getElementById('loading');
    const loadingText = document.getElementById('loading-text');
    const results = document.getElementById('results');
    const reportContent = document.getElementById('report-content');
    const jsonContent = document.getElementById('json-content');
    const validationStatus = document.getElementById('validation-status');
    const errorMessage = document.getElementById('error-message');
    const luxPanel = document.getElementById('lux-panel');
    const luxIframe = document.getElementById('lux-iframe');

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

        // Reset UI
        errorMessage.classList.add('hidden');
        results.classList.add('hidden');
        loading.classList.remove('hidden');
        analyzeBtn.disabled = true;
        
        let loadingState = 0;
        const states = [
            "Profiling dataset...",
            "Computing statistical summary...",
            "Generating analysis report...",
            "Finalizing visualizations..."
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

            // Display Results
            results.classList.remove('hidden');
            
            // JSON
            jsonContent.textContent = JSON.stringify(data.stats, null, 2);
            
            // Validation Status
            if (data.is_valid) {
                validationStatus.textContent = '✓ 100% Grounded';
                validationStatus.className = 'status-badge valid';
            } else {
                validationStatus.textContent = `⚠ ${data.flags.length} Unverified Claims`;
                validationStatus.className = 'status-badge invalid';
            }
            
            // Render Markdown
            reportContent.innerHTML = marked.parse(data.report_validated);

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
                    modalSpec.height = 400; // scale up height to look good
                }
                
                vegaEmbed('#modal-chart-target', modalSpec, {
                    actions: { export: true, source: true, compiled: false, editor: true }
                }).catch(console.error);
            });
            
            // Render using Vega-Embed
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
