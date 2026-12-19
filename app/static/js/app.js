/* SDP front-end helpers: loading overlay, sortable tables, upload source toggle, job progress polling. */
(function () {
  "use strict";

  // Loading overlay for long-running form submissions (forms with data-loading="...").
  document.querySelectorAll("form[data-loading]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var overlay = document.getElementById("loading-overlay");
      var text = document.getElementById("loading-text");
      if (text) text.textContent = form.getAttribute("data-loading") || "Working…";
      if (overlay) overlay.hidden = false;
      form.querySelectorAll("button[type=submit]").forEach(function (b) { b.disabled = true; });
    });
  });
  // Back/forward cache restores the overlay state; reset it.
  window.addEventListener("pageshow", function () {
    var overlay = document.getElementById("loading-overlay");
    if (overlay) overlay.hidden = true;
    document.querySelectorAll("form[data-loading] button[type=submit]").forEach(function (b) { b.disabled = false; });
  });

  // Sortable tables: <table data-sortable> with <th class="sortable" data-key> and <td data-sort-value>.
  document.querySelectorAll("table[data-sortable]").forEach(function (table) {
    var headers = table.querySelectorAll("th.sortable");
    headers.forEach(function (th, idx) {
      var colIndex = Array.prototype.indexOf.call(th.parentNode.children, th);
      var trigger = th.querySelector("button") || th;
      trigger.addEventListener("click", function () {
        var current = th.getAttribute("aria-sort");
        var numeric = (th.getAttribute("data-type") || "text") === "number";
        var dir;
        if (current === "descending") dir = "ascending";
        else if (current === "ascending") dir = "descending";
        else dir = numeric ? "descending" : "ascending";  // first click: biggest numbers / A→Z
        headers.forEach(function (h) { h.setAttribute("aria-sort", "none"); });
        th.setAttribute("aria-sort", dir);
        var tbody = table.tBodies[0];
        var rows = Array.prototype.slice.call(tbody.querySelectorAll(":scope > tr[data-row]"));
        var type = th.getAttribute("data-type") || "text";
        rows.sort(function (a, b) {
          var va = a.children[colIndex].getAttribute("data-sort-value");
          var vb = b.children[colIndex].getAttribute("data-sort-value");
          var cmp;
          if (type === "number") { cmp = parseFloat(va) - parseFloat(vb); }
          else { cmp = String(va).localeCompare(String(vb)); }
          if (cmp === 0) { cmp = Number(a.getAttribute("data-index")) - Number(b.getAttribute("data-index")); }
          return dir === "ascending" ? cmp : -cmp;
        });
        rows.forEach(function (r) {
          tbody.appendChild(r);
          var detail = tbody.querySelector('tr[data-detail-for="' + r.id + '"]');
          if (detail) tbody.appendChild(detail);
        });
        table.setAttribute("data-sorted-by", th.getAttribute("data-key") + ":" + dir);
      });
    });
  });

  // Upload page: show the inputs for the selected source.
  var sourceRadios = document.querySelectorAll("input[name=source]");
  function syncSource() {
    var checked = document.querySelector("input[name=source]:checked");
    var value = checked ? checked.value : "file";
    document.querySelectorAll("[data-source-panel]").forEach(function (panel) {
      panel.hidden = panel.getAttribute("data-source-panel") !== value;
    });
  }
  sourceRadios.forEach(function (r) { r.addEventListener("change", syncSource); });
  if (sourceRadios.length) syncSource();
  // Report page while an analysis runs: poll its status, reload when it finishes.
  var progress = document.getElementById("report-progress");
  if (progress) {
    var stageEl = document.getElementById("report-stage");
    var poll = function () {
      fetch(progress.getAttribute("data-status-url"), { headers: { "Accept": "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (data && (data.status === "done" || data.status === "failed")) { window.location.reload(); return; }
          if (data && data.stage && stageEl) stageEl.textContent = data.stage;
          setTimeout(poll, 1500);
        })
        .catch(function () { setTimeout(poll, 5000); });
    };
    setTimeout(poll, 1000);
  }
  // Light / dark theme toggle (the choice is a per-browser convenience).
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var root = document.documentElement;
      var next = root.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-bs-theme", next);
      try { localStorage.setItem("sdp-theme", next); } catch (e) {}
      document.dispatchEvent(new CustomEvent("sdp:theme", { detail: next }));
    });
  });

  // Example repository chips on the upload page fill the URL field.
  document.querySelectorAll("[data-example-url]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var input = document.getElementById("git-url-input");
      if (!input) return;
      input.value = btn.getAttribute("data-example-url");
      var ref = document.getElementById("git-ref-input");
      if (ref) ref.value = btn.getAttribute("data-example-ref") || "";
      input.focus();
    });
  });

  // Report table: filter rows by path text and risk level.
  var table = document.getElementById("report-table");
  var filterInput = document.getElementById("report-filter-input");
  if (table && filterInput) {
    var riskRadios = document.querySelectorAll("input[name=risk-filter]");
    var counter = document.getElementById("report-filter-count");
    var applyFilter = function () {
      var q = filterInput.value.trim().toLowerCase();
      var risk = (document.querySelector("input[name=risk-filter]:checked") || {}).value || "all";
      var shown = 0;
      table.querySelectorAll("tbody > tr[data-row]").forEach(function (row) {
        var ok = (!q || row.getAttribute("data-path").toLowerCase().indexOf(q) !== -1) &&
                 (risk === "all" || row.getAttribute("data-risk") === risk);
        row.classList.toggle("is-filtered", !ok);
        var detail = table.querySelector('tr[data-detail-for="' + row.id + '"]');
        if (detail) detail.classList.toggle("is-filtered", !ok);
        if (ok) shown++;
      });
      if (counter) counter.textContent = shown;
    };
    filterInput.addEventListener("input", applyFilter);
    riskRadios.forEach(function (r) { r.addEventListener("change", applyFilter); });
  }
})();
