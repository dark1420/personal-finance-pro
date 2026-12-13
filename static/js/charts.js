/* Рендер диаграмм Chart.js из JSON-блоков <script type="application/json" id="chart-data-*">.
   Все данные приходят из реальных расчётов сервера; тема подхватывается автоматически. */
(function () {
  "use strict";
  const PF = (window.PF = window.PF || {});
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const fmtNum = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
  let CCY = "";
  const short = (v) => {
    const a = Math.abs(v);
    if (a >= 1e9) return (v / 1e9).toFixed(1).replace(".0", "") + " млрд";
    if (a >= 1e6) return (v / 1e6).toFixed(1).replace(".0", "") + " млн";
    if (a >= 1e3) return (v / 1e3).toFixed(0) + " тыс";
    return fmtNum.format(v);
  };
  const money = (v) => fmtNum.format(Math.round(v)) + " " + CCY;
  const charts = [];

  function base() {
    const text = css("--pf-muted"), grid = css("--pf-border");
    Chart.defaults.font.family = '"Inter", system-ui, sans-serif';
    Chart.defaults.color = text;
    return { text, grid };
  }
  function scales(horizontal) {
    const { grid } = base();
    const val = { grid: { color: grid, drawBorder: false }, border: { display: false }, ticks: { callback: short, maxTicksLimit: 6 } };
    const cat = { grid: { display: false }, border: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 14 } };
    return horizontal ? { x: val, y: cat } : { x: cat, y: val };
  }
  const tooltip = () => ({
    backgroundColor: css("--pf-card"), titleColor: css("--pf-text"), bodyColor: css("--pf-text"), borderColor: css("--pf-border"),
    borderWidth: 1, padding: 12, cornerRadius: 12, boxPadding: 5, usePointStyle: true,
    callbacks: { label: (c) => " " + (c.dataset.label ? c.dataset.label + ": " : "") + money(c.parsed.y ?? c.parsed.x ?? c.parsed) },
  });
  function grad(ctx, color) {
    const h = ctx.canvas.clientHeight || 280;
    const g = ctx.createLinearGradient(0, 0, 0, h);
    g.addColorStop(0, color + "55"); g.addColorStop(1, color + "00"); return g;
  }
  const inc = () => css("--pf-income"), exp = () => css("--pf-expense"), pri = () => css("--pf-primary"), acc = () => css("--pf-accent");

  const builders = {
    flow: (d, ctx) => ({ type: "bar", data: { labels: d.labels, datasets: [
      { label: "Доходы", data: d.income, backgroundColor: inc(), borderRadius: 6, maxBarThickness: 22 },
      { label: "Расходы", data: d.expense, backgroundColor: exp(), borderRadius: 6, maxBarThickness: 22 }] },
      options: { scales: scales(), plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 8 } }, tooltip: tooltip() } } }),
    doughnut: (d) => ({ type: "doughnut", data: { labels: d.labels, datasets: [{ data: d.values, backgroundColor: d.colors, borderWidth: 3, borderColor: css("--pf-card"), hoverOffset: 8 }] },
      options: { cutout: "66%", plugins: { legend: { position: "right", labels: { usePointStyle: true, boxWidth: 8, padding: 12 } },
        tooltip: { ...tooltip(), callbacks: { label: (c) => " " + c.label + ": " + money(c.parsed) } } } } }),
    line: (d, ctx) => ({ type: "line", data: { labels: d.labels, datasets: [{ label: d.name || "Баланс", data: d.values, borderColor: pri(), backgroundColor: grad(ctx, pri()), fill: true, tension: .35, pointRadius: 3, pointHoverRadius: 6, pointBackgroundColor: pri(), borderWidth: 2.5 }] },
      options: { scales: scales(), plugins: { legend: { display: false }, tooltip: tooltip() } } }),
    compare: (d) => ({ type: "bar", data: { labels: d.labels, datasets: [
      { label: "Прошлый месяц", data: d.prev, backgroundColor: css("--pf-border"), borderRadius: 8, maxBarThickness: 40 },
      { label: "Текущий месяц", data: d.cur, backgroundColor: [inc(), exp()], borderRadius: 8, maxBarThickness: 40 }] },
      options: { scales: scales(), plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 8 } }, tooltip: tooltip() } } }),
    net: (d) => ({ type: "bar", data: { labels: d.labels, datasets: [{ label: "Чистая прибыль", data: d.values, backgroundColor: d.values.map((v) => (v >= 0 ? inc() : exp())), borderRadius: 6, maxBarThickness: 24 }] },
      options: { scales: scales(), plugins: { legend: { display: false }, tooltip: tooltip() } } }),
    hbar: (d) => ({ type: "bar", data: { labels: d.labels, datasets: [{ label: "Расходы", data: d.values, backgroundColor: d.colors, borderRadius: 8, maxBarThickness: 22 }] },
      options: { indexAxis: "y", scales: scales(true), plugins: { legend: { display: false }, tooltip: tooltip() } } }),
    bar: (d) => ({ type: "bar", data: { labels: d.labels, datasets: [{ label: d.name || "Расходы", data: d.values, backgroundColor: pri(), borderRadius: 8, maxBarThickness: 34 }] },
      options: { scales: scales(), plugins: { legend: { display: false }, tooltip: tooltip() } } }),
  };

  PF.renderCharts = function () {
    charts.splice(0).forEach((c) => c.destroy());
    if (!window.Chart) return;
    base();
    document.querySelectorAll("canvas[data-chart]").forEach((cv) => {
      const src = document.getElementById(cv.dataset.src);
      if (!src) return;
      const payload = JSON.parse(src.textContent);
      CCY = payload.currency || "";
      const data = payload.charts[cv.dataset.key];
      if (!data) return;
      const ctx = cv.getContext("2d");
      const hasData = (data.values && data.values.some((v) => v !== 0)) || (data.income && (data.income.some((v) => v) || data.expense.some((v) => v))) || (data.cur && (data.cur.some((v) => v) || data.prev.some((v) => v)));
      const box = cv.parentElement;
      let msg = box.querySelector(".chart-empty");
      if (!hasData) {
        cv.style.display = "none";
        if (!msg) { msg = document.createElement("div"); msg.className = "chart-empty empty"; msg.innerHTML = "Пока нет данных для графика"; box.appendChild(msg); }
        return;
      }
      cv.style.display = ""; if (msg) msg.remove();
      const cfg = builders[cv.dataset.type](data, ctx);
      cfg.options = Object.assign({ responsive: true, maintainAspectRatio: false, animation: { duration: 700, easing: "easeOutQuart" }, interaction: { mode: "index", intersect: false } }, cfg.options);
      if (cfg.type === "doughnut") cfg.options.interaction = { mode: "nearest", intersect: true };
      charts.push(new Chart(ctx, cfg));
    });
  };
  document.addEventListener("DOMContentLoaded", PF.renderCharts);
  document.addEventListener("pf:theme", PF.renderCharts);
})();
