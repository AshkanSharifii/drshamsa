document.addEventListener('DOMContentLoaded', function () {
    // --- Helper Functions for UI Feedback ---
    function showLoadingSpinner() {
        const overlay = document.getElementById('loading-overlay');
        if (overlay) {
            overlay.classList.add('show');
        }
    }

    function hideLoadingSpinner() {
        const overlay = document.getElementById('loading-overlay');
        if (overlay) {
            overlay.classList.remove('show');
        }
    }

    function showToast(message, type = 'info') {
        const toastContainer = document.getElementById('toast-container');
        if (!toastContainer) return;

        const toastHtml = `
            <div class="toast align-items-center text-white bg-${type} border-0" role="alert" aria-live="assertive" aria-atomic="true">
                <div class="d-flex">
                    <div class="toast-body">
                        ${message}
                    </div>
                    <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button>
                </div>
            </div>
        `;
        const toastElement = document.createElement('div');
        toastElement.innerHTML = toastHtml;
        const actualToastElement = toastElement.firstElementChild; // Get the actual element
        toastContainer.appendChild(actualToastElement); // Append it first

        // Initialize Bootstrap Toast after appending to DOM
        const bsToast = new bootstrap.Toast(actualToastElement, {
            autohide: true,
            delay: 5000 // Show for 5 seconds
        });
        bsToast.show();

        // Remove toast from DOM after it's hidden
        actualToastElement.addEventListener('hidden.bs.toast', function () {
            actualToastElement.remove();
        });
    }

    // --- Socket.IO Client Setup ---
    // Make socket globally available
    window.socket = io();
    const socket = window.socket;

    // Store chart instances globally or in a way that allows access for updates
    const chartInstances = {};

    // Function to update KPIs and re-render charts
    function updateDashboardKPIsAndGraphs(data) {
        console.log('Received KPI update:', data);

        try {
            // Update KPI values
            if (data.kpi) {
                const kpiElements = {
                    'kpi-total-revenue': data.kpi.total_revenue,
                    'kpi-net-profit': data.kpi.net_profit,
                    'kpi-roi': data.kpi.roi,
                    'kpi-roas': data.kpi.roas,
                    'kpi-unique-patients': data.kpi.unique_patients,
                    'kpi-cac': data.kpi.cac,
                    'kpi-aov': data.kpi.aov,
                    'kpi-clv': data.kpi.clv,
                    'kpi-clv-cac-ratio': data.kpi.clv_cac_ratio,
                    'kpi-clv-cac-status': data.kpi.clv_cac_status,
                    'kpi-retention-rate': data.kpi.retention_rate,
                    'kpi-conversion-rate': data.kpi.conversion_rate
                };
                for (const id in kpiElements) {
                    const element = document.getElementById(id);
                    if (element) {
                        element.innerText = kpiElements[id] || '--';
                    }
                }
            }
        } catch (e) {
            console.error('Error updating KPI values:', e);
            showToast('خطا در به‌روزرسانی شاخص‌های کلیدی عملکرد (KPI).', 'danger');
        }

        try {
            // Update insights text
            if (data.insights) {
                const insightsElement = document.getElementById('insights-text');
                if (insightsElement) {
                    insightsElement.innerText = data.insights;
                }
            }
        } catch (e) {
            console.error('Error updating insights text:', e);
            showToast('خطا در به‌روزرسانی تحلیل‌ها.', 'danger');
        }

        try {
            // Re-render charts
            if (data.graphs) {
                for (const id in data.graphs) {
                    if (data.graphs.hasOwnProperty(id)) {
                        const chartConfig = data.graphs[id];
                        const chartElementId = id === 'financial_summary' ? 'monthlyRevenueCostChart' : (id === 'channel_customer_distribution' ? 'channelCustomerDistributionChart' : `${id}_chart`);
                        const chartElement = document.getElementById(chartElementId);

                        if (chartElement) {
                            // Get and destroy existing chart instance if it exists on this canvas
                            const existingChart = Chart.getChart(chartElement);
                            if (existingChart) {
                                existingChart.destroy();
                            }
                            const ctx = chartElement.getContext('2d');
                            // Re-create chart with new data and options
                            chartInstances[chartElementId] = new Chart(ctx, chartConfig);
                        }
                    }
                }
            }
        } catch (e) {
            console.error('Error re-rendering charts:', e);
            showToast('خطا در به‌روزرسانی نمودارها.', 'danger');
        }

        try {
            // Reload DataTables if they are on the current page
            if (typeof patientsTableElement !== 'undefined' && patientsTableElement.length && patientsTableElement[0].parentNode) {
                if ($.fn.DataTable.isDataTable('#patientsTable')) {
                    try {
                        patientsTableElement.DataTable().ajax.reload(null, false); // Reload without resetting paging
                    } catch (e) {
                        console.warn('Error reloading patients table:', e);
                    }
                }
            }
            if (typeof costsTableElement !== 'undefined' && costsTableElement.length && costsTableElement[0].parentNode) {
                if ($.fn.DataTable.isDataTable('#costsTable')) {
                    try {
                        costsTableElement.DataTable().ajax.reload(null, false); // Reload without resetting paging
                    } catch (e) {
                        console.warn('Error reloading costs table:', e);
                    }
                }
            }
        } catch (e) {
            console.error('Error reloading DataTables:', e);
            showToast('خطا در به‌روزرسانی جداول.', 'danger');
        } finally {
            // Hide loading spinner after updates
            hideLoadingSpinner();
        }
    }

    // Listen for KPI updates from the server
    // Use global socket
    const socketInstance = window.socket || socket;
    socketInstance.on('kpi_update', function(data) {
        updateDashboardKPIsAndGraphs(data);
    });

    // --- No Sidebar Toggle Needed Anymore ---

    // --- Drag and Drop File Upload (Updated for AJAX and Feedback) ---
    const uploadArea = document.getElementById('upload-area');
    const fileInput = document.getElementById('file');
    const uploadForm = document.getElementById('uploadForm');
    
    // Store dropped files globally for form submission
    let droppedFiles = null;

    if (uploadArea && fileInput && uploadForm) {
        // Prevent default drag behaviors
        ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
            uploadArea.addEventListener(eventName, preventDefaults, false);
            document.body.addEventListener(eventName, preventDefaults, false);
        });

        // Add hover effect on drag
        ['dragenter', 'dragover'].forEach(eventName => {
            uploadArea.addEventListener(eventName, (e) => {
                uploadArea.classList.add('hover');
                uploadArea.style.border = '3px dashed #667eea';
                uploadArea.style.backgroundColor = 'rgba(102, 126, 234, 0.1)';
            }, false);
        });

        // Remove hover effect
        ['dragleave', 'drop'].forEach(eventName => {
            uploadArea.addEventListener(eventName, (e) => {
                uploadArea.classList.remove('hover');
                uploadArea.style.border = '';
                uploadArea.style.backgroundColor = '';
            }, false);
        });

        // Handle drop
        uploadArea.addEventListener('drop', handleDrop, false);
        
        // Click to select file
        uploadArea.addEventListener('click', () => fileInput.click());
        
        // Handle file input change
        fileInput.addEventListener('change', (e) => {
            if (e.target.files && e.target.files.length > 0) {
                droppedFiles = e.target.files;
                handleFiles(e.target.files);
            }
        });

        function preventDefaults(e) {
            e.preventDefault();
            e.stopPropagation();
        }

        function handleDrop(e) {
            e.preventDefault();
            e.stopPropagation();
            
            const dt = e.dataTransfer;
            const files = dt.files;
            
            if (files && files.length > 0) {
                // Check if it's an Excel file
                const file = files[0];
                if (!file.name.endsWith('.xlsx') && !file.name.endsWith('.xls')) {
                    showToast('لطفاً فقط فایل اکسل (.xlsx) را بارگذاری کنید.', 'danger');
                    return;
                }
                
                droppedFiles = files;
                handleFiles(files);
                
                // Create a new FileList-like object and assign to input
                // Use DataTransfer to properly set files
                const dataTransfer = new DataTransfer();
                dataTransfer.items.add(file);
                fileInput.files = dataTransfer.files;
            }
        }

        function handleFiles(files) {
            if (files && files.length > 0) {
                const fileName = files[0].name;
                const originalContent = uploadArea.innerHTML;
                
                // Update UI to show selected file
                uploadArea.innerHTML = `
                    <i class="bi bi-file-earmark-excel-fill text-success" style="font-size: 4rem;"></i>
                    <p class="mt-3 mb-2"><strong>فایل انتخاب شده:</strong></p>
                    <p class="text-primary fw-bold">${fileName}</p>
                    <p class="text-muted mt-2 small">برای ارسال، روی دکمه پردازش کلیک کنید.</p>
                    <button type="button" class="btn btn-sm btn-outline-secondary mt-2" onclick="resetUploadArea()">
                        <i class="bi bi-x-circle me-1"></i> تغییر فایل
                    </button>
                `;
                
                // Make resetUploadArea globally available
                window.resetUploadArea = function() {
                    fileInput.value = '';
                    droppedFiles = null;
                    uploadArea.innerHTML = originalContent;
                    // Re-attach click handler
                    uploadArea.addEventListener('click', () => fileInput.click());
                };
            }
        }

        // Handle form submission for file upload via AJAX
        uploadForm.addEventListener('submit', async function (e) {
            e.preventDefault(); // Prevent default form submission

            // Check for files from either input or drag-drop
            const filesToUpload = droppedFiles || fileInput.files;
            
            if (!filesToUpload || filesToUpload.length === 0) {
                showToast('لطفاً فایلی را انتخاب کنید.', 'danger');
                return;
            }

            showLoadingSpinner();
            const submitButton = uploadForm.querySelector('button[type="submit"]');
            if (submitButton) {
                submitButton.disabled = true;
                submitButton.innerHTML = `
                    <span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>
                    در حال پردازش...
                `;
            }

            const formData = new FormData();
            // Use dropped files if available, otherwise use file input
            const fileToUpload = (droppedFiles && droppedFiles[0]) || fileInput.files[0];
            formData.append('file', fileToUpload);

            try {
                const response = await fetch(uploadForm.action, {
                    method: uploadForm.method,
                    body: formData,
                });

                if (response.ok) {
                    const result = await response.json();
                    showToast(result.message || 'فایل با موفقیت بارگذاری و پردازش شد.', 'success');
                    // No redirect here, SocketIO will update the dashboard
                    // Optionally, you can still redirect if you want to force a full page refresh
                    // setTimeout(() => { window.location.href = '/analysis'; }, 1500);
                } else {
                    const errorText = await response.text(); // Get raw error text
                    showToast(`خطا در بارگذاری فایل: ${errorText}`, 'danger');
                }
            } catch (error) {
                console.error('Error during file upload:', error);
                showToast('خطا در ارتباط با سرور یا شبکه. لطفاً اتصال اینترنت خود را بررسی کنید.', 'danger');
            } finally {
                hideLoadingSpinner();
                if (submitButton) {
                    submitButton.disabled = false;
                    submitButton.innerHTML = 'پردازش و بارگذاری';
                }
            }
        });
    }

    // --- General Form Submission Feedback (for other forms) ---
    const otherForms = document.querySelectorAll('form:not(#uploadForm):not(#addRecordForm):not(#addCostForm)');
    otherForms.forEach(form => {
        form.addEventListener('submit', function (e) {
            showLoadingSpinner();
            const submitButton = form.querySelector('button[type="submit"]');
            if (submitButton) {
                submitButton.disabled = true;
                submitButton.innerHTML = `
                    <span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>
                    در حال پردازش...
                `;
            }
        });
    });

    // --- Google Sheet Import (Updated for AJAX and Feedback) ---
    const googleSheetUrlInput = document.getElementById('googleSheetUrl');
    const importFromUrlBtn = document.getElementById('importFromUrlBtn');

    if (importFromUrlBtn && googleSheetUrlInput) {
        importFromUrlBtn.addEventListener('click', async function() {
            const sheetUrl = googleSheetUrlInput.value.trim();

            if (!sheetUrl) {
                showToast('لطفاً لینک گوگل شیت را وارد کنید.', 'danger');
                return;
            }

            // Basic client-side URL validation
            if (!sheetUrl.startsWith('https://docs.google.com/spreadsheets/d/')) {
                showToast('لینک وارد شده یک لینک معتبر گوگل شیت نیست. لطفاً از فرمت صحیح استفاده کنید.', 'danger');
                return;
            }

            showLoadingSpinner();
            this.disabled = true;
            const originalButtonHtml = this.innerHTML;
            this.innerHTML = `
                <span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>
                در حال وارد کردن...
            `;

            try {
                const response = await fetch('/api/upload-from-sheet', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                    },
                    body: JSON.stringify({ sheetUrl: sheetUrl })
                });

                const result = await response.json();

                if (response.ok) {
                    showToast(result.message || 'اطلاعات گوگل شیت با موفقیت وارد شد.', 'success');
                    // No redirect here, SocketIO will update the dashboard
                    // setTimeout(() => { window.location.href = '/analysis'; }, 1500);
                } else {
                    let errorMessage = result.message || 'لینک نامعتبر است یا دسترسی به آن وجود ندارد.';
                    showToast(`خطا در وارد کردن داده از گوگل شیت: ${errorMessage}`, 'danger');
                }
            } catch (error) {
                console.error('Error importing from Google Sheet:', error);
                showToast('خطا در ارتباط با سرور یا شبکه. لطفاً اتصال اینترنت خود را بررسی کنید.', 'danger');
            } finally {
                hideLoadingSpinner();
                this.disabled = false;
                this.innerHTML = originalButtonHtml;
            }
        });
    }

    // --- Chart.js Global Defaults for Light Theme ---
    function setupChartDefaults() {
        if (!window.Chart) return;
        Chart.defaults.maintainAspectRatio = false;
        Chart.defaults.color = getComputedStyle(document.documentElement).getPropertyValue('--primary-text').trim();
        Chart.defaults.borderColor = getComputedStyle(document.documentElement).getPropertyValue('--border-color').trim();
        Chart.defaults.plugins.title.color = getComputedStyle(document.documentElement).getPropertyValue('--primary-text').trim();
        Chart.defaults.plugins.legend.labels.color = getComputedStyle(document.documentElement).getPropertyValue('--secondary-text').trim();
        Chart.defaults.scale.grid.color = getComputedStyle(document.documentElement).getPropertyValue('--border-color').trim();
        Chart.defaults.scale.ticks.color = getComputedStyle(document.documentElement).getPropertyValue('--secondary-text').trim();
    }
    
    // Setup defaults when Chart.js loads
    if (window.Chart) {
        setupChartDefaults();
    } else if (window.loadChartJS) {
        window.loadChartJS().then(setupChartDefaults);
    }

    // --- Chart Rendering (Lazy Load) ---
    // Only render charts when they become visible
    function renderInitialCharts(graphsData) {
        if (!graphsData) return;
        
        if (!window.Chart) {
            // Chart.js not loaded yet, wait for it
            if (window.loadChartJS) {
                window.loadChartJS().then(() => {
                    setupChartDefaults();
                    renderInitialCharts(graphsData);
                });
            }
            return;
        }
        
        // Use Intersection Observer to lazy load charts
        const observer = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    const chartElement = entry.target;
                    const chartId = chartElement.id;
                    
                    // Find matching chart config
                    for (const id in graphsData) {
                        const expectedId = id === 'financial_summary' ? 'monthlyRevenueCostChart' : 
                                          (id === 'channel_customer_distribution' ? 'channelCustomerDistributionChart' : `${id}_chart`);
                        if (chartId === expectedId) {
                            const chartConfig = graphsData[id];
                            const ctx = chartElement.getContext('2d');
                            if (!Chart.getChart(chartElement)) {
                                try {
                                    chartInstances[chartId] = new Chart(ctx, chartConfig);
                                } catch (error) {
                                    console.error('Error creating chart:', chartId, error);
                                }
                            }
                            observer.unobserve(chartElement);
                            break;
                        }
                    }
                }
            });
        }, { rootMargin: '50px' });
        
        // Observe all chart canvases
        const chartIds = ['monthlyRevenueCostChart', 'acquisition_channel_chart', 'cost_type_breakdown_chart', 
                         'profitable_services_chart', 'popular_services_chart', 'channelCustomerDistributionChart'];
        chartIds.forEach(id => {
            const element = document.getElementById(id);
            if (element) observer.observe(element);
        });
    }

    // Initial call to render charts if data is available
    if (typeof graphs !== 'undefined' && graphs !== null) {
        // Load Chart.js first, then render
        if (!window.Chart && window.loadChartJS) {
            window.loadChartJS().then(() => {
                setupChartDefaults();
                renderInitialCharts(graphs);
            });
        } else if (window.Chart) {
            renderInitialCharts(graphs);
        }
    }

    // --- DataTables.js Initialization (Lazy Load) ---
    function initDataTables() {
        if (!window.DataTable) {
            // DataTables not loaded yet, load it first
            if (window.loadDataTables) {
                window.loadDataTables().then(() => {
                    initDataTables();
                });
            }
            return;
        }
        
        // Patients Table - Only init when tab is visible
        const patientsTableElement = $('#patientsTable');
        if (patientsTableElement.length && !$.fn.DataTable.isDataTable('#patientsTable')) {
            patientsTableElement.DataTable({
                "ajax": {
                    "url": "/api/patients_data",
                    "dataSrc": "data"
                },
                "columns": [
                    { "data": "patient_name" },
                    { "data": "patient_national_code" },
                    { "data": "date" },
                    { "data": "total_payments" },
                    { "data": "status" },
                    { "data": "services" },
                    { "data": "description" },
                    { "data": "created_at" }
                ],
                "language": {
                    "url": "/static/js/fa.json"
                },
                "responsive": true,
                "order": [[ 7, "desc" ]],
                "deferRender": true // Defer rendering for performance
            });
        }

        // Costs Table - Only init when tab is visible
        const costsTableElement = $('#costsTable');
        if (costsTableElement.length && !$.fn.DataTable.isDataTable('#costsTable')) {
            costsTableElement.DataTable({
                "ajax": {
                    "url": "/api/costs_data",
                    "dataSrc": "data"
                },
                "columns": [
                    { "data": "category" },
                    { "data": "cost_type" },
                    { "data": "amount" },
                    { "data": "created_at" }
                ],
                "language": {
                    "url": "/static/js/fa.json"
                },
                "responsive": true,
                "order": [[ 3, "desc" ]],
                "deferRender": true // Defer rendering for performance
            });
        }
    }
    
    // Lazy load DataTables when tables tab is clicked
    document.addEventListener('click', function(e) {
        const target = e.target.closest('[data-bs-toggle="tab"]');
        if (target && (target.id === 'all-patients-tab' || target.id === 'all-costs-tab')) {
            // Small delay to ensure tab is shown
            setTimeout(() => {
                initDataTables();
            }, 100);
        }
    });
    
    // Also initialize DataTables if already on those tabs
    const activeTab = document.querySelector('.nav-link.active');
    if (activeTab && (activeTab.id === 'all-patients-tab' || activeTab.id === 'all-costs-tab')) {
        setTimeout(() => {
            initDataTables();
        }, 500);
    }

    // --- Modal Form Handling (Add Patient/Cost) ---
    const addRecordModal = new bootstrap.Modal(document.getElementById('addRecordModal'));
    const addCostModal = new bootstrap.Modal(document.getElementById('addCostModal'));

    // Load form content into modal when opened
    document.getElementById('addRecordModal').addEventListener('show.bs.modal', function (event) {
        const modalBody = this.querySelector('.modal-body');
        fetch('/add-record') // Fetch the partial template
            .then(response => response.text())
            .then(html => {
                modalBody.innerHTML = html;
                // Initialize Persian Date Picker
                $('.persian-date-picker').persianDatepicker({
                    format: 'YYYY/MM/DD',
                    autoClose: true,
                    initialValueType: 'persian',
                    onSelect: function (unix) {
                        const selectedDate = new persianDate(unix).format('YYYY/MM/DD');
                        $(this.el).val(selectedDate);
                    }
                });
                // Populate acquisition channels dropdown
                populateAcquisitionChannelsDropdown();
                // Attach submit listener to the newly loaded form
                const form = modalBody.querySelector('#addRecordForm');
                if (form) {
                    form.addEventListener('submit', async function (e) {
                        e.preventDefault();
                        showLoadingSpinner();
                        const formData = new FormData(form);
                        try {
                            const response = await fetch(form.action, {
                                method: 'POST',
                                body: formData
                            });
                            const result = await response.json();
                            if (response.ok) {
                                showToast(result.message, 'success');
                                addRecordModal.hide(); // Close modal on success
                                // DataTables and KPIs will be updated via SocketIO
                            } else {
                                showToast(result.message || 'خطا در ثبت بیمار جدید.', 'danger');
                            }
                        } catch (error) {
                            console.error('Error submitting add record form:', error);
                            showToast('خطا در ارتباط با سرور.', 'danger');
                        } finally {
                            hideLoadingSpinner();
                        }
                    });
                }
            })
            .catch(error => {
                console.error('Error loading add record form:', error);
                modalBody.innerHTML = '<p class="text-danger">خطا در بارگذاری فرم.</p>';
            });
    });

    // Function to populate acquisition channels dropdown
    async function populateAcquisitionChannelsDropdown() {
        const selectElement = document.getElementById('acquisition_channel_id');
        if (!selectElement) return;

        try {
            const response = await fetch('/api/channels');
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            const channels = await response.json();
            
            // Clear existing options except the default one
            selectElement.innerHTML = '<option value="">انتخاب کنید...</option>';

            channels.forEach(channel => {
                const option = document.createElement('option');
                option.value = channel.id;
                option.innerText = channel.name;
                selectElement.appendChild(option);
            });
        } catch (error) {
            console.error('Error fetching acquisition channels:', error);
            showToast('خطا در بارگذاری کانال‌های جذب.', 'danger');
        }
    }

    document.getElementById('addCostModal').addEventListener('show.bs.modal', function (event) {
        const modalBody = this.querySelector('.modal-body');
        fetch('/add-cost') // Fetch the partial template
            .then(response => response.text())
            .then(html => {
                console.log('Fetched add_cost HTML:', html); // Debugging line
                modalBody.innerHTML = html;

                const costTypeSelect = modalBody.querySelector('#cost_type');
                const relatedChannelGroup = modalBody.querySelector('#related-channel-group');
                const relatedChannelSelect = modalBody.querySelector('#related_channel_id');

                // Function to toggle channel dropdown visibility and populate it
                const toggleChannelDropdown = async () => {
                    const selectedCostType = costTypeSelect.value;
                    // Define which cost types should show the channel dropdown
                    const marketingCostTypes = ['Sell-out', 'Sell-in', 'تبلیغات', 'Marketing']; // Add other relevant types

                    if (marketingCostTypes.includes(selectedCostType)) {
                        relatedChannelGroup.style.display = 'block';
                        // Populate the dropdown if it's not already populated or needs refresh
                        // Channels are now pre-rendered by Jinja2
                    } else {
                        relatedChannelGroup.style.display = 'none';
                        relatedChannelSelect.value = ''; // Reset selected value when hidden
                    }
                };

                // Initial call to set visibility based on default selected value
                toggleChannelDropdown();

                // Listen for changes on the cost type select
                costTypeSelect.addEventListener('change', toggleChannelDropdown);

                // Attach submit listener to the newly loaded form
                const form = modalBody.querySelector('#addCostForm');
                if (form) {
                    form.addEventListener('submit', async function (e) {
                        e.preventDefault();
                        showLoadingSpinner();
                        const formData = new FormData(form);
                        try {
                            const response = await fetch(form.action, {
                                method: 'POST',
                                body: formData
                            });
                            const result = await response.json();
                            if (response.ok) {
                                showToast(result.message, 'success');
                                addCostModal.hide(); // Close modal on success
                                // DataTables and KPIs will be updated via SocketIO
                            } else {
                                showToast(result.message || 'خطا در ثبت هزینه جدید.', 'danger');
                            }
                        } catch (error) {
                            console.error('Error submitting add cost form:', error);
                            showToast('خطا در ارتباط با سرور.', 'danger');
                        } finally {
                            hideLoadingSpinner();
                        }
                    });
                }
            })
            .catch(error => {
                console.error('Error loading add cost form:', error);
                modalBody.innerHTML = '<p class="text-danger">خطا در بارگذاری فرم.</p>';
            });
    });

    

    // Initial call to hide spinner in case of page load without explicit action
    hideLoadingSpinner();
});

function confirmDelete() {
    if (confirm('آیا مطمئن هستید که می‌خواهید تمام داده‌ها به جز اطلاعات کاربری را حذف کنید؟ این عمل قابل بازگشت نیست.')) {
        document.getElementById('deleteDataForm').submit();
    }
}

// Socket.IO is already initialized in the first DOMContentLoaded handler above
// No need to initialize again here

// Global chart instances
var monthlyRevenueCostChart;
var acquisitionChannelChart;
var costTypeBreakdownChart;
var profitableServicesChart;
var popularServicesChart;
var channelCustomerDistributionChart;

function initializeCharts(graphsData) {
    // Ensure Chart.js is loaded
    if (!window.Chart) {
        if (window.loadChartJS) {
            window.loadChartJS().then(() => {
                initializeCharts(graphsData);
            });
        }
        return;
    }
    
    // Helper function to safely destroy and create chart
    function createOrUpdateChart(canvasId, chartConfig, globalVarName) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return null;
        
        // Destroy existing chart if it exists
        const existingChart = Chart.getChart(canvas);
        if (existingChart) {
            existingChart.destroy();
        }
        
        // Create new chart
        try {
            return new Chart(canvas, chartConfig);
        } catch (error) {
            console.error('Error creating chart for', canvasId, ':', error);
            return null;
        }
    }

    // Monthly Revenue and Cost Chart
    if (graphsData.financial_summary) {
        monthlyRevenueCostChart = createOrUpdateChart('monthlyRevenueCostChart', {
            type: graphsData.financial_summary.type,
            data: graphsData.financial_summary.data,
            options: graphsData.financial_summary.options
        }, 'monthlyRevenueCostChart');
    }

    // Acquisition Channel Chart
    if (graphsData.acquisition_channel) {
        acquisitionChannelChart = createOrUpdateChart('acquisition_channel_chart', {
            type: graphsData.acquisition_channel.type,
            data: graphsData.acquisition_channel.data,
            options: graphsData.acquisition_channel.options
        }, 'acquisitionChannelChart');
    }

    // Cost Type Breakdown Chart
    if (graphsData.cost_type_breakdown) {
        costTypeBreakdownChart = createOrUpdateChart('cost_type_breakdown_chart', {
            type: graphsData.cost_type_breakdown.type,
            data: graphsData.cost_type_breakdown.data,
            options: graphsData.cost_type_breakdown.options
        }, 'costTypeBreakdownChart');
    }

    // Profitable Services Chart
    if (graphsData.profitable_services) {
        profitableServicesChart = createOrUpdateChart('profitable_services_chart', {
            type: graphsData.profitable_services.type,
            data: graphsData.profitable_services.data,
            options: graphsData.profitable_services.options
        }, 'profitableServicesChart');
    }

    // Popular Services Chart
    if (graphsData.popular_services) {
        popularServicesChart = createOrUpdateChart('popular_services_chart', {
            type: graphsData.popular_services.type,
            data: graphsData.popular_services.data,
            options: graphsData.popular_services.options
        }, 'popularServicesChart');
    }

    // Channel Customer Distribution Chart
    if (graphsData.channel_customer_distribution) {
        channelCustomerDistributionChart = createOrUpdateChart('channelCustomerDistributionChart', {
            type: graphsData.channel_customer_distribution.type,
            data: graphsData.channel_customer_distribution.data,
            options: graphsData.channel_customer_distribution.options
        }, 'channelCustomerDistributionChart');
    }
}

function updateKpiText(kpiData) {
    document.getElementById('kpi-total-revenue').innerText = kpiData.total_revenue || '--';
    document.getElementById('kpi-net-profit').innerText = kpiData.net_profit || '--';
    document.getElementById('kpi-roi').innerText = kpiData.roi || '--';
    document.getElementById('kpi-unique-patients').innerText = kpiData.unique_patients || '--';
    
    // Financial KPIs
    document.getElementById('kpi-aov').innerText = kpiData.aov || '--';
    document.getElementById('kpi-roas').innerText = kpiData.roas || '--';
    document.getElementById('kpi-cac').innerText = kpiData.cac || '--';

    // Marketing KPIs
    document.getElementById('kpi-clv-cac-ratio').innerText = kpiData.clv_cac_ratio || '--';
    document.getElementById('kpi-clv-cac-status').innerText = kpiData.clv_cac_status || '';
    document.getElementById('kpi-retention-rate').innerText = kpiData.retention_rate || '--';
    document.getElementById('kpi-conversion-rate').innerText = kpiData.conversion_rate || '--';

    // Update channel marketing KPIs table
    var channelKpisTableBody = document.getElementById('channel-kpis-table-body');
    if (channelKpisTableBody) {
        channelKpisTableBody.innerHTML = ''; // Clear existing rows
        if (kpiData.channel_marketing_kpis) {
            for (const channelName in kpiData.channel_marketing_kpis) {
                const channel = kpiData.channel_marketing_kpis[channelName];
                var row = `
                    <tr>
                        <td>${channel.channel_name || 'نامشخص'}</td>
                        <td>${channel.total_customers || '--'}</td>
                        <td>${channel.total_revenue || '--'}</td>
                        <td>${channel.cac || '--'}</td>
                        <td>${channel.cpo || '--'}</td>
                        <td>${channel.roi || '--'}</td>
                        <td>${channel.roas || '--'}</td>
                        <td>${channel.cr || '--'}</td>
                        <td>${channel.clv || '--'}</td>
                        <td>${channel.aov || '--'}</td>
                    </tr>
                `;
                channelKpisTableBody.insertAdjacentHTML('beforeend', row);
            }
        } else {
            channelKpisTableBody.innerHTML = '<tr><td colspan="10" class="text-center">داده‌ای برای تحلیل کانال‌ها وجود ندارد.</td></tr>';
        }
    }
}

document.addEventListener('DOMContentLoaded', function() {
    // Initial chart rendering and KPI text update using data from Flask
    var initialGraphs = typeof graphs !== 'undefined' ? graphs : {};
    var initialKpi = typeof kpi !== 'undefined' ? kpi : {};
    var initialInsights = typeof insights !== 'undefined' ? insights : '';
    var initialRecentPatients = typeof recent_patients !== 'undefined' ? recent_patients : [];

    initializeCharts(initialGraphs);
    updateKpiText(initialKpi);
    document.querySelector('.card-text').innerText = initialInsights; // Update executive summary
    
    // Manually update recent patients table on initial load
    var recentPatientsTableBody = document.querySelector('#services table tbody');
    if (recentPatientsTableBody) {
        recentPatientsTableBody.innerHTML = ''; // Clear existing rows
        if (initialRecentPatients && initialRecentPatients.length > 0) {
            initialRecentPatients.forEach(function(patient) {
                var row = `
                    <tr>
                        <td>${patient.patient_name || '--'}</td>
                        <td>${patient.patient_national_code || '--'}</td>
                        <td>${patient.date ? (patient.date.split('T')[0] || '--') : '--'}</td>
                        <td>${patient.total_payments || '--'}</td>
                        <td><span class="badge bg-success">${patient.status || '--'}</span></td>
                    </tr>
                `;
                recentPatientsTableBody.insertAdjacentHTML('beforeend', row);
            });
        } else {
            recentPatientsTableBody.innerHTML = '<tr><td colspan="5" class="text-center">هیچ بیمار جدیدی برای نمایش وجود ندارد.</td></tr>';
        }
    }


    // SocketIO listener for KPI updates
    // Use global socket if available, otherwise create new one
    const socketInstance = window.socket || io();
    socketInstance.on('kpi_update', function(data) {
        initializeCharts(data.graphs);
        updateKpiText(data.kpi);
        document.querySelector('.card-text').innerText = data.insights; // Update executive summary
    });

    // DataTables initialization - only if not already initialized
    // Note: DataTables are initialized in the first DOMContentLoaded handler above
    // This section is only for updating with URL parameters if needed
    const currentParams = window.location.search;
    
    // Only update/reload tables if they exist and have URL parameters
    if (currentParams) {
        // Reload patients table with new parameters if it exists
        if ($.fn.DataTable.isDataTable('#patientsTable')) {
            try {
                const table = $('#patientsTable').DataTable();
                // Update AJAX URL with new parameters
                table.ajax.url('/api/patients_data' + currentParams).load();
            } catch (e) {
                console.warn('Error updating patients table:', e);
            }
        }
        
        // Reload costs table with new parameters if it exists
        if ($.fn.DataTable.isDataTable('#costsTable')) {
            try {
                const table = $('#costsTable').DataTable();
                // Update AJAX URL with new parameters
                table.ajax.url('/api/costs_data' + currentParams).load();
            } catch (e) {
                console.warn('Error updating costs table:', e);
            }
        }
    }

    // Metric Search Functionality
    const metricSearchInput = document.getElementById('metricSearch');
    metricSearchInput.addEventListener('keyup', function() {
        const searchTerm = metricSearchInput.value.toLowerCase();
        document.querySelectorAll('.card').forEach(card => {
            const cardText = card.innerText.toLowerCase();
            if (cardText.includes(searchTerm)) {
                card.style.display = '';
            } else {
                card.style.display = 'none';
            }
        });
        document.querySelectorAll('.nav-item').forEach(navItem => {
            const navText = navItem.innerText.toLowerCase();
            if (navText.includes(searchTerm)) {
                navItem.style.display = '';
            } else {
                navItem.style.display = 'none';
            }
        });
    });
});