"use strict";

const formatMoney = new Intl.NumberFormat("ru-RU", {
  style: "currency",
  currency: "RUB",
  minimumFractionDigits: 2,
});
Chart.defaults.font.family = "Rubik, system-ui, sans-serif";

const categoryChart = document.querySelector("#category-chart");
if (categoryChart) {
  const { labels, cents, colors } = JSON.parse(categoryChart.dataset.chart);
  new Chart(categoryChart, {
    type: "doughnut",
    data: {
      labels,
      datasets: [{
        data: cents,
        backgroundColor: colors,
        borderColor: "#fff",
        borderWidth: 3,
        hoverOffset: 3,
      }],
    },
    options: {
      cutout: "74%",
      animation: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: ({ label, raw }) => label + ": " + formatMoney.format(raw / 100),
          },
        },
      },
    },
  });
}

const monthlyChart = document.querySelector("#monthly-chart");
if (monthlyChart) {
  const months = JSON.parse(monthlyChart.dataset.chart);
  new Chart(monthlyChart, {
    type: "line",
    data: {
      labels: months.map(({ label }) => label),
      datasets: [
        { label: "Доходы", data: months.map(({ income }) => income), borderColor: "#6a5fc1" },
        { label: "Расходы", data: months.map(({ expense }) => expense), borderColor: "#fa7faa" },
      ],
    },
    options: {
      maintainAspectRatio: false,
      animation: false,
      interaction: { intersect: false, mode: "index" },
      elements: { line: { tension: 0.22, borderWidth: 3 }, point: { radius: 4 } },
      scales: {
        x: { grid: { display: false } },
        y: {
          beginAtZero: true,
          grid: { color: "#ece8f2" },
          ticks: { callback: (value) => new Intl.NumberFormat("ru-RU").format(value / 100) + " ₽" },
        },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: ({ dataset, raw }) => dataset.label + ": " + formatMoney.format(raw / 100),
          },
        },
      },
    },
  });
}

for (const bar of document.querySelectorAll(".rank-bar canvas")) {
  new Chart(bar, {
    type: "bar",
    data: {
      labels: [""],
      datasets: [{
        data: [Number(bar.dataset.share)],
        backgroundColor: "#6a5fc1",
        borderRadius: 6,
        borderSkipped: false,
        barThickness: 6,
      }],
    },
    options: {
      indexAxis: "y",
      maintainAspectRatio: false,
      animation: false,
      events: [],
      scales: { x: { display: false, min: 0, max: 100 }, y: { display: false } },
      plugins: { legend: { display: false }, tooltip: { enabled: false } },
    },
  });
}
