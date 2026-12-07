"""5단계: HTML 대시보드 (단일 파일, 오프라인 동작).

외부 CDN/라이브러리를 쓰지 않는다 — 사내망에서 파일 하나만 열어도 그대로 보인다.
차트는 CSS 막대로 그리고, 필터는 전체 차트와 표에 동시에 적용된다.
색상은 검증된 팔레트를 사용한다 (등급=상태색, 진행상태=식별색).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .config import Config
from .registry import effective_severity, load_registry, sorted_risks
from .util import now_iso

SEVERITY_ORDER = ["상", "중", "하"]


def _payload(cfg: Config) -> dict:
    from .ingest import load_extracts
    from .scan import load_documents

    data = load_registry(cfg)
    records = sorted_risks(cfg, data)
    extracts = load_extracts(cfg)
    docs = load_documents(cfg)

    risks = []
    for record in records:
        severity = effective_severity(record, cfg)
        status = record.get("status") or cfg.status_values[0]
        risks.append({
            "id": record["risk_id"],
            "project": record["project"],
            "projectLabel": cfg.project_label(record["project"]),
            "category": record.get("category", "기타"),
            "title": record.get("title", ""),
            "description": record.get("description", ""),
            "evidence": record.get("evidence", ""),
            "mitigation": record.get("mitigation", ""),
            "severity": severity,
            "score": int(record.get("score") or 0),
            "impact": int(record.get("impact") or 0),
            "likelihood": int(record.get("likelihood") or 0),
            "status": status,
            "owner": record.get("owner", ""),
            "dueDate": record.get("due_date", ""),
            "flag": record.get("flag", ""),
            "sourceFiles": record.get("source_files", ""),
            "lastSeen": record.get("last_seen", ""),
            "open": status not in ("해소", "기각"),
        })

    summaries = [
        {
            "project": extract.project,
            "projectLabel": cfg.project_label(extract.project),
            "fileName": extract.file_name,
            "docTitle": extract.doc_title or extract.file_name,
            "docType": extract.doc_type,
            "summary": extract.summary,
            "keyPoints": extract.key_points,
            "riskCount": len(extract.risks),
        }
        for extract in sorted(extracts.values(), key=lambda e: (e.project, e.file_name))
    ]

    projects = sorted({r["project"] for r in risks} | {s["project"] for s in summaries})
    runs = data.get("runs", [])
    return {
        "generatedAt": now_iso(),
        "risks": risks,
        "summaries": summaries,
        "projects": [{"key": p, "label": cfg.project_label(p)} for p in projects],
        "categories": cfg.categories,
        "statuses": cfg.status_values,
        "severities": SEVERITY_ORDER,
        "docTotal": len(docs),
        "docAnalyzed": len(extracts),
        "docPending": sum(1 for d in docs.values() if d.status in ("pending", "prompted")),
        "runCount": len(runs),
        "lastRun": runs[-1] if runs else None,
    }


def build_dashboard(cfg: Config) -> Path:
    cfg.out.mkdir(parents=True, exist_ok=True)
    html = TEMPLATE.replace(
        "__DATA_JSON__", json.dumps(_payload(cfg), ensure_ascii=False)
    )
    path = cfg.out / "dashboard.html"
    path.write_text(html, encoding="utf-8")
    return path


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>품질 리스크 대시보드</title>
<style>
  :root {
    color-scheme: light;
    --page:#f9f9f9; --surface-1:#ffffff;
    --text-primary:#191919; --text-secondary:#666666;
    --grid:#e7e7e7; --baseline:#c2c2c2; --ring:rgba(11,11,11,0.10);
    --sev-high:#dc3c3d; --sev-mid:#fbb315; --sev-low:#0aac23;
    --on-fill:#ffffff; --on-warning:#0b0b0b;
    --s1:#257de0; --s2:#f47230; --s3:#00b894;
    --s4:#f2a600; --s5:#ee7fac; --s6:#008a17;
    --accent:#257de0;
  }
  @media (prefers-color-scheme: dark) {
    :root:where(:not([data-theme="light"])) {
      color-scheme: dark;
      --page:#0b0b0b; --surface-1:#191919;
      --text-primary:#efefef; --text-secondary:#9c9c9c;
      --grid:#303030; --baseline:#474747; --ring:rgba(255,255,255,0.10);
      --s1:#338ced; --s2:#e76624; --s3:#00a888;
      --s4:#d28e05; --s5:#e24d8b; --s6:#0aac23;
      --accent:#338ced;
    }
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --page:#0b0b0b; --surface-1:#191919;
    --text-primary:#efefef; --text-secondary:#9c9c9c;
    --grid:#303030; --baseline:#474747; --ring:rgba(255,255,255,0.10);
    --s1:#338ced; --s2:#e76624; --s3:#00a888;
    --s4:#d28e05; --s5:#e24d8b; --s6:#0aac23;
    --accent:#338ced;
  }
  * { box-sizing:border-box; }
  body {
    margin:0; padding:24px 20px 56px;
    background:var(--page); color:var(--text-primary);
    font-family:system-ui,-apple-system,"Segoe UI","Malgun Gothic",sans-serif;
    font-size:14px; line-height:1.5;
  }
  .wrap { max-width:1180px; margin:0 auto; }
  header { display:flex; align-items:flex-end; justify-content:space-between; gap:16px; margin-bottom:18px; }
  h1 { font-size:20px; font-weight:650; margin:0 0 4px; letter-spacing:-0.01em; }
  .sub { color:var(--text-secondary); font-size:12px; }
  button.ghost {
    background:var(--surface-1); color:var(--text-secondary);
    border:1px solid var(--ring); border-radius:8px;
    padding:7px 12px; font-size:12px; cursor:pointer; font-family:inherit;
  }
  button.ghost:hover { color:var(--text-primary); }

  /* 필터는 한 줄로, 모든 차트와 표에 동시 적용 */
  .filters {
    display:flex; flex-wrap:wrap; gap:10px; align-items:center;
    background:var(--surface-1); border:1px solid var(--ring);
    border-radius:10px; padding:12px 14px; margin-bottom:18px;
  }
  .filters label { font-size:11px; color:var(--text-secondary); display:block; margin-bottom:3px; }
  select, input[type=search] {
    font-family:inherit; font-size:13px; padding:6px 9px; min-width:132px;
    color:var(--text-primary); background:var(--surface-1);
    border:1px solid var(--baseline); border-radius:7px;
  }
  .filters .spacer { flex:1; }
  .chipcount { font-size:12px; color:var(--text-secondary); white-space:nowrap; }

  .tiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(168px,1fr)); gap:12px; margin-bottom:18px; }
  .tile {
    background:var(--surface-1); border:1px solid var(--ring);
    border-radius:10px; padding:14px 16px;
  }
  .tile .k { font-size:11px; color:var(--text-secondary); margin-bottom:6px; }
  .tile .v { font-size:29px; font-weight:650; line-height:1.1; letter-spacing:-0.02em; }
  .tile .n { font-size:11px; color:var(--text-secondary); margin-top:4px; }
  .tile.alert .v { color:var(--sev-high); }

  .grid2 { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
  @media (max-width:900px) { .grid2 { grid-template-columns:1fr; } }
  .card {
    background:var(--surface-1); border:1px solid var(--ring);
    border-radius:10px; padding:16px 18px 18px; margin-bottom:14px;
  }
  .card h2 { font-size:13px; font-weight:620; margin:0 0 2px; }
  .card .cap { font-size:11px; color:var(--text-secondary); margin-bottom:14px; }

  .legend { display:flex; flex-wrap:wrap; gap:14px; margin:0 0 12px; }
  .legend span { display:inline-flex; align-items:center; gap:6px; font-size:11px; color:var(--text-secondary); }
  .swatch { width:9px; height:9px; border-radius:2px; flex:none; }

  /* 가로 막대: 데이터 끝만 4px 라운드, 세그먼트 사이 2px 서피스 간격 */
  .rows { display:flex; flex-direction:column; gap:11px; }
  .row { display:grid; grid-template-columns:118px 1fr 52px; gap:10px; align-items:center; }
  .row .nm { font-size:12px; color:var(--text-primary); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .track { position:relative; height:16px; border-left:1px solid var(--grid); }
  .bar { position:absolute; inset:0; display:flex; gap:2px; }
  .seg { height:16px; border-radius:0 4px 4px 0; min-width:3px; position:relative; cursor:default; }
  .seg:not(:last-child) { border-radius:0; }
  .seg .inlab { position:absolute; inset:0; display:flex; align-items:center; justify-content:center;
                font-size:10px; font-weight:600; letter-spacing:0; }
  .row .val { font-size:12px; text-align:right; font-variant-numeric:tabular-nums; color:var(--text-secondary); }

  .onebar { display:flex; gap:2px; height:34px; margin-bottom:12px; }
  .onebar .seg { height:34px; border-radius:0; }
  .onebar .seg:first-child { border-radius:4px 0 0 4px; }
  .onebar .seg:last-child { border-radius:0 4px 4px 0; }

  table { width:100%; border-collapse:collapse; font-size:12px; }
  th, td { text-align:left; padding:8px 9px; border-bottom:1px solid var(--grid); vertical-align:top; }
  th { font-size:11px; color:var(--text-secondary); font-weight:600; white-space:nowrap;
       position:sticky; top:0; background:var(--surface-1); cursor:pointer; }
  th:hover { color:var(--text-primary); }
  td.num { text-align:center; font-variant-numeric:tabular-nums; }
  td.nw { white-space:nowrap; }
  .tblwrap { max-height:620px; overflow:auto; }
  .pill { display:inline-flex; align-items:center; gap:4px; font-size:11px; font-weight:600;
          padding:2px 7px; border-radius:20px; white-space:nowrap; }
  .mono { font-variant-numeric:tabular-nums; color:var(--text-secondary); white-space:nowrap; }
  .flagmark { color:var(--sev-high); font-weight:700; }
  details.sumdoc { border-bottom:1px solid var(--grid); padding:9px 0; }
  details.sumdoc summary { cursor:pointer; font-size:12.5px; font-weight:600; list-style:none; }
  details.sumdoc summary::-webkit-details-marker { display:none; }
  details.sumdoc summary::before { content:"▸ "; color:var(--text-secondary); }
  details.sumdoc[open] summary::before { content:"▾ "; }
  details.sumdoc p { margin:7px 0 0 14px; font-size:12.5px; color:var(--text-primary); }
  details.sumdoc ul { margin:6px 0 0 30px; padding:0; font-size:12px; color:var(--text-secondary); }
  .meta { font-size:11px; color:var(--text-secondary); font-weight:400; }
  .empty { color:var(--text-secondary); font-size:12.5px; padding:16px 0; }
  #tip {
    position:fixed; z-index:50; pointer-events:none; opacity:0; transition:opacity .08s;
    background:var(--surface-1); color:var(--text-primary);
    border:1px solid var(--ring); border-radius:8px; padding:8px 10px;
    font-size:11.5px; box-shadow:0 4px 14px rgba(0,0,0,.14); max-width:280px;
  }
  #tip b { font-weight:650; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>품질 리스크 대시보드</h1>
      <div class="sub" id="meta"></div>
    </div>
    <button class="ghost" id="themeBtn" type="button">다크 모드</button>
  </header>

  <div class="filters">
    <div><label for="fProject">프로젝트</label><select id="fProject"></select></div>
    <div><label for="fSeverity">등급</label><select id="fSeverity"></select></div>
    <div><label for="fStatus">상태</label><select id="fStatus"></select></div>
    <div><label for="fOpen">해소 여부</label><select id="fOpen">
      <option value="open">미해소만</option>
      <option value="all">전체</option>
      <option value="closed">해소·기각만</option>
    </select></div>
    <div><label for="fText">검색</label><input type="search" id="fText" placeholder="리스크 / 담당자 / 파일"></div>
    <div class="spacer"></div>
    <div class="chipcount" id="count"></div>
  </div>

  <div class="tiles" id="tiles"></div>

  <div class="grid2">
    <div class="card">
      <h2>프로젝트별 리스크 등급 분포</h2>
      <div class="cap">막대 길이는 리스크 건수입니다. 색과 라벨이 함께 등급을 나타냅니다.</div>
      <div class="legend" id="legSeverity"></div>
      <div class="rows" id="chartProject"></div>
    </div>
    <div class="card">
      <h2>분류별 리스크 건수</h2>
      <div class="cap">건수가 많은 분류부터 표시합니다.</div>
      <div class="rows" id="chartCategory"></div>
    </div>
  </div>

  <div class="card">
    <h2>진행 상태 구성</h2>
    <div class="cap">전체 리스크를 상태별 비중으로 나눈 것입니다.</div>
    <div class="onebar" id="chartStatus"></div>
    <div class="legend" id="legStatus"></div>
  </div>

  <div class="card">
    <h2>리스크 목록 <span class="meta">(헤더를 누르면 정렬)</span></h2>
    <div class="cap">차트와 같은 필터가 적용됩니다. 모든 값은 이 표에서 그대로 읽을 수 있습니다.</div>
    <div class="tblwrap">
      <table id="tbl">
        <thead><tr>
          <th data-k="id">Risk ID</th>
          <th data-k="projectLabel">프로젝트</th>
          <th data-k="category">분류</th>
          <th data-k="title">리스크</th>
          <th data-k="severity">등급</th>
          <th data-k="score">점수</th>
          <th data-k="owner">담당자</th>
          <th data-k="status">상태</th>
          <th data-k="dueDate">목표일</th>
          <th data-k="mitigation">대응방안</th>
        </tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <h2>문서 요약</h2>
    <div class="cap">프로젝트 필터가 적용됩니다. 제목을 누르면 요약이 펼쳐집니다.</div>
    <div id="summaries"></div>
  </div>
</div>
<div id="tip" role="tooltip"></div>

<script>
const DATA = __DATA_JSON__;

const SEV_COLOR = { "상":"var(--sev-high)", "중":"var(--sev-mid)", "하":"var(--sev-low)" };
const SEV_INK   = { "상":"var(--on-fill)", "중":"var(--on-warning)", "하":"var(--on-fill)" };
const SEV_ICON  = { "상":"▲", "중":"◆", "하":"●" };
const SLOTS = ["var(--s1)","var(--s2)","var(--s3)","var(--s4)","var(--s5)","var(--s6)"];
const SLOT_INK = ["var(--on-fill)","var(--on-fill)","var(--on-fill)",
                  "var(--on-warning)","var(--on-fill)","var(--on-fill)"];
// 색은 '상태'라는 대상에 고정 — 필터로 건수가 바뀌어도 색이 바뀌지 않는다
const STATUS_SLOT = {};
DATA.statuses.forEach((s, i) => { STATUS_SLOT[s] = i % SLOTS.length; });

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) =>
  ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;" }[c]));

let sortKey = null, sortDir = 1;

function initFilters() {
  const fill = (el, items, allLabel) => {
    el.innerHTML = `<option value="">${allLabel}</option>` +
      items.map((it) => typeof it === "string"
        ? `<option value="${esc(it)}">${esc(it)}</option>`
        : `<option value="${esc(it.key)}">${esc(it.label)}</option>`).join("");
  };
  fill($("fProject"), DATA.projects, "전체 프로젝트");
  fill($("fSeverity"), DATA.severities, "전체 등급");
  fill($("fStatus"), DATA.statuses, "전체 상태");
  ["fProject","fSeverity","fStatus","fOpen","fText"].forEach((id) => {
    $(id).addEventListener("input", render);
  });
  $("fOpen").value = "all";
}

function slice() {
  const project = $("fProject").value, severity = $("fSeverity").value;
  const status = $("fStatus").value, openMode = $("fOpen").value;
  const text = $("fText").value.trim().toLowerCase();
  return DATA.risks.filter((r) => {
    if (project && r.project !== project) return false;
    if (severity && r.severity !== severity) return false;
    if (status && r.status !== status) return false;
    if (openMode === "open" && !r.open) return false;
    if (openMode === "closed" && r.open) return false;
    if (text) {
      const hay = [r.id, r.title, r.description, r.owner, r.category,
                   r.sourceFiles, r.mitigation].join(" ").toLowerCase();
      if (!hay.includes(text)) return false;
    }
    return true;
  });
}

function tiles(rows) {
  const open = rows.filter((r) => r.open);
  const high = open.filter((r) => r.severity === "상");
  const noOwner = open.filter((r) => !r.owner);
  const flagged = rows.filter((r) => r.flag);
  const closed = rows.length - open.length;
  const rate = rows.length ? Math.round((closed / rows.length) * 100) : 0;
  const items = [
    { k:"미해소 리스크", v:open.length, n:`전체 ${rows.length}건 중`, alert:false },
    { k:"등급 '상' 미해소", v:high.length, n:"즉시 대응 대상", alert:high.length > 0 },
    { k:"담당자 미지정", v:noOwner.length, n:"배정 필요", alert:noOwner.length > 0 },
    { k:"해소율", v:rate + "%", n:`해소·기각 ${closed}건`, alert:false },
    { k:"분석 문서", v:DATA.docAnalyzed, n:`미처리 ${DATA.docPending}건`, alert:false },
    { k:"재검출·해소후보", v:flagged.length, n:"확인 필요", alert:flagged.length > 0 },
  ];
  $("tiles").innerHTML = items.map((t) => `
    <div class="tile${t.alert ? " alert" : ""}">
      <div class="k">${esc(t.k)}</div>
      <div class="v">${esc(t.v)}</div>
      <div class="n">${esc(t.n)}</div>
    </div>`).join("");
}

function segments(parts, total, max) {
  // parts: [{label, value, color, ink, tip}]
  return parts.filter((p) => p.value > 0).map((p) => {
    const pct = max ? (p.value / max) * 100 : 0;
    const wide = pct > 6 && p.value >= 1;
    return `<div class="seg" style="width:${pct.toFixed(2)}%;background:${p.color}"
      data-tip="${esc(p.tip)}">${wide
        ? `<span class="inlab" style="color:${p.ink}">${p.value}</span>` : ""}</div>`;
  }).join("");
}

function chartProject(rows) {
  const keys = DATA.projects.map((p) => p.key)
    .filter((k) => rows.some((r) => r.project === k));
  if (!keys.length) { $("chartProject").innerHTML = '<div class="empty">표시할 데이터가 없습니다.</div>'; return; }
  const counts = keys.map((k) => {
    const subset = rows.filter((r) => r.project === k);
    return { key:k,
      label:(DATA.projects.find((p) => p.key === k) || {}).label || k,
      total:subset.length,
      by:DATA.severities.map((s) => subset.filter((r) => r.severity === s).length) };
  }).sort((a, b) => b.total - a.total);
  const max = Math.max(...counts.map((c) => c.total), 1);

  $("chartProject").innerHTML = counts.map((c) => {
    const parts = DATA.severities.map((s, i) => ({
      label:s, value:c.by[i], color:SEV_COLOR[s], ink:SEV_INK[s],
      tip:`<b>${c.label}</b><br>등급 ${s} · ${c.by[i]}건 / 총 ${c.total}건`,
    }));
    return `<div class="row">
      <div class="nm" title="${esc(c.label)}">${esc(c.label)}</div>
      <div class="track"><div class="bar">${segments(parts, c.total, max)}</div></div>
      <div class="val">${c.total}</div>
    </div>`;
  }).join("");

  $("legSeverity").innerHTML = DATA.severities.map((s) =>
    `<span><i class="swatch" style="background:${SEV_COLOR[s]}"></i>
     <span aria-hidden="true">${SEV_ICON[s]}</span> 등급 ${esc(s)}</span>`).join("");
}

function chartCategory(rows) {
  const counts = DATA.categories.map((c) => ({
    label:c, value:rows.filter((r) => r.category === c).length,
  })).filter((c) => c.value > 0).sort((a, b) => b.value - a.value);
  if (!counts.length) { $("chartCategory").innerHTML = '<div class="empty">표시할 데이터가 없습니다.</div>'; return; }
  const max = Math.max(...counts.map((c) => c.value), 1);
  // 단일 계열이므로 하나의 색만 쓴다 (범례 없음 — 제목이 계열을 설명)
  $("chartCategory").innerHTML = counts.map((c) => `
    <div class="row">
      <div class="nm" title="${esc(c.label)}">${esc(c.label)}</div>
      <div class="track"><div class="bar">
        <div class="seg" style="width:${((c.value / max) * 100).toFixed(2)}%;background:var(--s1)"
             data-tip="<b>${esc(c.label)}</b><br>${c.value}건"></div>
      </div></div>
      <div class="val">${c.value}</div>
    </div>`).join("");
}

function chartStatus(rows) {
  const counts = DATA.statuses.map((s) => ({
    label:s, value:rows.filter((r) => r.status === s).length, slot:STATUS_SLOT[s],
  })).filter((s) => s.value > 0);
  const total = counts.reduce((sum, s) => sum + s.value, 0);
  if (!total) {
    $("chartStatus").innerHTML = '';
    $("legStatus").innerHTML = '<span>표시할 데이터가 없습니다.</span>';
    return;
  }
  $("chartStatus").innerHTML = counts.map((s) => {
    const pct = (s.value / total) * 100;
    return `<div class="seg" style="width:${pct.toFixed(2)}%;background:${SLOTS[s.slot]}"
      data-tip="<b>${esc(s.label)}</b><br>${s.value}건 (${pct.toFixed(0)}%)">${
      pct > 7 ? `<span class="inlab" style="color:${SLOT_INK[s.slot]}">${s.value}</span>` : ""}</div>`;
  }).join("");
  $("legStatus").innerHTML = counts.map((s) =>
    `<span><i class="swatch" style="background:${SLOTS[s.slot]}"></i>${esc(s.label)} ${s.value}건</span>`
  ).join("");
}

function table(rows) {
  const sorted = rows.slice();
  if (sortKey) {
    const rank = { "상":0, "중":1, "하":2 };
    sorted.sort((a, b) => {
      let x = a[sortKey], y = b[sortKey];
      if (sortKey === "severity") { x = rank[x]; y = rank[y]; }
      if (typeof x === "number" && typeof y === "number") return (x - y) * sortDir;
      return String(x ?? "").localeCompare(String(y ?? ""), "ko") * sortDir;
    });
  }
  const body = sorted.map((r) => `
    <tr>
      <td class="mono">${esc(r.id)}${r.flag ? ` <span class="flagmark" title="${esc(r.flag)}">*</span>` : ""}</td>
      <td class="nw">${esc(r.projectLabel)}</td>
      <td class="nw">${esc(r.category)}</td>
      <td><b>${esc(r.title)}</b>${r.description ? `<br><span class="meta">${esc(r.description)}</span>` : ""}</td>
      <td><span class="pill" style="background:${SEV_COLOR[r.severity]};color:${SEV_INK[r.severity]}">
          <span aria-hidden="true">${SEV_ICON[r.severity]}</span>${esc(r.severity)}</span></td>
      <td class="num">${r.score}<br><span class="meta">${r.impact}×${r.likelihood}</span></td>
      <td class="nw">${esc(r.owner) || '<span class="meta">미정</span>'}</td>
      <td class="nw">${esc(r.status)}</td>
      <td class="mono">${esc(r.dueDate)}</td>
      <td>${esc(r.mitigation)}</td>
    </tr>`).join("");
  $("tbl").querySelector("tbody").innerHTML = body ||
    '<tr><td colspan="10" class="empty">조건에 맞는 리스크가 없습니다.</td></tr>';
}

function summaries() {
  const project = $("fProject").value;
  const items = DATA.summaries.filter((s) => !project || s.project === project);
  $("summaries").innerHTML = items.length ? items.map((s) => `
    <details class="sumdoc">
      <summary>${esc(s.docTitle)}
        <span class="meta">— ${esc(s.projectLabel)}${s.docType ? " · " + esc(s.docType) : ""}
        · 리스크 ${s.riskCount}건</span></summary>
      <p>${esc(s.summary)}</p>
      ${s.keyPoints && s.keyPoints.length
        ? `<ul>${s.keyPoints.map((k) => `<li>${esc(k)}</li>`).join("")}</ul>` : ""}
      <p class="meta">파일: ${esc(s.fileName)}</p>
    </details>`).join("")
    : '<div class="empty">분석된 문서가 없습니다.</div>';
}

function render() {
  const rows = slice();
  $("count").textContent = `리스크 ${rows.length} / ${DATA.risks.length}건 표시`;
  tiles(rows);
  chartProject(rows);
  chartCategory(rows);
  chartStatus(rows);
  table(rows);
  summaries();
}

// 툴팁 — 값은 표에도 모두 있으므로 보조 수단이다
const tip = $("tip");
document.addEventListener("mousemove", (event) => {
  const target = event.target.closest("[data-tip]");
  if (!target) { tip.style.opacity = 0; return; }
  tip.innerHTML = target.dataset.tip;
  tip.style.opacity = 1;
  const box = tip.getBoundingClientRect();
  tip.style.left = Math.min(event.clientX + 14, window.innerWidth - box.width - 12) + "px";
  tip.style.top = Math.max(event.clientY - box.height - 12, 8) + "px";
});

$("tbl").querySelectorAll("th").forEach((th) => {
  th.addEventListener("click", () => {
    const key = th.dataset.k;
    sortDir = sortKey === key ? -sortDir : 1;
    sortKey = key;
    render();
  });
});

$("themeBtn").addEventListener("click", () => {
  const dark = document.documentElement.dataset.theme === "dark";
  document.documentElement.dataset.theme = dark ? "light" : "dark";
  $("themeBtn").textContent = dark ? "다크 모드" : "라이트 모드";
});

$("meta").textContent =
  `생성 ${DATA.generatedAt} · 문서 ${DATA.docTotal}건(분석 완료 ${DATA.docAnalyzed}건)` +
  ` · 리스크 ${DATA.risks.length}건 · 누적 실행 ${DATA.runCount}회`;
initFilters();
render();
</script>
</body>
</html>
"""
