/* Muscle Memory runtime: chart rendering (charts.js) + mobile nav (nav.js). Needs Chart.js 4, chartjs-adapter-date-fns and chartjs-plugin-annotation loaded first for charts. */
/* ToneGet charts. Renders every <canvas data-chart="id"> from the JSON in
 * <script type="application/json" id="id-data">. Exposes only renderCharts().
 * Series colours come from CSS custom properties (--c-<name>) in app.css. */
(function () {
  "use strict";

  var DAY = 86400000;

  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }
  function color(key) { return cssVar("--c-" + key) || cssVar("--text-secondary"); }
  function alpha(hex, a) {
    var h = hex.replace("#", "");
    if (h.length === 3) h = h.split("").map(function (c) { return c + c; }).join("");
    var n = parseInt(h, 16);
    return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + a + ")";
  }
  function ms(iso) { return new Date(iso + "T00:00:00").getTime(); }
  function fmt(v) {
    if (v === null || v === undefined) return "–";
    var a = Math.abs(v);
    if (a >= 1e6) return (v / 1e6).toFixed(2).replace(/\.?0+$/, "") + "M";
    if (a >= 1e4) return (v / 1e3).toFixed(1).replace(/\.0$/, "") + "k";
    return Math.round(v).toLocaleString();
  }
  function isCompact(chart) { return chart.width < 560; }

  /* Value labels at line ends: a colour dot (identity) + text in text ink. */
  var endLabels = {
    id: "toneEndLabels",
    afterDatasetsDraw: function (chart) {
      if (!chart.options.plugins.toneEndLabels || isCompact(chart)) return;
      var ctx = chart.ctx, items = [];
      chart.data.datasets.forEach(function (ds, i) {
        var meta = chart.getDatasetMeta(i);
        if (meta.hidden || !meta.data.length) return;
        var pt = meta.data[meta.data.length - 1];
        items.push({ x: pt.x, y: pt.y, text: ds.label + " " + fmt(ds.data[ds.data.length - 1].y), color: ds.borderColor });
      });
      items.sort(function (a, b) { return a.y - b.y; });
      for (var k = 1; k < items.length; k++) {           // keep labels >= 15px apart
        if (items[k].y - items[k - 1].y < 15) items[k].y = items[k - 1].y + 15;
      }
      ctx.save();
      ctx.font = "600 12px " + cssVar("--font");
      ctx.textBaseline = "middle";
      items.forEach(function (it) {
        ctx.fillStyle = it.color;
        ctx.beginPath(); ctx.arc(it.x + 8, it.y, 3.5, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = cssVar("--text-primary");
        ctx.fillText(it.text, it.x + 15, it.y);
      });
      ctx.restore();
    }
  };

  /* Neon glow: a coloured shadow under each line dataset (bars stay crisp). */
  var glow = {
    id: "toneGlow",
    beforeDatasetDraw: function (chart, args) {
      var ds = chart.data.datasets[args.index];
      if (chart.config.type !== "line" || !ds.showLine) return;
      var ctx = chart.ctx;
      ctx.save();
      ctx.shadowColor = alpha(ds.borderColor, 0.6);
      ctx.shadowBlur = ds.borderWidth >= 3 ? 12 : 8;
    },
    afterDatasetDraw: function (chart, args) {
      var ds = chart.data.datasets[args.index];
      if (chart.config.type !== "line" || !ds.showLine) return;
      chart.ctx.restore();
    }
  };

  /* Vertical gradient between two alphas of one colour; flat until the chart has laid out. */
  function vGradient(c, topA, bottomA) {
    return function (context) {
      var area = context.chart.chartArea;
      if (!area) return alpha(c, (topA + bottomA) / 2);
      var g = context.chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
      g.addColorStop(0, alpha(c, topA));
      g.addColorStop(1, alpha(c, bottomA));
      return g;
    };
  }

  function annotations(cfg) {
    var out = {}, muted = cssVar("--text-muted"), surface = cssVar("--surface-1"), font = cssVar("--font");
    var eras = cfg.eras || [];
    var eraColors = ["--era-0", "--era-1", "--era-2", "--era-3", "--era-4"];
    function showLabel(ctx) { return !isCompact(ctx.chart); }
    if (eras.length && cfg.xmin && ms(cfg.xmin) < ms(eras[0].start)) {
      out.preEra = { type: "box", xMin: ms(cfg.xmin), xMax: ms(eras[0].start), backgroundColor: "rgba(0,0,0,0.22)",
        borderWidth: 0, drawTime: "beforeDatasetsDraw" };
    }
    eras.forEach(function (e, i) {
      var c = cssVar(eraColors[i % eraColors.length]);
      out["era" + i] = {
        type: "box", xMin: ms(e.start), xMax: ms(e.end) + DAY, backgroundColor: alpha(c, 0.09),
        borderWidth: 0, drawTime: "beforeDatasetsDraw",
        label: cfg.eraLabels ? { display: showLabel, content: e.label, position: { x: "start", y: "start" },
          color: c, font: { size: 11, weight: "700", family: font }, padding: 4 } : { display: false }
      };
    });
    (cfg.markers || []).forEach(function (mk, i) {
      out["mk" + i] = {
        type: "line", scaleID: "x", value: ms(mk.date), borderColor: mk.is_baseline ? cssVar("--text-secondary") : muted,
        borderWidth: mk.is_baseline ? 2 : 1, borderDash: mk.is_baseline ? [] : [4, 4],
        label: { display: showLabel, content: mk.label, position: "end", backgroundColor: surface,
          color: cssVar("--text-secondary"), font: { size: 11, family: font }, padding: 3 }
      };
    });
    (cfg.callouts || []).forEach(function (c, i) {
      out["co" + i] = {
        type: "label", xValue: ms(c.date), yValue: c.value, content: c.text, yAdjust: -16,
        display: showLabel,
        backgroundColor: surface, borderColor: cssVar("--warn"), borderWidth: 1, borderRadius: 6,
        color: cssVar("--text-primary"), font: { size: 11, weight: "600", family: font }, padding: 5
      };
    });
    return out;
  }

  function buildConfig(cfg) {
    var grid = cssVar("--grid"), muted = cssVar("--text-muted"), font = cssVar("--font");
    var isLine = cfg.type === "line";
    var aligned = !!(cfg.endLabels || cfg.alignEnd);       // shares the strength chart's x geometry
    var shift = !isLine && cfg.unit === "month" ? 14 * DAY : 0;  // centre monthly bars mid-month
    var pad = aligned ? 0 : (isLine ? 0 : (cfg.unit === "month" ? 16 : 4) * DAY);
    var eraTop = cfg.eraLabels && (cfg.eras || []).length ? 18 : 4;
    var datasets = cfg.datasets.map(function (ds) {
      var c = color(ds.color);
      var data = ds.data.map(function (p) { return { x: ms(p.x) + shift, y: p.y }; });
      if (isLine) {
        var hero = ds.color === "overall" && !ds.points;
        return { label: ds.label, data: data, borderColor: c, backgroundColor: hero ? vGradient(c, 0.22, 0) : c,
          fill: hero ? "start" : false, borderWidth: hero ? 3 : 2,
          borderDash: ds.dash ? [6, 4] : [], showLine: !ds.points, stepped: ds.step ? "before" : false,
          pointRadius: ds.points ? 4.5 : (data.length > 40 || ds.step ? 0 : 2.5), pointHoverRadius: 6,
          pointBackgroundColor: c, pointBorderColor: cssVar("--surface-1"), pointBorderWidth: ds.points ? 2 : 0,
          pointHitRadius: 10, tension: 0, spanGaps: true };
      }
      return { label: ds.label, data: data, backgroundColor: vGradient(c, 1, 0.72), borderColor: cssVar("--surface-1"),
        borderWidth: cfg.stacked ? { top: 2 } : 0, borderRadius: 3, borderSkipped: "start",
        maxBarThickness: 36, categoryPercentage: 0.85, barPercentage: 0.9 };
    });
    var x = { type: "time", grid: { color: grid, drawTicks: false }, border: { display: false },
      ticks: {
        color: muted, maxRotation: 0, autoSkipPadding: 18,
        font: { family: font, size: function (ctx) { return isCompact(ctx.chart) ? 10 : 11; } },
        maxTicksLimit: function (ctx) { return isCompact(ctx.chart) ? 4 : undefined; }
      },
      time: { tooltipFormat: cfg.unit === "month" ? "MMM yyyy" : "d MMM yyyy" } };
    if (cfg.unit) x.time.unit = cfg.unit;
    if (cfg.xmin) x.min = ms(cfg.xmin) - pad;
    if (cfg.xmax) x.max = ms(cfg.xmax) + pad;
    if (cfg.stacked) x.stacked = true;
    if (aligned) x.offset = false;
    var y = { grid: { color: grid, drawTicks: false }, border: { display: false }, beginAtZero: !!cfg.yZero,
      afterFit: function (scale) { scale.width = isCompact(scale.chart) ? 40 : 52; },
      ticks: {
        color: muted, padding: 6, callback: function (v) { return fmt(v); },
        font: { family: font, size: function (ctx) { return isCompact(ctx.chart) ? 10 : 11; } }
      } };
    if (cfg.stacked) y.stacked = true;
    if (cfg.yLabel) y.title = { display: false, text: cfg.yLabel };
    return {
      type: cfg.type,
      data: { datasets: datasets },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, normalized: true,
        layout: {
          padding: function (ctx) {
            var right = aligned ? (isCompact(ctx.chart) ? 8 : 104) : 6;
            return { right: right, top: eraTop };
          }
        },
        interaction: isLine ? { mode: "index", intersect: false } : { mode: cfg.stacked ? "index" : "nearest", intersect: !cfg.stacked },
        scales: { x: x, y: y },
        plugins: {
          legend: { display: false },
          toneEndLabels: !!cfg.endLabels,
          filler: { drawTime: "beforeDatasetsDraw" },   // area fills under every line, not over them
          tooltip: {
            backgroundColor: cssVar("--surface-2"), borderColor: cssVar("--border"), borderWidth: 1,
            titleColor: cssVar("--text-primary"), bodyColor: cssVar("--text-secondary"), padding: 10,
            boxPadding: 4, usePointStyle: true,
            filter: function (item) { return item.parsed.y !== 0 || !cfg.stacked; },
            callbacks: {
              title: function (items) {
                if (!items.length) return "";
                var d = new Date(items[0].parsed.x - shift);
                return cfg.unit === "month" ? d.toLocaleDateString(undefined, { month: "short", year: "numeric" })
                  : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
              },
              label: function (ctx) {
                return " " + ctx.dataset.label + ": " + Math.round(ctx.parsed.y).toLocaleString() + (cfg.yLabel ? " " + cfg.yLabel : "");
              }
            }
          },
          annotation: { clip: true, annotations: annotations(cfg) }
        }
      },
      plugins: [glow, endLabels]
    };
  }

  /* An accessible table view of the same numbers, collapsed under the chart. */
  function dataTable(cfg) {
    var rows = {}, labels = cfg.datasets.map(function (d) { return d.label; });
    cfg.datasets.forEach(function (ds, i) {
      ds.data.forEach(function (p) { (rows[p.x] = rows[p.x] || [])[i] = p.y; });
    });
    var keys = Object.keys(rows).sort();
    if (!keys.length) return null;
    var det = document.createElement("details");
    det.className = "chart-table";
    var html = "<summary>Data table</summary><div class='table-wrap'><table class='data'><thead><tr><th>Date</th>";
    labels.forEach(function (l) { html += "<th class='num'></th>"; });
    html += "</tr></thead><tbody></tbody></table></div>";
    det.innerHTML = html;
    var ths = det.querySelectorAll("th.num");
    labels.forEach(function (l, i) { ths[i].textContent = l; });
    var tbody = det.querySelector("tbody");
    keys.forEach(function (k) {
      var tr = document.createElement("tr"), td = document.createElement("td");
      td.textContent = k; tr.appendChild(td);
      labels.forEach(function (_, i) {
        var c = document.createElement("td"); c.className = "num";
        var v = rows[k][i]; c.textContent = v === undefined || v === null ? "" : Math.round(v).toLocaleString();
        tr.appendChild(c);
      });
      tbody.appendChild(tr);
    });
    return det;
  }

  function renderCharts() {
    if (!window.Chart) return;
    if (window["chartjs-plugin-annotation"]) window.Chart.register(window["chartjs-plugin-annotation"]);
    document.querySelectorAll("canvas[data-chart]").forEach(function (canvas) {
      var el = document.getElementById(canvas.getAttribute("data-chart") + "-data");
      if (!el || canvas._toneChart) return;
      var cfg = JSON.parse(el.textContent);
      var hasData = cfg.datasets.some(function (d) { return d.data.length; });
      if (!hasData) {
        var p = document.createElement("p");
        p.className = "muted"; p.textContent = "No data in this range.";
        canvas.parentNode.replaceWith(p);
        return;
      }
      canvas._toneChart = new window.Chart(canvas, buildConfig(cfg));
      var table = dataTable(cfg);
      if (table) canvas.parentNode.insertAdjacentElement("afterend", table);
    });

    // Range form: dates switch the preset to Custom; selects apply immediately.
    document.querySelectorAll("form[data-autosubmit]").forEach(function (form) {
      if (form._wired) return;
      form._wired = true;
      var preset = form.querySelector("select[name=range]");
      form.querySelectorAll("input[type=date]").forEach(function (inp) {
        inp.addEventListener("change", function () { if (preset) preset.value = "custom"; });
      });
      form.querySelectorAll("select, input[type=radio]").forEach(function (sel) {
        sel.addEventListener("change", function () { form.submit(); });
      });
    });
  }

  window.MuscleMemory = window.MuscleMemory || {};
  window.MuscleMemory.renderCharts = renderCharts;
  window.renderCharts = renderCharts;  // the app calls the bare name
})();

/* Mobile nav (from nav.js): hamburger toggle for the topbar. Adds .js so CSS
 * can hide the open-by-default nav; Escape and outside click close the menu.
 * MuscleMemory.wireNav(root?) wires the first .topbar under root (default document). */
(function () {
  "use strict";
  document.documentElement.classList.add("js");
  function wireNav(root) {
    root = root || document;
    var header = root.querySelector(".topbar");
    var toggle = root.querySelector(".nav-toggle");
    var nav = header && header.querySelector(".nav");
    if (!header || !toggle || !nav || header._mmNav) return;
    header._mmNav = true;
  function setOpen(open) {
      header.classList.toggle("nav-open", open);
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    }

    toggle.addEventListener("click", function () {
      setOpen(!header.classList.contains("nav-open"));
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") setOpen(false);
    });

    document.addEventListener("click", function (e) {
      if (!header.classList.contains("nav-open")) return;
      if (!header.contains(e.target)) setOpen(false);
    });
  }
  window.MuscleMemory = window.MuscleMemory || {};
  window.MuscleMemory.wireNav = wireNav;
})();

/* Profile auto-save: the topbar form has no Save button. Sex saves on change;
 * bodyweight saves after a pause in typing, or at once on Enter / blur.
 * Invalid or unchanged values never submit.
 * MuscleMemory.wireProfile(root?, delayMs?) wires the first form.profile under root. */
(function () {
  "use strict";
  function wireProfile(root, delayMs) {
    root = root || document;
    delayMs = delayMs == null ? 1000 : delayMs;
    var form = root.querySelector("form.profile");
    if (!form || form._mmProfile) return;
    form._mmProfile = true;
    var sex = form.elements.sex;
    var bw = form.elements.bodyweight;
    var saved = { sex: sex && sex.value, bw: bw && bw.value };
    var timer = null;
    var submitting = false;

    function save() {
      clearTimeout(timer);
      if (submitting || !form.checkValidity()) return;
      if (sex.value === saved.sex && Number(bw.value) === Number(saved.bw)) return;
      submitting = true;
      form.setAttribute("aria-busy", "true");
      form.submit();
    }

    if (sex) sex.addEventListener("change", save);
    if (bw) {
      bw.addEventListener("input", function () {
        clearTimeout(timer);
        timer = setTimeout(save, delayMs);
      });
      bw.addEventListener("change", save);
    }
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      save();
    });
  }
  window.MuscleMemory = window.MuscleMemory || {};
  window.MuscleMemory.wireProfile = wireProfile;
})();
