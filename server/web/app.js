(() => {
  "use strict";

  const DEVICE_KEY = "smartmed_lab_device_id";
  const SECRET_KEY = "smartmed_lab_device_secret";

  let deviceId = sessionStorage.getItem(DEVICE_KEY) || "";
  let deviceSecret = sessionStorage.getItem(SECRET_KEY) || "";
  let selectedAllergies = new Set();
  let currentScanDraft = null;
  let currentSchedule = null;
  let eventSource = null;
  let reconnectTimer = null;
  let lastVerifiedSlot = "morning";

  const VERDICT_LABEL_ZH = {
    MATCH: "核對符合",
    COUNT_MISMATCH: "顆數不符",
    LOOKALIKE_CONFIRM_IMPRINT: "外觀相似請核對刻字",
    LOW_CONFIDENCE_RETRY: "請重拍",
    NO_ACTIVE_SLOT: "尚未排藥",
  };

  const SEVERITY_LABEL_ZH = {
    CRITICAL: "危急",
    HIGH: "高風險",
    MODERATE: "注意",
    CLEAR: "正常",
    SAFE: "正常",
    COMPLETED: "已完成",
  };

  const TIMING_LABEL_ZH = {
    PC: "飯後",
    AC: "飯前",
    HS: "睡前",
    PRN: "必要時",
  };

  const EVENT_LABEL_ZH = {
    profile_updated: "已更新個人設定。",
    prescription_saved: "已加入新藥單。",
    prescription_deleted: "已移除藥單。",
    adherence_updated: "已更新服藥紀錄。",
    pill_verified: "已完成藥丸核對。",
    reference_pill_enrolled: "已記錄藥丸外觀。",
    demo_seeded: "已載入範例資料。",
  };

  let startTodayIfPast = true;

  function localTodayStr() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function isPrescriptionExpired(visitDate, meds) {
    if (!visitDate || !/^\d{4}-\d{2}-\d{2}$/.test(visitDate.slice(0, 10))) return false;
    const maxDays = Math.max(1, ...(meds || []).map((m) => Number(m.days || 3)));
    const startMs = Date.parse(`${visitDate.slice(0, 10)}T00:00:00`);
    const endMs = startMs + (maxDays - 1) * 86400000;
    const todayMs = Date.parse(`${localTodayStr()}T00:00:00`);
    return endMs < todayMs;
  }

  function formatEventTime(iso) {
    if (!iso) return "";
    // Show concise YYYY-MM-DD HH:mm without seconds or timezone offset
    const m = String(iso).match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/);
    return m ? `${m[1]} ${m[2]}` : String(iso).slice(0, 16);
  }

  function setStatusLine(id, text, tone = "info") {
    const st = document.getElementById(id);
    if (!st) return;
    st.classList.remove("hidden", "is-warn", "is-danger");
    if (tone === "warn") st.classList.add("is-warn");
    else if (tone === "danger") st.classList.add("is-danger");
    st.textContent = text;
  }

  // Safe DOM builder — never interpolates API strings into innerHTML
  function el(tag, props = {}, children = []) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v === null || v === undefined) continue;
      if (k === "className") node.className = v;
      else if (k === "text") node.textContent = String(v);
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2).toLowerCase(), v);
      else node.setAttribute(k, String(v));
    }
    for (const c of Array.isArray(children) ? children : [children]) {
      if (c === null || c === undefined) continue;
      node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    }
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function elderHeaders(extra = {}) {
    const h = { ...extra };
    if (deviceId) h["X-Device-Id"] = deviceId;
    if (deviceSecret) h["X-Device-Secret"] = deviceSecret;
    return h;
  }

  function setConnState(state, text) {
    const pill = document.getElementById("conn-pill");
    const label = document.getElementById("conn-text");
    pill.classList.remove("is-live", "is-reconnecting");
    if (state === "live") pill.classList.add("is-live");
    else if (state === "reconnecting") pill.classList.add("is-reconnecting");
    label.textContent = text;
  }

  async function parseApiJson(res) {
    let data = {};
    try {
      data = await res.json();
    } catch (_e) {
      data = {};
    }
    if (!res.ok) {
      const msg = (data && data.error && data.error.message_zh) || `請求失敗 (HTTP ${res.status})`;
      const err = new Error(msg);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function calcPackCounts(meds) {
    let whole = 0;
    let half = 0;
    for (const m of meds) {
      const dose = Number(m.dose_per_time || 1);
      if (dose <= 0) {
        whole += 1;
        continue;
      }
      const w = Math.floor(dose);
      const h = dose - w > 1e-3 ? 1 : 0;
      whole += w;
      half += h;
      if (w === 0 && h === 0) whole += 1;
    }
    return { total: whole + half, whole, half };
  }

  function formatPieceCount(counts) {
    const parts = [];
    if (counts.whole > 0) parts.push(`${counts.whole} 整顆`);
    if (counts.half > 0) parts.push(`${counts.half} 半顆`);
    return parts.length ? `${counts.total} 顆（${parts.join(" + ")}）` : "0 顆";
  }

  function formatAppearance(m) {
    const ref = m.reference_pill || {};
    const app = m.appearance || {};
    const color = ref.color_zh || app.color_zh || "";
    const shape = ref.shape_zh || app.shape_zh || "";
    const desc = [color, shape].filter((x) => x && x !== "外觀未定" && x !== "形狀未定").join("");
    const imprint = app.imprint_1 || m.visual_hint || "";
    if (desc && imprint) return `${desc}（刻字：${imprint}）`;
    if (desc) return desc;
    if (imprint) return `刻字 ${imprint}`;
    return "";
  }

  async function ensureLabDevice() {
    if (!deviceId) {
      deviceId = (crypto.randomUUID ? crypto.randomUUID() : `lab-${Date.now()}-${Math.random().toString(16).slice(2)}`);
      sessionStorage.setItem(DEVICE_KEY, deviceId);
    }
    const res = await fetch("/api/v2/auth/device", {
      method: "POST",
      headers: elderHeaders(),
    });
    const data = await parseApiJson(res);
    if (data.device_secret) {
      deviceSecret = data.device_secret;
      sessionStorage.setItem(SECRET_KEY, deviceSecret);
    }
    applyProfileToForm(data.profile || {});
  }

  function applyProfileToForm(profile) {
    const nameEl = document.getElementById("lab-name");
    const ageEl = document.getElementById("lab-age");
    if (nameEl) nameEl.value = profile.elder_name || "";
    if (ageEl) ageEl.value = profile.age !== null && profile.age !== undefined ? String(profile.age) : "";
    selectedAllergies = new Set(profile.allergies || []);
    document.querySelectorAll(".chip-toggle").forEach((btn) => {
      btn.classList.toggle("is-selected", selectedAllergies.has(btn.dataset.allergy));
    });
  }

  function switchView(viewName) {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("is-active", b.dataset.view === viewName));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("is-active", v.id === `view-${viewName}`));
    if (viewName === "warroom") {
      tryLoadWarRoomOverview();
    } else {
      refreshLabMedBox();
    }
  }

  // ---------- Render Safety Alert Boxes ----------
  function buildAlertElement(alert) {
    const sev = alert.severity || "MODERATE";
    const sevClass = sev.toLowerCase();
    const box = el("div", { className: `alert-box ${sevClass}` });
    box.appendChild(
      el("div", { className: "alert-head" }, [
        el("span", { className: `sev-badge ${sev}`, text: SEVERITY_LABEL_ZH[sev] || sev }),
        el("span", { className: "alert-title", text: alert.title_zh || "" }),
      ])
    );
    if (alert.detail_zh) box.appendChild(el("p", { className: "alert-detail", text: alert.detail_zh }));
    if (alert.action_zh) box.appendChild(el("p", { className: "alert-detail", text: `建議：${alert.action_zh}` }));
    if (alert.pharmacist_script_zh) {
      box.appendChild(el("div", { className: "alert-script", text: `可這樣問藥師：「${alert.pharmacist_script_zh}」` }));
    }
    return box;
  }

  function renderSafetySummary(container, safetyReport) {
    clearNode(container);
    if (!safetyReport || !safetyReport.alerts || safetyReport.alerts.length === 0) {
      container.appendChild(
        el("div", { className: "alert-box clear" }, [
          el("strong", { text: "目前未偵測到過敏、重複成分、交互作用或高齡慎用提醒。" }),
        ])
      );
      return;
    }
    for (const a of safetyReport.alerts) {
      container.appendChild(buildAlertElement(a));
    }
  }

  // ---------- Clinic Bag Lab: Scan & Draft Editing ----------
  async function handlePrescriptionFile(file) {
    if (!file) return;
    const status = document.getElementById("rx-status");
    status.classList.remove("hidden");
    status.textContent = "正在辨識藥單內容...";
    document.getElementById("rx-result").classList.add("hidden");

    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/v2/prescriptions/scan", {
        method: "POST",
        headers: elderHeaders(),
        body: fd,
      });
      const data = await parseApiJson(res);
      currentScanDraft = {
        hospital_name: data.hospital_name || "診所藥單",
        clinic_nhi_id: data.clinic_nhi_id || null,
        visit_date: data.visit_date || "",
        meds: data.meds || [],
      };
      status.textContent = `辨識完成，共找到 ${currentScanDraft.meds.length} 項藥品。`;
      renderScanResult(data);
    } catch (err) {
      status.textContent = `辨識失敗：${err.message}`;
    }
  }

  function renderPackSummary(meds) {
    const box = document.getElementById("rx-pack-summary");
    clearNode(box);
    if (!meds || !meds.length) {
      box.classList.add("hidden");
      return;
    }

    const meals = meds.filter((m) => !m.is_prn && m.timing !== "PRN" && Number(m.times_per_day || 1) >= 2);
    const bedtime = meds.filter((m) => !m.is_prn && m.timing !== "PRN" && Number(m.times_per_day || 1) === 1);
    const prn = meds.filter((m) => m.is_prn || m.timing === "PRN");

    box.classList.remove("hidden");
    box.appendChild(el("div", { className: "pack-summary-title", text: "自動分包預覽" }));

    const grid = el("div", { className: "pack-summary-grid" });
    if (meals.length) {
      grid.appendChild(
        el("div", { className: "pack-card" }, [
          el("div", { className: "pack-card-label", text: "三餐包" }),
          el("div", { className: "pack-card-count", text: formatPieceCount(calcPackCounts(meals)) }),
          el("div", { className: "pack-card-meds", text: meals.map((m) => m.name).join("、") }),
        ])
      );
    }
    if (bedtime.length) {
      grid.appendChild(
        el("div", { className: "pack-card" }, [
          el("div", { className: "pack-card-label", text: "睡前包" }),
          el("div", { className: "pack-card-count", text: formatPieceCount(calcPackCounts(bedtime)) }),
          el("div", { className: "pack-card-meds", text: bedtime.map((m) => m.name).join("、") }),
        ])
      );
    }
    if (prn.length) {
      grid.appendChild(
        el("div", { className: "pack-card" }, [
          el("div", { className: "pack-card-label", text: "必要時" }),
          el("div", { className: "pack-card-count", text: formatPieceCount(calcPackCounts(prn)) }),
          el("div", { className: "pack-card-meds", text: prn.map((m) => m.name).join("、") }),
        ])
      );
    }
    box.appendChild(grid);
  }

  function renderScanResult(data) {
    document.getElementById("rx-result").classList.remove("hidden");

    const metaRow = document.getElementById("rx-meta-row");
    clearNode(metaRow);
    metaRow.appendChild(el("span", { className: "meta-tag", text: `院所：${data.hospital_name || "未標註"}` }));
    metaRow.appendChild(el("span", { className: "meta-tag", text: `就醫日期：${data.visit_date || "未標註"}` }));
    metaRow.appendChild(el("span", { className: "meta-tag", text: `共 ${(data.meds || []).length} 項藥品` }));

    const warnBox = document.getElementById("rx-warning-box");
    if (data.warning) {
      warnBox.classList.remove("hidden");
      warnBox.textContent = data.warning;
    } else {
      warnBox.classList.add("hidden");
    }

    const pastBox = document.getElementById("rx-past-date-box");
    clearNode(pastBox);
    if (isPrescriptionExpired(currentScanDraft.visit_date, currentScanDraft.meds)) {
      startTodayIfPast = true;
      const chk = el("input", { type: "checkbox", id: "chk-start-today" });
      chk.checked = true;
      chk.addEventListener("change", () => {
        startTodayIfPast = chk.checked;
      });
      pastBox.classList.remove("hidden");
      pastBox.appendChild(
        el("label", { className: "past-date-label" }, [
          chk,
          el("span", { text: `這張藥單日期已過（${currentScanDraft.visit_date}），改從今天起算以排入右側今日核對` }),
        ])
      );
    } else {
      startTodayIfPast = false;
      pastBox.classList.add("hidden");
    }

    renderPackSummary(currentScanDraft.meds);

    const splitBox = document.getElementById("rx-split-notes");
    clearNode(splitBox);
    const notes = (data.safety_report && data.safety_report.split_pack_notes) || [];
    for (const n of notes) {
      splitBox.appendChild(el("div", { className: "alert-box warn", text: n.note_zh }));
    }

    renderSafetySummary(document.getElementById("rx-safety-box"), data.safety_report);
    renderDraftMedsList(currentScanDraft.meds);
  }

  function renderDraftMedsList(meds) {
    const list = document.getElementById("rx-meds-list");
    clearNode(list);
    if (!meds.length) {
      list.appendChild(el("p", { className: "empty-hint", text: "沒有辨識出藥品，請換一張更清楚、光線更亮的照片。" }));
      return;
    }
    meds.forEach((m, idx) => {
      const row = el("div", { className: `med-row ${m.needs_review ? "needs-review" : ""}` });
      const ingText = (m.ingredients && m.ingredients.length) ? `主成分：${m.ingredients.join("、")}` : "主成分待確認";
      const appText = formatAppearance(m);

      row.appendChild(
        el("div", { className: "med-row-top" }, [
          el("span", { className: "med-name", text: `${idx + 1}. ${m.name}` }),
          el("span", { className: "med-ing", text: ingText }),
        ])
      );

      if (appText || m.needs_review) {
        const parts = [];
        if (appText) parts.push(`外觀：${appText}`);
        if (m.needs_review) parts.push("請手動確認用量");
        row.appendChild(el("div", { className: "med-meta-note", text: parts.join(" · ") }));
      }

      const nameIn = el("input", { type: "text", value: m.name });
      nameIn.addEventListener("change", () => {
        m.name = nameIn.value.trim();
        renderPackSummary(currentScanDraft.meds);
      });

      const doseIn = el("input", { type: "number", step: "0.25", min: "0.25", value: m.dose_per_time });
      doseIn.addEventListener("change", () => {
        m.dose_per_time = Number(doseIn.value) || 1;
        renderPackSummary(currentScanDraft.meds);
      });

      const freqIn = el("input", { type: "number", min: "1", max: "8", value: m.times_per_day });
      freqIn.addEventListener("change", () => {
        m.times_per_day = Number(freqIn.value) || 1;
        renderPackSummary(currentScanDraft.meds);
      });

      const daysIn = el("input", { type: "number", min: "1", max: "180", value: m.days || 3 });
      daysIn.addEventListener("change", () => {
        m.days = Number(daysIn.value) || 3;
      });

      const timingSel = el("select", {}, [
        el("option", { value: "PC", text: "飯後" }),
        el("option", { value: "AC", text: "飯前" }),
        el("option", { value: "HS", text: "睡前" }),
        el("option", { value: "PRN", text: "必要時" }),
      ]);
      timingSel.value = m.is_prn ? "PRN" : (m.timing || "PC");
      timingSel.addEventListener("change", () => {
        m.timing = timingSel.value;
        m.is_prn = timingSel.value === "PRN";
        renderPackSummary(currentScanDraft.meds);
      });

      const editGrid = el("div", { className: "med-edit-grid" }, [
        el("label", { className: "field med-field-name" }, [el("span", { text: "藥品名稱" }), nameIn]),
        el("label", { className: "field" }, [el("span", { text: "每次用量（錠/粒）" }), doseIn]),
        el("label", { className: "field" }, [el("span", { text: "每日次數" }), freqIn]),
        el("label", { className: "field" }, [el("span", { text: "天數" }), daysIn]),
        el("label", { className: "field" }, [el("span", { text: "服用時機" }), timingSel]),
      ]);
      row.appendChild(editGrid);

      list.appendChild(row);
    });
  }

  async function recheckDraftSafety() {
    if (!currentScanDraft) return;
    const status = document.getElementById("rx-status");
    status.textContent = "正在重新檢查用藥安全...";
    try {
      const res = await fetch("/api/v2/prescriptions/preview-safety", {
        method: "POST",
        headers: elderHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(currentScanDraft),
      });
      const data = await parseApiJson(res);
      currentScanDraft.meds = data.meds || [];
      renderPackSummary(currentScanDraft.meds);
      renderSafetySummary(document.getElementById("rx-safety-box"), data.safety_report);
      renderDraftMedsList(currentScanDraft.meds);
      status.textContent = "已更新安全檢查結果。";
    } catch (err) {
      status.textContent = `重查失敗：${err.message}`;
    }
  }

  async function saveDraftPrescription(ackCritical = false) {
    if (!currentScanDraft || !currentScanDraft.meds.length) return;
    const expired = isPrescriptionExpired(currentScanDraft.visit_date, currentScanDraft.meds);
    const useToday = expired && startTodayIfPast;
    const payload = {
      ...currentScanDraft,
      start_date: useToday ? localTodayStr() : currentScanDraft.visit_date,
      acknowledge_critical_alerts: ackCritical,
    };
    try {
      const res = await fetch("/api/v2/prescriptions", {
        method: "POST",
        headers: elderHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(payload),
      });
      if (res.status === 409) {
        const body = await res.json();
        openCriticalDialog(body.error);
        return;
      }
      await parseApiJson(res);
      if (expired && !useToday) {
        setStatusLine("rx-status", "已加入藥箱（因藥單日期已過，未排入今日核對）。", "warn");
      } else {
        setStatusLine("rx-status", "已加入藥箱並排入今日時段，現在可在右側核對藥丸。");
      }
      await refreshLabMedBox();
    } catch (err) {
      setStatusLine("rx-status", `儲存失敗：${err.message}`, "danger");
    }
  }

  function openCriticalDialog(errObj) {
    const dlg = document.getElementById("critical-dialog");
    document.getElementById("critical-dialog-msg").textContent = (errObj && errObj.message_zh) || "偵測到危急過敏警示。";
    const list = document.getElementById("critical-dialog-list");
    clearNode(list);
    const alerts = (errObj && errObj.details && errObj.details.safety_report && errObj.details.safety_report.alerts) || [];
    for (const a of alerts.filter((x) => x.severity === "CRITICAL")) {
      list.appendChild(buildAlertElement(a));
    }
    dlg.showModal();
  }

  // ---------- Clinic Bag Lab: Expected Slot Preview & Verification ----------
  function renderExpectedSlotPreview() {
    const slotKey = document.getElementById("pill-slot-select").value;
    const titleEl = document.getElementById("slot-expected-title");
    const countEl = document.getElementById("slot-expected-count");
    const listEl = document.getElementById("slot-expected-list");
    clearNode(listEl);

    if (!currentSchedule || !currentSchedule.slots) {
      titleEl.textContent = "本時段應服藥丸";
      countEl.textContent = "尚未排藥";
      listEl.appendChild(el("p", { className: "empty-hint", text: "先在左側上傳藥單並點「確認加入藥箱」。" }));
      return;
    }

    const slot = currentSchedule.slots.find((s) => s.slot_key === slotKey);
    const meds = (slot && slot.meds) || [];
    titleEl.textContent = slot ? `${slot.label_zh}應服藥丸` : "本時段應服藥丸";

    if (!meds.length) {
      countEl.textContent = "無應服藥品";
      listEl.appendChild(el("p", { className: "empty-hint", text: "這個時段目前沒有排定要吃的藥。" }));
      return;
    }

    const counts = calcPackCounts(meds);
    countEl.textContent = `應有 ${formatPieceCount(counts)}`;

    for (const m of meds) {
      const appText = formatAppearance(m);
      const timingTxt = TIMING_LABEL_ZH[m.timing] || "";
      const detailParts = [`${m.dose_per_time} ${m.unit || "份"}`];
      if (timingTxt) detailParts.push(timingTxt);
      if (appText) detailParts.push(appText);
      listEl.appendChild(
        el("div", { className: "expected-item" }, [
          el("span", { className: "expected-name", text: m.name }),
          el("span", { className: "expected-meta", text: detailParts.join(" · ") }),
        ])
      );
    }
  }

  async function refreshLabMedBox() {
    const box = document.getElementById("lab-medbox-list");
    try {
      const [rxRes, schRes] = await Promise.all([
        fetch("/api/v2/prescriptions", { headers: elderHeaders() }),
        fetch("/api/v2/schedule/today", { headers: elderHeaders() }),
      ]);
      const rxData = await parseApiJson(rxRes);
      if (schRes.ok) {
        const schData = await schRes.json();
        currentSchedule = schData.schedule || schData;
        renderExpectedSlotPreview();
      }

      const rxs = rxData.prescriptions || [];
      clearNode(box);
      const allMeds = rxs.flatMap((r) => r.meds || []);
      if (!allMeds.length) {
        box.appendChild(el("p", { className: "empty-hint", text: "目前沒有已加入的藥品。" }));
        return;
      }
      for (const m of allMeds) {
        const item = el("div", { className: "medbox-item" });
        const ref = m.reference_pill;
        const thumb = ref && ref.thumbnail_base64
          ? el("img", { className: "pill-thumb", src: ref.thumbnail_base64, alt: m.name })
          : el("div", { className: "pill-thumb-empty", text: "未拍照" });

        const descParts = [`每次 ${m.dose_per_time}${m.unit || "份"}`, m.is_prn ? "必要時" : `一日 ${m.times_per_day} 次`];
        const appText = formatAppearance(m);
        if (appText) descParts.push(appText);

        item.appendChild(
          el("div", { className: "medbox-info" }, [
            thumb,
            el("div", {}, [
              el("div", { className: "med-name", text: m.name }),
              el("div", { className: "med-meta-note", text: descParts.join(" · ") }),
            ]),
          ])
        );

        const fileInput = el("input", { type: "file", accept: "image/jpeg,image/png,image/webp", className: "sr-only" });
        fileInput.addEventListener("change", () => {
          if (fileInput.files && fileInput.files[0]) {
            enrollReferencePill(m.id, m.name, fileInput.files[0]);
          }
        });
        const labelBtn = el("label", { className: "btn btn-outline btn-sm" }, [
          ref ? "重新拍照" : "拍 1 顆建檔",
          fileInput,
        ]);
        item.appendChild(labelBtn);
        box.appendChild(item);
      }
    } catch (err) {
      clearNode(box);
      box.appendChild(el("p", { className: "inline-error", text: `讀取藥箱失敗：${err.message}` }));
    }
  }

  async function enrollReferencePill(medId, medName, file) {
    const status = document.getElementById("pill-status");
    status.classList.remove("hidden");
    status.textContent = `正在記錄「${medName}」的藥丸外觀...`;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch(`/api/v2/prescriptions/meds/${medId}/reference-pill`, {
        method: "POST",
        headers: elderHeaders(),
        body: fd,
      });
      const data = await parseApiJson(res);
      const fp = data.fingerprint || {};
      status.textContent = `已記錄「${medName}」外觀：${fp.color_zh || ""}${fp.shape_zh || ""}。`;
      if (data.lasa_pairs && data.lasa_pairs.length) {
        const lasaList = document.getElementById("pill-lasa-list");
        document.getElementById("pill-verify-output").classList.remove("hidden");
        clearNode(lasaList);
        for (const lp of data.lasa_pairs) {
          lasaList.appendChild(el("div", { className: "alert-box warn", text: lp.warning_zh }));
        }
      }
      await refreshLabMedBox();
    } catch (err) {
      status.textContent = `拍照建檔失敗：${err.message}`;
    }
  }

  async function handlePillVerifyFile(file) {
    if (!file) return;
    const slotKey = document.getElementById("pill-slot-select").value;
    lastVerifiedSlot = slotKey;
    const status = document.getElementById("pill-status");
    status.classList.remove("hidden");
    status.textContent = "正在數藥丸與比對外觀...";

    const fd = new FormData();
    fd.append("file", file);
    fd.append("slot_key", slotKey);
    try {
      const res = await fetch("/api/v2/pills/verify", {
        method: "POST",
        headers: elderHeaders(),
        body: fd,
      });
      const data = await parseApiJson(res);
      document.getElementById("pill-verify-output").classList.remove("hidden");

      const markBtn = document.getElementById("btn-mark-slot-taken");
      // Hide redundant status banner once verdict box renders
      document.getElementById("pill-status").classList.add("hidden");
      if (data.verdict === "NO_ACTIVE_SLOT" || data.verdict === "LOW_CONFIDENCE_RETRY") {
        markBtn.classList.add("hidden");
      } else {
        markBtn.classList.remove("hidden");
      }

      const verdictBox = document.getElementById("pill-verdict-box");
      const clsMap = {
        MATCH: "safe",
        COUNT_MISMATCH: "high",
        LOOKALIKE_CONFIRM_IMPRINT: "warn",
        LOW_CONFIDENCE_RETRY: "warn",
        NO_ACTIVE_SLOT: "warn",
      };
      verdictBox.className = `alert-box ${clsMap[data.verdict] || "warn"}`;
      clearNode(verdictBox);
      const badgeCls = data.verdict === "MATCH" ? "MATCH" : (data.verdict === "COUNT_MISMATCH" ? "HIGH" : "MODERATE");
      const countTxt = (data.expected_half_count > 0 || data.detected_half_count > 0)
        ? `拍到 ${data.detected_whole_count ?? data.detected_count} 整顆 + ${data.detected_half_count ?? 0} 半顆（應有 ${data.expected_whole_count ?? data.expected_count} 整顆 + ${data.expected_half_count ?? 0} 半顆）`
        : `拍到 ${data.detected_count} / 應有 ${data.expected_count} 顆`;
      verdictBox.appendChild(
        el("div", { className: "alert-head" }, [
          el("span", { className: `sev-badge ${badgeCls}`, text: VERDICT_LABEL_ZH[data.verdict] || data.verdict }),
          el("strong", { text: countTxt }),
        ])
      );
      verdictBox.appendChild(el("p", { className: "alert-detail", text: data.summary_zh || "" }));

      const frame = document.getElementById("pill-preview-frame");
      clearNode(frame);
      if (data.annotated_preview_base64 && data.verdict !== "NO_ACTIVE_SLOT") {
        frame.classList.remove("hidden");
        frame.appendChild(el("img", { src: data.annotated_preview_base64, alt: "藥丸核對標註圖" }));
      } else {
        frame.classList.add("hidden");
      }

      const labelsBox = document.getElementById("pill-labels-box");
      clearNode(labelsBox);
      const detPills = data.detected_pills || [];
      if (detPills.length) {
        labelsBox.appendChild(el("div", { className: "subhead-mini", text: "逐顆辨識結果" }));
        for (const dp of detPills) {
          const shapeTxt = dp.is_half_candidate ? `${dp.color_zh}半顆` : `${dp.color_zh}${dp.shape_zh}`;
          const nameTxt = dp.matched_label || "未辨識藥品";
          const isExtra = dp.in_current_slot === false;
          const tagTxt = dp.slot_note_zh || (isExtra ? "非本餐" : "本餐應服");
          const rowCls = isExtra ? "pill-label-row is-extra" : (dp.matched_label ? "pill-label-row is-certain" : "pill-label-row");
          const metaParts = [shapeTxt];
          if (dp.imprint_detected) metaParts.push(`刻字：${dp.imprint_detected}`);
          if (dp.match_reason) metaParts.push(dp.match_reason);

          const rowChildren = [
            el("span", { className: "pill-num", text: `#${dp.index}` }),
          ];
          if (dp.crop_base64) {
            rowChildren.push(
              el("img", { className: "pill-thumb", src: dp.crop_base64, alt: `藥丸 ${dp.index} 放大圖` })
            );
          }
          rowChildren.push(
            el("div", { className: "pill-main-info" }, [
              el("div", { className: "pill-med-name", text: nameTxt }),
              el("div", { className: "pill-sub-meta", text: metaParts.join(" · ") }),
            ])
          );
          rowChildren.push(
            el("span", { className: `pill-slot-tag ${isExtra ? "is-extra" : "is-slot"}`, text: tagTxt })
          );

          const wrap = el("div", { className: `${rowCls} ${dp.crop_base64 ? "has-thumb" : ""}` }, rowChildren);
          if (dp.crop_base64) {
            const proofGridChildren = [
              el("div", { className: "pill-proof-card" }, [
                el("img", { className: "pill-proof-img", src: dp.crop_base64, alt: `${nameTxt} 實拍放大` }),
                el("div", { className: "pill-proof-cap", text: "實拍放大（核對刻字）" }),
              ]),
            ];
            if (dp.ref_image_url) {
              const refImg = el("img", { className: "pill-proof-img", src: dp.ref_image_url, alt: `${nameTxt} 參考圖` });
              const refCard = el("div", { className: "pill-proof-card" }, [
                refImg,
                el("div", { className: "pill-proof-cap", text: "食藥署參考圖" }),
              ]);
              refImg.addEventListener("error", () => {
                refCard.classList.add("hidden");
              });
              proofGridChildren.push(refCard);
            }
            const proofDetails = el("details", { className: "pill-proof-details" }, [
              el("summary", { text: "放大核對外觀" }),
              el("div", { className: "pill-proof-grid" }, proofGridChildren),
            ]);
            wrap.appendChild(proofDetails);
          }
          labelsBox.appendChild(wrap);
        }
      }

      const lasaList = document.getElementById("pill-lasa-list");
      clearNode(lasaList);
      for (const lp of data.lasa_pairs || []) {
        lasaList.appendChild(el("div", { className: "alert-box warn", text: lp.warning_zh }));
      }
    } catch (err) {
      status.textContent = `核對失敗：${err.message}`;
    }
  }

  // ---------- Caregiver War-Room ----------
  async function tryLoadWarRoomOverview() {
    try {
      const res = await fetch("/api/v2/caregiver/overview");
      if (res.status === 401) {
        showPairGate();
        return;
      }
      const data = await parseApiJson(res);
      renderWarRoom(data);
      connectSSE();
    } catch (_err) {
      showPairGate();
    }
  }

  function showPairGate() {
    closeSSE();
    setConnState("idle", "尚未配對");
    document.getElementById("pair-gate").classList.remove("hidden");
    document.getElementById("warroom-body").classList.add("hidden");
  }

  function renderWarRoom(data) {
    document.getElementById("pair-gate").classList.add("hidden");
    document.getElementById("warroom-body").classList.remove("hidden");

    const p = data.profile || {};
    document.getElementById("wr-elder-name").textContent = p.elder_name || "長輩照護總覽";
    const tags = document.getElementById("wr-elder-tags");
    clearNode(tags);
    if (p.age !== null && p.age !== undefined) {
      tags.appendChild(el("span", { className: "meta-tag", text: `${p.age} 歲` }));
    }
    for (const a of p.allergies || []) {
      tags.appendChild(el("span", { className: "sev-badge HIGH", text: `過敏：${a}` }));
    }

    const sr = data.safety_report || {};
    const overall = sr.overall_level || "CLEAR";
    const overallBadge = document.getElementById("wr-overall-badge");
    overallBadge.className = `sev-badge ${overall}`;
    overallBadge.textContent = SEVERITY_LABEL_ZH[overall] || overall;

    const strip = document.getElementById("wr-summary-stats");
    clearNode(strip);
    const c = sr.counts || {};
    strip.appendChild(el("span", { className: "stat-pill", text: `危急 ${c.critical || 0}` }));
    strip.appendChild(el("span", { className: "stat-pill", text: `高風險 ${c.high || 0}` }));
    strip.appendChild(el("span", { className: "stat-pill", text: `注意 ${c.moderate || 0}` }));
    strip.appendChild(el("span", { className: "stat-pill", text: `抗膽鹼負荷 ${sr.total_acb_score || 0}` }));
    if (sr.has_fall_risk) {
      strip.appendChild(el("span", { className: "sev-badge MODERATE", text: "含跌倒風險" }));
    }

    renderSafetySummary(document.getElementById("wr-alerts-list"), sr);
    renderTimeline(data.prescriptions || [], sr);
    renderSlots(data.today_schedule || {});
    renderEvents(data.recent_events || []);
  }

  function renderTimeline(prescriptions, safetyReport) {
    const box = document.getElementById("wr-timeline");
    clearNode(box);
    const allMeds = prescriptions.flatMap((rx) =>
      (rx.meds || []).map((m) => ({ ...m, hospital_name: rx.hospital_name || "處方" }))
    );
    if (!allMeds.length) {
      box.appendChild(el("p", { className: "empty-hint", text: "目前沒有使用中的處方。" }));
      return;
    }

    const riskyNames = new Set();
    for (const a of (safetyReport && safetyReport.alerts) || []) {
      for (const im of a.involved_meds || []) riskyNames.add(im.med_name);
    }

    const toMs = (s) => Date.parse(`${(s || "").slice(0, 10)}T00:00:00Z`);
    const starts = allMeds.map((m) => toMs(m.start_date)).filter((v) => !Number.isNaN(v));
    const ends = allMeds.map((m) => toMs(m.end_date)).filter((v) => !Number.isNaN(v));
    const minMs = Math.min(...starts);
    const maxMs = Math.max(...ends);
    const spanMs = Math.max(86400000, maxMs - minMs + 86400000);

    const table = el("div", { className: "tl-table" });
    table.appendChild(
      el("div", { className: "tl-row" }, [
        el("div", { className: "tl-label muted", text: "院所 / 藥品" }),
        el("div", { className: "tl-axis" }, [
          el("span", { text: new Date(minMs).toISOString().slice(0, 10) }),
          el("span", { text: new Date(maxMs).toISOString().slice(0, 10) }),
        ]),
      ])
    );

    const hospSet = Array.from(new Set(allMeds.map((m) => m.hospital_name)));
    for (const m of allMeds) {
      const s = toMs(m.start_date);
      const e = toMs(m.end_date);
      const leftPct = Math.max(0, ((s - minMs) / spanMs) * 100);
      const widthPct = Math.max(6, ((e - s + 86400000) / spanMs) * 100);
      const barCls = riskyNames.has(m.name) ? "tl-bar risk" : (hospSet.indexOf(m.hospital_name) % 2 === 1 ? "tl-bar alt" : "tl-bar");

      table.appendChild(
        el("div", { className: "tl-row" }, [
          el("div", { className: "tl-label" }, [
            el("strong", { text: m.name }),
            el("span", { className: "muted", text: m.hospital_name }),
          ]),
          el("div", { className: "tl-track" }, [
            el("div", {
              className: barCls,
              style: `left:${leftPct.toFixed(1)}%;width:${Math.min(100 - leftPct, widthPct).toFixed(1)}%`,
              text: `${(m.start_date || "").slice(5)}–${(m.end_date || "").slice(5)}`,
            }),
          ]),
        ])
      );
    }
    box.appendChild(table);
  }

  function renderSlots(schedule) {
    document.getElementById("wr-adh-pct").textContent = `${schedule.adherence_pct || 0}%`;
    const list = document.getElementById("wr-slots-list");
    clearNode(list);
    for (const s of schedule.slots || []) {
      const row = el("div", { className: `slot-row ${s.status}` });
      row.appendChild(
        el("div", { className: "row-between" }, [
          el("strong", { text: `${s.label_zh} (${s.time_hhmm})` }),
          el("span", { className: `sev-badge ${s.status === "COMPLETED" ? "COMPLETED" : ""}`, text: `${s.taken_count}/${s.total_count}` }),
        ])
      );
      const medsTxt = (s.meds && s.meds.length)
        ? s.meds.map((m) => `${m.name} (${m.dose_per_time}${m.unit})`).join("、")
        : "此時段無應服藥品";
      row.appendChild(el("div", { className: "slot-meds-txt", text: medsTxt }));
      list.appendChild(row);
    }
  }

  function renderEvents(events) {
    const feed = document.getElementById("wr-events-list");
    clearNode(feed);
    if (!events.length) {
      feed.appendChild(el("p", { className: "empty-hint", text: "目前尚無動態。" }));
      return;
    }
    for (const ev of [...events].reverse()) {
      const summary = (ev.payload && ev.payload.summary_zh) || EVENT_LABEL_ZH[ev.event_type] || "已更新紀錄。";
      feed.appendChild(
        el("div", { className: "event-item" }, [
          el("div", { className: "event-time", text: formatEventTime(ev.created_at) }),
          el("div", { text: summary }),
        ])
      );
    }
  }

  function closeSSE() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
  }

  function connectSSE() {
    closeSSE();
    eventSource = new EventSource("/api/v2/caregiver/events");
    eventSource.onopen = () => setConnState("live", "即時同步中");
    eventSource.onerror = () => {
      setConnState("reconnecting", "重新連線中...");
    };
    const refresh = () => {
      fetch("/api/v2/caregiver/overview")
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => { if (data) renderWarRoom(data); })
        .catch(() => {});
    };
    for (const evtName of ["prescription_saved", "prescription_deleted", "adherence_updated", "pill_verified", "reference_pill_enrolled", "profile_updated", "demo_seeded"]) {
      eventSource.addEventListener(evtName, refresh);
    }
  }

  // ---------- Event Wiring ----------
  document.addEventListener("DOMContentLoaded", async () => {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    document.querySelectorAll(".chip-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tag = btn.dataset.allergy;
        if (selectedAllergies.has(tag)) selectedAllergies.delete(tag);
        else selectedAllergies.add(tag);
        btn.classList.toggle("is-selected", selectedAllergies.has(tag));
      });
    });

    document.getElementById("btn-save-profile").addEventListener("click", async () => {
      const ageVal = document.getElementById("lab-age").value;
      const body = {
        elder_name: document.getElementById("lab-name").value.trim(),
        age: ageVal === "" ? null : Number(ageVal),
        allergies: Array.from(selectedAllergies),
      };
      try {
        await parseApiJson(await fetch("/api/v2/profile", {
          method: "PUT",
          headers: elderHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify(body),
        }));
        const st = document.getElementById("rx-status");
        st.classList.remove("hidden");
        st.textContent = "設定已儲存。";
      } catch (err) {
        alert(err.message);
      }
    });

    document.getElementById("btn-show-pair-code").addEventListener("click", async () => {
      try {
        const data = await parseApiJson(await fetch("/api/v2/pairing/code", { method: "POST", headers: elderHeaders() }));
        document.getElementById("pair-code-value").textContent = data.pairing_code;
        document.getElementById("pair-code-banner").classList.remove("hidden");
      } catch (err) {
        alert(err.message);
      }
    });

    document.getElementById("btn-hide-pair-code").addEventListener("click", () => {
      document.getElementById("pair-code-banner").classList.add("hidden");
    });

    const openWrBtn = document.getElementById("btn-open-my-warroom");
    if (openWrBtn) {
      openWrBtn.addEventListener("click", async () => {
        const data = await parseApiJson(await fetch("/api/v2/caregiver/follow-device", { method: "POST", headers: elderHeaders() }));
        switchView("warroom");
        renderWarRoom(data.overview);
        connectSSE();
      });
    }

    // Dropzone & file input
    const rxInput = document.getElementById("rx-file-input");
    const dropzone = document.getElementById("rx-dropzone");
    rxInput.addEventListener("change", () => {
      if (rxInput.files && rxInput.files[0]) handlePrescriptionFile(rxInput.files[0]);
      rxInput.value = "";
    });
    dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("is-drag"); });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-drag"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-drag");
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
        handlePrescriptionFile(e.dataTransfer.files[0]);
      }
    });

    document.getElementById("btn-recheck-safety").addEventListener("click", recheckDraftSafety);
    document.getElementById("btn-save-rx").addEventListener("click", () => saveDraftPrescription(false));
    document.getElementById("btn-clear-rx").addEventListener("click", () => {
      currentScanDraft = null;
      document.getElementById("rx-result").classList.add("hidden");
      document.getElementById("rx-status").classList.add("hidden");
    });

    document.getElementById("btn-critical-cancel").addEventListener("click", () => document.getElementById("critical-dialog").close());
    document.getElementById("btn-critical-confirm").addEventListener("click", () => {
      document.getElementById("critical-dialog").close();
      saveDraftPrescription(true);
    });

    // Pill verify & slot selector
    const slotSel = document.getElementById("pill-slot-select");
    slotSel.addEventListener("change", () => {
      lastVerifiedSlot = slotSel.value;
      renderExpectedSlotPreview();
    });

    const pvInput = document.getElementById("pill-verify-input");
    pvInput.addEventListener("change", () => {
      if (pvInput.files && pvInput.files[0]) handlePillVerifyFile(pvInput.files[0]);
      pvInput.value = "";
    });
    document.getElementById("btn-refresh-lab").addEventListener("click", refreshLabMedBox);
    document.getElementById("btn-mark-slot-taken").addEventListener("click", async () => {
      try {
        await parseApiJson(await fetch("/api/v2/adherence/slot", {
          method: "POST",
          headers: elderHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ slot_key: lastVerifiedSlot, status: "TAKEN", verified_by_pill_check: true }),
        }));
        const st = document.getElementById("pill-status");
        st.classList.remove("hidden");
        st.textContent = "已標記這個時段已服藥。";
      } catch (err) {
        alert(err.message);
      }
    });

    // War-Room actions
    document.getElementById("btn-submit-pair").addEventListener("click", async () => {
      const code = document.getElementById("pair-input").value.trim();
      const errEl = document.getElementById("pair-error");
      errEl.classList.add("hidden");
      try {
        const data = await parseApiJson(await fetch("/api/v2/caregiver/pair", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pairing_code: code }),
        }));
        renderWarRoom(data.overview);
        connectSSE();
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
    });

    const triggerDemoSeed = async () => {
      const data = await parseApiJson(await fetch("/api/v2/demo/seed", { method: "POST" }));
      renderWarRoom(data.overview);
      connectSSE();
    };
    document.getElementById("btn-demo-seed").addEventListener("click", triggerDemoSeed);
    document.getElementById("btn-wr-demo-seed").addEventListener("click", triggerDemoSeed);

    document.getElementById("btn-follow-lab").addEventListener("click", async () => {
      const data = await parseApiJson(await fetch("/api/v2/caregiver/follow-device", { method: "POST", headers: elderHeaders() }));
      renderWarRoom(data.overview);
      connectSSE();
    });

    document.getElementById("btn-sim-adherence").addEventListener("click", async () => {
      await fetch("/api/v2/demo/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "adherence", slot_key: "noon" }),
      });
    });

    document.getElementById("btn-sim-pill").addEventListener("click", async () => {
      await fetch("/api/v2/demo/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "pill_verify", slot_key: "noon" }),
      });
    });

    document.getElementById("btn-wr-unpair").addEventListener("click", showPairGate);

    await ensureLabDevice();
    await refreshLabMedBox();
  });
})();
