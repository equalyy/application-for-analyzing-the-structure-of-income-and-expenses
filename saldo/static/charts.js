"use strict";

const formatMoney = new Intl.NumberFormat("ru-RU", {
  style: "currency",
  currency: "RUB",
  minimumFractionDigits: 2,
});
Chart.defaults.font.family = "Rubik, system-ui, sans-serif";

const composition = document.querySelector(".composition");
if (composition) {
  const switches = composition.querySelectorAll("[data-chart-type]");
  const views = composition.querySelectorAll(".composition-view");
  const selectedType = document.querySelector('.date-form input[name="type"]');
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let chart;

  function drawCategoryChart(view) {
    chart?.destroy();
    chart = undefined;

    const canvas = view.querySelector("canvas");
    if (!canvas) return;

    const { labels, cents, colors } = JSON.parse(canvas.dataset.chart);
    chart = new Chart(canvas, {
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
        maintainAspectRatio: false,
        animation: reducedMotion.matches ? false : {
          duration: 650,
          easing: "easeOutCubic",
          animateRotate: true,
          animateScale: true,
        },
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

  drawCategoryChart(composition.querySelector('.composition-view[aria-hidden="false"]'));

  for (const link of switches) {
    link.addEventListener("click", (event) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();

      const activeView = document.getElementById(link.getAttribute("aria-controls"));
      if (!link.hasAttribute("aria-current")) {
        composition.querySelector("[data-chart-type][aria-current]").removeAttribute("aria-current");
        link.setAttribute("aria-current", "true");
        for (const view of views) {
          view.setAttribute("aria-hidden", String(view !== activeView));
        }
        selectedType.value = link.dataset.chartType;
        history.replaceState(history.state, "", link.href);
      }

      drawCategoryChart(activeView);
    });
  }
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
