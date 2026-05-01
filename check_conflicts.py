#!/usr/bin/env python3
"""Check shavtzak Excel for scheduling conflicts (same person in 2 spots at the same time)."""

import re
import sys
from collections import defaultdict
from openpyxl import load_workbook

HOURS_SEQUENCE = list(range(6, 24)) + list(range(0, 6))

COLUMN_TASK_MAP = {
    2: "חמל",
    3: "סיור",
    4: "כיתת כוננות",
    5: "שג",
    6: "מערבית",
}

LONG_TASK_COLUMNS = {2, 3, 4}
SHORT_TASK_COLUMNS = {5, 6}
NO_ASSIGNMENT_VALUES = {"אין", "אין "}
DATE_PATTERN = re.compile(r"^(\d{1,2})\.(\d{1,2})")

# Tasks excluded from overlap checks, rest gap checks, and hour totals.
# They still appear in the per-person schedule detail.
EXCLUDED_TASKS = {"כיתת כוננות"}


def find_day_boundaries(ws):
    boundaries = []
    for row_idx in range(1, ws.max_row + 1):
        cell = ws.cell(row_idx, 1)
        val = cell.value
        if val is None:
            continue
        val_str = str(val).strip()
        match = DATE_PATTERN.match(val_str)
        if match:
            next_val = ws.cell(row_idx + 1, 1).value
            if next_val is not None and "שעה" in str(next_val):
                day = int(match.group(1))
                month = int(match.group(2))
                label = val_str
                boundaries.append((row_idx, day, month, label))
    return boundaries


def extract_names(cell_value):
    stripped = cell_value.strip()
    if stripped in NO_ASSIGNMENT_VALUES:
        return []
    names = []
    for line in stripped.split("\n"):
        name = line.strip()
        if name and name not in NO_ASSIGNMENT_VALUES:
            names.append(name)
    return names


def parse_schedule(xlsx_path):
    """Returns list of (name, task, date_label, start_hour, end_hour) tuples."""
    wb = load_workbook(xlsx_path, data_only=True)
    ws = wb.active

    day_boundaries = find_day_boundaries(ws)
    assignments = []

    for day_start_row, day, month, label in day_boundaries:
        hours_base_row = day_start_row + 2

        for mc in ws.merged_cells.ranges:
            col = mc.min_col
            if col not in COLUMN_TASK_MAP:
                continue

            day_row_start = hours_base_row
            day_row_end = hours_base_row + 23

            if mc.min_row < day_row_start or mc.min_row > day_row_end:
                continue

            task_name = COLUMN_TASK_MAP[col]
            row_offset = mc.min_row - hours_base_row
            if row_offset < 0 or row_offset >= len(HOURS_SEQUENCE):
                continue

            start_hour = HOURS_SEQUENCE[row_offset]
            span = mc.max_row - mc.min_row + 1

            cell_value = ws.cell(mc.min_row, col).value
            if cell_value is None:
                continue

            names = extract_names(str(cell_value))
            for name in names:
                assignments.append((name, task_name, label, day, month, start_hour, span))

    return assignments


def hours_overlap(start1, span1, start2, span2):
    """Check if two time ranges overlap, handling midnight wraparound within a day."""
    hours1 = set()
    for i in range(span1):
        hours1.add((start1 + i) % 24)
    hours2 = set()
    for i in range(span2):
        hours2.add((start2 + i) % 24)
    return hours1 & hours2


def check_conflicts(assignments):
    """Find cases where a person is in 2 spots at overlapping times on the same day."""
    by_person_day = defaultdict(list)
    for name, task, label, day, month, start_hour, span in assignments:
        if task in EXCLUDED_TASKS:
            continue
        key = (name, day, month)
        by_person_day[key].append((task, label, start_hour, span))

    conflicts = []
    for (name, day, month), slots in by_person_day.items():
        for i in range(len(slots)):
            for j in range(i + 1, len(slots)):
                task1, label1, start1, span1 = slots[i]
                task2, label2, start2, span2 = slots[j]
                overlap = hours_overlap(start1, span1, start2, span2)
                if overlap:
                    conflicts.append({
                        "name": name,
                        "date": f"{day}.{month}",
                        "label": label1,
                        "task1": task1,
                        "hours1": f"{start1:02d}:00-{(start1+span1)%24:02d}:00",
                        "task2": task2,
                        "hours2": f"{start2:02d}:00-{(start2+span2)%24:02d}:00",
                        "overlap_hours": sorted(overlap),
                    })
    return conflicts


def to_absolute_hour(day, month, hour):
    """Convert (day, month, hour) to a single number for cross-day gap calculation.

    Schedule days run 06:00-05:00. Hours 00:00-05:00 are the night portion,
    which falls on the next calendar day, so we add 24.
    """
    base = (month * 31 + day) * 24
    if hour < 6:
        return base + hour + 24
    return base + hour


def check_rest_gaps(assignments, min_gap=6):
    """Find cases where a person has < min_gap hours between end of one task and start of next."""
    by_person = defaultdict(list)
    for name, task, label, day, month, start_hour, span in assignments:
        end_hour = (start_hour + span) % 24
        end_day, end_month = day, month
        if start_hour + span >= 24:
            end_day += 1
            if end_day > 31:
                end_day = 1
                end_month += 1
        abs_start = to_absolute_hour(day, month, start_hour)
        abs_end = abs_start + span
        if task in EXCLUDED_TASKS:
            continue
        by_person[name].append((task, f"{day}.{month}", start_hour, span, abs_start, abs_end))

    violations = []
    for name, slots in by_person.items():
        slots.sort(key=lambda s: s[4])
        for i in range(len(slots) - 1):
            _, date1, start1, span1, abs_start1, abs_end1 = slots[i]
            task2, date2, start2, span2, abs_start2, abs_end2 = slots[i + 1]
            task1 = slots[i][0]
            gap = abs_start2 - abs_end1
            if 0 < gap < min_gap:
                violations.append({
                    "name": name,
                    "task1": task1,
                    "date1": date1,
                    "hours1": f"{start1:02d}:00-{(start1+span1)%24:02d}:00",
                    "task2": task2,
                    "date2": date2,
                    "hours2": f"{start2:02d}:00-{(start2+span2)%24:02d}:00",
                    "gap": gap,
                })
    return violations


def person_report(assignments):
    """Build per-person summary: schedule + total hours by task."""
    by_person = defaultdict(list)
    for name, task, label, day, month, start_hour, span in assignments:
        abs_start = to_absolute_hour(day, month, start_hour)
        by_person[name].append((abs_start, label, task, start_hour, span))

    report = {}
    for name, slots in by_person.items():
        slots.sort(key=lambda s: s[0])
        total_hours = sum(s[4] for s in slots if s[2] not in EXCLUDED_TASKS)
        hours_by_task = defaultdict(int)
        schedule_lines = []
        for _, label, task, start, span in slots:
            if task not in EXCLUDED_TASKS:
                hours_by_task[task] += span
            schedule_lines.append(f"  {label:<18s} {start:02d}:00-{(start+span)%24:02d}:00  {task}")
        report[name] = {
            "total_hours": total_hours,
            "hours_by_task": dict(hours_by_task),
            "schedule_lines": schedule_lines,
        }
    return report


TASK_COLORS = {
    "חמל": "#4a90d9",
    "סיור": "#e07b7b",
    "כיתת כוננות": "#7bc47b",
    "שג": "#c9a0dc",
    "מערבית": "#f0c75e",
}


def write_html_report(assignments, conflicts, violations, out_dir):
    """Write a single HTML report with summary + per-person details."""
    import os
    os.makedirs(out_dir, exist_ok=True)

    rep = person_report(assignments)
    sorted_people = sorted(rep.items(), key=lambda x: -x[1]["total_hours"])
    total_hours = sum(d["total_hours"] for _, d in sorted_people)
    avg_hours = total_hours / len(sorted_people) if sorted_people else 0

    html = []
    html.append("""<!DOCTYPE html>
<html dir="rtl" lang="he">
<head>
<meta charset="utf-8">
<title>Schedule Report</title>
<style>
  body { font-family: -apple-system, sans-serif; background: #1a1a2e; color: #e0e0e0; margin: 0; padding: 20px; }
  h1 { color: #fff; text-align: center; margin-bottom: 5px; }
  .subtitle { text-align: center; color: #888; margin-bottom: 30px; }
  .cards { display: flex; flex-wrap: wrap; gap: 12px; justify-content: center; margin-bottom: 30px; }
  .stat-card { background: #16213e; border-radius: 10px; padding: 16px 24px; text-align: center; min-width: 120px; }
  .stat-card .num { font-size: 2em; font-weight: bold; color: #4fc3f7; }
  .stat-card .label { font-size: 0.85em; color: #999; }
  .section { background: #16213e; border-radius: 10px; padding: 20px; margin-bottom: 20px; }
  .section h2 { margin-top: 0; color: #4fc3f7; font-size: 1.1em; }
  table { width: 100%%; border-collapse: collapse; }
  th { text-align: right; padding: 8px 10px; border-bottom: 2px solid #333; color: #999; font-size: 0.85em; }
  td { padding: 8px 10px; border-bottom: 1px solid #222; }
  .bar-cell { width: 40%%; }
  .bar-bg { background: #0d1b36; border-radius: 4px; height: 22px; position: relative; }
  .bar-fill { height: 100%%; border-radius: 4px; display: flex; }
  .bar-seg { height: 100%%; }
  .bar-seg:first-child { border-radius: 0 4px 4px 0; }
  .bar-seg:last-child { border-radius: 4px 0 0 4px; }
  .tag { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.8em; margin: 1px; color: #000; }
  .over { color: #ff6b6b; font-weight: bold; }
  .under { color: #ffd93d; font-weight: bold; }
  .ok { color: #6bff6b; }
  .alert-section { background: #2a1a1a; border: 1px solid #4a2222; }
  .alert-section.clean { background: #1a2a1a; border: 1px solid #224a22; }
  .violation-row { padding: 6px 0; border-bottom: 1px solid #333; font-size: 0.95em; }
  .person-detail { display: none; background: #0d1b36; border-radius: 8px; padding: 14px; margin-top: 8px; }
  .person-detail.open { display: block; }
  .toggle-btn { cursor: pointer; user-select: none; }
  .toggle-btn:hover { color: #4fc3f7; }
  .sched-row { display: flex; gap: 10px; padding: 4px 0; border-bottom: 1px solid #1a1a2e; align-items: center; }
  .sched-date { min-width: 100px; color: #999; }
  .sched-time { min-width: 100px; font-family: monospace; }
  .sched-task { padding: 2px 10px; border-radius: 4px; color: #000; font-weight: 500; }
  .legend { display: flex; gap: 14px; justify-content: center; margin-bottom: 20px; flex-wrap: wrap; }
  .legend-item { display: flex; align-items: center; gap: 5px; font-size: 0.85em; }
  .legend-color { width: 14px; height: 14px; border-radius: 3px; }
</style>
</head>
<body>
<h1>Schedule Report</h1>""")

    html.append(f'<div class="subtitle">{len(sorted_people)} people | {total_hours} total hours | avg {avg_hours:.1f}h/person</div>')

    # Legend
    html.append('<div class="legend">')
    for task, color in TASK_COLORS.items():
        html.append(f'<div class="legend-item"><div class="legend-color" style="background:{color}"></div>{task}</div>')
    html.append('</div>')

    # Stat cards
    html.append('<div class="cards">')
    html.append(f'<div class="stat-card"><div class="num">{len(sorted_people)}</div><div class="label">People</div></div>')
    html.append(f'<div class="stat-card"><div class="num">{total_hours}</div><div class="label">Total Hours</div></div>')
    html.append(f'<div class="stat-card"><div class="num">{avg_hours:.0f}</div><div class="label">Avg Hours</div></div>')
    html.append(f'<div class="stat-card"><div class="num">{len(conflicts)}</div><div class="label">Overlaps</div></div>')
    html.append(f'<div class="stat-card"><div class="num">{len(violations)}</div><div class="label">Rest Gaps</div></div>')
    html.append('</div>')

    # Validation alerts
    if conflicts:
        html.append('<div class="section alert-section"><h2>Overlaps</h2>')
        for c in conflicts:
            overlap_str = ", ".join(f"{h:02d}:00" for h in c["overlap_hours"])
            html.append(f'<div class="violation-row">{c["name"]} | {c["date"]} | {c["task1"]} ({c["hours1"]}) + {c["task2"]} ({c["hours2"]}) | overlap: {overlap_str}</div>')
        html.append('</div>')

    gap_class = "alert-section" if violations else "alert-section clean"
    html.append(f'<div class="section {gap_class}"><h2>Rest Gap Violations (&lt;6h)</h2>')
    if not violations:
        html.append('<div>No violations found.</div>')
    else:
        for v in violations:
            date_str = v['date1'] if v['date1'] == v['date2'] else f"{v['date1']}->{v['date2']}"
            html.append(f'<div class="violation-row">{v["name"]} | {date_str} | {v["task1"]} ({v["hours1"]}) -> {v["task2"]} ({v["hours2"]}) | gap: {v["gap"]}h</div>')
    html.append('</div>')

    # Per-person table
    max_hours = sorted_people[0][1]["total_hours"] if sorted_people else 1
    html.append('<div class="section"><h2>Per-Person Summary</h2>')
    html.append('<table><tr><th>Name</th><th>Hours</th><th>Status</th><th class="bar-cell">Tasks</th><th>Breakdown</th></tr>')

    for idx, (name, data) in enumerate(sorted_people):
        pct = (data["total_hours"] - avg_hours) / avg_hours * 100 if avg_hours else 0
        if pct > 50:
            status = f'<span class="over">+{pct:.0f}%</span>'
        elif pct < -50:
            status = f'<span class="under">{pct:.0f}%</span>'
        else:
            status = f'<span class="ok">{pct:+.0f}%</span>'

        bar_width = data["total_hours"] / max_hours * 100
        bar_segs = ""
        for task, hours in sorted(data["hours_by_task"].items(), key=lambda x: -x[1]):
            seg_pct = hours / data["total_hours"] * 100
            color = TASK_COLORS.get(task, "#888")
            bar_segs += f'<div class="bar-seg" style="width:{seg_pct}%;background:{color}" title="{task}: {hours}h"></div>'

        tags = " ".join(f'<span class="tag" style="background:{TASK_COLORS.get(t, "#888")}">{t} {h}h</span>'
                        for t, h in sorted(data["hours_by_task"].items(), key=lambda x: -x[1]))

        html.append(f'<tr class="toggle-btn" onclick="toggle({idx})">')
        html.append(f'<td>{name}</td><td>{data["total_hours"]}h</td><td>{status}</td>')
        html.append(f'<td class="bar-cell"><div class="bar-bg"><div class="bar-fill" style="width:{bar_width}%">{bar_segs}</div></div></td>')
        html.append(f'<td>{tags}</td></tr>')

        # Expandable detail row
        html.append(f'<tr><td colspan="5"><div class="person-detail" id="detail-{idx}">')
        person_assignments = [(to_absolute_hour(d, m, s), l, t, s, sp)
                              for n, t, l, d, m, s, sp in assignments if n == name]
        person_assignments.sort(key=lambda x: x[0])
        for _, label, task, start, span in person_assignments:
                color = TASK_COLORS.get(task, "#888")
                html.append(f'<div class="sched-row"><span class="sched-date">{label}</span>'
                            f'<span class="sched-time">{start:02d}:00-{(start+span)%24:02d}:00</span>'
                            f'<span class="sched-task" style="background:{color}">{task}</span></div>')

        html.append('</div></td></tr>')

    html.append('</table></div>')

    html.append("""
<script>
function toggle(idx) {
  var el = document.getElementById('detail-' + idx);
  el.classList.toggle('open');
}
</script>
</body></html>""")

    path = os.path.join(out_dir, "report.html")
    with open(path, "w") as f:
        f.write("\n".join(html))
    return path


def main():
    import os
    xlsx_path = sys.argv[1] if len(sys.argv) > 1 else "שבצק עד שבת.xlsx"
    out_dir = os.path.join(os.path.dirname(os.path.abspath(xlsx_path)), "reports")
    assignments = parse_schedule(xlsx_path)
    conflicts = check_conflicts(assignments)
    violations = check_rest_gaps(assignments)

    path = write_html_report(assignments, conflicts, violations, out_dir)
    print(f"Report written to: {path}")


if __name__ == "__main__":
    main()
