const COUNTRIES = {
  taiwan: { label: "대만", defaultFlight: 650000 },
  singapore: { label: "싱가폴", defaultFlight: 950000 },
  malaysia: { label: "말레이시아", defaultFlight: 850000 },
  india: { label: "인도", defaultFlight: 1250000 },
};

const OTHER_DEFAULTS = {
  country: "taiwan",
  count: 5,
  flightRate: COUNTRIES.taiwan.defaultFlight,
  travelDays: 2,
  programDays: 3,
  hotelNights: 4,
  occupancy: "2",
  hotelRate: 150000,
  mealRate: 50000,
  airportTransfer: 300000,
  dailyLocalTransport: 200000,
  venueDailyRate: 500000,
  touristRate: 100000,
  culturalEventRate: 80000,
  giftRate: 30000,
  commsRate: 20000,
  insuranceDailyRate: 5000,
  contingencyPercent: 12,
};

const STORAGE_KEY = "overseasBudgetCalcInputs";
const won = (n) => Math.round(n).toLocaleString("ko-KR") + "원";

function applyDefaults() {
  for (const [id, val] of Object.entries(OTHER_DEFAULTS)) {
    const el = document.getElementById(id);
    if (el) el.value = val;
  }
}

function readInputs() {
  const num = (id) => Number(document.getElementById(id).value) || 0;
  return {
    country: document.getElementById("country").value,
    count: num("count"),
    flightRate: num("flightRate"),
    travelDays: num("travelDays"),
    programDays: num("programDays"),
    hotelNights: num("hotelNights"),
    occupancy: num("occupancy") || 1,
    hotelRate: num("hotelRate"),
    mealRate: num("mealRate"),
    airportTransfer: num("airportTransfer"),
    dailyLocalTransport: num("dailyLocalTransport"),
    venueDailyRate: num("venueDailyRate"),
    touristRate: num("touristRate"),
    culturalEventRate: num("culturalEventRate"),
    giftRate: num("giftRate"),
    commsRate: num("commsRate"),
    insuranceDailyRate: num("insuranceDailyRate"),
    contingencyPercent: num("contingencyPercent"),
  };
}

function calculate(inputs) {
  const totalPeople = inputs.count;
  const totalDays = inputs.travelDays + inputs.programDays;

  const flightTotal = totalPeople * inputs.flightRate;
  const rooms = totalPeople > 0 ? Math.ceil(totalPeople / inputs.occupancy) : 0;
  const hotelTotal = rooms * inputs.hotelRate * inputs.hotelNights;
  const mealsTotal = totalPeople * inputs.mealRate * totalDays;
  const transportTotal = inputs.airportTransfer + inputs.dailyLocalTransport * inputs.programDays;
  const venueTotal = inputs.venueDailyRate * inputs.programDays;
  const touristTotal = totalPeople * inputs.touristRate;
  const culturalTotal = totalPeople * inputs.culturalEventRate;
  const giftsTotal = totalPeople * inputs.giftRate;
  const commsTotal = totalPeople * inputs.commsRate;
  const insuranceTotal = totalPeople * inputs.insuranceDailyRate * totalDays;

  const categories = [
    { key: "flight", label: "항공료", value: flightTotal },
    { key: "hotel", label: "숙박비", value: hotelTotal },
    { key: "meals", label: "식비", value: mealsTotal },
    { key: "transport", label: "국내 이동", value: transportTotal },
    { key: "venue", label: "대관/장비비", value: venueTotal },
    { key: "tourist", label: "한국 관광비", value: touristTotal },
    { key: "cultural", label: "문화행사/환영만찬", value: culturalTotal },
    { key: "gifts", label: "기념품/자료", value: giftsTotal },
    { key: "comms", label: "통신비", value: commsTotal },
    { key: "insurance", label: "여행자보험", value: insuranceTotal },
  ];

  const subtotal = categories.reduce((s, c) => s + c.value, 0);
  const contingency = subtotal * (inputs.contingencyPercent / 100);
  const grandTotal = subtotal + contingency;
  categories.push({ key: "contingency", label: "예비비", value: contingency });

  return { totalPeople, totalDays, categories, subtotal, contingency, grandTotal };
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

function runCalculation() {
  const inputs = readInputs();
  const result = calculate(inputs);
  renderSummary(result);
  renderBarChart(document.getElementById("category-chart"), result.categories.map((c) => ({ label: c.label, value: c.value })));
  renderCategoryTable(result);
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
  const lines = [["항목", "금액(원)"]];
  result.categories.forEach((c) => lines.push([c.label, Math.round(c.value)]));
  lines.push(["총 예산", Math.round(result.grandTotal)]);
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

  document.getElementById("country").addEventListener("change", (e) => {
    document.getElementById("flightRate").value = COUNTRIES[e.target.value].defaultFlight;
  });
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
