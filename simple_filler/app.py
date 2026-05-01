"""
Simple Filler UI - minimal Flask app for slot-by-slot schedule filling.
Run: python simple_filler/app.py
"""

import os
import sys

from flask import Flask, jsonify, render_template_string, request, send_file

# Add parent dir to path so we can import filler_engine
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from simple_filler.filler_engine import (
    assign_person,
    get_available_people,
    get_next_empty_slot,
    get_schedule_summary,
    load_constraints,
    load_people,
    load_schedule,
    undo_last_assignment,
)

EXCEL_PATH = "/Users/ofek_cubic_mac/Projects/shavtzak/shavtzak_working_copy.xlsx"
CSV_PATH = "/Users/ofek_cubic_mac/Projects/shavtzak/uploads/attendance.csv"
YAML_PATH = "/Users/ofek_cubic_mac/Projects/shavtzak/config/requirements.yaml"

app = Flask(__name__)

# State
schedule = None
people = None
constraints = None
assignment_log = []
skipped_slots = set()

# Issue #6: More distinct task colors
TASK_COLORS = {
    "חמל": "#D6EAF8",
    "סיור": "#AED6F1",
    "כיתת כוננות": "#85C1E9",
    "שג": "#D7BDE2",
    "מערבית": "#C39BD3",
}

# Issue #6: Shift duration text
TASK_DURATION_TEXT = {
    "חמל": "8 שעות",
    "סיור": "8 שעות",
    "כיתת כוננות": "8 שעות",
    "שג": "2 שעות",
    "מערבית": "2 שעות",
}


def reload_state():
    global schedule, people, constraints
    schedule = load_schedule(EXCEL_PATH)
    people = load_people(CSV_PATH)
    constraints = load_constraints(YAML_PATH)


def _slot_key(slot):
    """Unique key for a slot to track skips."""
    return f"{slot['date']}|{slot['hour']}|{slot['task']}"


def _get_current_slot():
    """Get the next empty slot, skipping any in skipped_slots."""
    seen = set()
    temp_schedule = schedule
    while True:
        slot = get_next_empty_slot(temp_schedule)
        if slot is None:
            return None
        key = _slot_key(slot)
        if key not in skipped_slots:
            return slot
        if key in seen:
            return None
        seen.add(key)
        # Mark this slot temporarily to move past it
        # Actually we need to iterate differently - just scan all slots
        break

    # Fallback: scan all slots manually
    for day in schedule["days"]:
        for slot in day["slots"]:
            if not slot["is_filled"]:
                key = f"{day['date']}|{slot['hour']}|{slot['task']}"
                if key not in skipped_slots:
                    result = dict(slot)
                    result["day_label"] = day["label"]
                    result["date"] = day["date"]
                    return result
    return None


def _time_range(slot):
    """Get human-readable time range for a slot."""
    hour = slot["hour"]
    h = int(hour.split(":")[0])
    if slot["block_type"] == "long_8h":
        end_h = (h + 8) % 24
    else:
        end_h = (h + 2) % 24
    return f"{hour}-{end_h:02d}:00"


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html dir="rtl" lang="he">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>שבצק - מילוי משמרות</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: system-ui, -apple-system, sans-serif; font-size: 16px;
       background: #f5f5f5; color: #333; padding: 16px; }

.slot-header {
    background: #D6EAF8; border-radius: 12px; padding: 20px;
    text-align: center; margin-bottom: 16px; font-size: 20px; font-weight: bold;
    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
}
.slot-header .sub { font-size: 14px; font-weight: normal; margin-top: 4px; color: #555; }
.slot-header .duration { font-size: 13px; font-weight: normal; color: #666; }

.controls { display: flex; gap: 8px; margin-bottom: 16px; justify-content: center; flex-wrap: wrap; }
.controls button {
    height: 48px; min-width: 120px; border: none; border-radius: 8px;
    font-size: 16px; font-weight: bold; cursor: pointer;
    transition: transform 0.1s;
}
.controls button:active { transform: scale(0.97); }
.btn-skip { background: #FFF3CD; color: #856404; }
.btn-undo { background: #F8D7DA; color: #721C24; }
.btn-export { background: #D4EDDA; color: #155724; }
.btn-unskip { background: #E3F2FD; color: #1565C0; }
.shortcut-hint { font-size: 13px; font-weight: normal; display: block; margin-top: 2px; color: #555; background: #f0f0f0; padding: 2px 6px; border-radius: 4px; }

.people-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
    gap: 10px; margin-bottom: 16px;
}
.card {
    background: #fff; border-radius: 12px; padding: 16px; text-align: center;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1); transition: box-shadow 0.15s, transform 0.1s, background 0.15s;
    position: relative;
}
.card.available { cursor: pointer; }
.card.available:hover { box-shadow: 0 4px 12px rgba(0,0,0,0.15); transform: translateY(-2px); }
.card.suggested { border: 3px solid #4CAF50; background: #e8f5e9; }
.card.assigning { background: #fff9c4 !important; }

/* FIX 1: Distinct unavailability styles per reason */
.card.unavail-overlap { opacity: 0.5; cursor: not-allowed; background: #ffebee; border: 2px solid #ef9a9a; }
.card.unavail-rest { opacity: 0.5; cursor: not-allowed; background: #fff3e0; border: 2px solid #ffcc80; }
.card.unavail-absent { opacity: 0.35; cursor: not-allowed; background: #f5f5f5; border: 2px solid #bdbdbd; }
.card.unavail-ineligible { opacity: 0.45; cursor: not-allowed; background: #fffde7; border: 2px solid #fff176; }
.card.unavail-other { opacity: 0.4; cursor: not-allowed; }

/* Issue #7: Fairness color coding */
.card.fairness-low { background: #fff; }
.card.fairness-mid { background: #fffde7; }
.card.fairness-high { background: #fff3e0; }
.card.suggested.fairness-low { background: #e8f5e9; }
.card.suggested.fairness-mid { background: #e8f5e9; }
.card.suggested.fairness-high { background: #e8f5e9; }

.card .name { font-size: 18px; font-weight: bold; }
.card .team { font-size: 13px; color: #777; margin-top: 2px; }
/* Issue #7: Larger task count badges */
.card .badge {
    position: absolute; top: 6px; left: 6px; background: #2196F3; color: #fff;
    border-radius: 50%; width: 30px; height: 30px; font-size: 14px;
    display: flex; align-items: center; justify-content: center;
}
.card .rec-badge {
    position: absolute; top: 6px; right: 6px; background: #4CAF50; color: #fff;
    border-radius: 4px; padding: 2px 6px; font-size: 11px;
}
/* Issue #10: Larger reason text */
.card .reason { font-size: 13px; color: #999; margin-top: 4px; }

.bottom { display: flex; gap: 16px; flex-wrap: wrap; }
.log-section { flex: 1; min-width: 250px; background: #fff; border-radius: 12px;
               padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); max-height: 300px; overflow-y: auto; }
.log-section h3 { margin-bottom: 8px; }
.log-item { padding: 4px 0; border-bottom: 1px solid #eee; font-size: 14px; }

.stats-section { min-width: 250px; background: #fff; border-radius: 12px;
                 padding: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
.stats-section h3 { margin-bottom: 8px; }
.progress-bar { background: #e0e0e0; border-radius: 8px; height: 24px; overflow: hidden; margin: 8px 0; }
.progress-fill { height: 100%; background: linear-gradient(90deg, #4CAF50, #8BC34A);
                 transition: width 0.3s; border-radius: 8px; }
.stat-line { font-size: 14px; margin: 4px 0; }

.done-msg { text-align: center; padding: 40px; font-size: 24px; color: #4CAF50; }
.loading { text-align: center; padding: 40px; color: #999; }
.keyboard-hint { text-align: center; font-size: 12px; color: #999; margin-bottom: 8px; }

/* Issue #2: Processing state */
#app.processing { pointer-events: none; opacity: 0.7; }

/* FIX 2: Sticky mini progress bar */
#sticky-progress { position: fixed; bottom: 0; left: 0; right: 0; background: white; border-top: 1px solid #ddd; padding: 4px 16px; z-index: 100; font-size: 12px; display: flex; align-items: center; gap: 12px; }
#sticky-progress .mini-bar { flex: 1; height: 4px; background: #e0e0e0; border-radius: 2px; overflow: hidden; }
#sticky-progress .mini-bar-fill { height: 100%; background: #4CAF50; transition: width 0.3s; border-radius: 2px; }
#sticky-progress .mini-text { white-space: nowrap; color: #555; }

/* FIX 5: Secondary export button */
.btn-export-secondary { background: #fff !important; color: #555 !important; border: 1px solid #bbb !important; }
.btn-export-secondary:hover { background: #f5f5f5 !important; }

/* FIX 10: Toast notification */
.toast { position: fixed; top: 20px; left: 50%; transform: translateX(-50%); background: #4CAF50; color: #fff; padding: 12px 24px; border-radius: 8px; font-size: 16px; z-index: 200; box-shadow: 0 4px 12px rgba(0,0,0,0.2); transition: opacity 0.5s; }
.toast.fade-out { opacity: 0; }
</style>
</head>
<body>

<div id="app">
    <div class="loading">טוען...</div>
</div>

<script>
const API = '';
// Issue #2: Double-click protection
let isProcessing = false;

async function fetchJSON(url, opts) {
    const r = await fetch(API + url, opts);
    return r.json();
}

async function refresh(forceSlot) {
    let url = '/api/current-slot';
    if (forceSlot) url += '?force_slot=' + encodeURIComponent(forceSlot);
    const data = await fetchJSON(url);
    // Issue #4: Fetch log from server
    const logData = await fetchJSON('/api/log');
    data._serverLog = logData.log || [];
    // Issue #3: Fetch skipped count
    const skippedData = await fetchJSON('/api/skipped');
    data._skippedCount = (skippedData.skipped || []).length;
    render(data);
    // FIX 2: Update sticky bar
    updateStickyProgress(data);
}

function setProcessing(val) {
    isProcessing = val;
    const appEl = document.getElementById('app');
    if (appEl) {
        if (val) appEl.classList.add('processing');
        else appEl.classList.remove('processing');
    }
}

// FIX 1: Classify unavailability reason with distinct categories
function unavailClass(reason) {
    if (!reason) return 'unavail-other';
    if (reason === 'not_present') return 'unavail-absent';
    if (reason.startsWith('overlap_with_') || reason === 'already_assigned_here') return 'unavail-overlap';
    if (reason.startsWith('rest_gap_')) return 'unavail-rest';
    if (reason === 'role_not_eligible' || reason === 'team_not_eligible') return 'unavail-ineligible';
    return 'unavail-other';
}

// Issue #7: Fairness class
function fairnessClass(taskCount) {
    if (taskCount >= 4) return 'fairness-high';
    if (taskCount >= 2) return 'fairness-mid';
    return 'fairness-low';
}

function render(data) {
    const app = document.getElementById('app');

    // Issue #9: Preserve scroll position of log div
    const logDiv = document.querySelector('.log-section');
    const savedScroll = logDiv ? logDiv.scrollTop : 0;

    if (!data.slot) {
        app.innerHTML = '<div class="done-msg">כל המשמרות מלאות!</div>' + renderBottom(data);
        return;
    }

    const s = data.slot;
    const filled = s.assigned_to ? s.assigned_to.length : 0;
    const needed = s.people_needed;
    const color = data.task_color || '#D6EAF8';
    const durationText = data.duration_text || '';

    let html = '';
    // Header - Issue #6: show duration text
    html += `<div class="slot-header" style="background:${color}">
        ${s.day_label} ${formatDate(s.date)} | ${data.time_range} | ${s.task}
        ${durationText ? '<span class="duration"> (' + durationText + ')</span>' : ''}
        <div class="sub">צריך ${needed} אנשים (${filled}/${needed})</div>
    </div>`;

    // Issue #8: Keyboard hint
    html += '<div class="keyboard-hint">Enter = מומלץ | Esc = דלג | Ctrl+Z = בטל</div>';

    // Controls - FIX 5: Export button separated, secondary style
    html += `<div class="controls">
        <button class="btn-skip" onclick="skip()">דלג<span class="shortcut-hint">Esc</span></button>
        <button class="btn-undo" onclick="undo()">בטל אחרון<span class="shortcut-hint">Ctrl+Z</span></button>`;

    // Issue #3: Show unskip button if there are skipped slots
    if (data._skippedCount > 0) {
        html += `<button class="btn-unskip" onclick="unskip()">חזור לדילוגים (${data._skippedCount})</button>`;
    }
    html += '</div>';
    // FIX 5: Export in secondary row
    html += `<div class="controls"><button class="btn-export-secondary controls-button" onclick="exportFile()" style="height:40px;min-width:100px;border-radius:8px;font-size:14px;cursor:pointer;">הורד אקסל</button></div>`;

    // People grid
    html += '<div class="people-grid">';
    for (const p of data.people) {
        let cls;
        if (p.is_available) {
            cls = 'card available ' + fairnessClass(p.task_count);
            if (p.is_suggested) cls += ' suggested';
        } else {
            cls = 'card ' + unavailClass(p.unavail_reason);
        }
        const onclick = p.is_available ? `onclick="assign('${escapeName(p.name)}')"` : '';
        const title = p.unavail_reason ? `title="${p.unavail_reason}"` : '';
        html += `<div class="${cls}" ${onclick} ${title} data-name="${escapeName(p.name)}">
            <div class="badge" title="מספר משימות שהוקצו">${p.task_count}</div>
            ${p.is_suggested ? '<div class="rec-badge">מומלץ</div>' : ''}
            <div class="name">${p.name}</div>
            <div class="team">${p.team}</div>
            ${!p.is_available ? '<div class="reason">' + formatReason(p.unavail_reason) + '</div>' : ''}
        </div>`;
    }
    html += '</div>';

    html += renderBottom(data);
    app.innerHTML = html;

    // Issue #9: Restore scroll
    const newLogDiv = document.querySelector('.log-section');
    if (newLogDiv) newLogDiv.scrollTop = savedScroll;
}

function renderBottom(data) {
    let html = '<div class="bottom">';

    // Issue #4: Log from server
    const serverLog = data._serverLog || [];
    html += '<div class="log-section"><h3>יומן שיבוצים</h3>';
    for (const item of serverLog.slice(-20).reverse()) {
        html += `<div class="log-item">${item.message || item}</div>`;
    }
    if (serverLog.length === 0) html += '<div style="color:#999">אין שיבוצים עדיין</div>';
    html += '</div>';

    // Stats - Issue #11: show skipped/empty/filled separately
    const prog = data.progress || {filled: 0, total: 1, empty: 0};
    const skippedCount = data._skippedCount || 0;
    const pct = prog.total > 0 ? Math.round(prog.filled / prog.total * 100) : 0;
    html += `<div class="stats-section"><h3>התקדמות</h3>
        <div class="progress-bar"><div class="progress-fill" style="width:${pct}%"></div></div>
        <div class="stat-line">שובצו: ${prog.filled} / ${prog.total} (${pct}%)</div>
        <div class="stat-line">ריקים: ${prog.empty - skippedCount} | דולגו: ${skippedCount} | שובצו: ${prog.filled}</div>
    </div>`;

    html += '</div>';
    return html;
}

function formatDate(d) {
    if (!d) return '';
    const parts = d.split('-');
    if (parts.length === 3) return parts[2] + '.' + parts[1];
    return d;
}

function formatReason(r) {
    if (!r) return '';
    const map = {
        'not_present': 'לא נוכח',
        'role_not_eligible': 'לא כשיר',
        'team_not_eligible': 'לא כשיר',
        'already_assigned_here': 'כבר משובץ',
    };
    if (map[r]) return map[r];
    if (r.startsWith('overlap_with_')) return 'חפיפה: ' + r.replace('overlap_with_', '');
    if (r.startsWith('rest_gap_')) return 'מנוחה';
    return r;
}

function escapeName(n) { return n.replace(/'/g, "\\'"); }

async function assign(name) {
    // Issue #2: Double-click protection
    if (isProcessing) return;
    setProcessing(true);

    // Issue #5: Brief visual confirmation
    const card = document.querySelector(`.card[data-name="${name.replace(/'/g, "\\'")}"]`);
    if (card) card.classList.add('assigning');

    await new Promise(r => setTimeout(r, 150));

    try {
        const res = await fetchJSON('/api/assign', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({person_name: name})
        });
        if (!res.success) {
            console.warn('Assign failed:', res.error || res.message);
        }
        await refresh();
    } finally {
        setProcessing(false);
    }
}

async function skip() {
    if (isProcessing) return;
    setProcessing(true);
    try {
        await fetchJSON('/api/skip', {method: 'POST'});
        await refresh();
    } finally {
        setProcessing(false);
    }
}

async function undo() {
    if (isProcessing) return;
    setProcessing(true);
    try {
        const res = await fetchJSON('/api/undo', {method: 'POST'});
        // FIX 9: Navigate to the undone slot
        const forceSlot = res.undo_slot || null;
        await refresh(forceSlot);
    } finally {
        setProcessing(false);
    }
}

// Issue #3: Unskip
async function unskip() {
    if (isProcessing) return;
    setProcessing(true);
    try {
        await fetchJSON('/api/unskip', {method: 'POST'});
        await refresh();
    } finally {
        setProcessing(false);
    }
}

// Issue #8: Keyboard shortcuts
document.addEventListener('keydown', function(e) {
    if (isProcessing) return;
    if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        // Assign suggested person
        const suggestedCard = document.querySelector('.card.suggested');
        if (suggestedCard) {
            const name = suggestedCard.getAttribute('data-name');
            if (name) assign(name.replace(/\\'/g, "'"));
        }
    } else if (e.key === 'Escape') {
        e.preventDefault();
        skip();
    } else if (e.ctrlKey && e.key === 'z') {
        e.preventDefault();
        undo();
    }
});

// FIX 2: Update sticky progress bar
function updateStickyProgress(data) {
    let bar = document.getElementById('sticky-progress');
    if (!bar) {
        bar = document.createElement('div');
        bar.id = 'sticky-progress';
        document.body.appendChild(bar);
        document.body.style.paddingBottom = '30px';
    }
    const prog = data.progress || {filled: 0, total: 1, empty: 0};
    const totalAssignments = data.total_individual_assignments || prog.filled;
    const pct = prog.total > 0 ? Math.round(prog.filled / prog.total * 100) : 0;
    bar.innerHTML = `<div class="mini-bar"><div class="mini-bar-fill" style="width:${pct}%"></div></div>` +
        `<span class="mini-text">${pct}% | שובצו: ${prog.filled} | ריקים: ${prog.empty} | שיבוצים: ${totalAssignments}</span>`;
}

// FIX 10: Toast notification
function showToast(msg) {
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = msg;
    document.body.appendChild(toast);
    setTimeout(() => { toast.classList.add('fade-out'); }, 2500);
    setTimeout(() => { toast.remove(); }, 3000);
}

// FIX 5 + FIX 10: Export with success toast
async function exportFile() {
    const a = document.createElement('a');
    a.href = '/api/export';
    a.download = 'shavtzak_schedule.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    showToast('הקובץ הורד בהצלחה');
}

refresh();
</script>
</body>
</html>"""


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/current-slot")
def api_current_slot():
    # FIX 9: Support force_slot to navigate to a specific slot after undo
    force_slot_key = request.args.get("force_slot")
    slot = None
    if force_slot_key:
        parts = force_slot_key.split("|")
        if len(parts) == 3:
            target_label, target_hour, target_task = parts
            for day in schedule["days"]:
                if day["label"] == target_label:
                    for s in day["slots"]:
                        if s["hour"] == target_hour and s["task"] == target_task and not s["is_filled"]:
                            slot = dict(s)
                            slot["day_label"] = day["label"]
                            slot["date"] = day["date"]
                            break
                    if slot:
                        break
    if slot is None:
        slot = _get_current_slot()

    # FIX 7: Count total individual assignments across all slots
    total_individual = 0
    for day in schedule["days"]:
        for s in day["slots"]:
            if s["assigned_to"]:
                total_individual += len(s["assigned_to"])

    if slot is None:
        summary = get_schedule_summary(schedule, people)
        return jsonify({
            "slot": None,
            "people": [],
            "total_individual_assignments": total_individual,
            "progress": {
                "filled": summary["total_filled"],
                "empty": summary["total_empty"],
                "total": summary["total_slots"],
            },
        })

    available = get_available_people(schedule, slot, people, constraints)
    summary = get_schedule_summary(schedule, people)

    return jsonify({
        "slot": slot,
        "people": available,
        "available_people": [p for p in available if p["is_available"]],
        "time_range": _time_range(slot),
        "task_color": TASK_COLORS.get(slot["task"], "#D6EAF8"),
        "duration_text": TASK_DURATION_TEXT.get(slot["task"], ""),
        "total_individual_assignments": total_individual,
        "progress": {
            "filled": summary["total_filled"],
            "empty": summary["total_empty"],
            "total": summary["total_slots"],
        },
    })


@app.route("/api/assign", methods=["POST"])
def api_assign():
    global schedule
    data = request.get_json()
    person_name = data.get("person_name")
    if not person_name:
        return jsonify({"success": False, "error": "missing person_name"}), 400

    slot = _get_current_slot()
    if slot is None:
        return jsonify({"success": False, "error": "no empty slot"}), 400

    # Issue #1: Server-side validation - check person is actually available
    available = get_available_people(schedule, slot, people, constraints)
    available_names = [p["name"] for p in available if p["is_available"]]
    if person_name not in available_names:
        return jsonify({"success": False, "error": f"{person_name} is not available for this slot"}), 400

    result = assign_person(EXCEL_PATH, slot, person_name)
    if result["success"]:
        log_entry = {
            "cell_ref": slot["cell_ref"],
            "person_name": person_name,
            "people_needed": slot["people_needed"],
            "previous_value": None,
            "task": slot["task"],
            "hour": slot["hour"],
            "day_label": slot.get("day_label", ""),
            "message": f"{person_name} -> {slot['task']} {slot['hour']} ({slot.get('day_label', '')})",
        }
        assignment_log.append(log_entry)
        # Reload schedule from Excel to get updated state
        schedule = load_schedule(EXCEL_PATH)

    return jsonify({
        "success": result["success"],
        "message": result.get("message", ""),
    })


@app.route("/api/skip", methods=["POST"])
def api_skip():
    slot = _get_current_slot()
    if slot is None:
        return jsonify({"success": False, "message": "no slot to skip"})
    skipped_slots.add(_slot_key(slot))
    return jsonify({"success": True})


# Issue #3: Unskip endpoint
@app.route("/api/unskip", methods=["POST"])
def api_unskip():
    skipped_slots.clear()
    return jsonify({"success": True})


# Issue #3: Skipped slots endpoint
@app.route("/api/skipped")
def api_skipped():
    return jsonify({"skipped": list(skipped_slots)})


@app.route("/api/undo", methods=["POST"])
def api_undo():
    global schedule
    if not assignment_log:
        return jsonify({"success": False, "message": "nothing to undo"})

    last = assignment_log.pop()
    result = undo_last_assignment(EXCEL_PATH, last)
    if result["success"]:
        schedule = load_schedule(EXCEL_PATH)
    # FIX 9: Return the slot key so JS can navigate back to it
    undo_slot_key = f"{last.get('day_label', '')}|{last['hour']}|{last['task']}"
    return jsonify({
        "success": result["success"],
        "undone": f"{last['person_name']} - {last['task']} {last['hour']}",
        "undo_slot": undo_slot_key,
    })


# Issue #4: Log endpoint
@app.route("/api/log")
def api_log():
    return jsonify({"log": [
        {"message": entry.get("message", f"{entry['person_name']} -> {entry['task']} {entry['hour']}")}
        for entry in assignment_log
    ]})


@app.route("/api/summary")
def api_summary():
    summary = get_schedule_summary(schedule, people)
    return jsonify(summary)


@app.route("/api/export")
def api_export():
    return send_file(EXCEL_PATH, as_attachment=True,
                     download_name="shavtzak_schedule.xlsx")


if __name__ == "__main__":
    reload_state()
    app.run(host="0.0.0.0", port=5001, debug=True)
