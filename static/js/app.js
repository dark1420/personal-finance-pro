/* Personal Finance Pro — клиентская логика: тема, модальные формы, удаление, горячие клавиши, калькулятор. */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const PF = (window.PF = window.PF || {});
  const csrf = () => (document.querySelector("[name=csrfmiddlewaretoken]") || {}).value || getCookie("csrftoken");
  function getCookie(n) { const m = document.cookie.match("(^|;)\\s*" + n + "\\s*=\\s*([^;]+)"); return m ? decodeURIComponent(m.pop()) : ""; }
  const icons = () => window.lucide && window.lucide.createIcons();
  PF.icons = icons;

  /* ---------- Истёкшая сессия: сервер отвечает 401 на AJAX — переходим на страницу входа ---------- */
  if (window.fetch && !window.fetch.pfWrapped) {
    const origFetch = window.fetch.bind(window);
    window.fetch = async function (...args) {
      const r = await origFetch(...args);
      const login = r.status === 401 && r.headers.get("X-Login-Url");
      if (login) location.href = login + "?next=" + encodeURIComponent(location.pathname + location.search);
      return r;
    };
    window.fetch.pfWrapped = true;
  }

  /* ---------- Поля сумм: 31000000 -> 31 000 000 прямо при вводе ---------- */
  function fmtMoney(raw) {
    let s = raw.replace(/[^\d.,]/g, "").replace(",", ".");
    const i = s.indexOf(".");
    let int = i < 0 ? s : s.slice(0, i);
    const frac = i < 0 ? null : s.slice(i + 1).replace(/[.,]/g, "").slice(0, 2);
    int = int.replace(/^0+(?=\d)/, "");
    if (int === "" && frac !== null) int = "0";
    int = int.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
    return frac === null ? int : int + "." + frac;
  }
  PF.fmtMoney = fmtMoney;
  document.addEventListener("input", (e) => {
    const el = e.target;
    if (!el.matches || !el.matches("input[data-money]")) return;
    const before = el.value, pos = el.selectionStart == null ? before.length : el.selectionStart;
    const sig = (before.slice(0, pos).match(/[\d.,]/g) || []).length;  // значимых символов слева от курсора
    const after = fmtMoney(before);
    if (after === before) return;
    el.value = after;
    let n = 0, np = 0;
    while (np < after.length && n < sig) { if (/[\d.]/.test(after[np])) n++; np++; }
    try { el.setSelectionRange(np, np); } catch (_) {}
  });

  // уже заполненные поля (фильтры, курсы) тоже показываем с разрядами
  PF.formatMoneyInputs = (root) => (root || document).querySelectorAll("input[data-money]").forEach((el) => { if (el.value) el.value = fmtMoney(el.value); });
  document.addEventListener("DOMContentLoaded", () => PF.formatMoneyInputs());

  /* ---------- Тема ---------- */
  function applyTheme(pref) {
    const dark = pref === "dark" || (pref === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.setAttribute("data-bs-theme", dark ? "dark" : "light");
    document.dispatchEvent(new Event("pf:theme"));
  }
  PF.toggleTheme = function () {
    const next = document.documentElement.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
    try { localStorage.setItem("pf-theme", next); } catch (e) {}
    applyTheme(next);
    const fd = new FormData(); fd.append("theme", next); fd.append("csrfmiddlewaretoken", csrf());
    fetch(document.body.dataset.themeUrl, { method: "POST", body: fd }).catch(() => {});
  };

  /* ---------- Toast ---------- */
  PF.toast = function (text, level) {
    const box = $("#toastBox");
    const el = document.createElement("div");
    el.className = "toast toast-pf " + (level || "info");
    el.setAttribute("role", "alert");
    el.innerHTML = '<div class="d-flex"><div class="toast-body"></div><button type="button" class="btn-close me-2 m-auto" data-bs-dismiss="toast"></button></div>';
    el.querySelector(".toast-body").textContent = text;
    box.appendChild(el);
    const t = new bootstrap.Toast(el, { delay: level === "error" ? 7000 : 4000 });
    el.addEventListener("hidden.bs.toast", () => el.remove());
    t.show();
  };

  /* ---------- Модальные формы ---------- */
  let modal, modalEl, dialogEl, contentEl;
  function ensureModal() {
    modalEl = $("#pfModal"); dialogEl = $("#pfModalDialog"); contentEl = $("#pfModalContent");
    modal = bootstrap.Modal.getOrCreateInstance(modalEl);
  }
  function setContent(html, size) {
    contentEl.innerHTML = html;
    dialogEl.className = "modal-dialog modal-dialog-centered modal-dialog-scrollable" + (size ? " modal-" + size : "");
    const root = contentEl.querySelector("[data-modal-size]");
    if (root) dialogEl.classList.add("modal-" + root.dataset.modalSize);
    icons(); initForm(contentEl);
    const first = contentEl.querySelector("input:not([type=hidden]):not([type=radio]):not([type=checkbox]),select,textarea");
    if (first) setTimeout(() => first.focus(), 250);
  }
  PF.openModal = async function (url) {
    ensureModal();
    setContent('<div class="modal-body py-5 text-center text-muted">Загрузка…</div>');
    modal.show();
    try {
      const r = await fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" } });
      if (!r.ok) throw new Error(r.status);
      setContent(await r.text());
    } catch (e) {
      setContent('<div class="modal-body text-center py-4"><p>Не удалось открыть форму.</p><button class="btn btn-outline-pf" data-bs-dismiss="modal">Закрыть</button></div>');
    }
  };

  function initForm(root) {
    const form = root.querySelector("form[data-pf-form]");
    if (form && !form.dataset.bound) {
      form.dataset.bound = "1";
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const btn = form.querySelector("[type=submit]");
        if (btn) { btn.disabled = true; }
        try {
          const r = await fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Requested-With": "XMLHttpRequest" } });
          const ct = r.headers.get("content-type") || "";
          if (ct.includes("json")) {
            const j = await r.json();
            if (j.ok) { modal.hide(); sessionStorage.setItem("pf-scroll", window.scrollY); location.reload(); return; }
            PF.toast(j.error || "Ошибка", "error");
          } else { setContent(await r.text()); return; }
        } catch (err) { PF.toast("Ошибка сети. Попробуйте ещё раз.", "error"); }
        if (btn) btn.disabled = false;
      });
    }
    // выбор иконки
    $$("[data-icon-picker]", root).forEach((p) => {
      const input = p.querySelector("input");
      p.addEventListener("click", (e) => {
        const b = e.target.closest(".icon-opt"); if (!b) return;
        input.value = b.dataset.icon;
        $$(".icon-opt", p).forEach((x) => x.classList.toggle("active", x === b));
      });
    });
    // выбор цвета
    $$("[data-color-picker]", root).forEach((p) => {
      const input = p.querySelector("input");
      p.addEventListener("click", (e) => { const b = e.target.closest(".color-opt"); if (b) input.value = b.dataset.color; });
    });
    initTxForm(root);
  }

  // Динамика формы операции: категории по типу, валюта счёта, повтор
  function initTxForm(root) {
    const cat = root.querySelector("select[name=category][data-types]");
    if (!cat) return;
    const types = JSON.parse(cat.dataset.types);
    const typeInputs = $$("input[name=type]", root);
    const curType = () => (typeInputs.find((r) => r.checked) || {}).value;
    const sync = () => {
      const t = curType(); if (!t) return;
      let selectedOk = false;
      Array.from(cat.options).forEach((o) => {
        if (!o.value) return;
        const ok = types[o.value] === t;
        o.hidden = !ok; o.disabled = !ok;
        if (ok && o.selected) selectedOk = true;
      });
      if (!selectedOk) {
        // сначала последняя использованная категория этого типа, иначе первая подходящая
        const pref = last[t];
        const f = Array.from(cat.options).find((o) => o.value && String(o.value) === String(pref) && types[o.value] === t)
               || Array.from(cat.options).find((o) => o.value && types[o.value] === t);
        cat.value = f ? f.value : "";
      }
    };
    const last = cat.dataset.last ? JSON.parse(cat.dataset.last) : {};
    typeInputs.forEach((r) => r.addEventListener("change", sync)); sync();

    // Быстрый ввод: известное название подставляет тип, категорию и сумму; кнопки частых трат делают то же
    const title = root.querySelector("input[name=title][data-suggest]");
    const amountEl = root.querySelector("input[name=amount]");
    const fillFrom = (s, force) => {
      const r = typeInputs.find((x) => x.value === s.t);
      if (r && !r.checked) { r.checked = true; sync(); }
      if (s.c) cat.value = String(s.c);
      if (amountEl && s.a && (force || !amountEl.value)) amountEl.value = fmtMoney(String(s.a));
    };
    if (title) {
      const sug = JSON.parse(title.dataset.suggest || "{}");
      const pick = () => { const s = sug[title.value.trim()]; if (s) fillFrom(s, false); };
      title.addEventListener("change", pick);
      title.addEventListener("input", (e) => { if (e.inputType === "insertReplacementText") pick(); });
    }
    $$("[data-quick]", root).forEach((b) => b.addEventListener("click", () => {
      if (title) title.value = b.dataset.title;
      fillFrom({ t: b.dataset.type, c: b.dataset.category, a: b.dataset.amount }, true);
      if (amountEl) amountEl.focus();
    }));
    const acc = root.querySelector("[name=account][data-currencies]");
    const ccy = root.querySelector("#amountCcy");
    if (acc && ccy) {
      const cur = JSON.parse(acc.dataset.currencies);
      const sym = { UZS: "сум", USD: "$", EUR: "€", RUB: "₽" };
      const upd = () => (ccy.textContent = sym[cur[acc.value]] || "");
      acc.addEventListener("change", upd); upd();
    }
    const rep = root.querySelector("input[name=repeat]"), fr = root.querySelector("[data-freq-wrap]");
    if (rep && fr) { const u = () => (fr.style.display = rep.checked ? "" : "none"); rep.addEventListener("change", u); u(); }
  }

  /* ---------- Делегирование кликов ---------- */
  document.addEventListener("click", async (e) => {
    const m = e.target.closest("[data-pf-modal]");
    if (m) { e.preventDefault(); PF.openModal(m.dataset.pfModal); return; }
    const d = e.target.closest("[data-pf-delete]");
    if (d) {
      e.preventDefault();
      if (!(await PF.confirm(d.dataset.pfConfirm || "Удалить? Действие нельзя отменить."))) return;
      const fd = new FormData(); fd.append("csrfmiddlewaretoken", csrf());
      const r = await fetch(d.dataset.pfDelete, { method: "POST", body: fd, headers: { "X-Requested-With": "XMLHttpRequest" } });
      let j = {}; try { j = await r.json(); } catch (_) {}
      if (j.ok) { if (d.dataset.pfRedirect) location.href = d.dataset.pfRedirect; else location.reload(); }
      else PF.toast(j.error || "Не удалось удалить", "error");
      return;
    }
    const c = e.target.closest("[data-confirm]");
    if (c) { if (!(await PF.confirm(c.dataset.confirm))) e.preventDefault(); }
  }, true);

  // Подтверждение для обычных форм (data-confirm на <form>)
  document.addEventListener("submit", async (e) => {
    const f = e.target;
    if (f.dataset.confirmForm && !f.dataset.confirmed) {
      e.preventDefault();
      if (await PF.confirm(f.dataset.confirmForm)) { f.dataset.confirmed = "1"; f.submit(); }
    }
  });

  PF.confirm = function (text) {
    return new Promise((resolve) => {
      const el = $("#confirmModal"); $("#confirmText").textContent = text;
      const inst = bootstrap.Modal.getOrCreateInstance(el); let done = false;
      const ok = $("#confirmOk"); const finish = (v) => { if (done) return; done = true; ok.onclick = null; inst.hide(); resolve(v); };
      ok.onclick = () => finish(true);
      el.addEventListener("hidden.bs.modal", () => finish(false), { once: true });
      inst.show();
    });
  };

  /* ---------- Калькулятор ---------- */
  const calc = { expr: "" };
  function safeEval(expr) {
    const s = expr.replace(/×/g, "*").replace(/÷/g, "/").replace(/,/g, ".").replace(/(\d+(?:\.\d+)?)%/g, "($1/100)");
    if (!/^[0-9+\-*/().\s]+$/.test(s)) return null;
    try { const v = Function('"use strict";return (' + s + ")")(); return Number.isFinite(v) ? v : null; } catch (e) { return null; }
  }
  function calcRender() {
    $("#calcExpr").textContent = calc.expr || "";
    const v = safeEval(calc.expr);
    $("#calcRes").textContent = calc.expr ? (v === null ? "…" : String(Math.round(v * 100) / 100).replace(".", ",")) : "0";
  }
  PF.calcInit = function () {
    const box = $("#calcKeys"); if (!box || box.dataset.ready) return; box.dataset.ready = 1;
    "C ( ) ÷ 7 8 9 × 4 5 6 − 1 2 3 + 0 , % ⌫ =".split(" ").forEach((k) => {
      const b = document.createElement("button"); b.type = "button"; b.textContent = k;
      if ("÷×−+%".includes(k)) b.className = "op"; if (k === "=") b.className = "eq";
      b.addEventListener("click", () => calcKey(k)); box.appendChild(b);
    });
  };
  function calcKey(k) {
    if (k === "C") calc.expr = "";
    else if (k === "⌫") calc.expr = calc.expr.slice(0, -1);
    else if (k === "=") { const v = safeEval(calc.expr); if (v !== null) calc.expr = String(Math.round(v * 100) / 100).replace(".", ","); }
    else calc.expr += k === "−" ? "-" : k;
    calcRender();
  }
  document.addEventListener("keydown", (e) => {
    const m = $("#calcModal"); if (!m || !m.classList.contains("show")) return;
    if (/^[0-9+\-*/().,%]$/.test(e.key)) { calc.expr += e.key === "*" ? "×" : e.key === "/" ? "÷" : e.key; calcRender(); e.preventDefault(); }
    else if (e.key === "Enter") { calcKey("="); e.preventDefault(); }
    else if (e.key === "Backspace") { calcKey("⌫"); e.preventDefault(); }
    else if (e.key === "Escape") { /* закрытие делает bootstrap */ }
  });
  PF.calcToTransaction = function () {
    const v = safeEval(calc.expr); if (v === null || v <= 0) { PF.toast("Сначала посчитайте положительную сумму", "warning"); return; }
    bootstrap.Modal.getOrCreateInstance($("#calcModal")).hide();
    setTimeout(() => PF.openModal(document.body.dataset.txAddUrl + "?amount=" + encodeURIComponent(Math.round(v * 100) / 100)), 300);
  };

  /* ---------- Горячие клавиши ---------- */
  let gPending = false, gTimer;
  document.addEventListener("keydown", (e) => {
    const t = e.target, typing = t.matches && t.matches("input,textarea,select,[contenteditable]");
    if (e.key === "Escape" && typing) { t.blur(); return; }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
    if ($(".modal.show")) return;
    const k = e.key.toLowerCase();
    if (gPending) {
      gPending = false; clearTimeout(gTimer);
      const map = { d: "dashUrl", t: "txUrl", a: "accUrl", b: "budUrl", g: "goalUrl", s: "anUrl", r: "recUrl", c: "catUrl", p: "repUrl", e: "setUrl" };
      const key = map[k]; if (key && document.body.dataset[key]) { location.href = document.body.dataset[key]; e.preventDefault(); }
      return;
    }
    if (k === "n" || k === "т") { e.preventDefault(); PF.openModal(document.body.dataset.txAddUrl); }
    else if (k === "i" || k === "ш") { e.preventDefault(); PF.openModal(document.body.dataset.txAddUrl + "?type=income"); }
    else if (k === "/" ) { e.preventDefault(); const s = $("#globalSearch"); if (s) s.focus(); }
    else if (k === "c" || k === "с") { e.preventDefault(); bootstrap.Modal.getOrCreateInstance($("#calcModal")).show(); }
    else if (k === "t" && false) { }
    else if (k === "m") { PF.toggleTheme(); }
    else if (k === "?") { bootstrap.Modal.getOrCreateInstance($("#helpModal")).show(); }
    else if (k === "g") { gPending = true; gTimer = setTimeout(() => (gPending = false), 1200); }
  });

  /* ---------- Старт ---------- */
  document.addEventListener("DOMContentLoaded", () => {
    icons();
    PF.calcInit();
    $("#calcModal") && $("#calcModal").addEventListener("shown.bs.modal", calcRender);
    $$("#pf-messages span").forEach((s) => PF.toast(s.textContent, s.dataset.level));
    const sc = sessionStorage.getItem("pf-scroll"); if (sc) { window.scrollTo(0, +sc); sessionStorage.removeItem("pf-scroll"); }
    // оповещения о бюджете — один раз за сессию на каждое состояние
    $$("[data-budget-alert]").forEach((a) => {
      const key = "pf-alert-" + a.dataset.budgetAlert;
      if (!sessionStorage.getItem(key)) { sessionStorage.setItem(key, "1"); PF.toast(a.dataset.text, a.dataset.level === "over" ? "error" : "warning"); }
    });
    // автооткрытие формы по ?add=1 (из пустых состояний)
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      if ((document.documentElement.dataset.themePref || "auto") === "auto" && !localStorage.getItem("pf-theme")) applyTheme("auto");
    });
  });
})();
