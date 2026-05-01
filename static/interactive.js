/**
 * Shavtzak - Interactive Scheduling UI (Multi-day + People Panel)
 */
(function () {
    'use strict';

    var availableDates = [];
    var allSlots = {};
    var selectedSlot = null;
    var selectedPerson = null;   // person-first mode
    var personAvailableSlots = []; // slots this person can fill
    var highlightedIdx = -1;
    var candidatesData = [];

    var TASK_COLUMNS = ['חמל', 'סיור', 'כיתת_כוננות', 'שג', 'מערבית'];
    var TASK_DISPLAY = {'חמל':'חמ"ל','סיור':'סיור','כיתת_כוננות':'כיתת כוננות','שג':'ש"ג','מערבית':'מערבית'};
    var HOURS = [6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,0,1,2,3,4,5];
    var LONG_TASKS = ['חמל', 'סיור', 'כיתת_כוננות'];
    var DAY_NAMES = ['ראשון','שני','שלישי','רביעי','חמישי','שישי','שבת'];

    document.addEventListener('DOMContentLoaded', function () {
        bindEvents();
        loadAllDays();
    });

    function bindEvents() {
        document.getElementById('btn-auto-fill').addEventListener('click', autoFillAll);
        document.getElementById('btn-clear').addEventListener('click', clearSchedule);
        document.getElementById('panel-close').addEventListener('click', closePanel);
        document.getElementById('modal-close').addEventListener('click', closeModal);
        document.getElementById('person-load-overlay').addEventListener('click', function (e) {
            if (e.target === this) closeModal();
        });
        document.getElementById('people-search').addEventListener('input', filterPeoplePanel);
        document.getElementById('people-available-only').addEventListener('change', filterPeoplePanel);
        document.getElementById('people-date-filter').addEventListener('change', function () {
            loadPeoplePanel();
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') {
                var overlay = document.getElementById('person-load-overlay');
                if (overlay.style.display !== 'none') closeModal();
                else if (selectedPerson) deselectPerson();
                else closePanel();
                return;
            }
            var panel = document.getElementById('candidate-panel');
            if (panel.style.display !== 'flex') return;
            var rows = document.querySelectorAll('.candidate-row.candidate-eligible');
            if (rows.length === 0) return;
            if (e.key === 'ArrowDown') { e.preventDefault(); highlightedIdx = Math.min(highlightedIdx+1, rows.length-1); updateHighlight(rows); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); highlightedIdx = Math.max(highlightedIdx-1, 0); updateHighlight(rows); }
            else if (e.key === 'Enter' && highlightedIdx >= 0) { e.preventDefault(); rows[highlightedIdx].click(); }
        });
    }

    function updateHighlight(rows) {
        for (var i = 0; i < rows.length; i++) rows[i].classList.toggle('candidate-highlighted', i === highlightedIdx);
        if (highlightedIdx >= 0 && rows[highlightedIdx]) rows[highlightedIdx].scrollIntoView({block:'nearest'});
    }

    // ---------------------------------------------------------------
    // Load all days
    // ---------------------------------------------------------------
    function loadAllDays() {
        fetch('/api/schedule')
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (!data.days || data.days.length === 0) {
                    document.getElementById('all-days-container').innerHTML =
                        '<p style="text-align:center;padding:2rem;color:#7f8c8d;">אין שבצק פעיל. לחץ על הגדרות וצור שבצק.</p>';
                    return;
                }
                availableDates = data.days;
                populateDateFilter();
                loadSlotsForAllDays();
                loadPeoplePanel();
            });
    }

    function populateDateFilter() {
        var sel = document.getElementById('people-date-filter');
        sel.innerHTML = '<option value="">כל הימים</option>';
        for (var i = 0; i < availableDates.length; i++) {
            var opt = document.createElement('option');
            opt.value = availableDates[i];
            opt.textContent = formatDateShort(availableDates[i]);
            sel.appendChild(opt);
        }
    }

    function loadSlotsForAllDays() {
        var promises = availableDates.map(function (dateStr) {
            return fetch('/api/interactive/slots?date=' + encodeURIComponent(dateStr))
                .then(function (r) { return r.json(); })
                .then(function (slots) {
                    if (!slots.error) allSlots[dateStr] = slots;
                    return {date: dateStr, slots: slots.error ? [] : slots};
                });
        });
        Promise.all(promises).then(renderAllDays);
    }

    function renderAllDays(dayResults) {
        var container = document.getElementById('all-days-container');
        container.innerHTML = '';
        for (var d = 0; d < dayResults.length; d++) {
            var dateStr = dayResults[d].date;
            var slots = dayResults[d].slots;
            var section = document.createElement('div');
            section.className = 'day-section';
            section.setAttribute('data-date', dateStr);
            var header = document.createElement('div');
            header.className = 'day-header';
            header.textContent = formatDateHebrew(dateStr);
            section.appendChild(header);
            var table = document.createElement('table');
            table.className = 'interactive-grid';
            var thead = document.createElement('thead');
            var hrow = document.createElement('tr');
            ['שעה','חמ"ל','סיור','כיתת כוננות','ש"ג','מערבית'].forEach(function (t, i) {
                var th = document.createElement('th');
                th.textContent = t;
                th.className = i === 0 ? 'col-hour' : (i >= 4 ? 'col-task-short' : 'col-task');
                hrow.appendChild(th);
            });
            thead.appendChild(hrow);
            table.appendChild(thead);
            var tbody = document.createElement('tbody');
            renderDayGrid(tbody, slots, dateStr);
            table.appendChild(tbody);
            section.appendChild(table);
            container.appendChild(section);
        }
    }

    function formatDateHebrew(ds) { var p=ds.split('-'); var d=new Date(+p[0],+p[1]-1,+p[2]); return DAY_NAMES[d.getDay()]+' - '+p[2]+'.'+p[1]+'.'+p[0]; }
    function formatDateShort(ds) { var p=ds.split('-'); var d=new Date(+p[0],+p[1]-1,+p[2]); return DAY_NAMES[d.getDay()]+' '+p[2]+'.'+p[1]; }
    function padHour(h) { return h < 10 ? '0'+h : ''+h; }

    // ---------------------------------------------------------------
    // Render day grid
    // ---------------------------------------------------------------
    function renderDayGrid(tbody, slots, dateStr) {
        var slotMap = {}, taskStarts = {};
        for (var i = 0; i < slots.length; i++) {
            var s = slots[i];
            slotMap[s.task_key+'_'+s.slot.start_hour] = s;
            if (!taskStarts[s.task_key]) taskStarts[s.task_key] = {};
            taskStarts[s.task_key][s.slot.start_hour] = s.slot.duration_hours;
        }
        var covered = {};
        for (var c = 0; c < TASK_COLUMNS.length; c++) covered[c] = {};

        for (var hi = 0; hi < HOURS.length; hi++) {
            var hour = HOURS[hi];
            var tr = document.createElement('tr');
            var htd = document.createElement('td');
            htd.className = 'hour-cell';
            htd.textContent = padHour(hour)+':00';
            tr.appendChild(htd);
            for (var ci = 0; ci < TASK_COLUMNS.length; ci++) {
                var tk = TASK_COLUMNS[ci];
                if (covered[ci][hi]) continue;
                var starts = taskStarts[tk] || {};
                if (starts[hour] !== undefined) {
                    var dur = starts[hour];
                    var td = createSlotCell(slotMap[tk+'_'+hour], tk, hour, dur, dateStr);
                    td.setAttribute('rowspan', String(dur));
                    td.classList.add(dur >= 8 ? 'long-block' : 'short-block');
                    tr.appendChild(td);
                    for (var r = 1; r < dur; r++) covered[ci][hi+r] = true;
                } else {
                    var empty = document.createElement('td');
                    empty.className = 'slot-cell slot-inactive';
                    tr.appendChild(empty);
                }
            }
            tbody.appendChild(tr);
        }
    }

    function createSlotCell(slotData, taskKey, startHour, duration, dateStr) {
        var td = document.createElement('td');
        td.className = 'slot-cell';
        td.setAttribute('data-task', taskKey);
        td.setAttribute('data-hour', startHour);
        td.setAttribute('data-date', dateStr);
        if (!slotData) { td.classList.add('slot-inactive'); return td; }

        var needed = slotData.needed, assigned = slotData.assigned_count;
        var names = slotData.assigned_names || [];
        if (assigned >= needed) td.classList.add('slot-filled');
        else if (assigned > 0) td.classList.add('slot-partial');
        else td.classList.add('slot-empty');
        td.classList.add(getTimeClass(startHour, duration));

        if (names.length > 0) {
            for (var i = 0; i < names.length; i++) {
                var span = document.createElement('span');
                span.className = 'slot-person-name';
                span.textContent = names[i];
                td.appendChild(span);
                if (i < names.length - 1) td.appendChild(document.createElement('br'));
            }
        }
        var badge = document.createElement('span');
        badge.className = 'slot-count-badge';
        badge.textContent = assigned+'/'+needed;
        td.appendChild(badge);

        td.style.cursor = 'pointer';
        td.addEventListener('click', (function (tk, dt, sh) {
            return function () {
                if (selectedPerson) {
                    // Person-first: assign selected person to this slot
                    assignPerson(selectedPerson, tk, dt, sh);
                } else {
                    // Slot-first: open candidate panel
                    selectSlot(tk, dt, sh);
                }
            };
        })(taskKey, dateStr, startHour));

        return td;
    }

    function getTimeClass(sh, dur) {
        if (dur >= 8) { if (sh>=6&&sh<12) return 'time-morning'; if (sh>=12&&sh<20) return 'time-afternoon'; return 'time-night'; }
        if (sh >= 22 || sh < 6) return 'time-short-night';
        return 'time-short-day';
    }

    // ---------------------------------------------------------------
    // People Panel
    // ---------------------------------------------------------------
    function loadPeoplePanel() {
        var dateStr = document.getElementById('people-date-filter').value;
        var url = '/api/interactive/people-by-team';
        if (dateStr) url += '?date=' + encodeURIComponent(dateStr);
        fetch(url)
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (data.error) return;
                window._peopleData = data;
                renderPeoplePanel(data);
            });
    }

    function renderPeoplePanel(teams) {
        var container = document.getElementById('people-teams-list');
        container.innerHTML = '';
        var searchVal = (document.getElementById('people-search').value || '').trim().toLowerCase();
        var availOnly = document.getElementById('people-available-only').checked;

        var teamNames = Object.keys(teams).sort();
        for (var t = 0; t < teamNames.length; t++) {
            var teamName = teamNames[t];
            var people = teams[teamName];
            var filtered = people.filter(function (p) {
                if (availOnly && !p.available) return false;
                if (searchVal && p.name.toLowerCase().indexOf(searchVal) < 0) return false;
                return true;
            });
            if (filtered.length === 0) continue;

            var teamDiv = document.createElement('div');
            teamDiv.className = 'people-team-group';
            var teamHeader = document.createElement('div');
            teamHeader.className = 'people-team-header';
            teamHeader.textContent = teamName + ' (' + filtered.length + ')';
            teamDiv.appendChild(teamHeader);

            for (var p = 0; p < filtered.length; p++) {
                var person = filtered[p];
                var pRow = document.createElement('div');
                pRow.className = 'people-person-row';
                if (!person.available) pRow.classList.add('person-unavailable');
                if (selectedPerson === person.name) pRow.classList.add('person-selected');
                pRow.setAttribute('data-person', person.name);

                var nameSpan = document.createElement('span');
                nameSpan.className = 'people-person-name';
                nameSpan.textContent = person.name;

                var statsSpan = document.createElement('span');
                statsSpan.className = 'people-person-stats';
                statsSpan.textContent = person.total_hours + 'ש | ' + person.night_count + 'ל | ' + person.assignment_count + 'מ';

                pRow.appendChild(nameSpan);
                pRow.appendChild(statsSpan);

                pRow.addEventListener('click', (function (pName) {
                    return function () { togglePersonSelection(pName); };
                })(person.name));

                teamDiv.appendChild(pRow);
            }
            container.appendChild(teamDiv);
        }
    }

    function filterPeoplePanel() {
        if (window._peopleData) renderPeoplePanel(window._peopleData);
    }

    function togglePersonSelection(personName) {
        if (selectedPerson === personName) {
            deselectPerson();
            return;
        }
        selectedPerson = personName;
        closePanel(); // close slot panel if open

        // Highlight in people panel
        document.querySelectorAll('.people-person-row').forEach(function (el) {
            el.classList.toggle('person-selected', el.getAttribute('data-person') === personName);
        });

        // Show available slots for this person across all days
        showToast('נבחר: ' + personName + ' — לחץ על משבצת לשיבוץ', 'info');
        highlightPersonSlots(personName);
    }

    function deselectPerson() {
        selectedPerson = null;
        personAvailableSlots = [];
        document.querySelectorAll('.people-person-row').forEach(function (el) {
            el.classList.remove('person-selected');
        });
        // Remove all person-available highlights
        document.querySelectorAll('.slot-cell').forEach(function (el) {
            el.classList.remove('slot-person-available');
        });
    }

    function highlightPersonSlots(personName) {
        // Clear old highlights
        document.querySelectorAll('.slot-cell.slot-person-available').forEach(function (el) {
            el.classList.remove('slot-person-available');
        });
        personAvailableSlots = [];

        // Fetch available slots for each day
        var promises = availableDates.map(function (dateStr) {
            return fetch('/api/interactive/person-slots?person=' + encodeURIComponent(personName) +
                         '&date=' + encodeURIComponent(dateStr))
                .then(function (r) { return r.json(); })
                .then(function (slots) { return Array.isArray(slots) ? slots : []; });
        });
        Promise.all(promises).then(function (results) {
            for (var d = 0; d < results.length; d++) {
                var slots = results[d];
                for (var s = 0; s < slots.length; s++) {
                    var sl = slots[s];
                    personAvailableSlots.push(sl);
                    var cell = document.querySelector(
                        '.slot-cell[data-task="'+sl.task_key+'"][data-hour="'+sl.start_hour+'"][data-date="'+sl.date+'"]');
                    if (cell) cell.classList.add('slot-person-available');
                }
            }
        });
    }

    // ---------------------------------------------------------------
    // Select Slot (slot-first mode)
    // ---------------------------------------------------------------
    function selectSlot(taskKey, dateStr, startHour) {
        selectedSlot = {taskKey:taskKey, date:dateStr, startHour:startHour};
        highlightedIdx = -1;
        document.querySelectorAll('.slot-cell.slot-selected').forEach(function (el) { el.classList.remove('slot-selected'); });
        document.querySelectorAll('.slot-cell[data-task="'+taskKey+'"][data-hour="'+startHour+'"][data-date="'+dateStr+'"]').forEach(function (el) { el.classList.add('slot-selected'); });

        var dn = TASK_DISPLAY[taskKey] || taskKey;
        var dur = LONG_TASKS.indexOf(taskKey)>=0 ? 8 : 2;
        document.getElementById('panel-title').textContent = dn+' '+padHour(startHour)+':00-'+padHour((startHour+dur)%24)+':00 | '+formatDateHebrew(dateStr);
        document.getElementById('candidates-list').innerHTML = '<div class="no-candidates">טוען מועמדים...</div>';
        openPanel();

        fetch('/api/interactive/candidates?task='+encodeURIComponent(taskKey)+'&date='+encodeURIComponent(dateStr)+'&start_hour='+startHour)
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (data && data.error) { document.getElementById('candidates-list').innerHTML = '<div class="no-candidates">'+data.error+'</div>'; return; }
                if (!Array.isArray(data)) { document.getElementById('candidates-list').innerHTML = '<div class="no-candidates">שגיאה</div>'; return; }
                candidatesData = data;
                renderCandidatePanel(data, taskKey, dateStr, startHour);
            })
            .catch(function (err) { document.getElementById('candidates-list').innerHTML = '<div class="no-candidates">שגיאה: '+err.message+'</div>'; });
    }

    function renderCandidatePanel(candidates, taskKey, dateStr, startHour) {
        var assignedDiv = document.getElementById('assigned-list');
        assignedDiv.innerHTML = '';
        var slotData = findSlotData(dateStr, taskKey, startHour);
        if (slotData && slotData.assigned_names && slotData.assigned_names.length > 0) {
            document.getElementById('panel-assigned').style.display = 'block';
            slotData.assigned_names.forEach(function (name) {
                var row = document.createElement('div'); row.className = 'assigned-row';
                var ne = document.createElement('span'); ne.className = 'assigned-name'; ne.textContent = name;
                var btn = document.createElement('button'); btn.className = 'btn-unassign'; btn.textContent = 'הסר';
                btn.addEventListener('click', function () { unassignPerson(name, taskKey, dateStr, startHour); });
                row.appendChild(ne); row.appendChild(btn);
                assignedDiv.appendChild(row);
            });
        } else { document.getElementById('panel-assigned').style.display = 'none'; }

        var listDiv = document.getElementById('candidates-list');
        listDiv.innerHTML = '';
        if (candidates.length === 0) { listDiv.innerHTML = '<div class="no-candidates">אין מועמדים</div>'; return; }

        candidates.forEach(function (c) {
            var cRow = document.createElement('div');
            cRow.className = 'candidate-row '+(c.eligible ? 'candidate-eligible' : 'candidate-disqualified');
            if (c.eligible) cRow.addEventListener('click', function () { assignPerson(c.name, taskKey, dateStr, startHour); });

            var main = document.createElement('div'); main.className = 'candidate-main';
            var nt = document.createElement('div'); nt.className = 'candidate-name-team';
            var ns = document.createElement('span'); ns.className = 'candidate-name'; ns.textContent = c.name;
            var ts = document.createElement('span'); ts.className = 'candidate-team'; ts.textContent = c.team;
            nt.appendChild(ns); nt.appendChild(ts);
            var sb = document.createElement('span'); sb.className = 'score-badge';
            if (c.eligible) { sb.textContent = c.score; sb.classList.add(c.score>=20?'score-high':c.score>=0?'score-mid':'score-low'); }
            else { sb.textContent = 'X'; sb.classList.add('score-dq'); }
            main.appendChild(nt); main.appendChild(sb);
            cRow.appendChild(main);

            if (!c.eligible && c.disqualification_reason) {
                var dq = document.createElement('div'); dq.className = 'dq-reason';
                dq.textContent = {'wrong_team':'צוות/תפקיד לא מתאים','not_available':'לא נוכח','overlap':'חפיפה','no_rest':'מנוחה לא מספיקה','long_block_overlap':'חפיפה עם משמרת ארוכה'}[c.disqualification_reason]||c.disqualification_reason;
                cRow.appendChild(dq);
            }
            if (c.eligible && c.score_breakdown) {
                var toggle = document.createElement('div'); toggle.className = 'breakdown-toggle'; toggle.textContent = 'פירוט';
                var bd = document.createElement('div'); bd.className = 'score-breakdown hidden';
                bd.innerHTML = '<div class="breakdown-item"><span>שעות:</span><span>'+c.score_breakdown.total_hours+'</span></div>'
                    +'<div class="breakdown-item"><span>לילות:</span><span>'+c.score_breakdown.night_count+'</span></div>'
                    +'<div class="breakdown-item"><span>מנוחה:</span><span>'+c.score_breakdown.rest_gap_hours+'ש</span></div>';
                toggle.addEventListener('click', function (e) { e.stopPropagation(); bd.classList.toggle('hidden'); });
                cRow.appendChild(toggle); cRow.appendChild(bd);
            }
            listDiv.appendChild(cRow);
        });
    }

    function findSlotData(dateStr, taskKey, startHour) {
        var slots = allSlots[dateStr] || [];
        for (var i = 0; i < slots.length; i++) {
            if (slots[i].task_key === taskKey && slots[i].slot.start_hour === startHour) return slots[i];
        }
        return null;
    }

    function openPanel() { var p=document.getElementById('candidate-panel'); p.style.display='flex'; p.classList.add('panel-open'); }
    function closePanel() {
        var p=document.getElementById('candidate-panel'); p.classList.remove('panel-open'); p.style.display='none';
        selectedSlot=null; highlightedIdx=-1;
        document.querySelectorAll('.slot-cell.slot-selected').forEach(function(e){e.classList.remove('slot-selected');});
    }

    // ---------------------------------------------------------------
    // Assign / Unassign
    // ---------------------------------------------------------------
    function assignPerson(person, task, dateStr, startHour) {
        fetch('/api/interactive/assign', {
            method:'POST', headers:{'Content-Type':'application/json'},
            body:JSON.stringify({person:person, task:task, date:dateStr, start_hour:startHour})
        })
        .then(function(r){return r.json();})
        .then(function(data) {
            if (data.error) { showToast(data.error,'error'); return; }
            showToast(person+' שובץ בהצלחה','success');
            refreshDay(dateStr, function () {
                loadPeoplePanel();
                if (selectedPerson) highlightPersonSlots(selectedPerson);
                else if (selectedSlot) selectSlot(task, dateStr, startHour);
            });
        })
        .catch(function(){showToast('שגיאה','error');});
    }

    function unassignPerson(person, task, dateStr, startHour) {
        fetch('/api/interactive/unassign', {
            method:'POST', headers:{'Content-Type':'application/json'},
            body:JSON.stringify({person:person, task:task, date:dateStr, start_hour:startHour})
        })
        .then(function(r){return r.json();})
        .then(function(data) {
            if (data.status==='not_found'){showToast('לא נמצא','error');return;}
            showToast(person+' הוסר','success');
            refreshDay(dateStr, function () {
                loadPeoplePanel();
                if (selectedSlot) selectSlot(task, dateStr, startHour);
            });
        })
        .catch(function(){showToast('שגיאה','error');});
    }

    function autoFillAll() {
        var btn=document.getElementById('btn-auto-fill'); btn.textContent='ממלא...'; btn.disabled=true;
        var total=0, idx=0;
        function next() {
            if (idx>=availableDates.length) {
                btn.textContent='מילוי אוטומטי'; btn.disabled=false;
                showToast('שובצו '+total+' שיבוצים','success');
                loadSlotsForAllDays(); loadPeoplePanel(); return;
            }
            fetch('/api/interactive/auto-fill',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({date:availableDates[idx++]})})
                .then(function(r){return r.json();}).then(function(d){if(d.assignments)total+=d.assignments.length;next();}).catch(next);
        }
        next();
    }

    function clearSchedule() {
        if (!confirm('לנקות את כל השיבוצים ולהתחיל מחדש?')) return;
        fetch('/api/interactive/clear',{method:'POST'})
            .then(function(r){return r.json();})
            .then(function(data) {
                if (data.error){showToast(data.error,'error');return;}
                showToast('השבצק נוקה','success');
                deselectPerson(); closePanel();
                allSlots = {};
                loadSlotsForAllDays(); loadPeoplePanel();
            });
    }

    function refreshDay(dateStr, callback) {
        fetch('/api/interactive/slots?date='+encodeURIComponent(dateStr))
            .then(function(r){return r.json();})
            .then(function(data) {
                if (!data.error) {
                    allSlots[dateStr] = data;
                    var section = document.querySelector('.day-section[data-date="'+dateStr+'"]');
                    if (section) { var tbody=section.querySelector('tbody'); tbody.innerHTML=''; renderDayGrid(tbody,data,dateStr); }
                }
                if (callback) callback();
            });
    }

    // ---------------------------------------------------------------
    // Modal / Toast
    // ---------------------------------------------------------------
    function closeModal() { var o=document.getElementById('person-load-overlay'); o.classList.add('hidden'); o.style.display='none'; }

    function showToast(msg, type) {
        var ex=document.querySelector('.toast-notification'); if(ex)ex.remove();
        var t=document.createElement('div'); t.className='toast-notification toast-'+(type||'info'); t.textContent=msg;
        document.body.appendChild(t);
        setTimeout(function(){t.classList.add('toast-visible');},10);
        setTimeout(function(){t.classList.remove('toast-visible');setTimeout(function(){t.remove();},300);},3000);
    }
})();
