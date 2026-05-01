/**
 * Shavtzak - Client-side interactions
 *
 * Handles:
 * - Drag-and-drop file upload (CSV + YAML)
 * - Generate schedule form submission
 * - Warning section toggle
 * - Person name navigation
 * - HTML attendance upload
 * - Previous schedule import
 * - Incremental generation
 * - Status polling
 */

document.addEventListener('DOMContentLoaded', function () {

    // ---------------------------------------------------------------
    // Drag-and-drop upload zones
    // ---------------------------------------------------------------
    var dropZones = document.querySelectorAll('.drop-zone');

    dropZones.forEach(function (zone) {
        var fileInput = zone.querySelector('.drop-zone-input');
        var statusEl = zone.querySelector('.drop-zone-status');
        var uploadUrl = zone.dataset.uploadUrl;

        // Click to open file picker
        zone.addEventListener('click', function () {
            if (fileInput) fileInput.click();
        });

        // File selected via picker
        if (fileInput) {
            fileInput.addEventListener('change', function () {
                if (fileInput.files.length > 0) {
                    uploadFile(fileInput.files[0], uploadUrl, zone, statusEl);
                }
            });
        }

        // Drag events
        zone.addEventListener('dragover', function (e) {
            e.preventDefault();
            zone.classList.add('drag-over');
        });

        zone.addEventListener('dragleave', function () {
            zone.classList.remove('drag-over');
        });

        zone.addEventListener('drop', function (e) {
            e.preventDefault();
            zone.classList.remove('drag-over');
            if (e.dataTransfer.files.length > 0) {
                uploadFile(e.dataTransfer.files[0], uploadUrl, zone, statusEl);
            }
        });
    });

    /**
     * Upload a file to the given URL via fetch.
     */
    function uploadFile(file, url, zone, statusEl) {
        var formData = new FormData();
        formData.append('file', file);

        if (statusEl) statusEl.textContent = 'מעלה...';

        fetch(url, {
            method: 'POST',
            body: formData,
        })
        .then(function (response) { return response.json(); })
        .then(function (data) {
            if (data.status === 'ok') {
                zone.classList.add('uploaded');
                if (statusEl) statusEl.textContent = file.name + ' - הועלה בהצלחה';
            } else {
                if (statusEl) statusEl.textContent = 'שגיאה: ' + (data.error || 'unknown');
            }
        })
        .catch(function (err) {
            if (statusEl) statusEl.textContent = 'שגיאה בהעלאה';
            console.error('Upload error:', err);
        });
    }

    // ---------------------------------------------------------------
    // Generate form: also submit via regular form POST
    // (the form action handles CSV + redirect)
    // ---------------------------------------------------------------
    var generateForm = document.getElementById('generate-form');
    if (generateForm) {
        generateForm.addEventListener('submit', function (e) {
            var btn = document.getElementById('btn-generate');
            if (btn) {
                btn.textContent = 'מייצר שבצק...';
                btn.disabled = true;
            }
        });
    }

    // ---------------------------------------------------------------
    // Warning section toggle
    // ---------------------------------------------------------------
    var warningToggle = document.getElementById('warning-toggle');
    if (warningToggle) {
        warningToggle.addEventListener('click', function () {
            var warningList = document.getElementById('warning-list');
            var toggleIcon = document.getElementById('toggle-icon');
            if (warningList) {
                var isHidden = warningList.classList.toggle('hidden');
                if (toggleIcon) {
                    toggleIcon.innerHTML = isHidden ? '&#9654;' : '&#9660;';
                }
            }
        });
    }

    // ---------------------------------------------------------------
    // Person name links -> dashboard navigation
    // (handled by regular <a> href, but adding hover effect)
    // ---------------------------------------------------------------
    var personLinks = document.querySelectorAll('.person-link');
    personLinks.forEach(function (link) {
        // The href is already set in the template, no JS needed
        // But we can add a visual indicator
        link.title = 'לחץ לדשבורד של ' + link.textContent.trim();
    });

    // ---------------------------------------------------------------
    // HTML Attendance Upload
    // ---------------------------------------------------------------
    var btnUploadHtml = document.getElementById('btn-upload-html');
    if (btnUploadHtml) {
        btnUploadHtml.addEventListener('click', function () {
            var fileInput = document.getElementById('html-files');
            if (!fileInput || fileInput.files.length === 0) {
                showResult('html-upload-result', 'לא נבחרו קבצים', 'error');
                return;
            }

            // Build company configs from input rows
            var companyConfigs = {};
            var rows = document.querySelectorAll('.company-config-row');
            rows.forEach(function (row) {
                var nameInput = row.querySelector('.company-name-input');
                var cutoffInput = row.querySelector('.company-cutoff-input');
                if (nameInput && cutoffInput && nameInput.value.trim()) {
                    companyConfigs[nameInput.value.trim()] = {
                        available_until: cutoffInput.value.trim() || null
                    };
                }
            });

            var formData = new FormData();
            for (var i = 0; i < fileInput.files.length; i++) {
                formData.append('files', fileInput.files[i]);
            }
            formData.append('company_configs', JSON.stringify(companyConfigs));

            btnUploadHtml.textContent = 'מעלה...';
            btnUploadHtml.disabled = true;

            fetch('/upload/html-attendance', {
                method: 'POST',
                body: formData,
            })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                btnUploadHtml.textContent = 'העלה נוכחות HTML';
                btnUploadHtml.disabled = false;

                if (data.status === 'ok') {
                    showResult('html-upload-result',
                        'נטענו ' + data.people_count + ' אנשים מ-' +
                        data.files_parsed.length + ' קבצים', 'success');
                    refreshStatus();
                } else {
                    showResult('html-upload-result', data.error || 'שגיאה', 'error');
                }
            })
            .catch(function (err) {
                btnUploadHtml.textContent = 'העלה נוכחות HTML';
                btnUploadHtml.disabled = false;
                showResult('html-upload-result', 'שגיאה בהעלאה', 'error');
                console.error(err);
            });
        });
    }

    // Add company config row
    var btnAddCompany = document.getElementById('btn-add-company');
    if (btnAddCompany) {
        btnAddCompany.addEventListener('click', function () {
            var list = document.getElementById('company-config-list');
            var row = document.createElement('div');
            row.className = 'company-config-row';
            row.innerHTML =
                '<input type="text" class="company-name-input" placeholder="שם פלגה (למשל: פלגה א)">' +
                '<input type="text" class="company-cutoff-input" placeholder="זמין עד (למשל: 12:00)">' +
                '<button type="button" class="btn btn-small btn-remove-company" title="הסר">&times;</button>';
            list.appendChild(row);

            // Bind remove button
            row.querySelector('.btn-remove-company').addEventListener('click', function () {
                row.remove();
            });

            // Show remove button on the first row if there are now multiple
            updateRemoveButtons();
        });
    }

    function updateRemoveButtons() {
        var rows = document.querySelectorAll('.company-config-row');
        rows.forEach(function (row, idx) {
            var btn = row.querySelector('.btn-remove-company');
            if (btn) {
                btn.style.visibility = rows.length > 1 ? 'visible' : 'hidden';
            }
        });
    }

    // ---------------------------------------------------------------
    // Import Previous Schedule
    // ---------------------------------------------------------------
    var btnImport = document.getElementById('btn-import-schedule');
    if (btnImport) {
        btnImport.addEventListener('click', function () {
            var fileInput = document.getElementById('prev-schedule-file');
            if (!fileInput || !fileInput.files[0]) {
                showResult('import-result', 'לא נבחר קובץ', 'error');
                return;
            }

            var formData = new FormData();
            formData.append('file', fileInput.files[0]);

            btnImport.textContent = 'מייבא...';
            btnImport.disabled = true;

            fetch('/upload/previous-schedule', {
                method: 'POST',
                body: formData,
            })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                btnImport.textContent = 'ייבא שבצק';
                btnImport.disabled = false;

                if (data.status === 'ok') {
                    var msg = 'יובאו ' + data.days + ' ימים, ' +
                              data.assignments + ' שיבוצים';
                    if (data.last_date) {
                        msg += '. תאריך אחרון: ' + data.last_date;
                    }
                    showResult('import-result', msg, 'success');
                    refreshStatus();

                    // Auto-fill the target date input
                    if (data.last_date) {
                        var lastDate = new Date(data.last_date);
                        lastDate.setDate(lastDate.getDate() + 1);
                        var nextStr = lastDate.toISOString().split('T')[0];
                        var dateInput = document.getElementById('target-date');
                        if (dateInput) dateInput.value = nextStr;
                    }
                } else {
                    showResult('import-result', data.error || 'שגיאה', 'error');
                }
            })
            .catch(function (err) {
                btnImport.textContent = 'ייבא שבצק';
                btnImport.disabled = false;
                showResult('import-result', 'שגיאה בייבוא', 'error');
                console.error(err);
            });
        });
    }

    // ---------------------------------------------------------------
    // Generate Incremental (next day)
    // ---------------------------------------------------------------
    var btnIncremental = document.getElementById('btn-generate-incremental');
    if (btnIncremental) {
        btnIncremental.addEventListener('click', function () {
            var dateInput = document.getElementById('target-date');
            var targetDate = dateInput ? dateInput.value : '';

            var body = {};
            if (targetDate) {
                body.target_date = targetDate;
            }

            btnIncremental.textContent = 'מייצר...';
            btnIncremental.disabled = true;

            fetch('/generate/incremental', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                btnIncremental.textContent = 'צור שבצק ליום הבא';
                btnIncremental.disabled = false;

                if (data.status === 'ok') {
                    var msg = 'נוצר שבצק ליום ' + data.target_date +
                              '. ' + data.new_day_assignments + ' שיבוצים חדשים' +
                              ', ' + data.warnings_count + ' אזהרות';
                    showResult('incremental-result', msg, 'success');
                    refreshStatus();
                    // Enable interactive mode button
                    enableInteractiveButton();
                    // Reload page to show the full schedule
                    setTimeout(function () {
                        window.location.reload();
                    }, 1500);
                } else {
                    showResult('incremental-result', data.error || 'שגיאה', 'error');
                }
            })
            .catch(function (err) {
                btnIncremental.textContent = 'צור שבצק ליום הבא';
                btnIncremental.disabled = false;
                showResult('incremental-result', 'שגיאה ביצירה', 'error');
                console.error(err);
            });
        });
    }

    // ---------------------------------------------------------------
    // Status Polling
    // ---------------------------------------------------------------
    function refreshStatus() {
        fetch('/api/status')
            .then(function (r) { return r.json(); })
            .then(function (data) {
                var section = document.getElementById('status-section');
                if (section) section.style.display = '';

                // People status
                var peopleVal = document.getElementById('status-people-val');
                if (peopleVal) {
                    if (data.people_loaded) {
                        var src = data.people_source === 'html' ? 'HTML' :
                                  data.people_source === 'csv' ? 'CSV' : '';
                        peopleVal.textContent = data.people_count + ' (' + src + ')';
                        peopleVal.classList.add('status-ok');
                        peopleVal.classList.remove('status-missing');
                    } else {
                        peopleVal.textContent = 'לא נטענו';
                        peopleVal.classList.add('status-missing');
                        peopleVal.classList.remove('status-ok');
                    }
                }

                // Base schedule status
                var baseVal = document.getElementById('status-base-val');
                if (baseVal) {
                    if (data.base_schedule_loaded) {
                        baseVal.textContent = data.base_days + ' ימים, ' +
                                              data.base_assignments + ' שיבוצים';
                        baseVal.classList.add('status-ok');
                        baseVal.classList.remove('status-missing');
                    } else {
                        baseVal.textContent = 'לא נטען';
                        baseVal.classList.add('status-missing');
                        baseVal.classList.remove('status-ok');
                    }
                }

                // Current schedule status
                var schedVal = document.getElementById('status-schedule-val');
                if (schedVal) {
                    if (data.current_schedule_loaded) {
                        schedVal.textContent = data.current_days + ' ימים';
                        schedVal.classList.add('status-ok');
                        schedVal.classList.remove('status-missing');
                    } else {
                        schedVal.textContent = 'לא נוצר';
                        schedVal.classList.add('status-missing');
                        schedVal.classList.remove('status-ok');
                    }
                }

                // Enable/disable incremental button
                var btnInc = document.getElementById('btn-generate-incremental');
                if (btnInc) {
                    btnInc.disabled = !(data.people_loaded &&
                                       data.base_schedule_loaded);
                }

                // Set next date if available
                if (data.next_date) {
                    var dateInput = document.getElementById('target-date');
                    if (dateInput && !dateInput.value) {
                        dateInput.value = data.next_date;
                    }
                }

                // Interactive mode
                if (data.interactive_ready || data.current_schedule_loaded) {
                    enableInteractiveButton();
                }
            })
            .catch(function (err) {
                console.error('Status fetch error:', err);
            });
    }

    function enableInteractiveButton() {
        var btn = document.getElementById('btn-interactive-mode');
        if (btn) {
            btn.style.pointerEvents = '';
            btn.style.opacity = '';
        }
        var hint = document.getElementById('interactive-hint');
        if (hint) {
            hint.textContent = 'לחץ כדי לערוך שיבוצים ידנית';
        }
    }

    function showResult(elementId, message, type) {
        var el = document.getElementById(elementId);
        if (!el) return;
        el.style.display = '';
        el.textContent = message;
        el.className = 'upload-result upload-result-' + (type || 'info');
    }

    // Initial status refresh
    refreshStatus();
});
