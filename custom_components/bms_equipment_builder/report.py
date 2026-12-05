"""Standalone HTML report for one equipment: health, findings, coverage, points and checklist."""

from __future__ import annotations

from html import escape

SEVERITY_COLOR = {"critical": "#c62828", "warning": "#b26a00", "info": "#4a6572", "ok": "#2e7d32"}

CSS = """
body{font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1b2a33;margin:32px;max-width:1100px}
h1{font-size:24px;margin:0} h2{font-size:17px;margin:28px 0 8px;border-bottom:1px solid #d5dde2;padding-bottom:4px}
.sub{color:#5b6f7b} table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #e3e8eb;vertical-align:top}
th{background:#f2f5f7} .tag{display:inline-block;padding:1px 8px;border-radius:10px;color:#fff;font-size:12px}
.kpis{display:flex;gap:12px;flex-wrap:wrap;margin-top:16px}
.kpi{border:1px solid #d5dde2;border-radius:8px;padding:10px 14px;min-width:150px}
.kpi b{display:block;font-size:22px} .muted{color:#8a9aa4} .mono{font-family:ui-monospace,monospace}
@media print{body{margin:12mm}}
"""


def _e(value):
    return escape("" if value is None else str(value))


def _tag(severity):
    return f'<span class="tag" style="background:{SEVERITY_COLOR.get(severity, "#4a6572")}">{_e(severity)}</span>'


def equipment_report(record, template, status, states, activity, generated):
    """HTML document (string). Every value from records or Home Assistant is escaped."""
    findings = status["findings"]
    rows = []
    for point in template["points"]:
        binding = record["bindings"].get(point["tag"], {})
        entity = binding.get("entity_id") or ""
        live = states.get(entity, {}) if entity else {}
        state = live.get("state", "") if entity else ""
        unit = live.get("unit") or "" if entity else ""
        if not entity:
            check = '<span class="muted">unbound</span>'
        elif point["engineering_unit"]:
            check = (
                "verified"
                if binding.get("unit_verified")
                else '<span class="muted">not verified</span>'
            )
        else:
            check = "—"
        rows.append(
            "<tr>"
            f'<td class="mono">{_e(point["tag"])}</td><td>{_e(point["label"])}</td>'
            f'<td>{_e(point["role"])}</td><td class="mono">{_e(entity)}</td>'
            f"<td>{_e(state)} {_e(unit)}</td><td>{_e(point['engineering_unit'] or '')}</td>"
            f"<td>{check}</td></tr>"
        )
    checks = []
    for test in template["tests"]:
        result = record.get("checks", {}).get(test["id"], {})
        checks.append(
            f"<tr><td>{_e(test['id'])}</td><td>{_e(test['description'])}</td>"
            f"<td>{_e(result.get('result', 'pending'))}</td><td>{_e(result.get('evidence', ''))}</td></tr>"
        )
    finding_rows = (
        "".join(
            f"<tr><td>{_tag(f['severity'])}</td><td><b>{_e(f['title'])}</b><br>"
            f'<span class="sub">{_e(f["detail"])}</span></td>'
            f'<td class="mono">{_e(", ".join(f["points"]))}</td></tr>'
            for f in findings
        )
        or '<tr><td colspan="3">No active findings on the bound points.</td></tr>'
    )
    activity_rows = (
        "".join(
            f"<tr><td>{_e(a.get('time', ''))}</td><td>{_e(a.get('action', ''))}</td>"
            f"<td>{_e(a.get('revision', ''))}</td><td>{_e(a.get('user', ''))}</td></tr>"
            for a in activity
        )
        or '<tr><td colspan="4">No recorded changes.</td></tr>'
    )
    safety = (
        f"{status['safety_mapped']} / {status['safety_total']}" if status["safety_total"] else "n/a"
    )
    missing = (
        f'<p class="sub">Safety statuses not mapped: {_e(", ".join(status["safety_missing"]))}</p>'
        if status["safety_missing"]
        else ""
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_e(record["name"])} — equipment report</title><style>{CSS}</style></head><body>
<h1>{_e(record["name"])}</h1>
<div class="sub"><span>{_e(template["name"])}</span> · <span class="mono">{_e(record["id"])}</span>
{" · <span>" + _e(record["location"]) + "</span>" if record.get("location") else ""}
· <span>Revision {_e(record.get("revision", ""))}</span> · <span>Generated {_e(generated)}</span></div>
<div class="kpis">
<div class="kpi">Health<b>{_tag(status["health"])}</b></div>
<div class="kpi">Mapped points<b>{status["mapped"]} / {status["total"]}</b></div>
<div class="kpi">Units verified<b>{status["units_verified"]}</b></div>
<div class="kpi">Safety coverage<b>{safety}</b></div>
<div class="kpi">Points online<b>{status["points_online"]}</b>
<span class="sub"><span>{status["points_offline"]} offline</span> · <span>{status["points_stale"]} stale</span></span></div>
</div>
{missing}
<h2>Live diagnostics</h2><table><tr><th>Severity</th><th>Finding</th><th>Points</th></tr>{finding_rows}</table>
<h2>Points</h2><table><tr><th>Tag</th><th>Point</th><th>Role</th><th>Entity</th><th>Live value</th>
<th>Expected unit</th><th>Unit check</th></tr>{"".join(rows)}</table>
<h2>Commissioning checklist</h2><table><tr><th>Test</th><th>Description</th><th>Result</th><th>Evidence</th></tr>
{"".join(checks)}</table>
<h2>Sequence of operation (reference)</h2><p>{_e(template["sequence"])}</p>
<h2>Recent changes</h2><table><tr><th>Time (UTC)</th><th>Action</th><th>Revision</th><th>User</th></tr>{activity_rows}</table>
<p class="sub">Generated by BMS Equipment Builder. Engineering review document: findings are review aids, not a life-safety or alarm record. Independent safeties remain in field devices and controllers.</p>
</body></html>
"""
