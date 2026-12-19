/* Report charts (Chart.js, vendored). Colours come from the CSS theme tokens and follow the
   light/dark toggle. Animations off so screenshots/tests see the final state. */
(function () {
  "use strict";
  var el = document.getElementById("report-data");
  if (!el || typeof Chart === "undefined") return;
  var data = JSON.parse(el.textContent);
  var levels = ["High", "Medium", "Low"];
  var charts = [];
  Chart.defaults.animation = false;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;

  function token(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function draw() {
    charts.forEach(function (c) { c.destroy(); });
    charts = [];
    var COLORS = { High: token("--sdp-high"), Medium: token("--sdp-medium"), Low: token("--sdp-low") };
    var text = token("--sdp-muted"), grid = token("--sdp-border"), surface = token("--sdp-surface");
    Chart.defaults.color = text;

    var riskCanvas = document.getElementById("risk-chart");
    if (riskCanvas) {
      charts.push(new Chart(riskCanvas, {
        type: "doughnut",
        data: {
          labels: levels,
          datasets: [{ data: levels.map(function (k) { return data.risk_counts[k]; }),
                       backgroundColor: levels.map(function (k) { return COLORS[k]; }),
                       borderColor: surface, borderWidth: 3 }]
        },
        options: { maintainAspectRatio: false, cutout: "64%",
                   plugins: { legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 8 } } } }
      }));
      riskCanvas.setAttribute("data-rendered", "true");
    }

    var topCanvas = document.getElementById("top-files-chart");
    if (topCanvas) {
      var short = data.top.map(function (p) { return p.length > 38 ? "…" + p.slice(-37) : p; });
      charts.push(new Chart(topCanvas, {
        type: "bar",
        data: {
          labels: short,
          datasets: [{ label: "Risk score", data: data.top_probs, borderRadius: 4, maxBarThickness: 14,
                       backgroundColor: data.top_risks.map(function (r) { return COLORS[r]; }) }]
        },
        options: {
          indexAxis: "y", maintainAspectRatio: false,
          scales: { x: { min: 0, max: 1, grid: { color: grid }, title: { display: true, text: "Risk score" } },
                    y: { grid: { display: false }, ticks: { autoSkip: false, font: { size: 11 } } } },
          plugins: { legend: { display: false },
                     tooltip: { callbacks: { title: function (items) { return data.top[items[0].dataIndex]; } } } }
        }
      }));
      topCanvas.setAttribute("data-rendered", "true");
    }
  }

  draw();
  document.addEventListener("sdp:theme", draw);
})();
