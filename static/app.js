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
            "Stage 1: Computing Statistics...",
            "Stage 2: LLM Drafting Narrative...",
            "Stage 3: Grounding Validator..."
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
            
        } catch (error) {
            clearInterval(interval);
            loading.classList.add('hidden');
            analyzeBtn.disabled = false;
            errorMessage.textContent = error.message;
            errorMessage.classList.remove('hidden');
        }
    });
});
