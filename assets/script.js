const COUNTRIES = [
  { key: "taiwan", label: "대만", defaultCount: 3, defaultFlight: 550000 },
  { key: "singapore", label: "싱가폴", defaultCount: 2, defaultFlight: 850000 },
  { key: "malaysia", label: "말레이시아", defaultCount: 2, defaultFlight: 750000 },
  { key: "india", label: "인도", defaultCount: 3, defaultFlight: 1100000 },
];

const OTHER_DEFAULTS = {
  travelDays: 2,
  programDays: 3,
  hotelNights: 4,
  occupancy: "2",
  hotelRate: 150000,
  mealRate: 50000,
  airportTransfer: 300000,
  dailyLocalTransport: 200000,
  interpreterCount: 2,
  interpreterDailyRate: 300000,
  venueDailyRate: 500000,
  culturalEventRate: 80000,
  giftRate: 30000,
  commsRate: 20000,
  insuranceDailyRate: 5000,
  contingencyPercent: 12,
};

const STORAGE_KEY = "overseasBudgetCalcInputs";
const won = (n) => Math.round(n).toLocaleString("ko-KR") + "원";

function buildCountryInputRows() {
  const body = document.getElementById("country-input-body");
  body.innerHTML = COUNTRIES.map(
    (c) => `
    <tr>
      <td>${c.label}</td>
      <td><input type="number" min="0" id="count-${c.key}" value="${c.defaultCount}"></td>
      <td><input type="number" min="0" id="flight-${c.key}" value="${c.defaultFlight}"></td>
    </tr>`
  ).join("");
}

function applyDefaults() {
  buildCountryInputRows();
  for (const [id, val] of Object.entries(OTHER_DEFAULTS)) {
    const el = document.getElementById(id);
    if (el) el.value = val;
  }
}

function readInputs() {
  const countries = COUNTRIES.map((c) => ({
    ...c,
    count: Number(document.getElementById(`count-${c.key}`).value) || 0,
    flightRate: Number(document.getElementById(`flight-${c.key}`).value) || 0,
  }));
  const num = (id) => Number(document.getElementById(id).value) || 0;
  return {
    countries,
    travelDays: num("travelDays"),
    programDays: num("programDays"),
    hotelNights: num("hotelNights"),
    occupancy: num("occupancy") || 1,
    hotelRate: num("hotelRate"),
    mealRate: num("mealRate"),
    airportTransfer: num("airportTransfer"),
    dailyLocalTransport: num("dailyLocalTransport"),
    interpreterCount: num("interpreterCount"),
    interpreterDailyRate: num("interpreterDailyRate"),
    venueDailyRate: num("venueDailyRate"),
    culturalEventRate: num("culturalEventRate"),
    giftRate: num("giftRate"),
    commsRate: num("commsRate"),
    insuranceDailyRate: num("insuranceDailyRate"),
    contingencyPercent: num("contingencyPercent"),
  };
}

function calculate(inputs) {
  const totalPeople = inputs.countries.reduce((s, c) => s + c.count, 0);
  const totalDays = inputs.travelDays + inputs.programDays;

  const flightTotal = inputs.countries.reduce((s, c) => s + c.count * c.flightRate, 0);
  const rooms = totalPeople > 0 ? Math.ceil(totalPeople / inputs.occupancy) : 0;
  const hotelTotal = rooms * inputs.hotelRate * inputs.hotelNights;
  const mealsTotal = totalPeople * inputs.mealRate * totalDays;
  const transportTotal = inputs.airportTransfer + inputs.dailyLocalTransport * inputs.programDays;
  const interpretationTotal = inputs.interpreterCount * inputs.interpreterDailyRate * inputs.programDays;
  const venueTotal = inputs.venueDailyRate * inputs.programDays;
  const culturalTotal = totalPeople * inputs.culturalEventRate;
  const giftsTotal = totalPeople * inputs.giftRate;
  const commsTotal = totalPeople * inputs.commsRate;
  const insuranceTotal = totalPeople * inputs.insuranceDailyRate * totalDays;

  const categories = [
    { key: "flight", label: "항공료", value: flightTotal },
    { key: "hotel", label: "숙박비", value: hotelTotal },
    { key: "meals", label: "식비", value: mealsTotal },
    { key: "transport", label: "국내 이동", value: transportTotal },
    { key: "interpretation", label: "통역비", value: interpretationTotal },
    { key: "venue", label: "대관/장비비", value: venueTotal },
    { key: "cultural", label: "문화행사/환영만찬", value: culturalTotal },
    { key: "gifts", label: "기념품/자료", value: giftsTotal },
    { key: "comms", label: "통신비", value: commsTotal },
    { key: "insurance", label: "여행자보험", value: insuranceTotal },
  ];

  const subtotal = categories.reduce((s, c) => s + c.value, 0);
  const contingency = subtotal * (inputs.contingencyPercent / 100);
  const grandTotal = subtotal + contingency;
  categories.push({ key: "contingency", label: "예비비", value: contingency });

  const commonTotal =
    hotelTotal + mealsTotal + transportTotal + interpretationTotal + venueTotal +
    culturalTotal + giftsTotal + commsTotal + insuranceTotal + contingency;

  const countryBreakdown = inputs.countries.map((c) => {
    const shareRatio = totalPeople > 0 ? c.count / totalPeople : 0;
    const flight = c.count * c.flightRate;
    const allocatedCommon = commonTotal * shareRatio;
    const total = flight + allocatedCommon;
    return {
      label: c.label,
      count: c.count,
      flight,
      allocatedCommon,
      total,
      perPerson: c.count > 0 ? total / c.count : 0,
    };
  });

  return { totalPeople, totalDays, categories, subtotal, contingency, grandTotal, countryBreakdown };
}

function renderBarChart(container, items) {
  const max = Math.max(...items.map((i) => i.value), 1);
  container.innerHTML = items
    .map((i) => {
      const pct = Math.max((i.value / max) * 100, 1);
      return `
      <div class="bar-row">
        <div class="bar-label">${i.label}</div>
        <div class="bar-track" title="${i.label}: ${won(i.value)}">
          <div class="bar-fill" style="width:${pct}%"></div>
          <div class="bar-value">${won(i.value)}</div>
        </div>
      </div>`;
    })
    .join("");
}

function renderSummary(result) {
  const cards = [
    { label: "총 예산", value: won(result.grandTotal) },
    { label: "소계 (예비비 제외)", value: won(result.subtotal) },
    { label: "예비비", value: won(result.contingency) },
    { label: "총 인원", value: `${result.totalPeople}명` },
    { label: "1인당 평균", value: result.totalPeople ? won(result.grandTotal / result.totalPeople) : "-" },
  ];
  document.getElementById("summary-cards").innerHTML = cards
    .map((c) => `<div class="summary-card"><div class="label">${c.label}</div><div class="value">${c.value}</div></div>`)
    .join("");
}

function renderCategoryTable(result) {
  const tbody = document.querySelector("#category-table tbody");
  tbody.innerHTML = result.categories
    .map(
      (c) =>
        `<tr><td>${c.label}</td><td>${won(c.value)}</td><td>${result.grandTotal ? ((c.value / result.grandTotal) * 100).toFixed(1) : "0.0"}%</td></tr>`
    )
    .join("");
}

function renderCountryTable(result) {
  const tbody = document.querySelector("#country-output-table tbody");
  tbody.innerHTML = result.countryBreakdown
    .map(
      (c) =>
        `<tr><td>${c.label}</td><td>${c.count}명</td><td>${won(c.flight)}</td><td>${won(c.allocatedCommon)}</td><td>${won(c.total)}</td><td>${won(c.perPerson)}</td></tr>`
    )
    .join("");
}

function runCalculation() {
  const inputs = readInputs();
  const result = calculate(inputs);
  renderSummary(result);
  renderBarChart(document.getElementById("category-chart"), result.categories.map((c) => ({ label: c.label, value: c.value })));
  renderCategoryTable(result);
  renderBarChart(
    document.getElementById("country-chart"),
    result.countryBreakdown.map((c) => ({ label: c.label, value: c.total }))
  );
  renderCountryTable(result);
  saveInputsToStorage();
  return result;
}

function saveInputsToStorage() {
  const inputs = readInputs();
  localStorage.setItem(STORAGE_KEY, JSON.stringify(inputs));
}

function loadInputsFromStorage() {
  const raw = localStorage.getItem(STORAGE_KEY);
  if (!raw) return false;
  try {
    const inputs = JSON.parse(raw);
    buildCountryInputRows();
    inputs.countries.forEach((c) => {
      const countEl = document.getElementById(`count-${c.key}`);
      const flightEl = document.getElementById(`flight-${c.key}`);
      if (countEl) countEl.value = c.count;
      if (flightEl) flightEl.value = c.flightRate;
    });
    for (const key of Object.keys(OTHER_DEFAULTS)) {
      const el = document.getElementById(key);
      if (el && inputs[key] !== undefined) el.value = inputs[key];
    }
    return true;
  } catch {
    return false;
  }
}

function exportCsv(result) {
  const lines = [["구분", "항목", "금액(원)"]];
  result.categories.forEach((c) => lines.push(["항목별", c.label, Math.round(c.value)]));
  lines.push(["합계", "총 예산", Math.round(result.grandTotal)]);
  lines.push([]);
  lines.push(["국가", "인원", "항공료", "공통비 배분", "합계", "1인당"]);
  result.countryBreakdown.forEach((c) =>
    lines.push([c.label, c.count, Math.round(c.flight), Math.round(c.allocatedCommon), Math.round(c.total), Math.round(c.perPerson)])
  );
  const csv = lines.map((row) => row.join(",")).join("\n");
  const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "overseas_visit_budget.csv";
  a.click();
  URL.revokeObjectURL(url);
}

function initTheme() {
  const btn = document.getElementById("theme-toggle");
  const stored = localStorage.getItem("theme");
  if (stored) document.documentElement.setAttribute("data-theme", stored);
  btn.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme") ||
      (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("theme", next);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initTheme();
  if (!loadInputsFromStorage()) {
    applyDefaults();
  }
  let currentResult = runCalculation();

  document.getElementById("calc-btn").addEventListener("click", () => {
    currentResult = runCalculation();
  });
  document.getElementById("reset-btn").addEventListener("click", () => {
    localStorage.removeItem(STORAGE_KEY);
    applyDefaults();
    currentResult = runCalculation();
  });
  document.getElementById("csv-btn").addEventListener("click", () => {
    exportCsv(currentResult);
  });
  document.getElementById("print-btn").addEventListener("click", () => {
    window.print();
  });
});
