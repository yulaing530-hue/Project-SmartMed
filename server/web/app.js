(() => {
  "use strict";

  const DEVICE_KEY = "smartmed_lab_device_id";
  const SECRET_KEY = "smartmed_lab_device_secret";
  const UNPAIRED_GATE_KEY = "smartmed_caregiver_unpaired";
  const MAX_FILE_BYTES = 10 * 1024 * 1024;
  const ALLOWED_IMAGE_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

  // Persist credentials in localStorage (migrate smoothly from older sessionStorage)
  function readStored(key) {
    try {
      const localVal = localStorage.getItem(key);
      if (localVal) return localVal;
      const sessVal = sessionStorage.getItem(key);
      if (sessVal) {
        localStorage.setItem(key, sessVal);
        return sessVal;
      }
    } catch (_e) {
      // Storage blocked fallback
    }
    return "";
  }

  function writeStored(key, val) {
    try {
      localStorage.setItem(key, val);
    } catch (_e) {
      // Ignore storage quota errors
    }
  }

  let deviceId = readStored(DEVICE_KEY);
  let deviceSecret = readStored(SECRET_KEY);
  let localProfile = null;
  let monitoredDeviceId = "";
  let selectedAllergies = new Set();
  let currentScanDraft = null;
  let currentSchedule = null;
  let lastOverviewData = null;
  let activeAlertFilter = "ALL";
  let alertsExpanded = false;
  let eventSource = null;
  let reconnectTimer = null;
  let reconnectAttempts = 0;
  let isCaregiverActive = false;
  let lastVerifiedSlot = "morning";
  let verifiedResultSlot = "";
  let slotUserPicked = false;
  let startTodayIfPast = true;
  let rxScanSeq = 0;
  let pendingArchiveRx = null;
  let pendingNicknameMed = null;
  let pairCodeCountdownTimer = null;
  let rateLimitTimer = null;
  let currentUploadPreviewUrl = null;
  let topAlertScriptText = "";
  let demoAutoplayCancelled = false;
  let demoAutoplayRunning = false;
  let demoStepBusy = false;

  const PRESET_ALLERGIES = new Set(["PENICILLIN", "NSAID", "ASPIRIN", "SULFA", "CEPHALOSPORIN"]);

  const ALLERGY_LABEL_ZH = {
    PENICILLIN: "盤尼西林",
    NSAID: "消炎止痛藥",
    ASPIRIN: "阿斯匹靈",
    SULFA: "磺胺類",
    CEPHALOSPORIN: "頭孢菌素類",
    AMOXICILLIN: "安莫西林（盤尼西林類）",
    DICLOFENAC: "雙氯芬酸（消炎止痛藥）",
    IBUPROFEN: "布洛芬（消炎止痛藥）",
    NAPROXEN: "那普洛仙（消炎止痛藥）",
    PARACETAMOL: "乙醯胺酚",
  };

  const VERDICT_LABEL_ZH = {
    MATCH: "核對符合",
    COUNT_MISMATCH: "顆數不符",
    LOOKALIKE_CONFIRM_IMPRINT: "外觀相似請核對刻字",
    LOOKALIKE_FLIP_TO_VERIFY: "請翻面再拍一次",
    LOW_CONFIDENCE_RETRY: "請重拍",
    NO_ACTIVE_SLOT: "尚未排藥",
  };

  const CONFIDENCE_LABEL_ZH = {
    GREEN: "已確認",
    YELLOW: "請對照刻字",
    RED: "未在藥箱中",
    HIGH: "高信心",
    MEDIUM: "待確認",
    LOW: "建議補拍",
  };

  const SEVERITY_LABEL_ZH = {
    CRITICAL: "危急",
    HIGH: "高風險",
    MODERATE: "注意",
    CLEAR: "正常",
    SAFE: "正常",
    COMPLETED: "已完成",
    DUE: "待確認",
    PARTIAL: "部分完成",
    UPCOMING: "未到時間",
    EMPTY: "無排藥",
  };

  const LAYER_LABEL_ZH = {
    L4_ALLERGY: "個人過敏阻擋",
    L1_DUPLICATE: "跨院重複用藥",
    L1_DOSE: "每日劑量提醒",
    L1_MAX_DOSE: "每日劑量提醒",
    L1_DUPLICATE_THERAPY: "同類藥品重複",
    L2_DDI: "藥物交互作用",
    L3_BEERS: "高齡慎用提醒",
    L3_ACB: "嗜睡與跌倒風險",
    L3_ELDERLY: "高齡用藥提醒",
  };

  const TIMING_LABEL_ZH = {
    PC: "飯後",
    AC: "飯前",
    HS: "睡前",
    PRN: "必要時",
  };

  const EVENT_LABEL_ZH = {
    profile_updated: "已更新長輩個人設定。",
    prescription_saved: "已加入新處方。",
    prescription_deleted: "已封存移除處方。",
    adherence_updated: "已更新服藥紀錄。",
    dose_overdue: "偵測到逾期未服藥時段提醒。",
    pill_verified: "已完成藥丸核對。",
    reference_pill_enrolled: "已建立藥丸外觀參考。",
    multi_packet_enrolled: "已完成多包藥丸自動建檔。",
    demo_seeded: "已載入展示案例。",
  };

  // ---------- Utility Helpers ----------
  function localTodayStr() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function localNowTimeStr() {
    const now = new Date();
    return [now.getHours(), now.getMinutes(), now.getSeconds()]
      .map((n) => String(n).padStart(2, "0"))
      .join(":");
  }

  function formatAllergyZh(tag) {
    if (!tag) return "";
    const key = String(tag).trim().toUpperCase();
    return ALLERGY_LABEL_ZH[key] || String(tag).trim();
  }

  function formatLayerZh(layer) {
    if (!layer) return "";
    if (LAYER_LABEL_ZH[layer]) return LAYER_LABEL_ZH[layer];
    const up = String(layer).toUpperCase();
    if (up.includes("ALLERGY")) return "個人過敏阻擋";
    if (up.includes("DDI")) return "藥物交互作用";
    if (up.includes("DUPLICATE") || up.includes("DOSE")) return "跨院重複與劑量";
    if (up.includes("BEERS") || up.includes("ACB") || up.includes("FALL")) return "高齡慎用提醒";
    return "";
  }

  function sanitizeDisplayText(raw) {
    if (!raw) return "";
    return String(raw)
      .replace(/安全等級[：:]\s*CRITICAL/gi, "安全等級：危急")
      .replace(/安全等級[：:]\s*HIGH/gi, "安全等級：高風險")
      .replace(/安全等級[：:]\s*MODERATE/gi, "安全等級：注意")
      .replace(/安全等級[：:]\s*(CLEAR|SAFE)/gi, "安全等級：正常")
      .replace(/Moderate\s*[（(]\s*中度\s*[）)]/gi, "中度")
      .replace(/Major\s*[（(]\s*(?:嚴重|重度)\s*[）)]/gi, "重度")
      .replace(/Minor\s*[（(]\s*輕度\s*[）)]/gi, "輕度")
      .replace(/國際藥物交互作用資料庫\s*DDInter(?:\s*2\.0)?/gi, "國際藥物交互作用資料庫")
      .replace(/\bDDInter(?:\s*2\.0)?\b/gi, "藥物交互作用資料庫")
      .replace(/非類固醇消炎止痛藥\s*[（(]\s*NSAIDs?\s*[）)]/gi, "非類固醇消炎止痛藥")
      .replace(/苯二氮平類\s*[（(]\s*BZD\s*[）)]/gi, "苯二氮平類")
      .replace(/\bZ-drug\s*/gi, "非苯二氮平類")
      .replace(/\bACB\s*總分/gi, "抗膽鹼總分")
      .replace(/\bNSAIDs?\b/gi, "非類固醇消炎止痛藥")
      .replace(/\bPENICILLIN\b/g, "盤尼西林")
      .replace(/\bCEPHALOSPORIN\b/g, "頭孢菌素類")
      .replace(/\bSULFA\b/g, "磺胺類")
      .replace(/\bASPIRIN\b/g, "阿斯匹靈")
      .replace(/\bCRITICAL\b/g, "危急")
      .replace(/\bHIGH\b/g, "高風險")
      .replace(/\bMODERATE\b/g, "注意")
      .replace(/\bCLEAR\b/g, "正常")
      .replace(/\bTAKEN\b/g, "已服藥")
      .replace(/\bSKIPPED\b/g, "略過")
      .replace(/啟動\s*Demo\s*戰情室/gi, "體驗展示案例")
      .replace(/\bDemo\b/gi, "展示案例")
      .replace(/X-Device-Id/gi, "裝置識別資訊")
      .replace(/\b(?:YOLO\w*|DINOv2|ONNX|Conformal|ArUco|SSE|OCR|Watershed|CIELAB|SQLite)\b/gi, "");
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
    const m = String(iso).match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/);
    return m ? `${m[1]} ${m[2]}` : String(iso).slice(0, 16);
  }

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes <= 0) return "";
    if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function validateImageFile(file) {
    if (!file) return "請選擇一張圖片檔案。";
    if (file.size > MAX_FILE_BYTES) {
      return `圖片檔案超過 10 MB 上限（目前約 ${formatBytes(file.size)}），請壓縮或重拍。`;
    }
    const extOk = /\.(jpe?g|png|webp)$/i.test(file.name || "");
    if (file.type && !ALLOWED_IMAGE_TYPES.has(file.type) && !extOk) {
      return "僅支援 JPG、PNG 或 WEBP 格式的圖片。";
    }
    return "";
  }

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

  function svgIcon(pathD, cls = "") {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 20 20");
    svg.setAttribute("aria-hidden", "true");
    if (cls) svg.setAttribute("class", cls);
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", pathD);
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", "currentColor");
    path.setAttribute("stroke-width", "2");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    svg.appendChild(path);
    return svg;
  }

  function clearNode(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function setStatusLine(id, text, tone = "info") {
    const st = document.getElementById(id);
    if (!st) return;
    st.classList.remove("hidden", "is-warn", "is-danger");
    if (tone === "warn") st.classList.add("is-warn");
    else if (tone === "danger") st.classList.add("is-danger");
    st.textContent = text;
  }

  function hideStatusLine(id) {
    const st = document.getElementById(id);
    if (st) st.classList.add("hidden");
  }

  function showToast(message, tone = "info", durationMs = 3400) {
    const region = document.getElementById("toast-region");
    if (!region || !message) return;
    while (region.children.length >= 2) {
      region.removeChild(region.firstChild);
    }
    const item = el("div", {
      className: `toast${tone === "danger" ? " is-danger" : tone === "warn" ? " is-warn" : ""}`,
      onClick: () => {
        if (item.parentNode) item.parentNode.removeChild(item);
      },
      title: "點擊關閉通知",
    }, [
      el("span", { text: message }),
    ]);
    region.appendChild(item);
    setTimeout(() => {
      if (item.parentNode) item.parentNode.removeChild(item);
    }, durationMs);
  }

  async function copyText(text, successMsg = "已複製到剪貼簿。") {
    if (!text) return;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        showToast(successMsg);
        return;
      }
    } catch (_e) {
      // Fallback below
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      showToast(successMsg);
    } catch (_e) {
      showToast("無法自動複製，請手動選取文字。", "warn");
    } finally {
      document.body.removeChild(ta);
    }
  }

  async function withBusy(btn, busyLabel, fn) {
    if (!btn) return fn();
    if (btn.disabled) return;
    const labelEl = btn.querySelector(".btn-label");
    const originalText = labelEl ? labelEl.textContent : btn.textContent;
    const preservedIcons = !labelEl ? Array.from(btn.children).map((c) => c.cloneNode(true)) : [];
    btn.disabled = true;
    btn.classList.add("is-busy");
    btn.setAttribute("aria-busy", "true");
    if (busyLabel) {
      if (labelEl) {
        labelEl.textContent = busyLabel;
      } else if (preservedIcons.length) {
        clearNode(btn);
        for (const ic of preservedIcons) btn.appendChild(ic);
        btn.appendChild(document.createTextNode(busyLabel));
      } else {
        btn.textContent = busyLabel;
      }
    }
    try {
      return await fn();
    } finally {
      if (btn.dataset.lockDisabled !== "1") {
        btn.disabled = false;
      }
      btn.classList.remove("is-busy");
      btn.removeAttribute("aria-busy");
      if (busyLabel) {
        if (labelEl) {
          labelEl.textContent = originalText;
        } else if (preservedIcons.length) {
          clearNode(btn);
          for (const ic of preservedIcons) btn.appendChild(ic);
          btn.appendChild(document.createTextNode(originalText));
        } else {
          btn.textContent = originalText;
        }
      }
    }
  }

  function openImageLightbox(src, title = "圖片預覽") {
    const dlg = document.getElementById("image-dialog");
    const body = document.getElementById("image-dialog-body");
    const titleEl = document.getElementById("image-dialog-title");
    if (!dlg || !body || !src) return;
    clearNode(body);
    body.appendChild(el("img", { src, alt: title }));
    titleEl.textContent = title;
    dlg.showModal();
  }

  function elderHeaders(extra = {}) {
    const h = { ...extra };
    if (deviceId) h["X-Device-Id"] = deviceId;
    if (deviceSecret) h["X-Device-Secret"] = deviceSecret;
    return h;
  }

  async function parseApiJson(res) {
    let data = {};
    try {
      data = await res.json();
    } catch (_e) {
      data = {};
    }
    if (!res.ok) {
      const rawMsg = (data && data.error && data.error.message_zh) || "目前連線不順暢，請稍後再試一次。";
      const friendly = sanitizeDisplayText(rawMsg);
      const err = new Error(friendly);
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

  function formatMedPrimaryName(m) {
    if (!m) return "未命名藥品";
    const candidates = [m.nickname, m.display_name, m.name_zh, m.name];
    for (const c of candidates) {
      const txt = String(c || "").trim();
      if (txt) return txt;
    }
    return "未命名藥品";
  }

  function formatMedOriginalName(m) {
    if (!m || !m.name) return "";
    const orig = String(m.name).trim();
    return orig && orig !== formatMedPrimaryName(m) ? orig : "";
  }

  function formatMedPurpose(m) {
    return (m && m.purpose_zh ? String(m.purpose_zh).trim() : "");
  }

  function openNicknameDialog(med) {
    const dlg = document.getElementById("nickname-dialog");
    const sub = document.getElementById("nickname-dialog-sub");
    const inp = document.getElementById("nickname-dialog-input");
    if (!dlg || !inp || !med) return;
    pendingNicknameMed = med;
    const baseLabel = (med.name_zh || med.name || "").trim();
    if (sub) {
      sub.textContent = baseLabel
        ? `原藥名：${baseLabel}（留空並儲存即可恢復預設中文藥名）`
        : "留空並儲存即可恢復預設中文藥名。";
    }
    inp.value = med.nickname || "";
    dlg.showModal();
    setTimeout(() => inp.focus(), 30);
  }

  async function saveNicknameDialog() {
    const dlg = document.getElementById("nickname-dialog");
    const inp = document.getElementById("nickname-dialog-input");
    const btn = document.getElementById("btn-nickname-save");
    if (!pendingNicknameMed || !inp) return;
    const medId = pendingNicknameMed.id;
    const nickname = inp.value.trim();
    await withBusy(btn, "儲存中...", async () => {
      try {
        const res = await fetch(`/api/v2/prescriptions/meds/${medId}/nickname`, {
          method: "PATCH",
          headers: elderHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ nickname }),
        });
        const data = await parseApiJson(res);
        if (dlg) dlg.close();
        pendingNicknameMed = null;
        showToast(data.message_zh || "已更新藥品稱呼。");
        await refreshLabMedBox();
        if (isCaregiverActive && monitoredDeviceId === deviceId) {
          tryLoadWarRoomOverview(true);
        }
      } catch (err) {
        showToast(`更新稱呼失敗：${err.message}`, "danger");
      }
    });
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

  // ---------- Connection Status & Global Banner ----------
  function setConnState(state, text) {
    const pill = document.getElementById("conn-pill");
    const label = document.getElementById("conn-text");
    const reconnectBtn = document.getElementById("btn-rail-reconnect");
    const banner = document.getElementById("global-conn-banner");
    const bannerText = document.getElementById("global-conn-text");
    if (!pill || !label) return;

    pill.classList.remove("is-live", "is-reconnecting", "is-offline");
    if (state === "live") pill.classList.add("is-live");
    else if (state === "reconnecting") pill.classList.add("is-reconnecting");
    else if (state === "offline") pill.classList.add("is-offline");
    label.textContent = text;

    const showRetry = isCaregiverActive && (state === "reconnecting" || state === "offline");
    if (reconnectBtn) reconnectBtn.classList.toggle("hidden", !showRetry);
    if (banner && bannerText) {
      banner.classList.toggle("hidden", !showRetry);
      banner.classList.toggle("is-danger", state === "offline");
      if (state === "offline") {
        bannerText.textContent = "目前網路已離線，恢復網路後將自動重新同步。";
      } else if (state === "reconnecting") {
        bannerText.textContent = "即時同步暫時中斷，系統正在自動重新連線。";
      }
    }
  }

  function markSyncedNow() {
    const syncEl = document.getElementById("rail-sync-time");
    if (!syncEl) return;
    syncEl.textContent = `最後同步：${localNowTimeStr()}`;
    syncEl.classList.remove("hidden");
  }

  // ---------- Elder Device Auth & Profile State ----------
  async function ensureLabDevice() {
    if (!deviceId) {
      deviceId = (crypto.randomUUID ? crypto.randomUUID() : `lab-${Date.now()}-${Math.random().toString(16).slice(2)}`);
      writeStored(DEVICE_KEY, deviceId);
    }
    try {
      const res = await fetch("/api/v2/auth/device", {
        method: "POST",
        headers: elderHeaders(),
      });
      const data = await parseApiJson(res);
      if (data.device_secret) {
        deviceSecret = data.device_secret;
        writeStored(SECRET_KEY, deviceSecret);
      }
      applyProfileToForm(data.profile || {});
    } catch (_err) {
      // If stale secret caused 401, generate a fresh local device identity
      deviceId = (crypto.randomUUID ? crypto.randomUUID() : `lab-${Date.now()}-${Math.random().toString(16).slice(2)}`);
      deviceSecret = "";
      writeStored(DEVICE_KEY, deviceId);
      writeStored(SECRET_KEY, "");
      const res = await fetch("/api/v2/auth/device", {
        method: "POST",
        headers: elderHeaders(),
      });
      const data = await parseApiJson(res);
      if (data.device_secret) {
        deviceSecret = data.device_secret;
        writeStored(SECRET_KEY, deviceSecret);
      }
      applyProfileToForm(data.profile || {});
    }
  }

  function renderCustomAllergyChips() {
    const list = document.getElementById("custom-allergy-list");
    if (!list) return;
    clearNode(list);
    for (const tag of Array.from(selectedAllergies)) {
      if (PRESET_ALLERGIES.has(tag)) continue;
      const rmBtn = el("button", {
        type: "button",
        "aria-label": `移除過敏項目 ${formatAllergyZh(tag)}`,
        text: "×",
        onClick: () => {
          selectedAllergies.delete(tag);
          renderCustomAllergyChips();
        },
      });
      list.appendChild(
        el("span", { className: "custom-chip" }, [
          document.createTextNode(formatAllergyZh(tag)),
          rmBtn,
        ])
      );
    }
  }

  function updateLabContextStrip() {
    const summaryEl = document.getElementById("lab-context-summary");
    const allergyEl = document.getElementById("lab-context-allergies");
    const noticeEl = document.getElementById("lab-remote-notice");
    const p = localProfile || {};

    if (summaryEl) {
      const namePart = p.elder_name ? p.elder_name : "尚未填寫長輩稱呼";
      const agePart = p.age !== null && p.age !== undefined ? `・${p.age} 歲` : "";
      summaryEl.textContent = `本機藥箱（${namePart}${agePart}）`;
    }
    if (allergyEl) {
      const al = (p.allergies || []).map(formatAllergyZh);
      allergyEl.textContent = al.length ? `已登記過敏：${al.join("、")}` : "未登記過敏藥物";
    }
    if (noticeEl) {
      const viewingOther = Boolean(isCaregiverActive && monitoredDeviceId && monitoredDeviceId !== deviceId);
      noticeEl.classList.toggle("hidden", !viewingOther);
    }
  }

  function applyProfileToForm(profile) {
    localProfile = profile || {};
    const setVal = (id, val) => {
      const n = document.getElementById(id);
      if (n) n.value = val;
    };
    setVal("lab-name", localProfile.elder_name || "");
    setVal("lab-age", localProfile.age !== null && localProfile.age !== undefined ? String(localProfile.age) : "");
    setVal("lab-gender", localProfile.gender || "");
    setVal("lab-caregiver-name", localProfile.caregiver_name || "");
    setVal("lab-caregiver-phone", localProfile.caregiver_phone || "");
    setVal("lab-pharmacist-phone", localProfile.pharmacist_phone || "");

    selectedAllergies = new Set((localProfile.allergies || []).map((a) => String(a).trim()).filter(Boolean));
    document.querySelectorAll(".chip-toggle").forEach((btn) => {
      const active = selectedAllergies.has(btn.dataset.allergy);
      btn.classList.toggle("is-selected", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    renderCustomAllergyChips();
    refreshWebhookStatusUI();
    updateLabContextStrip();
  }

  function isMonitoringRemoteElder() {
    return Boolean(isCaregiverActive && monitoredDeviceId && monitoredDeviceId !== deviceId);
  }

  function refreshWebhookStatusUI() {
    const remote = isMonitoringRemoteElder();
    const targetProfile = (remote && lastOverviewData && lastOverviewData.profile)
      ? lastOverviewData.profile
      : localProfile;
    const targetNote = document.getElementById("webhook-target-note");
    if (targetNote) {
      const name = (targetProfile && targetProfile.elder_name) || (remote ? "目前監看中的長輩" : "未命名長輩");
      targetNote.textContent = remote
        ? `套用對象：${name}（目前監看中的已配對長輩）`
        : `套用對象：本機藥箱（${name}）`;
    }
    applyWebhookStatusToUI(targetProfile);
  }

  function applyWebhookStatusToUI(profile) {
    const badge = document.getElementById("webhook-status-badge");
    const preview = document.getElementById("webhook-masked-preview");
    const configured = Boolean(profile && profile.webhook_configured);
    if (badge) {
      badge.className = `sev-badge ${configured ? "COMPLETED" : "EMPTY"}`;
      badge.textContent = configured ? "已啟用推播" : "尚未設定";
    }
    if (preview) {
      if (configured && profile.webhook_masked) {
        preview.textContent = `目前通知位址：${profile.webhook_masked}`;
        preview.classList.remove("hidden");
      } else {
        preview.textContent = "";
        preview.classList.add("hidden");
      }
    }
  }

  // ---------- View Navigation ----------
  function switchView(viewName, opts = {}) {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const active = b.dataset.view === viewName;
      b.classList.toggle("is-active", active);
      if (active) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("is-active", v.id === `view-${viewName}`));
    updateLabContextStrip();

    if (viewName === "warroom" && !opts.skipFetch) {
      tryLoadWarRoomOverview();
    } else if (viewName === "lab" || viewName === "medbox") {
      refreshLabMedBox();
    }
  }

  // ---------- Shared Safety Alert Renderer ----------
  // Prescription name -> name shown on the page, so alerts and drawers call a medicine the same thing
  let medLabelByName = new Map();

  function rememberMedLabels(meds) {
    medLabelByName = new Map();
    for (const m of meds || []) {
      const raw = String((m && m.name) || "").trim();
      const label = formatMedPrimaryName(m);
      if (raw.length >= 3 && label !== raw) medLabelByName.set(raw, `${label}（${raw}）`);
    }
  }

  function alertText(raw) {
    const txt = String(raw || "");
    const names = [...medLabelByName.keys()].sort((a, b) => b.length - a.length);
    if (!names.length) return sanitizeDisplayText(txt);
    const pattern = new RegExp(names.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|"), "g");
    return sanitizeDisplayText(txt.replace(pattern, (n) => medLabelByName.get(n)));
  }

  function alertTitle(alert) {
    const med = (alert.involved_meds || [])[0];
    if (alert.layer === "L4_ALLERGY" && alert.severity === "CRITICAL" && med) {
      return `過敏藥警告：${alertText(med.med_name)}`;
    }
    return alertText(alert.title_zh);
  }

  // Critical alert for one medicine. Allergy alerts list only the first matching medicine, so also compare ingredients.
  function findCriticalAlert(med, alerts) {
    const hit = (alerts || []).filter((a) => {
      if (a.severity !== "CRITICAL") return false;
      if ((a.involved_meds || []).some((im) => im.med_name === med.name)) return true;
      return a.layer === "L4_ALLERGY" && (a.ingredients || []).some((i) => (med.ingredients || []).includes(i));
    });
    return hit.find((a) => a.layer === "L4_ALLERGY") || hit[0] || null;
  }

  function criticalMedWarning(alert, isTaken) {
    if (alert.layer === "L4_ALLERGY") {
      return isTaken ? "過敏藥已服用，請立即聯絡醫師或藥師" : "過敏藥，先不要吃，先問藥師";
    }
    return isTaken ? "有危急用藥提醒，請聯絡藥師" : "有危急用藥提醒，先問藥師";
  }

  function buildAlertElement(alert) {
    const sev = alert.severity || "MODERATE";
    const sevClass = sev.toLowerCase();
    const layerText = formatLayerZh(alert.layer);
    const box = el("div", { className: `alert-box ${sevClass}` });

    const headChildren = [
      el("span", { className: `sev-badge ${sev}`, text: SEVERITY_LABEL_ZH[sev] || sev }),
    ];
    if (layerText) {
      headChildren.push(el("span", { className: "layer-tag", text: layerText }));
    }
    headChildren.push(el("span", { className: "alert-title", text: alertTitle(alert) }));
    box.appendChild(el("div", { className: "alert-head" }, headChildren));

    if (alert.detail_zh) box.appendChild(el("p", { className: "alert-detail", text: alertText(alert.detail_zh) }));
    if (alert.action_zh) box.appendChild(el("p", { className: "alert-detail", text: `建議：${alertText(alert.action_zh)}` }));
    if (alert.pharmacist_script_zh) {
      const scriptTxt = alertText(alert.pharmacist_script_zh);
      box.appendChild(
        el("div", { className: "alert-script-row" }, [
          el("div", { className: "alert-script-text", text: `可這樣問藥師：「${scriptTxt}」` }),
          el("button", {
            type: "button",
            className: "btn btn-secondary btn-sm",
            text: "複製話術",
            onClick: () => copyText(scriptTxt, "已複製問藥師話術。"),
          }),
        ])
      );
    }
    return box;
  }

  function renderSafetySummary(container, safetyReport, filterMode = "ALL", collapsible = false) {
    clearNode(container);
    const allAlerts = (safetyReport && safetyReport.alerts) || [];
    if (!allAlerts.length) {
      container.appendChild(
        el("div", { className: "alert-box clear" }, [
          el("strong", { text: "目前未偵測到過敏、重複成分、交互作用或高齡慎用提醒。" }),
        ])
      );
      return;
    }
    const filtered = allAlerts.filter((a) => {
      if (filterMode === "HIGH_ONLY") return a.severity === "CRITICAL" || a.severity === "HIGH";
      if (filterMode === "MODERATE") return a.severity === "MODERATE";
      return true;
    });
    if (!filtered.length) {
      container.appendChild(el("p", { className: "empty-hint", text: "此篩選條件下沒有相關提醒。" }));
      return;
    }

    const defaultLimit = 3;
    const shouldFold = collapsible && !alertsExpanded && filtered.length > defaultLimit;
    // Always ensure all CRITICAL alerts stay visible even when folded
    let visibleCount = filtered.length;
    if (shouldFold) {
      const critCount = filtered.filter((a) => a.severity === "CRITICAL").length;
      visibleCount = Math.max(defaultLimit, critCount);
    }

    for (const a of filtered.slice(0, visibleCount)) {
      container.appendChild(buildAlertElement(a));
    }

    if (collapsible && filtered.length > defaultLimit) {
      const hiddenCount = filtered.length - visibleCount;
      const toggleBtn = el("button", {
        type: "button",
        className: "btn btn-secondary btn-sm alerts-toggle-btn",
        text: alertsExpanded ? "收合部分提醒" : `展開其餘 ${hiddenCount} 項提醒（共 ${filtered.length} 項）`,
        onClick: () => {
          alertsExpanded = !alertsExpanded;
          renderSafetySummary(container, safetyReport, filterMode, true);
        },
      });
      container.appendChild(toggleBtn);
    }
  }

  // ---------- View 2: Prescription Scan, Manual Entry & Draft Editing ----------
  function showRxUploadPreview(file) {
    const bar = document.getElementById("rx-upload-preview");
    const slot = document.getElementById("rx-upload-thumb-slot");
    const nameEl = document.getElementById("rx-upload-name");
    const sizeEl = document.getElementById("rx-upload-size");
    if (!bar || !slot) return;
    clearNode(slot);
    if (currentUploadPreviewUrl) {
      URL.revokeObjectURL(currentUploadPreviewUrl);
      currentUploadPreviewUrl = null;
    }
    if (!file) {
      bar.classList.add("hidden");
      return;
    }
    currentUploadPreviewUrl = URL.createObjectURL(file);
    slot.appendChild(
      el("img", {
        src: currentUploadPreviewUrl,
        alt: "已上傳的藥單預覽",
        onClick: () => openImageLightbox(currentUploadPreviewUrl, "已上傳的藥單照片"),
      })
    );
    nameEl.textContent = file.name || "藥單照片";
    sizeEl.textContent = `${formatBytes(file.size)} · 點縮圖可放大查看`;
    bar.classList.remove("hidden");
  }

  async function handlePrescriptionFile(file) {
    if (!file) return;
    const validationErr = validateImageFile(file);
    if (validationErr) {
      setStatusLine("rx-status", validationErr, "danger");
      return;
    }
    const seq = ++rxScanSeq;
    showRxUploadPreview(file);
    setStatusLine("rx-status", "正在辨識藥單內容與檢查用藥安全，請稍候...");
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
      if (seq !== rxScanSeq) return;
      currentScanDraft = {
        hospital_name: data.hospital_name || "診所藥單",
        clinic_nhi_id: data.clinic_nhi_id || null,
        visit_date: (data.visit_date || localTodayStr()).slice(0, 10),
        meds: data.meds || [],
      };
      startTodayIfPast = true;
      setStatusLine("rx-status", `辨識完成，共找到 ${currentScanDraft.meds.length} 項藥品。`);
      renderScanResult(data);
    } catch (err) {
      if (seq !== rxScanSeq) return;
      setStatusLine("rx-status", `辨識失敗：${err.message}`, "danger");
    }
  }

  function startManualPrescriptionDraft() {
    rxScanSeq += 1;
    showRxUploadPreview(null);
    startTodayIfPast = true;
    currentScanDraft = {
      hospital_name: "",
      clinic_nhi_id: null,
      visit_date: localTodayStr(),
      meds: [
        {
          name: "",
          dose_per_time: 1,
          unit: "錠",
          times_per_day: 3,
          days: 3,
          timing: "PC",
          is_prn: false,
          ingredients: [],
          needs_review: false,
        },
      ],
    };
    setStatusLine("rx-status", "已開啟手動輸入模式；填完藥品名稱與用量後可點「重新檢查安全」。");
    renderScanResult({
      hospital_name: "",
      visit_date: currentScanDraft.visit_date,
      meds: currentScanDraft.meds,
      safety_report: { alerts: [], split_pack_notes: [] },
      lasa_pairs: [],
    });
    const hospIn = document.getElementById("rx-hospital-input");
    if (hospIn) hospIn.focus();
  }

  function updatePastDateNotice(resetDefault = false) {
    const pastBox = document.getElementById("rx-past-date-box");
    const wasVisible = !pastBox.classList.contains("hidden");
    clearNode(pastBox);
    if (!currentScanDraft) {
      pastBox.classList.add("hidden");
      return;
    }
    if (isPrescriptionExpired(currentScanDraft.visit_date, currentScanDraft.meds)) {
      if (resetDefault || !wasVisible) {
        startTodayIfPast = true;
      }
      const chk = el("input", { type: "checkbox", id: "chk-start-today" });
      chk.checked = Boolean(startTodayIfPast);
      chk.addEventListener("change", () => {
        startTodayIfPast = chk.checked;
      });
      pastBox.classList.remove("hidden");
      pastBox.appendChild(
        el("label", { className: "past-date-label" }, [
          chk,
          el("span", { text: `這張藥單日期已過（${currentScanDraft.visit_date}），改從今天起算以排入今日核對` }),
        ])
      );
    } else {
      startTodayIfPast = false;
      pastBox.classList.add("hidden");
    }
  }

  function renderPackSummary(meds) {
    const box = document.getElementById("rx-pack-summary");
    clearNode(box);
    const namedMeds = (meds || []).filter((m) => (m.name || "").trim().length > 0);
    if (!namedMeds.length) {
      box.classList.add("hidden");
      return;
    }

    const meals = namedMeds.filter((m) => !m.is_prn && m.timing !== "PRN" && Number(m.times_per_day || 1) >= 2);
    const bedtime = namedMeds.filter((m) => !m.is_prn && m.timing !== "PRN" && Number(m.times_per_day || 1) === 1);
    const prn = namedMeds.filter((m) => m.is_prn || m.timing === "PRN");

    box.classList.remove("hidden");
    box.appendChild(el("div", { className: "pack-summary-title", text: "自動分包預覽" }));

    const grid = el("div", { className: "pack-summary-grid" });
    if (meals.length) {
      grid.appendChild(
        el("div", { className: "pack-card" }, [
          el("div", { className: "pack-card-label", text: "三餐包" }),
          el("div", { className: "pack-card-count tabular", text: formatPieceCount(calcPackCounts(meals)) }),
          el("div", { className: "pack-card-meds", text: meals.map(formatMedPrimaryName).join("、") }),
        ])
      );
    }
    if (bedtime.length) {
      grid.appendChild(
        el("div", { className: "pack-card" }, [
          el("div", { className: "pack-card-label", text: "單次包（早或睡前）" }),
          el("div", { className: "pack-card-count tabular", text: formatPieceCount(calcPackCounts(bedtime)) }),
          el("div", { className: "pack-card-meds", text: bedtime.map(formatMedPrimaryName).join("、") }),
        ])
      );
    }
    if (prn.length) {
      grid.appendChild(
        el("div", { className: "pack-card" }, [
          el("div", { className: "pack-card-label", text: "必要時備用" }),
          el("div", { className: "pack-card-count tabular", text: formatPieceCount(calcPackCounts(prn)) }),
          el("div", { className: "pack-card-meds", text: prn.map(formatMedPrimaryName).join("、") }),
        ])
      );
    }
    box.appendChild(grid);
  }

  function renderDraftSafetyExtras(data) {
    const splitBox = document.getElementById("rx-split-notes");
    clearNode(splitBox);
    const notes = (data.safety_report && data.safety_report.split_pack_notes) || [];
    for (const n of notes) {
      splitBox.appendChild(el("div", { className: "alert-box warn", text: sanitizeDisplayText(n.note_zh) }));
    }

    const lasaBox = document.getElementById("rx-lasa-box");
    if (lasaBox) {
      clearNode(lasaBox);
      for (const lp of data.lasa_pairs || []) {
        lasaBox.appendChild(el("div", { className: "alert-box warn", text: sanitizeDisplayText(lp.warning_zh) }));
      }
    }
  }

  function renderScanResult(data) {
    document.getElementById("rx-result").classList.remove("hidden");

    const hospInput = document.getElementById("rx-hospital-input");
    const dateInput = document.getElementById("rx-date-input");
    if (hospInput) hospInput.value = currentScanDraft.hospital_name || "";
    if (dateInput) dateInput.value = (currentScanDraft.visit_date || localTodayStr()).slice(0, 10);

    const warnBox = document.getElementById("rx-warning-box");
    if (data.warning) {
      warnBox.classList.remove("hidden");
      warnBox.textContent = sanitizeDisplayText(data.warning);
    } else {
      warnBox.classList.add("hidden");
    }

    updatePastDateNotice(true);
    renderPackSummary(currentScanDraft.meds);
    renderDraftSafetyExtras(data);
    rememberMedLabels(currentScanDraft.meds);
    renderSafetySummary(document.getElementById("rx-safety-box"), data.safety_report);
    renderDraftMedsList(currentScanDraft.meds);
  }

  function renderDraftMedsList(meds) {
    const list = document.getElementById("rx-meds-list");
    clearNode(list);
    if (!meds.length) {
      list.appendChild(el("p", { className: "empty-hint", text: "目前沒有藥品明細，請點上方「新增一項藥品」或重拍更清楚的藥單。" }));
      return;
    }
    meds.forEach((m, idx) => {
      const row = el("div", { className: `med-row ${m.needs_review ? "needs-review" : ""}` });
      const purposeTxt = formatMedPurpose(m);
      const origTxt = formatMedOriginalName(m);
      const metaParts = [];
      if (purposeTxt) metaParts.push(`用途：${purposeTxt}`);
      if (origTxt) metaParts.push(`藥袋原名：${origTxt}`);
      const subText = metaParts.length
        ? metaParts.join(" · ")
        : ((m.ingredients && m.ingredients.length) ? "已比對藥品資訊" : "儲存或重查安全時自動比對中文名稱與用途");
      const appText = formatAppearance(m);

      const titleSpan = el("span", { className: "med-name", text: `${idx + 1}. ${formatMedPrimaryName(m)}` });
      const removeBtn = el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        text: "移除",
        onClick: () => {
          currentScanDraft.meds.splice(idx, 1);
          renderPackSummary(currentScanDraft.meds);
          renderDraftMedsList(currentScanDraft.meds);
          updatePastDateNotice();
        },
      });

      row.appendChild(
        el("div", { className: "med-row-top" }, [
          el("div", {}, [
            titleSpan,
            el("div", { className: "med-ing", text: subText }),
          ]),
          removeBtn,
        ])
      );

      if (appText || m.needs_review) {
        const parts = [];
        if (appText) parts.push(`外觀：${appText}`);
        if (m.needs_review) parts.push("辨識待確認，請核對用量");
        row.appendChild(el("div", { className: "med-meta-note", text: parts.join(" · ") }));
      }

      const nameIn = el("input", { type: "text", value: m.name || "", placeholder: "例如：VOREN 25 MG" });
      nameIn.addEventListener("input", () => {
        m.name = nameIn.value.trim();
        titleSpan.textContent = `${idx + 1}. ${formatMedPrimaryName(m)}`;
        renderPackSummary(currentScanDraft.meds);
      });

      const nickIn = el("input", { type: "text", maxlength: "30", value: m.nickname || "", placeholder: "例如：高血壓藥、飯後胃藥" });
      nickIn.addEventListener("input", () => {
        m.nickname = nickIn.value.trim();
        titleSpan.textContent = `${idx + 1}. ${formatMedPrimaryName(m)}`;
        renderPackSummary(currentScanDraft.meds);
      });

      const doseIn = el("input", { type: "number", step: "0.25", min: "0.25", value: m.dose_per_time ?? 1 });
      doseIn.addEventListener("input", () => {
        const v = Number(doseIn.value);
        if (v > 0) {
          m.dose_per_time = v;
          renderPackSummary(currentScanDraft.meds);
        }
      });
      doseIn.addEventListener("change", () => {
        const v = Number(doseIn.value);
        m.dose_per_time = v > 0 ? v : 1;
        doseIn.value = String(m.dose_per_time);
        renderPackSummary(currentScanDraft.meds);
      });

      const freqIn = el("input", { type: "number", min: "1", max: "8", value: m.times_per_day ?? 3 });
      freqIn.addEventListener("input", () => {
        const v = Math.round(Number(freqIn.value));
        if (v >= 1 && v <= 8) {
          m.times_per_day = v;
          renderPackSummary(currentScanDraft.meds);
        }
      });
      freqIn.addEventListener("change", () => {
        const v = Math.round(Number(freqIn.value));
        m.times_per_day = v >= 1 && v <= 8 ? v : 1;
        freqIn.value = String(m.times_per_day);
        renderPackSummary(currentScanDraft.meds);
      });

      const daysIn = el("input", { type: "number", min: "1", max: "180", value: m.days ?? 3 });
      daysIn.addEventListener("input", () => {
        const v = Math.round(Number(daysIn.value));
        if (v >= 1 && v <= 180) {
          m.days = v;
          updatePastDateNotice(false);
        }
      });
      daysIn.addEventListener("change", () => {
        const v = Math.round(Number(daysIn.value));
        m.days = v >= 1 && v <= 180 ? v : 3;
        daysIn.value = String(m.days);
        updatePastDateNotice(false);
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

      row.appendChild(
        el("div", { className: "med-edit-grid" }, [
          el("label", { className: "field med-field-name" }, [el("span", { text: "藥袋原名" }), nameIn]),
          el("label", { className: "field med-field-name" }, [el("span", { text: "長輩稱呼（選填）" }), nickIn]),
          el("label", { className: "field" }, [el("span", { text: "每次用量（錠/粒）" }), doseIn]),
          el("label", { className: "field" }, [el("span", { text: "每日次數" }), freqIn]),
          el("label", { className: "field" }, [el("span", { text: "天數" }), daysIn]),
          el("label", { className: "field" }, [el("span", { text: "服用時機" }), timingSel]),
        ])
      );

      list.appendChild(row);
    });
  }

  function getValidDraftMeds() {
    if (!currentScanDraft) return [];
    return (currentScanDraft.meds || []).filter((m) => (m.name || "").trim().length > 0);
  }

  async function recheckDraftSafety() {
    const validMeds = getValidDraftMeds();
    if (!validMeds.length) {
      setStatusLine("rx-status", "請至少填寫 1 項藥品名稱再檢查安全。", "warn");
      return;
    }
    const btn = document.getElementById("btn-recheck-safety");
    await withBusy(btn, "檢查中...", async () => {
      setStatusLine("rx-status", "正在重新檢查用藥安全...");
      try {
        const expired = isPrescriptionExpired(currentScanDraft.visit_date, validMeds);
        const startDate = expired && startTodayIfPast ? localTodayStr() : (currentScanDraft.visit_date || localTodayStr());
        const res = await fetch("/api/v2/prescriptions/preview-safety", {
          method: "POST",
          headers: elderHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({
            ...currentScanDraft,
            hospital_name: (currentScanDraft.hospital_name || "").trim() || "本次藥單",
            start_date: startDate,
            meds: validMeds,
          }),
        });
        const data = await parseApiJson(res);
        currentScanDraft.meds = data.meds || [];
        renderPackSummary(currentScanDraft.meds);
        renderDraftSafetyExtras(data);
        renderSafetySummary(document.getElementById("rx-safety-box"), data.safety_report);
        renderDraftMedsList(currentScanDraft.meds);
        setStatusLine("rx-status", "已更新安全檢查結果。");
      } catch (err) {
        setStatusLine("rx-status", `重查失敗：${err.message}`, "danger");
      }
    });
  }

  let pendingRxIdempotencyKey = "";
  let pendingRxPayloadJson = "";

  function generateIdempotencyKey() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
    return `rx-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  }

  async function saveDraftPrescription(ackCritical = false) {
    const validMeds = getValidDraftMeds();
    if (!validMeds.length) {
      setStatusLine("rx-status", "請至少填寫 1 項藥品名稱後再加入藥箱。", "warn");
      return;
    }
    const expired = isPrescriptionExpired(currentScanDraft.visit_date, validMeds);
    const useToday = expired && startTodayIfPast;
    const payload = {
      ...currentScanDraft,
      hospital_name: (currentScanDraft.hospital_name || "").trim() || "診所藥單",
      meds: validMeds,
      start_date: useToday ? localTodayStr() : (currentScanDraft.visit_date || localTodayStr()),
      acknowledge_critical_alerts: ackCritical,
    };
    const payloadJson = JSON.stringify(payload);
    if (!pendingRxIdempotencyKey || pendingRxPayloadJson !== payloadJson) {
      pendingRxIdempotencyKey = generateIdempotencyKey();
      pendingRxPayloadJson = payloadJson;
    }

    const btn = document.getElementById("btn-save-rx");
    await withBusy(btn, "加入中...", async () => {
      try {
        const res = await fetch("/api/v2/prescriptions", {
          method: "POST",
          headers: elderHeaders({
            "Content-Type": "application/json",
            "Idempotency-Key": pendingRxIdempotencyKey,
          }),
          body: payloadJson,
        });
        if (res.status === 409) {
          const body = await res.json();
          openCriticalDialog(body.error);
          return;
        }
        await parseApiJson(res);
        pendingRxIdempotencyKey = "";
        pendingRxPayloadJson = "";
        if (expired && !useToday) {
          setStatusLine("rx-status", "已加入藥箱（因藥單日期已過，未排入今日核對）。", "warn");
        } else {
          setStatusLine("rx-status", "已加入藥箱並排入今日時段，現在可在右側核對藥丸。");
        }
        showToast("已將新藥單加入本機藥箱。");
        await refreshLabMedBox();
        if (isCaregiverActive && monitoredDeviceId === deviceId) {
          tryLoadWarRoomOverview(true);
        }
      } catch (err) {
        setStatusLine("rx-status", `儲存失敗：${err.message}`, "danger");
      }
    });
  }

  function openCriticalDialog(errObj) {
    const dlg = document.getElementById("critical-dialog");
    document.getElementById("critical-dialog-msg").textContent = sanitizeDisplayText(
      (errObj && errObj.message_zh) || "偵測到危急過敏警示，請先向藥師或醫師確認。"
    );
    const list = document.getElementById("critical-dialog-list");
    clearNode(list);
    const alerts = (errObj && errObj.details && errObj.details.safety_report && errObj.details.safety_report.alerts) || [];
    for (const a of alerts.filter((x) => x.severity === "CRITICAL")) {
      list.appendChild(buildAlertElement(a));
    }
    dlg.showModal();
  }

  function clearPillVerifyOutput() {
    verifiedResultSlot = "";
    const out = document.getElementById("pill-verify-output");
    if (out) out.classList.add("hidden");
    hideStatusLine("pill-status");
  }

  // ---------- View 2: Expected Slot Preview & Pill Verification ----------
  function renderExpectedSlotPreview() {
    const slotSel = document.getElementById("pill-slot-select");
    const slotKey = slotSel ? slotSel.value : "morning";
    const titleEl = document.getElementById("slot-expected-title");
    const countEl = document.getElementById("slot-expected-count");
    const listEl = document.getElementById("slot-expected-list");
    clearNode(listEl);

    if (!currentSchedule || !currentSchedule.slots) {
      titleEl.textContent = "本時段應服藥丸";
      countEl.textContent = "尚未排藥";
      listEl.appendChild(el("p", { className: "empty-hint", text: "先在左側上傳或輸入藥單並點「確認加入藥箱」。" }));
      return;
    }

    const slot = currentSchedule.slots.find((s) => s.slot_key === slotKey);
    const meds = (slot && slot.meds) || [];
    titleEl.textContent = slot ? `${slot.label_zh}（${slot.time_hhmm}）應服藥丸` : "本時段應服藥丸";

    if (!meds.length) {
      countEl.textContent = "無應服藥品";
      listEl.appendChild(el("p", { className: "empty-hint", text: "這個時段目前沒有排定要吃的藥。" }));
      return;
    }

    const doneSuffix = slot.status === "COMPLETED" ? " · 已服藥" : "";
    countEl.textContent = `應有 ${formatPieceCount(calcPackCounts(meds))}${doneSuffix}`;
    for (const m of meds) {
      const appText = formatAppearance(m);
      const timingTxt = TIMING_LABEL_ZH[m.timing] || "";
      const purposeTxt = formatMedPurpose(m);
      const detailParts = [];
      if (purposeTxt) detailParts.push(purposeTxt);
      detailParts.push(`${m.dose_per_time} ${m.unit || "份"}`);
      if (timingTxt) detailParts.push(timingTxt);
      if (appText) detailParts.push(appText);
      if (m.status === "TAKEN") detailParts.push("已服藥");
      listEl.appendChild(
        el("div", { className: "expected-item" }, [
          el("span", { className: "expected-name", text: formatMedPrimaryName(m) }),
          el("span", { className: "expected-meta", text: detailParts.join(" · ") }),
        ])
      );
    }
  }

  async function handlePillVerifyFile(file) {
    if (!file) return;
    const validationErr = validateImageFile(file);
    if (validationErr) {
      setStatusLine("pill-status", validationErr, "danger");
      return;
    }
    const slotKey = document.getElementById("pill-slot-select").value;
    lastVerifiedSlot = slotKey;
    const btnText = document.getElementById("pill-verify-btn-text");
    const btnLabel = document.getElementById("pill-verify-btn");
    if (btnLabel) btnLabel.classList.add("is-busy");
    if (btnText) btnText.textContent = "核對中...";
    setStatusLine("pill-status", "正在數藥丸並比對外觀，請稍候...");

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
      verifiedResultSlot = slotKey;
      document.getElementById("pill-verify-output").classList.remove("hidden");
      hideStatusLine("pill-status");

      const markBtn = document.getElementById("btn-mark-slot-taken");
      const retakeBtn = document.getElementById("btn-retake-pill");
      if (data.verdict === "NO_ACTIVE_SLOT" || data.verdict === "LOW_CONFIDENCE_RETRY") {
        markBtn.classList.add("hidden");
        if (retakeBtn) {
          retakeBtn.className = "btn btn-primary";
          retakeBtn.textContent = "重新拍一張";
        }
      } else if (data.verdict === "MATCH") {
        markBtn.classList.remove("hidden");
        markBtn.className = "btn btn-primary";
        markBtn.textContent = "標記本時段已服藥";
        if (retakeBtn) {
          retakeBtn.className = "btn btn-secondary";
          retakeBtn.textContent = "重新拍一張";
        }
      } else {
        // Count mismatch / lookalike / flip: prioritize retake over reflexive mark-taken
        markBtn.classList.remove("hidden");
        markBtn.className = "btn btn-outline";
        markBtn.textContent = "已自行確認，仍標記已服藥";
        if (retakeBtn) {
          retakeBtn.className = "btn btn-primary";
          retakeBtn.textContent = "重新拍照核對";
        }
      }

      const verdictBox = document.getElementById("pill-verdict-box");
      const clsMap = {
        MATCH: "safe",
        COUNT_MISMATCH: "high",
        LOOKALIKE_CONFIRM_IMPRINT: "warn",
        LOOKALIKE_FLIP_TO_VERIFY: "warn",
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
          el("span", { className: `sev-badge ${badgeCls}`, text: VERDICT_LABEL_ZH[data.verdict] || "請再確認" }),
          el("strong", { className: "tabular", text: countTxt }),
        ])
      );
      verdictBox.appendChild(el("p", { className: "alert-detail", text: sanitizeDisplayText(data.summary_zh || "") }));

      // Flip-to-verify prompt
      const detPills = data.detected_pills || [];
      const flipNums = detPills.filter((dp) => dp.flip_to_verify).map((dp) => `#${dp.index}`);
      const flipBanner = document.getElementById("pill-flip-banner");
      clearNode(flipBanner);
      if (flipNums.length > 0 || data.verdict === "LOOKALIKE_FLIP_TO_VERIFY") {
        flipBanner.classList.remove("hidden");
        flipBanner.appendChild(el("strong", { text: "需要翻面確認刻字" }));
        flipBanner.appendChild(
          el("p", {
            className: "alert-detail",
            text: `第 ${flipNums.join("、") || "相關"} 顆藥目前拍到的這一面看不到刻字，請輕輕翻到背面再拍一次確認。`,
          })
        );
        flipBanner.appendChild(
          el("div", { className: "action-bar" }, [
            el("button", {
              type: "button",
              className: "btn btn-secondary btn-sm",
              text: "翻面後重新拍一張",
              onClick: () => document.getElementById("pill-verify-input").click(),
            }),
          ])
        );
      } else {
        flipBanner.classList.add("hidden");
      }

      // Missing pills callout
      const missingBox = document.getElementById("pill-missing-box");
      clearNode(missingBox);
      const missingPills = data.missing_pills || [];
      if (missingPills.length > 0) {
        missingBox.classList.remove("hidden");
        missingBox.appendChild(el("strong", { text: "本餐可能漏拿的藥" }));
        for (const mp of missingPills) {
          const missDesc = [
            mp.name,
            `少 ${mp.missing_count} 顆`,
            mp.color_zh && mp.color_zh !== "外觀未定" ? `${mp.color_zh}${mp.shape_zh || ""}` : "",
            mp.imprint ? `刻字：${mp.imprint}` : "",
          ].filter(Boolean).join(" · ");
          missingBox.appendChild(el("div", { className: "alert-detail", text: missDesc }));
        }
      } else {
        missingBox.classList.add("hidden");
      }

      // Annotated preview image (clickable to enlarge)
      const frame = document.getElementById("pill-preview-frame");
      clearNode(frame);
      if (data.annotated_preview_base64 && data.verdict !== "NO_ACTIVE_SLOT") {
        frame.classList.remove("hidden");
        const img = el("img", {
          src: data.annotated_preview_base64,
          alt: "藥丸核對標註圖（點擊可放大）",
          onClick: () => openImageLightbox(data.annotated_preview_base64, "藥丸核對標註圖"),
        });
        frame.appendChild(img);
      } else {
        frame.classList.add("hidden");
      }

      // Per-pill list with confidence, measured mm & imprint
      const labelsBox = document.getElementById("pill-labels-box");
      clearNode(labelsBox);
      if (detPills.length) {
        labelsBox.appendChild(el("div", { className: "subhead-mini", text: "逐顆核對結果" }));
        for (const dp of detPills) {
          const shapeTxt = dp.is_half_candidate ? `${dp.color_zh}半顆` : `${dp.color_zh}${dp.shape_zh}`;
          const nameTxt = dp.matched_label || "未在藥箱中找到";
          const isExtra = dp.in_current_slot === false;
          const confLvl = dp.conformal_level || "";
          const confTxt = CONFIDENCE_LABEL_ZH[confLvl] || "";
          const confCls = confLvl === "GREEN" ? "is-green" : (confLvl === "YELLOW" ? "is-yellow" : "is-red");

          let rowCls = "pill-label-row";
          if (isExtra) rowCls += " is-extra";
          else if (dp.flip_to_verify) rowCls += " is-flip";
          if (dp.crop_base64) rowCls += " has-thumb";

          const metaParts = [shapeTxt];
          if (dp.measured_mm) metaParts.push(`實測約 ${dp.measured_mm} mm`);
          if (dp.imprint_detected) metaParts.push(`辨識刻字：${dp.imprint_detected}`);
          if (dp.flip_to_verify) metaParts.push("請翻到背面再拍一次");
          else if (dp.match_reason) metaParts.push(sanitizeDisplayText(dp.match_reason));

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
              el("div", { className: "pill-sub-meta tabular", text: metaParts.join(" · ") }),
            ])
          );

          const badges = [];
          if (confTxt) {
            badges.push(el("span", { className: `pill-slot-tag ${confCls}`, text: confTxt }));
          }
          const slotTagTxt = dp.slot_note_zh || (isExtra ? "非本餐" : "本餐應服");
          badges.push(el("span", { className: `pill-slot-tag ${isExtra ? "is-extra" : ""}`, text: slotTagTxt }));
          rowChildren.push(el("div", { className: "pill-badge-stack" }, badges));

          const wrap = el("div", { className: rowCls }, rowChildren);
          if (dp.crop_base64) {
            const proofGridChildren = [
              el("div", { className: "pill-proof-card" }, [
                el("img", {
                  className: "pill-proof-img",
                  src: dp.crop_base64,
                  alt: `${nameTxt} 實拍放大`,
                  onClick: () => openImageLightbox(dp.crop_base64, `#${dp.index} ${nameTxt} 實拍放大`),
                }),
                el("div", { className: "pill-proof-cap", text: "實拍放大（核對刻字）" }),
              ]),
            ];
            if (dp.ref_image_url) {
              const refImg = el("img", {
                className: "pill-proof-img",
                src: dp.ref_image_url,
                alt: `${nameTxt} 食藥署參考圖`,
                onClick: () => openImageLightbox(dp.ref_image_url, `${nameTxt} 食藥署參考圖`),
              });
              const refCard = el("div", { className: "pill-proof-card" }, [
                refImg,
                el("div", { className: "pill-proof-cap", text: "食藥署參考圖" }),
              ]);
              refImg.addEventListener("error", () => {
                refCard.classList.add("hidden");
              });
              proofGridChildren.push(refCard);
            }
            wrap.appendChild(
              el("details", { className: "pill-proof-details" }, [
                el("summary", { text: "放大核對外觀" }),
                el("div", { className: "pill-proof-grid" }, proofGridChildren),
              ])
            );
          }
          labelsBox.appendChild(wrap);
        }
      }

      const lasaList = document.getElementById("pill-lasa-list");
      clearNode(lasaList);
      for (const lp of data.lasa_pairs || []) {
        lasaList.appendChild(el("div", { className: "alert-box warn", text: sanitizeDisplayText(lp.warning_zh) }));
      }
    } catch (err) {
      setStatusLine("pill-status", `核對失敗：${err.message}`, "danger");
    } finally {
      if (btnLabel) btnLabel.classList.remove("is-busy");
      if (btnText) btnText.textContent = "拍整包藥丸核對";
    }
  }

  // ---------- Multi-Packet Auto Enrollment (2 to 4 packets) ----------
  async function handleMultiPacketEnroll() {
    const slotEls = Array.from(document.querySelectorAll(".mp-slot"));
    const fileEls = Array.from(document.querySelectorAll(".mp-file"));
    const chosen = [];
    for (let i = 0; i < Math.min(slotEls.length, fileEls.length); i++) {
      const f = fileEls[i].files && fileEls[i].files[0];
      if (f) {
        const err = validateImageFile(f);
        if (err) {
          setStatusLine("mp-status", `第 ${i + 1} 包：${err}`, "danger");
          return;
        }
        chosen.push({ slotKey: slotEls[i].value, file: f });
      }
    }
    if (chosen.length < 2) {
      setStatusLine("mp-status", "請至少選擇 2 包不同時段的藥包照片。", "warn");
      return;
    }
    const distinctSlots = new Set(chosen.map((x) => x.slotKey));
    if (distinctSlots.size < 2) {
      setStatusLine("mp-status", "請至少選擇 2 個不同時段（例如早餐與午餐）的藥包照片，系統才能分辨各藥外觀。", "warn");
      return;
    }

    const btn = document.getElementById("btn-multi-enroll");
    await withBusy(btn, "分析中...", async () => {
      setStatusLine("mp-status", `正在分析 ${chosen.length} 包藥袋並自動配對外觀...`);
      const resultsBox = document.getElementById("mp-results");
      clearNode(resultsBox);

      const fd = new FormData();
      fd.append("slot_keys", chosen.map((x) => x.slotKey).join(","));
      fd.append("auto_save", "true");
      for (const item of chosen) {
        fd.append("files", item.file);
      }

      try {
        const res = await fetch("/api/v2/pills/multi-packet-enroll", {
          method: "POST",
          headers: elderHeaders(),
          body: fd,
        });
        const data = await parseApiJson(res);
        setStatusLine("mp-status", sanitizeDisplayText(data.summary_zh || "分析完成。"));

        for (const a of data.assignments || []) {
          const fp = a.fingerprint || {};
          const confTxt = CONFIDENCE_LABEL_ZH[a.confidence_level] || "待確認";
          const confCls = a.confidence_level === "HIGH" ? "is-green" : (a.confidence_level === "MEDIUM" ? "is-yellow" : "is-red");
          const desc = [
            fp.color_zh && fp.shape_zh ? `${fp.color_zh}${fp.shape_zh}` : "",
            fp.measured_mm ? `約 ${fp.measured_mm} mm` : "",
          ].filter(Boolean).join(" · ");

          const kids = [
            el("span", { className: "pill-num", text: `#${a.cluster_id}` }),
          ];
          if (fp.thumbnail_base64) {
            kids.push(el("img", { className: "pill-thumb", src: fp.thumbnail_base64, alt: a.med_name }));
          }
          kids.push(
            el("div", { className: "pill-main-info" }, [
              el("div", { className: "pill-med-name", text: a.med_name }),
              el("div", { className: "pill-sub-meta tabular", text: desc || "已建立外觀紀錄" }),
            ])
          );
          kids.push(
            el("div", { className: "pill-badge-stack" }, [
              el("span", { className: `pill-slot-tag ${confCls}`, text: confTxt }),
            ])
          );
          resultsBox.appendChild(el("div", { className: `pill-label-row ${fp.thumbnail_base64 ? "has-thumb" : ""}` }, kids));
        }

        const unmatched = data.unmatched_clusters || [];
        if (unmatched.length) {
          resultsBox.appendChild(
            el("div", { className: "alert-box warn" }, [
              el("strong", { text: `另有 ${unmatched.length} 類藥丸尚未配對到藥單項目` }),
              el("p", {
                className: "alert-detail",
                text: "請確認藥袋內是否含備用藥或非進行中處方，或改至「藥箱與長輩設定」逐顆拍照建檔。",
              }),
            ])
          );
        }

        fileEls.forEach((fEl) => { fEl.value = ""; });
        await refreshLabMedBox();
        showToast("多包自動建檔已完成。");
      } catch (err) {
        setStatusLine("mp-status", `自動建檔失敗：${err.message}`, "danger");
      }
    });
  }

  // ---------- View 3: Medicine Cabinet & Prescription Management ----------
  async function refreshLabMedBox() {
    const box = document.getElementById("lab-medbox-list");
    const countEl = document.getElementById("medbox-count-summary");
    const navRxBadge = document.getElementById("nav-rx-badge");
    const includeArchived = Boolean(document.getElementById("chk-show-archived")?.checked);

    try {
      const [rxRes, schRes] = await Promise.all([
        fetch(`/api/v2/prescriptions?include_archived=${includeArchived ? "true" : "false"}`, { headers: elderHeaders() }),
        fetch("/api/v2/schedule/today", { headers: elderHeaders() }),
      ]);
      const rxData = await parseApiJson(rxRes);
      if (schRes.ok) {
        const schData = await schRes.json();
        currentSchedule = schData.schedule || schData;
        if (!slotUserPicked && currentSchedule.current_slot_key) {
          const slotSel = document.getElementById("pill-slot-select");
          if (slotSel) slotSel.value = currentSchedule.current_slot_key;
          lastVerifiedSlot = currentSchedule.current_slot_key;
        }
        renderExpectedSlotPreview();
      }

      const rxs = rxData.prescriptions || [];
      const activeCount = rxs.filter((r) => !r.deleted_at).length;
      if (navRxBadge) {
        navRxBadge.textContent = String(activeCount);
        navRxBadge.classList.toggle("hidden", activeCount === 0);
      }
      if (countEl) {
        const totalMeds = rxs.filter((r) => !r.deleted_at).reduce((acc, r) => acc + (r.meds || []).length, 0);
        countEl.textContent = activeCount
          ? `共 ${activeCount} 張進行中處方、${totalMeds} 項藥品`
          : "目前尚無進行中的處方";
      }

      clearNode(box);
      if (!rxs.length) {
        box.appendChild(
          el("div", { className: "empty-hint" }, [
            document.createTextNode("目前藥箱還是空的，前往「用藥與藥丸核對」拍一張藥袋或手動建立處方即可開始。"),
          ])
        );
        return;
      }

      for (const rx of rxs) {
        const isArchived = Boolean(rx.deleted_at);
        const card = el("article", { className: `rx-cabinet-card ${isArchived ? "is-archived" : ""}` });

        const metaParts = [];
        if (rx.department) metaParts.push(rx.department);
        if (rx.visit_date) metaParts.push(`就醫日 ${rx.visit_date}`);
        if (rx.start_date && rx.start_date !== rx.visit_date) metaParts.push(`起算日 ${rx.start_date}`);
        metaParts.push(`${(rx.meds || []).length} 項藥品`);
        if (isArchived) metaParts.push("已封存");

        const headActions = [];
        if (isArchived) {
          headActions.push(el("span", { className: "sev-badge EMPTY", text: "已封存" }));
        } else {
          headActions.push(
            el("button", {
              type: "button",
              className: "btn btn-ghost btn-sm",
              text: "封存移除",
              onClick: () => openArchiveDialog(rx),
            })
          );
        }

        card.appendChild(
          el("div", { className: "rx-cabinet-head" }, [
            el("div", {}, [
              el("h4", { className: "rx-cabinet-title", text: rx.hospital_name || "診所藥單" }),
              el("div", { className: "rx-cabinet-meta tabular", text: metaParts.join(" · ") }),
            ]),
            el("div", {}, headActions),
          ])
        );

        const medsWrap = el("div", { className: "stack-sm" });
        for (const m of rx.meds || []) {
          const item = el("div", { className: "medbox-item" });
          const ref = m.reference_pill;
          const primaryName = formatMedPrimaryName(m);
          const origName = formatMedOriginalName(m);
          const purposeTxt = formatMedPurpose(m);
          const thumb = ref && ref.thumbnail_base64
            ? el("img", {
                className: "pill-thumb",
                src: ref.thumbnail_base64,
                alt: primaryName,
                onClick: () => openImageLightbox(ref.thumbnail_base64, `${primaryName} 已建檔外觀`),
              })
            : el("div", { className: "pill-thumb-empty", text: "未建檔" });

          const timingZh = TIMING_LABEL_ZH[m.timing] || "";
          const descParts = [];
          if (purposeTxt) descParts.push(purposeTxt);
          descParts.push(
            `每次 ${m.dose_per_time}${m.unit || "份"}`,
            m.is_prn ? "必要時" : `一日 ${m.times_per_day} 次`,
          );
          if (timingZh) descParts.push(timingZh);
          descParts.push(`${m.days} 天`);
          const appText = formatAppearance(m);
          if (appText) descParts.push(appText);

          item.appendChild(
            el("div", { className: "medbox-info" }, [
              thumb,
              el("div", {}, [
                el("div", { className: "med-name", text: primaryName }),
                el("div", { className: "med-meta-note tabular", text: descParts.join(" · ") }),
                origName ? el("div", { className: "med-meta-note", text: `藥袋原名：${origName}` }) : null,
              ]),
            ])
          );

          if (!isArchived) {
            const fileInput = el("input", { type: "file", accept: "image/jpeg,image/png,image/webp", className: "sr-only" });
            fileInput.addEventListener("change", () => {
              if (fileInput.files && fileInput.files[0]) {
                enrollReferencePill(m.id, primaryName, fileInput.files[0]);
              }
              fileInput.value = "";
            });
            item.appendChild(
              el("div", { className: "medbox-item-actions" }, [
                el("button", {
                  type: "button",
                  className: "btn btn-ghost btn-sm",
                  text: "改稱呼",
                  onClick: () => openNicknameDialog(m),
                }),
                el("label", { className: "btn btn-secondary btn-sm" }, [
                  ref ? "重拍外觀" : "拍 1 顆建檔",
                  fileInput,
                ]),
              ])
            );

            // Optional progressive disclosure: pin appearance for clinic when multiple candidates exist
            const cands = m.appearance_candidates || [];
            if (rx.clinic_nhi_id && cands.length > 1) {
              const sel = el("select", {});
              for (const c of cands) {
                if (!c.license_no) continue;
                const label = [
                  c.color_zh || "",
                  c.shape_zh || "",
                  c.imprint_1 ? `刻字 ${c.imprint_1}` : "",
                  c.license_no,
                ].filter(Boolean).join(" · ");
                const opt = el("option", { value: c.license_no, text: label });
                if (c.license_no === m.license_no) opt.selected = true;
                sel.appendChild(opt);
              }
              if (sel.options.length > 1) {
                const pinBtn = el("button", {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  text: "記住本診所版本",
                  onClick: () => pinClinicDrug(rx.clinic_nhi_id, m.name, sel.value, pinBtn),
                });
                item.appendChild(
                  el("details", { className: "clinic-pin-details" }, [
                    el("summary", { text: "此診所同成分有多種外觀，指定慣用版本" }),
                    el("div", { className: "clinic-pin-row" }, [sel, pinBtn]),
                  ])
                );
              }
            }
          }

          medsWrap.appendChild(item);
        }

        card.appendChild(medsWrap);
        box.appendChild(card);
      }
    } catch (err) {
      clearNode(box);
      box.appendChild(el("p", { className: "inline-error", text: `讀取藥箱失敗：${err.message}` }));
    }
  }

  function openArchiveDialog(rx) {
    pendingArchiveRx = rx;
    const dlg = document.getElementById("archive-dialog");
    const msg = document.getElementById("archive-dialog-msg");
    msg.textContent = `確定要封存移除「${rx.hospital_name || "診所藥單"}」（就醫日 ${rx.visit_date || "未標註"}）嗎？封存後將移出今日核對與提醒，但仍保留歷史服藥紀錄。`;
    dlg.showModal();
  }

  async function confirmArchivePrescription() {
    if (!pendingArchiveRx) return;
    const rx = pendingArchiveRx;
    const btn = document.getElementById("btn-archive-confirm");
    await withBusy(btn, "封存中...", async () => {
      try {
        await parseApiJson(
          await fetch(`/api/v2/prescriptions/${rx.id}`, {
            method: "DELETE",
            headers: elderHeaders(),
          })
        );
        document.getElementById("archive-dialog").close();
        pendingArchiveRx = null;
        showToast(`已封存「${rx.hospital_name || "處方"}」。`);
        await refreshLabMedBox();
        if (isCaregiverActive && monitoredDeviceId === deviceId) {
          tryLoadWarRoomOverview(true);
        }
      } catch (err) {
        showToast(`封存失敗：${err.message}`, "danger");
      }
    });
  }

  async function pinClinicDrug(clinicId, drugName, licenseNo, btn) {
    await withBusy(btn, "儲存中...", async () => {
      try {
        await parseApiJson(
          await fetch("/api/v2/clinic-memory", {
            method: "POST",
            headers: elderHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({
              clinic_nhi_id: clinicId,
              drug_key: drugName,
              license_no: licenseNo,
            }),
          })
        );
        showToast(`已記住此診所「${drugName}」的慣用外觀，下次掃描將優先採用。`);
      } catch (err) {
        showToast(`設定失敗：${err.message}`, "danger");
      }
    });
  }

  async function enrollReferencePill(medId, medName, file) {
    const validationErr = validateImageFile(file);
    if (validationErr) {
      setStatusLine("medbox-status", validationErr, "danger");
      return;
    }
    setStatusLine("medbox-status", `正在記錄「${medName}」的藥丸外觀...`);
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
      const msg = `已記錄「${medName}」外觀：${fp.color_zh || ""}${fp.shape_zh || ""}。`;
      setStatusLine("medbox-status", msg);
      showToast(msg);
      if (data.lasa_pairs && data.lasa_pairs.length) {
        showToast(`提醒：藥箱內有 ${data.lasa_pairs.length} 組相似外觀藥丸，請多加留意刻字。`, "warn", 4600);
      }
      await refreshLabMedBox();
    } catch (err) {
      setStatusLine("medbox-status", `拍照建檔失敗：${err.message}`, "danger");
    }
  }

  // ---------- Pairing Code Live Countdown ----------
  function stopPairCodeTimer() {
    if (pairCodeCountdownTimer) {
      clearInterval(pairCodeCountdownTimer);
      pairCodeCountdownTimer = null;
    }
  }

  function startPairCodeCountdown(expiresIso) {
    stopPairCodeTimer();
    const label = document.getElementById("pair-code-countdown");
    if (!label) return;
    const expMs = Date.parse(expiresIso);
    const tick = () => {
      const remainSec = Number.isNaN(expMs) ? 900 : Math.floor((expMs - Date.now()) / 1000);
      if (remainSec <= 0) {
        label.textContent = "配對碼已過期，請重新產生";
        stopPairCodeTimer();
        return;
      }
      const m = Math.floor(remainSec / 60);
      const s = String(remainSec % 60).padStart(2, "0");
      label.textContent = `剩餘 ${m} 分 ${s} 秒有效`;
    };
    tick();
    pairCodeCountdownTimer = setInterval(tick, 1000);
  }

  // ---------- View 1: Caregiver Overview ----------
  async function tryLoadWarRoomOverview(silent = false, opts = {}) {
    const connectStream = opts.connectStream !== false;
    if (readStored(UNPAIRED_GATE_KEY) === "1") {
      showPairGate();
      return false;
    }
    const skeleton = document.getElementById("warroom-skeleton");
    const gate = document.getElementById("pair-gate");
    const body = document.getElementById("warroom-body");

    if (!silent && !isCaregiverActive && skeleton && gate && body) {
      gate.classList.add("hidden");
      body.classList.add("hidden");
      skeleton.classList.remove("hidden");
    }

    try {
      const res = await fetch("/api/v2/caregiver/overview");
      if (skeleton) skeleton.classList.add("hidden");
      if (res.status === 401) {
        showPairGate();
        return false;
      }
      const data = await parseApiJson(res);
      isCaregiverActive = true;
      renderWarRoom(data);
      markSyncedNow();
      if (connectStream && !eventSource) connectSSE();
      return true;
    } catch (_err) {
      if (skeleton) skeleton.classList.add("hidden");
      if (!isCaregiverActive) {
        showPairGate();
      } else {
        setConnState(navigator.onLine === false ? "offline" : "reconnecting", navigator.onLine === false ? "網路已離線" : "連線重試中");
      }
      return false;
    }
  }

  function showPairGate() {
    isCaregiverActive = false;
    monitoredDeviceId = "";
    lastOverviewData = null;
    closeSSE();
    setConnState("idle", "尚未配對");
    document.getElementById("rail-sync-time").classList.add("hidden");
    document.getElementById("rail-elder-info").textContent = "尚未連接長輩裝置";
    document.getElementById("rail-mode-tag").classList.add("hidden");
    document.getElementById("rail-elder-allergies").textContent = "";
    document.getElementById("rail-pharm-link").classList.add("hidden");
    const badge = document.getElementById("nav-slot-badge");
    badge.textContent = "—";
    badge.classList.add("hidden");
    document.getElementById("warroom-skeleton").classList.add("hidden");
    document.getElementById("pair-gate").classList.remove("hidden");
    document.getElementById("warroom-body").classList.add("hidden");
    refreshWebhookStatusUI();
    updateLabContextStrip();
  }

  function renderWarRoom(data) {
    lastOverviewData = data;
    document.getElementById("pair-gate").classList.add("hidden");
    document.getElementById("warroom-skeleton").classList.add("hidden");
    document.getElementById("warroom-body").classList.remove("hidden");

    const p = data.profile || {};
    monitoredDeviceId = p.device_id || "";
    const elderName = p.elder_name || "長輩";
    const localizedAllergies = (p.allergies || []).map(formatAllergyZh);

    document.getElementById("wr-elder-name").textContent = `${elderName}・今日照護總覽`;
    document.getElementById("rail-elder-info").textContent = p.age !== null && p.age !== undefined
      ? `${elderName}・${p.age} 歲`
      : elderName;

    const modeTag = document.getElementById("rail-mode-tag");
    const isDemoElder = monitoredDeviceId === "demo-elder-001";
    if (isDemoElder) {
      modeTag.textContent = "展示案例模式";
      modeTag.classList.remove("hidden");
    } else if (monitoredDeviceId && monitoredDeviceId === deviceId) {
      modeTag.textContent = "本機藥箱同步中";
      modeTag.classList.remove("hidden");
    } else if (monitoredDeviceId) {
      modeTag.textContent = "遠端即時監看中";
      modeTag.classList.remove("hidden");
    } else {
      modeTag.classList.add("hidden");
    }

    const simGroup = document.getElementById("wr-demo-sim-group");
    const demoPlaybook = document.getElementById("wr-demo-playbook");
    const demoSeedBtn = document.getElementById("btn-wr-demo-seed");
    const foldDesc = document.getElementById("wr-fold-desc");
    if (simGroup) simGroup.classList.toggle("hidden", !isDemoElder);
    if (demoPlaybook) demoPlaybook.classList.toggle("hidden", !isDemoElder);
    if (demoSeedBtn) demoSeedBtn.textContent = isDemoElder ? "重新載入展示案例" : "切換為展示案例（王阿公）";
    if (foldDesc) {
      foldDesc.textContent = isDemoElder
        ? "目前為展示案例模式，可點選下方按鈕即時體驗打卡與異常攔截推播。"
        : "如需讓另一位家人一起監看，請前往「藥箱與長輩設定」產生新的 6 位數配對碼。";
    }
    renderPrintClinicalSheet(data);

    document.getElementById("rail-elder-allergies").textContent = localizedAllergies.length
      ? `過敏：${localizedAllergies.join("、")}`
      : "無已登記藥物過敏";

    // Rail quick pharmacist link
    const railPharm = document.getElementById("rail-pharm-link");
    const railPharmText = document.getElementById("rail-pharm-text");
    if (p.pharmacist_phone) {
      railPharm.href = `tel:${p.pharmacist_phone.replace(/[^\d+*#-]/g, "")}`;
      railPharmText.textContent = `藥局：${p.pharmacist_phone}`;
      railPharm.classList.remove("hidden");
    } else {
      railPharm.classList.add("hidden");
    }

    const rxs = data.prescriptions || [];
    const hospCount = new Set(rxs.map((r) => r.hospital_name).filter(Boolean)).size;
    const schedule = data.today_schedule || {};
    const dateTxt = schedule.date || localTodayStr();
    document.getElementById("wr-date-summary").textContent = `${dateTxt}｜共 ${rxs.length} 張進行中處方，來自 ${hospCount || 0} 間院所`;

    const tags = document.getElementById("wr-elder-tags");
    clearNode(tags);
    if (p.age !== null && p.age !== undefined) {
      tags.appendChild(el("span", { className: "meta-tag tabular", text: `${p.age} 歲` }));
    }
    for (const a of localizedAllergies) {
      tags.appendChild(el("span", { className: "sev-badge HIGH", text: `過敏：${a}` }));
    }

    // Safety Hero Card + Detailed Alerts
    const sr = data.safety_report || {};
    rememberMedLabels(rxs.flatMap((r) => r.meds || []));
    const overall = sr.overall_level || "CLEAR";
    const topAlert = document.getElementById("wr-top-alert");
    topAlert.className = "sheet top-alert-sheet " + (
      overall === "CRITICAL" || overall === "HIGH" ? "is-danger"
      : overall === "MODERATE" ? "is-warn" : "is-clear"
    );
    const overallBadge = document.getElementById("wr-overall-badge");
    overallBadge.className = `sev-badge ${overall}`;
    overallBadge.textContent = SEVERITY_LABEL_ZH[overall] || "正常";

    const alerts = sr.alerts || [];
    const firstAlert = alerts[0];
    document.getElementById("wr-top-alert-layer").textContent = firstAlert ? formatLayerZh(firstAlert.layer) : "";
    document.getElementById("wr-top-alert-title").textContent = firstAlert
      ? alertTitle(firstAlert)
      : "目前未發現跨院衝突或過敏風險";
    document.getElementById("wr-top-alert-desc").textContent = firstAlert
      ? alertText(firstAlert.detail_zh || firstAlert.action_zh || "請查看下方安全提醒明細。")
      : "可持續追蹤今日四時段服藥進度與近期核對動態。";
    document.getElementById("wr-top-alert-meta").textContent = alerts.length
      ? `共 ${alerts.length} 項安全提醒`
      : "狀態正常";

    const copyTopBtn = document.getElementById("btn-copy-top-script");
    topAlertScriptText = alertText(firstAlert && firstAlert.pharmacist_script_zh);
    if (copyTopBtn) copyTopBtn.classList.toggle("hidden", !topAlertScriptText);

    const strip = document.getElementById("wr-summary-stats");
    clearNode(strip);
    const c = sr.counts || {};
    strip.appendChild(el("span", { className: "stat-pill tabular", text: `危急 ${c.critical || 0}` }));
    strip.appendChild(el("span", { className: "stat-pill tabular", text: `高風險 ${c.high || 0}` }));
    strip.appendChild(el("span", { className: "stat-pill tabular", text: `注意 ${c.moderate || 0}` }));
    if (sr.has_fall_risk) {
      strip.appendChild(el("span", { className: "sev-badge MODERATE", text: "含跌倒風險" }));
    }

    const filterRow = document.getElementById("wr-alert-filters");
    const hasHigh = (c.critical || 0) + (c.high || 0) > 0;
    const hasMod = (c.moderate || 0) > 0;
    if (filterRow) {
      filterRow.classList.toggle("hidden", !(hasHigh && hasMod));
      if (!(hasHigh && hasMod)) {
        activeAlertFilter = "ALL";
        filterRow.querySelectorAll(".filter-chip").forEach((ch) => ch.classList.toggle("is-active", ch.dataset.filter === "ALL"));
      }
    }

    renderSafetySummary(document.getElementById("wr-alerts-list"), sr, activeAlertFilter, true);
    renderLasaOverview(data.lasa_pairs || []);
    renderTimeline(rxs, sr, dateTxt);
    renderOverviewPrescriptions(rxs);
    renderSlots(schedule, sr.alerts || []);
    renderContactsCard(p);
    renderEvents(data.recent_events || []);
    refreshWebhookStatusUI();
    updateLabContextStrip();
  }

  function renderLasaOverview(lasaPairs) {
    const sec = document.getElementById("wr-lasa-section");
    if (!sec) return;
    clearNode(sec);
    if (!lasaPairs || !lasaPairs.length) {
      sec.classList.add("hidden");
      return;
    }
    sec.classList.remove("hidden");
    sec.appendChild(el("h4", { text: `相似外觀藥丸提醒（${lasaPairs.length} 組）` }));
    for (const lp of lasaPairs) {
      sec.appendChild(el("div", { className: "alert-box warn", text: sanitizeDisplayText(lp.warning_zh || "藥箱內有外觀相近的藥丸，服用前請核對刻字。") }));
    }
  }

  function renderOverviewPrescriptions(prescriptions) {
    const list = document.getElementById("wr-rx-overview-list");
    const meta = document.getElementById("wr-rx-overview-meta");
    if (!list) return;
    clearNode(list);

    if (!prescriptions || !prescriptions.length) {
      if (meta) meta.textContent = "目前無進行中處方";
      list.appendChild(el("p", { className: "empty-hint", text: "尚未加入進行中的處方。" }));
      return;
    }

    const totalMeds = prescriptions.reduce((acc, r) => acc + (r.meds || []).length, 0);
    if (meta) meta.textContent = `共 ${prescriptions.length} 張・${totalMeds} 項藥品`;

    for (const rx of prescriptions) {
      const card = el("div", { className: "rx-summary-card" });
      const headSub = [rx.department, rx.visit_date ? `就醫日 ${rx.visit_date}` : ""].filter(Boolean).join(" · ");
      card.appendChild(
        el("div", { className: "rx-summary-head" }, [
          el("strong", { text: rx.hospital_name || "診所藥單" }),
          el("span", { className: "muted small-txt tabular", text: headSub }),
        ])
      );
      const medsBox = el("div", { className: "rx-summary-meds" });
      for (const m of rx.meds || []) {
        const primaryName = formatMedPrimaryName(m);
        const origName = formatMedOriginalName(m);
        const purposeTxt = formatMedPurpose(m);
        const doseTxt = [
          purposeTxt,
          `${m.dose_per_time} ${m.unit || "份"}`,
          m.is_prn ? "必要時" : `一日 ${m.times_per_day} 次`,
          TIMING_LABEL_ZH[m.timing] || "",
          `${m.days} 天`,
        ].filter(Boolean).join(" · ");
        medsBox.appendChild(
          el("div", { className: "rx-summary-med-line" }, [
            el("div", {}, [
              el("span", { className: "med-name", text: primaryName }),
              origName ? el("div", { className: "muted small-txt", text: origName }) : null,
            ]),
            el("span", { className: "muted small-txt tabular", text: doseTxt }),
          ])
        );
      }
      card.appendChild(medsBox);
      list.appendChild(card);
    }
  }

  function renderContactsCard(profile) {
    const card = document.getElementById("wr-contacts-card");
    const list = document.getElementById("wr-contacts-list");
    if (!card || !list) return;
    clearNode(list);

    const rows = [];
    if (profile.pharmacist_phone) {
      rows.push({ role: "常去藥局", name: profile.pharmacist_phone, phone: profile.pharmacist_phone });
    }
    if (profile.caregiver_name || profile.caregiver_phone) {
      rows.push({
        role: "主要家屬聯絡人",
        name: profile.caregiver_name || profile.caregiver_phone,
        phone: profile.caregiver_phone || "",
      });
    }

    if (!rows.length) {
      card.classList.add("hidden");
      return;
    }

    card.classList.remove("hidden");
    for (const r of rows) {
      const right = r.phone
        ? el("a", {
            className: "btn btn-secondary btn-sm tabular",
            href: `tel:${r.phone.replace(/[^\d+*#-]/g, "")}`,
            text: `撥打 ${r.phone}`,
          })
        : null;
      list.appendChild(
        el("div", { className: "contact-item" }, [
          el("div", {}, [
            el("div", { className: "contact-role", text: r.role }),
            el("div", { className: "contact-name", text: r.name }),
          ]),
          right,
        ])
      );
    }
  }

  function renderTimeline(prescriptions, safetyReport, todayStr) {
    const box = document.getElementById("wr-timeline");
    clearNode(box);
    const allMeds = prescriptions.flatMap((rx) =>
      (rx.meds || []).map((m) => ({ ...m, hospital_name: rx.hospital_name || "處方" }))
    );
    if (!allMeds.length) {
      box.appendChild(el("p", { className: "empty-hint", text: "目前沒有進行中的處方。" }));
      return;
    }

    const riskyNames = new Set();
    for (const a of (safetyReport && safetyReport.alerts) || []) {
      for (const im of a.involved_meds || []) riskyNames.add(im.med_name);
    }

    const toMs = (s) => Date.parse(`${(s || "").slice(0, 10)}T00:00:00Z`);
    const starts = allMeds.map((m) => toMs(m.start_date)).filter((v) => !Number.isNaN(v));
    const ends = allMeds.map((m) => toMs(m.end_date)).filter((v) => !Number.isNaN(v));
    if (!starts.length || !ends.length) {
      box.appendChild(el("p", { className: "empty-hint", text: "處方缺少有效日期，暫無法繪製時間軸。" }));
      return;
    }
    const minMs = Math.min(...starts);
    const maxMs = Math.max(...ends);
    const spanMs = Math.max(86400000, maxMs - minMs + 86400000);
    const effectiveToday = todayStr || localTodayStr();
    const todayMs = toMs(effectiveToday);
    const todayPct = ((todayMs - minMs + 43200000) / spanMs) * 100;
    const showTodayLine = !Number.isNaN(todayPct) && todayPct >= 0 && todayPct <= 100;

    const tlHint = document.getElementById("wr-timeline-hint");
    if (tlHint) {
      tlHint.textContent = showTodayLine
        ? `紅條代表含用藥警示，虛線標示今天（${effectiveToday.slice(5)}）`
        : "紅條代表含用藥警示";
    }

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
      if (Number.isNaN(s) || Number.isNaN(e)) continue;
      const leftPct = Math.max(0, ((s - minMs) / spanMs) * 100);
      const widthPct = Math.max(10, ((e - s + 86400000) / spanMs) * 100);
      const primaryName = formatMedPrimaryName(m);
      const barCls = (riskyNames.has(m.name) || riskyNames.has(primaryName))
        ? "tl-bar risk"
        : (hospSet.indexOf(m.hospital_name) % 2 === 1 ? "tl-bar alt" : "tl-bar");

      const clampedWidth = Math.min(100 - leftPct, widthPct);
      const rangeStr = `${(m.start_date || "").slice(5)}–${(m.end_date || "").slice(5)}`;
      const barText = clampedWidth < 28 ? `${m.days || 1}天` : `${rangeStr}（${m.days || 1}天）`;

      const trackKids = [
        el("div", {
          className: barCls,
          style: `left:${leftPct.toFixed(1)}%;width:${clampedWidth.toFixed(1)}%`,
          title: `${primaryName}：${rangeStr}（共 ${m.days || 1} 天）`,
          text: barText,
        }),
      ];
      if (showTodayLine) {
        trackKids.push(el("div", { className: "tl-today-line", style: `left:${todayPct.toFixed(1)}%`, title: "今天" }));
      }

      table.appendChild(
        el("div", { className: "tl-row" }, [
          el("div", { className: "tl-label" }, [
            el("strong", { text: primaryName }),
            el("span", { className: "muted tabular", text: `${m.hospital_name} · ${rangeStr}` }),
          ]),
          el("div", { className: "tl-track" }, trackKids),
        ])
      );
    }
    box.appendChild(table);
  }

  function renderSlots(schedule, alerts) {
    const pct = Number(schedule.adherence_pct || 0);
    document.getElementById("wr-adh-pct").textContent = `${pct}%`;
    const clampedPct = Math.min(100, Math.max(0, pct));
    document.getElementById("wr-progress-fill").style.width = `${clampedPct}%`;
    const pb = document.getElementById("wr-progress-bar");
    if (pb) pb.setAttribute("aria-valuenow", String(clampedPct));

    const slots = schedule.slots || [];
    const activeSlots = slots.filter((s) => s.total_count > 0);
    const doneSlots = activeSlots.filter((s) => s.status === "COMPLETED");
    document.getElementById("wr-slot-fraction").textContent = `已完成 ${doneSlots.length} / ${activeSlots.length} 時段`;
    const navBadge = document.getElementById("nav-slot-badge");
    if (activeSlots.length) {
      navBadge.textContent = `${doneSlots.length}/${activeSlots.length}`;
      navBadge.classList.remove("hidden");
    } else {
      navBadge.classList.add("hidden");
    }

    const nextSlot = activeSlots.find((s) => s.status !== "COMPLETED");
    document.getElementById("wr-next-slot").textContent = nextSlot
      ? `下一餐：${nextSlot.label_zh} ${nextSlot.time_hhmm}（${nextSlot.total_count} 項）`
      : (activeSlots.length ? "今日應服時段已全部完成" : "今日尚未排入服藥時段");

    const kpiMeta = document.getElementById("wr-kpi-meta");
    clearNode(kpiMeta);
    const doneNames = doneSlots.map((s) => s.label_zh);
    kpiMeta.appendChild(el("span", { text: doneNames.length ? `已完成：${doneNames.join("、")}` : "今日尚無已打卡時段" }));
    const verifiedCount = activeSlots.reduce(
      (acc, s) => acc + (s.meds || []).filter((m) => m.verified_by_pill_check).length,
      0
    );
    kpiMeta.appendChild(el("span", { className: "tabular", text: `已核對藥品：${verifiedCount} 項` }));
    const prnMeds = schedule.prn_meds || [];
    if (prnMeds.length) {
      kpiMeta.appendChild(el("span", { className: "tabular", text: `必要時備用藥：${prnMeds.length} 項` }));
    }

    const canActOnSlot = Boolean(monitoredDeviceId && monitoredDeviceId === deviceId);
    const list = document.getElementById("wr-slots-list");
    clearNode(list);
    for (const s of slots) {
      const statusCls = s.status || "EMPTY";
      const badgeText = s.total_count > 0 ? (SEVERITY_LABEL_ZH[statusCls] || statusCls) : "無排藥";
      const col = el("div", { className: `slot-col ${statusCls}` });
      col.appendChild(el("div", { className: "slot-node", "aria-hidden": "true" }));

      const drawer = el("div", { className: `slot-drawer ${statusCls}` });
      drawer.appendChild(
        el("div", { className: "slot-drawer-top" }, [
          el("span", { className: "slot-time mono-num tabular", text: s.time_hhmm }),
          el("span", { className: `sev-badge ${statusCls}`, text: badgeText }),
        ])
      );
      drawer.appendChild(el("h4", { text: s.label_zh }));

      const medBox = el("div", { className: "slot-meds-list" });
      if (s.meds && s.meds.length) {
        for (const m of s.meds) {
          const isTaken = m.status === "TAKEN";
          const critical = findCriticalAlert(m, alerts);
          const icon = critical
            ? svgIcon("M10 3.2L18 16.8H2L10 3.2zM10 8.4v3.8M10 14.4v.2", "slot-med-icon is-critical")
            : isTaken
            ? svgIcon("M4.5 10.5l3.5 3.5 7.5-8", "slot-med-icon is-taken")
            : svgIcon("M10 4.5a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z", "slot-med-icon");
          const subParts = [];
          const purposeTxt = formatMedPurpose(m);
          if (purposeTxt) subParts.push(purposeTxt);
          if (TIMING_LABEL_ZH[m.timing]) subParts.push(TIMING_LABEL_ZH[m.timing]);
          if (m.verified_by_pill_check) subParts.push("已拍照核對");
          medBox.appendChild(
            el("div", { className: critical ? "slot-med-line is-critical" : "slot-med-line" }, [
              el("div", { className: "slot-med-left" }, [
                icon,
                el("div", {}, [
                  el("span", { className: "slot-med-name", text: formatMedPrimaryName(m) }),
                  critical ? el("span", { className: "slot-med-warning", text: criticalMedWarning(critical, isTaken) }) : null,
                  subParts.length ? el("span", { className: "slot-med-sub", text: subParts.join(" · ") }) : null,
                ]),
              ]),
              el("span", { className: "slot-med-dose tabular", text: `${m.dose_per_time} ${m.unit || "份"}` }),
            ])
          );
        }
      } else {
        medBox.appendChild(el("div", { className: "muted small-txt", text: "此時段無應服藥品" }));
      }
      drawer.appendChild(medBox);

      if (canActOnSlot && s.total_count > 0 && statusCls !== "COMPLETED") {
        drawer.appendChild(
          el("div", { className: "slot-drawer-foot" }, [
            el("span", { className: "muted small-txt tabular", text: `已服 ${s.taken_count}/${s.total_count}` }),
            el("button", {
              type: "button",
              className: "inline-action-btn",
              text: "前往核對此時段",
              onClick: () => {
                slotUserPicked = true;
                lastVerifiedSlot = s.slot_key;
                clearPillVerifyOutput();
                const sel = document.getElementById("pill-slot-select");
                if (sel) sel.value = s.slot_key;
                switchView("lab");
              },
            }),
          ])
        );
      }

      col.appendChild(drawer);
      list.appendChild(col);
    }

    // PRN Shelf
    const prnShelf = document.getElementById("wr-prn-shelf");
    if (prnShelf) {
      clearNode(prnShelf);
      if (prnMeds.length) {
        prnShelf.classList.remove("hidden");
        prnShelf.appendChild(el("strong", { text: "必要時備用藥（不舒服時再服）" }));
        const items = el("div", { className: "prn-items" });
        for (const pm of prnMeds) {
          items.appendChild(
            el("span", {
              className: "meta-tag tabular",
              text: `${formatMedPrimaryName(pm)}・每次 ${pm.dose_per_time} ${pm.unit || "份"}`,
            })
          );
        }
        prnShelf.appendChild(items);
      } else {
        prnShelf.classList.add("hidden");
      }
    }
  }

  function renderEvents(events) {
    const feed = document.getElementById("wr-events-list");
    clearNode(feed);
    if (!events.length) {
      feed.appendChild(el("p", { className: "empty-hint", text: "目前尚無照護動態。" }));
      return;
    }
    for (const ev of [...events].reverse().slice(0, 15)) {
      const rawSummary = (ev.payload && ev.payload.summary_zh) || EVENT_LABEL_ZH[ev.event_type] || "已更新紀錄。";
      feed.appendChild(
        el("div", { className: "event-item" }, [
          el("span", { className: "event-time", text: formatEventTime(ev.created_at) }),
          el("span", { text: sanitizeDisplayText(rawSummary) }),
        ])
      );
    }
  }

  // ---------- Production-Ready Real-Time Event Stream & Reconnection ----------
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

  async function verifySessionAndScheduleReconnect() {
    if (!isCaregiverActive) return;
    if (navigator.onLine === false) {
      setConnState("offline", "網路已離線");
      return;
    }
    // Probe session so expired 401 cookies stop reconnecting cleanly instead of looping forever
    try {
      const res = await fetch("/api/v2/caregiver/overview");
      if (res.status === 401) {
        showToast("親情配對連線已過期，請重新輸入 6 位數配對碼。", "warn", 5000);
        showPairGate();
        return;
      }
      if (res.ok) {
        const data = await res.json();
        renderWarRoom(data);
        markSyncedNow();
      }
    } catch (_e) {
      // Server unreachable; continue with exponential backoff
    }

    if (!isCaregiverActive || reconnectTimer) return;
    const baseMs = Math.min(30000, 2000 * Math.pow(2, reconnectAttempts));
    const jitterMs = Math.round(Math.random() * 600);
    reconnectAttempts += 1;
    setConnState("reconnecting", "連線重試中...");
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      if (isCaregiverActive) connectSSE();
    }, baseMs + jitterMs);
  }

  function connectSSE() {
    closeSSE();
    if (!isCaregiverActive) return;
    if (navigator.onLine === false) {
      setConnState("offline", "網路已離線");
      return;
    }
    eventSource = new EventSource("/api/v2/caregiver/events");
    eventSource.onopen = () => {
      reconnectAttempts = 0;
      setConnState("live", "即時同步中");
      markSyncedNow();
    };
    eventSource.onerror = () => {
      if (eventSource) {
        eventSource.close();
        eventSource = null;
      }
      verifySessionAndScheduleReconnect();
    };
    const refresh = () => {
      fetch("/api/v2/caregiver/overview")
        .then((r) => {
          if (r.status === 401) {
            showToast("親情配對連線已過期，請重新配對。", "warn", 5000);
            showPairGate();
            return null;
          }
          return r.ok ? r.json() : null;
        })
        .then((data) => {
          if (data) {
            renderWarRoom(data);
            markSyncedNow();
          }
        })
        .catch(() => {});
    };
    for (const evtName of [
      "prescription_saved",
      "prescription_deleted",
      "adherence_updated",
      "dose_overdue",
      "pill_verified",
      "reference_pill_enrolled",
      "multi_packet_enrolled",
      "profile_updated",
      "demo_seeded",
    ]) {
      eventSource.addEventListener(evtName, refresh);
    }
  }

  // ---------- A4 Printable Clinical Medication Summary (Monochrome & Minimal) ----------
  function renderPrintClinicalSheet(data) {
    const sheet = document.getElementById("print-clinical-sheet");
    if (!sheet) return;
    clearNode(sheet);
    if (!data) return;

    const p = data.profile || {};
    const rxs = data.prescriptions || [];
    const sr = data.safety_report || {};
    const alerts = sr.alerts || [];
    const elderName = p.elder_name || "未填寫";
    const ageText = p.age !== null && p.age !== undefined ? `${p.age} 歲` : "未填寫";
    const genderText = p.gender || "未填寫";
    const allergiesZh = (p.allergies || []).map(formatAllergyZh);

    sheet.appendChild(
      el("header", { className: "pcs-header" }, [
        el("h1", { text: "看診用藥總表" }),
        el("div", { className: "pcs-meta-right tabular" }, [
          el("div", { text: `製表日期：${localTodayStr()}` }),
        ]),
      ])
    );

    sheet.appendChild(
      el("section", { className: "pcs-patient-grid" }, [
        el("div", { className: "pcs-patient-cell" }, [
          el("strong", { text: "姓名／稱呼" }),
          el("span", { text: elderName }),
        ]),
        el("div", { className: "pcs-patient-cell" }, [
          el("strong", { text: "年齡／性別" }),
          el("span", { text: `${ageText}／${genderText}` }),
        ]),
        el("div", { className: "pcs-patient-cell" }, [
          el("strong", { text: "藥物過敏史" }),
          el("span", {
            className: allergiesZh.length ? "pcs-allergy-highlight" : "",
            text: allergiesZh.length ? allergiesZh.join("、") : "無登記",
          }),
        ]),
      ])
    );

    // Clinical Safety Alerts (essential risk info only, no pharmacist chat scripts)
    const safetySec = el("section", { className: "pcs-section" }, [
      el("h2", { text: "一、用藥安全警示" }),
    ]);
    if (!alerts.length) {
      safetySec.appendChild(
        el("div", { className: "pcs-alert-box is-clear" }, [
          el("div", { className: "pcs-alert-title", text: "無藥物過敏、重複用藥或交互作用警示。" }),
        ])
      );
    } else {
      for (const a of alerts) {
        const sev = a.severity || "MODERATE";
        const sevZh = SEVERITY_LABEL_ZH[sev] || "注意";
        const layerZh = formatLayerZh(a.layer);
        const boxCls = sev === "MODERATE" ? "pcs-alert-box is-moderate" : "pcs-alert-box";
        const detail = a.detail_zh ? sanitizeDisplayText(a.detail_zh) : "";
        safetySec.appendChild(
          el("div", { className: boxCls }, [
            el("div", {
              className: "pcs-alert-title",
              text: `[${sevZh}${layerZh ? `・${layerZh}` : ""}] ${sanitizeDisplayText(a.title_zh || "")}`,
            }),
            detail ? el("div", { className: "pcs-alert-detail", text: detail }) : null,
          ])
        );
      }
    }
    sheet.appendChild(safetySec);

    // Active Cross-hospital Medication Table (5 clinical columns)
    const tableSec = el("section", { className: "pcs-section" }, [
      el("h2", { text: "二、目前用藥明細" }),
    ]);
    const tbody = el("tbody");
    let medRowCount = 0;
    for (const rx of rxs) {
      const hosp = rx.hospital_name || "未填寫院所";
      const visitDate = rx.visit_date || "";
      for (const m of rx.meds || []) {
        medRowCount += 1;
        const timingZh = TIMING_LABEL_ZH[m.timing] || (m.is_prn ? "必要時" : "飯後");
        const freqZh = m.is_prn ? "必要時服用" : `每日 ${m.times_per_day} 次（${timingZh}）`;
        const doseZh = `每次 ${m.dose_per_time} ${m.unit || "份"}`;
        const dateRange = `${m.start_date || visitDate} ~ ${m.end_date || ""}`.trim();
        const ingredientsTxt = (m.ingredients || []).join(", ") || "待確認";
        const zhShort = (m.name_zh || "").trim();
        const rawEn = (m.name || "").trim();
        const printName = zhShort && rawEn && zhShort !== rawEn
          ? `${zhShort}\n${rawEn}`
          : (zhShort || rawEn || "未命名藥品");
        tbody.appendChild(
          el("tr", {}, [
            el("td", { text: printName }),
            el("td", { text: ingredientsTxt }),
            el("td", { text: `${doseZh}\n${freqZh}` }),
            el("td", { className: "tabular", text: `${m.days || 1} 天\n${dateRange}` }),
            el("td", { text: `${hosp}${visitDate ? `\n(${visitDate})` : ""}` }),
          ])
        );
      }
    }
    if (medRowCount === 0) {
      tbody.appendChild(
        el("tr", {}, [
          el("td", { colspan: "5", text: "目前無進行中處方藥品。" }),
        ])
      );
    }
    tableSec.appendChild(
      el("table", { className: "pcs-table" }, [
        el("thead", {}, [
          el("tr", {}, [
            el("th", { text: "藥品名稱" }),
            el("th", { text: "主要成分" }),
            el("th", { text: "劑量與用法" }),
            el("th", { text: "療程期間" }),
            el("th", { text: "開立院所" }),
          ]),
        ]),
        tbody,
      ])
    );
    sheet.appendChild(tableSec);

    sheet.appendChild(
      el("footer", { className: "pcs-footer" }, [
        el("span", { text: "僅供看診參考，實際用藥請以醫師與藥師指示為準。" }),
      ])
    );
  }

  function exportClinicalPdf() {
    if (!lastOverviewData) {
      showToast("請先連接長輩照護總覽後再匯出總表。", "warn");
      return;
    }
    renderPrintClinicalSheet(lastOverviewData);
    if (window.AndroidPrint && typeof window.AndroidPrint.printPage === "function") {
      window.AndroidPrint.printPage("智藥管家-看診用藥總表");
    } else {
      window.print();
    }
  }

  function formatWaitSeconds(sec) {
    const n = Math.max(0, Math.floor(sec));
    if (n >= 60) {
      const m = Math.floor(n / 60);
      const s = n % 60;
      return s > 0 ? `${m} 分 ${s} 秒` : `${m} 分鐘`;
    }
    return `${n} 秒`;
  }

  function startPairRateLimitCountdown(seconds) {
    if (rateLimitTimer) clearInterval(rateLimitTimer);
    const errEl = document.getElementById("pair-error");
    const submitBtn = document.getElementById("btn-submit-pair");
    let remain = Math.max(1, Number(seconds) || 10);
    if (submitBtn) {
      submitBtn.dataset.lockDisabled = "1";
      submitBtn.disabled = true;
    }
    const render = () => {
      if (errEl) {
        errEl.textContent = `配對失敗次數過多，請等待 ${formatWaitSeconds(remain)} 後再試。`;
        errEl.classList.remove("hidden");
      }
      if (remain <= 0) {
        clearInterval(rateLimitTimer);
        rateLimitTimer = null;
        if (submitBtn) {
          delete submitBtn.dataset.lockDisabled;
          submitBtn.disabled = false;
        }
        if (errEl) errEl.textContent = "現在可以重新輸入 6 位數配對碼。";
      }
      remain -= 1;
    };
    render();
    rateLimitTimer = setInterval(render, 1000);
  }

  // ---------- Event Wiring ----------
  document.addEventListener("DOMContentLoaded", async () => {
    // Nav tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    // Quick view switches
    document.getElementById("btn-go-scan").addEventListener("click", () => switchView("lab"));
    document.getElementById("btn-goto-settings").addEventListener("click", () => switchView("medbox"));
    document.getElementById("btn-medbox-go-scan").addEventListener("click", () => switchView("lab"));
    document.getElementById("btn-wr-refresh").addEventListener("click", async () => {
      const btn = document.getElementById("btn-wr-refresh");
      await withBusy(btn, "更新中...", async () => {
        const ok = await tryLoadWarRoomOverview(true);
        if (ok) showToast("已更新最新照護資料。");
      });
    });

    // Manual reconnect buttons + network / visibility listeners
    const manualReconnect = () => {
      reconnectAttempts = 0;
      closeSSE();
      setConnState("reconnecting", "重新連線中...");
      tryLoadWarRoomOverview(true, { connectStream: false }).then((ok) => {
        if (ok) connectSSE();
      });
    };
    document.getElementById("btn-rail-reconnect").addEventListener("click", manualReconnect);
    document.getElementById("btn-banner-reconnect").addEventListener("click", manualReconnect);

    window.addEventListener("offline", () => {
      if (isCaregiverActive) {
        closeSSE();
        setConnState("offline", "網路已離線");
      }
    });
    window.addEventListener("online", () => {
      if (isCaregiverActive) {
        showToast("網路已恢復，正在重新同步...");
        manualReconnect();
      }
    });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible" && isCaregiverActive) {
        tryLoadWarRoomOverview(true, { connectStream: true });
      }
    });

    // Copy top pharmacist script
    document.getElementById("btn-copy-top-script").addEventListener("click", () => {
      copyText(topAlertScriptText, "已複製問藥師話術。");
    });

    // Safety alert filter chips
    document.querySelectorAll("#wr-alert-filters .filter-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        activeAlertFilter = chip.dataset.filter;
        alertsExpanded = false;
        document.querySelectorAll("#wr-alert-filters .filter-chip").forEach((c) => c.classList.toggle("is-active", c === chip));
        if (lastOverviewData) {
          renderSafetySummary(document.getElementById("wr-alerts-list"), lastOverviewData.safety_report, activeAlertFilter, true);
        }
      });
    });

    // Profile allergy chips & custom allergy input
    document.querySelectorAll(".chip-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tag = btn.dataset.allergy;
        if (selectedAllergies.has(tag)) selectedAllergies.delete(tag);
        else selectedAllergies.add(tag);
        const active = selectedAllergies.has(tag);
        btn.classList.toggle("is-selected", active);
        btn.setAttribute("aria-pressed", active ? "true" : "false");
      });
    });

    const addCustomAllergy = () => {
      const inp = document.getElementById("custom-allergy-input");
      const val = (inp.value || "").trim();
      if (!val) return;
      selectedAllergies.add(val);
      inp.value = "";
      renderCustomAllergyChips();
    };
    document.getElementById("btn-add-allergy").addEventListener("click", addCustomAllergy);
    document.getElementById("custom-allergy-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        addCustomAllergy();
      }
    });

    // Save elder profile form
    document.getElementById("profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const ageVal = document.getElementById("lab-age").value;
      const parsedAge = ageVal === "" ? null : Number(ageVal);
      if (parsedAge !== null && (!Number.isFinite(parsedAge) || parsedAge < 0 || parsedAge > 125)) {
        showToast("請輸入 0 至 125 之間的有效年齡。", "warn");
        return;
      }
      const body = {
        elder_name: document.getElementById("lab-name").value.trim(),
        age: parsedAge,
        gender: document.getElementById("lab-gender").value,
        allergies: Array.from(selectedAllergies),
        caregiver_name: document.getElementById("lab-caregiver-name").value.trim(),
        caregiver_phone: document.getElementById("lab-caregiver-phone").value.trim(),
        pharmacist_phone: document.getElementById("lab-pharmacist-phone").value.trim(),
      };
      const btn = document.getElementById("btn-save-profile");
      await withBusy(btn, "儲存中...", async () => {
        try {
          const data = await parseApiJson(
            await fetch("/api/v2/profile", {
              method: "PUT",
              headers: elderHeaders({ "Content-Type": "application/json" }),
              body: JSON.stringify(body),
            })
          );
          applyProfileToForm(data.profile || body);
          showToast("長輩資料與過敏設定已儲存。");
          if (isCaregiverActive && monitoredDeviceId === deviceId) {
            tryLoadWarRoomOverview(true);
          }
        } catch (err) {
          showToast(`儲存失敗：${err.message}`, "danger");
        }
      });
    });

    // Export A4 clinical summary PDF
    document.getElementById("btn-export-clinical-pdf").addEventListener("click", exportClinicalPdf);
    document.getElementById("btn-demo-export-pdf").addEventListener("click", exportClinicalPdf);

    // Check overdue doses manually from Caregiver Overview
    document.getElementById("btn-check-overdue").addEventListener("click", async (e) => {
      await withBusy(e.currentTarget, "檢查中...", async () => {
        try {
          const data = await parseApiJson(
            await fetch("/api/v2/caregiver/check-overdue", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ grace_minutes: 30 }),
            })
          );
          const overdue = data.overdue_slots || [];
          if (!overdue.length) {
            showToast("目前沒有超過 30 分鐘未打卡的服藥時段。");
          } else if (data.newly_notified_count > 0) {
            showToast(`偵測到 ${overdue.length} 個逾期時段，已送出 ${data.newly_notified_count} 筆漏服提醒。`, "warn", 4200);
            tryLoadWarRoomOverview(true);
          } else {
            showToast(`目前有 ${overdue.length} 個逾期時段（今日已發送過提醒，不重複推播）。`, "warn", 4000);
          }
        } catch (err) {
          showToast(err.message, "danger");
        }
      });
    });

    // Save / test / clear caregiver webhook notification (targets monitored elder when paired)
    const buildProfilePayload = (overrideWebhook) => {
      const ageVal = document.getElementById("lab-age").value;
      const parsedAge = ageVal === "" ? null : Number(ageVal);
      const payload = {
        elder_name: document.getElementById("lab-name").value.trim(),
        age: Number.isFinite(parsedAge) ? parsedAge : null,
        gender: document.getElementById("lab-gender").value,
        allergies: Array.from(selectedAllergies),
        caregiver_name: document.getElementById("lab-caregiver-name").value.trim(),
        caregiver_phone: document.getElementById("lab-caregiver-phone").value.trim(),
        pharmacist_phone: document.getElementById("lab-pharmacist-phone").value.trim(),
      };
      if (overrideWebhook !== undefined) {
        payload.caregiver_webhook_url = overrideWebhook;
      }
      return payload;
    };

    const updateWebhookForActiveTarget = async (webhookValue) => {
      if (isMonitoringRemoteElder()) {
        const data = await parseApiJson(
          await fetch("/api/v2/caregiver/webhook", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ caregiver_webhook_url: webhookValue }),
          })
        );
        if (lastOverviewData && data.profile) {
          lastOverviewData.profile = data.profile;
        }
        refreshWebhookStatusUI();
        return data;
      }
      const data = await parseApiJson(
        await fetch("/api/v2/profile", {
          method: "PUT",
          headers: elderHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify(buildProfilePayload(webhookValue)),
        })
      );
      applyProfileToForm(data.profile || {});
      return data;
    };

    document.getElementById("btn-save-webhook").addEventListener("click", async (e) => {
      const urlInput = document.getElementById("lab-webhook-url");
      const rawUrl = (urlInput.value || "").trim();
      if (!rawUrl) {
        setStatusLine("webhook-status-line", "請先貼上有效的 https:// 群組通知網址。", "warn");
        return;
      }
      await withBusy(e.currentTarget, "儲存中...", async () => {
        try {
          await updateWebhookForActiveTarget(rawUrl);
          urlInput.value = "";
          setStatusLine("webhook-status-line", "已啟用家屬異常與漏服主動通知。");
          showToast("已儲存群組通知網址。");
        } catch (err) {
          setStatusLine("webhook-status-line", err.message, "danger");
        }
      });
    });

    document.getElementById("btn-test-webhook").addEventListener("click", async (e) => {
      const candidate = (document.getElementById("lab-webhook-url").value || "").trim();
      const useCaregiverRoute = isMonitoringRemoteElder();
      await withBusy(e.currentTarget, "測試中...", async () => {
        try {
          const data = await parseApiJson(
            await fetch(useCaregiverRoute ? "/api/v2/caregiver/webhook/test" : "/api/v2/profile/webhook/test", {
              method: "POST",
              headers: useCaregiverRoute
                ? { "Content-Type": "application/json" }
                : elderHeaders({ "Content-Type": "application/json" }),
              body: JSON.stringify({ webhook_url: candidate || null }),
            })
          );
          setStatusLine("webhook-status-line", data.message_zh || "測試通知已送出，請查看家人群組。");
          showToast("測試通知已送出。");
        } catch (err) {
          setStatusLine("webhook-status-line", err.message, "danger");
        }
      });
    });

    document.getElementById("btn-clear-webhook").addEventListener("click", async (e) => {
      await withBusy(e.currentTarget, "停用中...", async () => {
        try {
          await updateWebhookForActiveTarget("");
          document.getElementById("lab-webhook-url").value = "";
          setStatusLine("webhook-status-line", "已停用群組主動通知。");
          showToast("已停用群組主動通知。");
        } catch (err) {
          setStatusLine("webhook-status-line", err.message, "danger");
        }
      });
    });

    // 6-digit pairing code + QR generation
    document.getElementById("btn-show-pair-code").addEventListener("click", async () => {
      const btn = document.getElementById("btn-show-pair-code");
      await withBusy(btn, "產生中...", async () => {
        try {
          const data = await parseApiJson(await fetch("/api/v2/pairing/code", { method: "POST", headers: elderHeaders() }));
          const rawCode = String(data.pairing_code || "");
          const spaced = rawCode.length === 6 ? `${rawCode.slice(0, 3)} ${rawCode.slice(3)}` : rawCode;
          const valEl = document.getElementById("pair-code-value");
          valEl.textContent = spaced;
          valEl.dataset.rawCode = rawCode;
          valEl.dataset.pairUrl = data.pair_url || `${window.location.origin}/dashboard/?pair=${rawCode}`;

          const qrWrap = document.getElementById("pair-qr-wrap");
          const qrImg = document.getElementById("pair-qr-img");
          const copyLinkBtn = document.getElementById("btn-copy-pair-link");
          if (data.qr_png_base64 && qrWrap && qrImg) {
            qrImg.src = data.qr_png_base64;
            qrWrap.classList.remove("hidden");
          }
          if (copyLinkBtn) {
            copyLinkBtn.classList.toggle("hidden", !valEl.dataset.pairUrl);
          }

          document.getElementById("pair-code-box").classList.remove("hidden");
          startPairCodeCountdown(data.expires_at);
          showToast("已產生新的 6 位數親情配對碼與快速掃描圖碼。");
        } catch (err) {
          showToast(`無法產生配對碼：${err.message}`, "danger");
        }
      });
    });

    document.getElementById("btn-copy-pair-code").addEventListener("click", () => {
      const raw = document.getElementById("pair-code-value").dataset.rawCode || "";
      copyText(raw, "已複製 6 位數配對碼。");
    });

    document.getElementById("btn-copy-pair-link").addEventListener("click", () => {
      const link = document.getElementById("pair-code-value").dataset.pairUrl || "";
      copyText(link, "已複製快速配對連結，傳給家人點開即可自動連線。");
    });

    document.getElementById("btn-hide-pair-code").addEventListener("click", () => {
      stopPairCodeTimer();
      document.getElementById("pair-code-box").classList.add("hidden");
    });

    // Switch Overview to local device
    const followLocalDevice = async () => {
      try {
        const data = await parseApiJson(await fetch("/api/v2/caregiver/follow-device", { method: "POST", headers: elderHeaders() }));
        writeStored(UNPAIRED_GATE_KEY, "");
        isCaregiverActive = true;
        switchView("warroom", { skipFetch: true });
        renderWarRoom(data.overview);
        markSyncedNow();
        connectSSE();
        showToast("已切換照護總覽至本機藥箱。");
      } catch (err) {
        showToast(err.message, "danger");
      }
    };
    document.getElementById("btn-open-my-warroom").addEventListener("click", followLocalDevice);
    document.getElementById("btn-switch-overview-local").addEventListener("click", followLocalDevice);
    document.getElementById("btn-follow-lab").addEventListener("click", followLocalDevice);

    // Prescription scan & manual entry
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

    document.getElementById("btn-manual-rx").addEventListener("click", startManualPrescriptionDraft);
    document.getElementById("rx-hospital-input").addEventListener("input", (e) => {
      if (currentScanDraft) currentScanDraft.hospital_name = e.target.value;
    });
    document.getElementById("rx-date-input").addEventListener("change", (e) => {
      if (currentScanDraft) {
        currentScanDraft.visit_date = e.target.value || localTodayStr();
        updatePastDateNotice();
      }
    });

    document.getElementById("btn-add-draft-med").addEventListener("click", () => {
      if (!currentScanDraft) {
        startManualPrescriptionDraft();
        return;
      }
      currentScanDraft.meds.push({
        name: "",
        dose_per_time: 1,
        unit: "錠",
        times_per_day: 3,
        days: 3,
        timing: "PC",
        is_prn: false,
        ingredients: [],
        needs_review: false,
      });
      renderDraftMedsList(currentScanDraft.meds);
      renderPackSummary(currentScanDraft.meds);
    });

    document.getElementById("btn-recheck-safety").addEventListener("click", recheckDraftSafety);
    document.getElementById("btn-save-rx").addEventListener("click", () => saveDraftPrescription(false));
    document.getElementById("btn-clear-rx").addEventListener("click", () => {
      rxScanSeq += 1;
      currentScanDraft = null;
      showRxUploadPreview(null);
      document.getElementById("rx-result").classList.add("hidden");
      hideStatusLine("rx-status");
    });

    // Dialog controls (including Escape & backdrop dismiss for non-critical modals)
    const archiveDlg = document.getElementById("archive-dialog");
    const imageDlg = document.getElementById("image-dialog");
    document.getElementById("btn-critical-cancel").addEventListener("click", () => document.getElementById("critical-dialog").close());
    document.getElementById("btn-critical-confirm").addEventListener("click", () => {
      document.getElementById("critical-dialog").close();
      saveDraftPrescription(true);
    });
    document.getElementById("btn-archive-cancel").addEventListener("click", () => {
      pendingArchiveRx = null;
      archiveDlg.close();
    });
    archiveDlg.addEventListener("close", () => {
      pendingArchiveRx = null;
    });
    archiveDlg.addEventListener("click", (e) => {
      if (e.target === archiveDlg) archiveDlg.close();
    });
    document.getElementById("btn-archive-confirm").addEventListener("click", confirmArchivePrescription);
    const nickDlg = document.getElementById("nickname-dialog");
    const nickInp = document.getElementById("nickname-dialog-input");
    document.getElementById("btn-nickname-cancel").addEventListener("click", () => {
      pendingNicknameMed = null;
      nickDlg.close();
    });
    nickDlg.addEventListener("close", () => {
      pendingNicknameMed = null;
    });
    nickDlg.addEventListener("click", (e) => {
      if (e.target === nickDlg) nickDlg.close();
    });
    document.getElementById("btn-nickname-save").addEventListener("click", saveNicknameDialog);
    nickInp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        saveNicknameDialog();
      }
    });
    document.getElementById("btn-image-close").addEventListener("click", () => imageDlg.close());
    imageDlg.addEventListener("click", (e) => {
      if (e.target === imageDlg) imageDlg.close();
    });

    // Pill verify controls
    const slotSel = document.getElementById("pill-slot-select");
    slotSel.addEventListener("change", () => {
      slotUserPicked = true;
      lastVerifiedSlot = slotSel.value;
      clearPillVerifyOutput();
      renderExpectedSlotPreview();
    });

    const pvInput = document.getElementById("pill-verify-input");
    pvInput.addEventListener("change", () => {
      if (pvInput.files && pvInput.files[0]) handlePillVerifyFile(pvInput.files[0]);
      pvInput.value = "";
    });
    document.getElementById("btn-retake-pill").addEventListener("click", () => pvInput.click());

    document.getElementById("btn-multi-enroll").addEventListener("click", handleMultiPacketEnroll);
    document.getElementById("btn-refresh-lab").addEventListener("click", refreshLabMedBox);
    document.getElementById("chk-show-archived").addEventListener("change", refreshLabMedBox);

    document.getElementById("btn-mark-slot-taken").addEventListener("click", async () => {
      const targetSlot = verifiedResultSlot || lastVerifiedSlot;
      const btn = document.getElementById("btn-mark-slot-taken");
      await withBusy(btn, "記錄中...", async () => {
        try {
          await parseApiJson(
            await fetch("/api/v2/adherence/slot", {
              method: "POST",
              headers: elderHeaders({ "Content-Type": "application/json" }),
              body: JSON.stringify({ slot_key: targetSlot, status: "TAKEN", verified_by_pill_check: true }),
            })
          );
          setStatusLine("pill-status", "已標記這個時段為已服藥。");
          showToast("已完成本時段服藥打卡。");
          await refreshLabMedBox();
          if (isCaregiverActive && monitoredDeviceId === deviceId) {
            tryLoadWarRoomOverview(true);
          }
        } catch (err) {
          setStatusLine("pill-status", err.message, "danger");
        }
      });
    });

    // Pairing Gate Form (auto-digits + Enter submit + 429 handling)
    const pairInput = document.getElementById("pair-input");
    pairInput.addEventListener("input", () => {
      pairInput.value = pairInput.value.replace(/\D/g, "").slice(0, 6);
    });

    document.getElementById("pair-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const code = pairInput.value.trim();
      const errEl = document.getElementById("pair-error");
      errEl.classList.add("hidden");
      if (!/^\d{6}$/.test(code)) {
        errEl.textContent = "請先輸入完整的 6 位數親情配對碼。";
        errEl.classList.remove("hidden");
        pairInput.focus();
        return;
      }
      const btn = document.getElementById("btn-submit-pair");
      await withBusy(btn, "連接中...", async () => {
        try {
          const res = await fetch("/api/v2/caregiver/pair", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ pairing_code: code }),
          });
          if (res.status === 429) {
            const retrySec = Number(res.headers.get("Retry-After") || 15);
            startPairRateLimitCountdown(retrySec);
            return;
          }
          const data = await parseApiJson(res);
          writeStored(UNPAIRED_GATE_KEY, "");
          isCaregiverActive = true;
          pairInput.value = "";
          renderWarRoom(data.overview);
          markSyncedNow();
          connectSSE();
          showToast("已成功連接長輩照護總覽。");
        } catch (err) {
          errEl.textContent = err.message;
          errEl.classList.remove("hidden");
        }
      });
    });

    // Demo seed & live simulations
    const triggerDemoSeed = async (triggerBtn) => {
      await withBusy(triggerBtn, "載入中...", async () => {
        try {
          const data = await parseApiJson(await fetch("/api/v2/demo/seed", { method: "POST" }));
          writeStored(UNPAIRED_GATE_KEY, "");
          isCaregiverActive = true;
          renderWarRoom(data.overview);
          markSyncedNow();
          connectSSE();
          showToast("已載入展示案例（72 歲王阿公）。");
        } catch (err) {
          const errEl = document.getElementById("pair-error");
          errEl.textContent = err.message;
          errEl.classList.remove("hidden");
          showToast(err.message, "danger");
        }
      });
    };
    document.getElementById("btn-demo-seed").addEventListener("click", (e) => triggerDemoSeed(e.currentTarget));
    document.getElementById("btn-wr-demo-seed").addEventListener("click", (e) => triggerDemoSeed(e.currentTarget));

    document.getElementById("btn-sim-adherence").addEventListener("click", async (e) => {
      await withBusy(e.currentTarget, "模擬中...", async () => {
        try {
          await parseApiJson(
            await fetch("/api/v2/demo/simulate", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "adherence", slot_key: "noon" }),
            })
          );
          showToast("已送出模擬服藥打卡事件。");
        } catch (err) {
          showToast(err.message, "danger");
        }
      });
    });

    document.getElementById("btn-sim-pill").addEventListener("click", async (e) => {
      await withBusy(e.currentTarget, "模擬中...", async () => {
        try {
          await parseApiJson(
            await fetch("/api/v2/demo/simulate", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "pill_verify", slot_key: "noon" }),
            })
          );
          showToast("已送出模擬藥丸核對事件。");
        } catch (err) {
          showToast(err.message, "danger");
        }
      });
    });

    // Live Demo Playbook 4-step controls + auto-play
    const highlightDemoStep = (stepNum, statusText) => {
      document.querySelectorAll(".demo-step-btn").forEach((b) => {
        b.classList.toggle("is-active-step", Number(b.dataset.step) === stepNum);
      });
      const st = document.getElementById("demo-playbook-status");
      if (st && statusText) st.textContent = statusText;
    };

    const runDemoStep = async (stepNum) => {
      if (stepNum === 1) {
        highlightDemoStep(1, "步驟 1／4：正在重置 72 歲王阿公跨院衝突初始狀態...");
        const data = await parseApiJson(await fetch("/api/v2/demo/seed", { method: "POST" }));
        writeStored(UNPAIRED_GATE_KEY, "");
        isCaregiverActive = true;
        renderWarRoom(data.overview);
        markSyncedNow();
        connectSSE();
        highlightDemoStep(1, "步驟 1 完成：已回到 72 歲王阿公的跨院處方初始狀態。");
      } else if (stepNum === 2) {
        highlightDemoStep(2, "步驟 2／4：正在模擬新處方觸發盤尼西林過敏與重複用藥警示...");
        await parseApiJson(
          await fetch("/api/v2/demo/simulate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "scan", slot_key: "noon" }),
          })
        );
        await tryLoadWarRoomOverview(true, { connectStream: false });
        highlightDemoStep(2, "步驟 2 完成：已於照護動態即時推送危急處方攔截警示。");
      } else if (stepNum === 3) {
        highlightDemoStep(3, "步驟 3／4：正在模擬吃藥前多拿 1 顆藥丸的異常攔截...");
        await parseApiJson(
          await fetch("/api/v2/demo/simulate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "pill_verify", slot_key: "noon" }),
          })
        );
        await tryLoadWarRoomOverview(true, { connectStream: false });
        highlightDemoStep(3, "步驟 3 完成：已於照護動態即時推送多拿藥丸攔截提醒。");
      } else if (stepNum === 4) {
        highlightDemoStep(4, "步驟 4／4：正在模擬長輩核對無誤並完成中午服藥打卡...");
        await parseApiJson(
          await fetch("/api/v2/demo/simulate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action: "adherence", slot_key: "noon" }),
          })
        );
        await tryLoadWarRoomOverview(true, { connectStream: false });
        highlightDemoStep(4, "步驟 4 完成：今日服藥進度與午餐時段抽屜已即時更新。");
      }
    };

    for (const stepNum of [1, 2, 3, 4]) {
      const btn = document.getElementById(`btn-demo-step-${stepNum}`);
      if (btn) {
        btn.addEventListener("click", async () => {
          if (demoStepBusy) return;
          if (demoAutoplayRunning) {
            demoAutoplayCancelled = true;
          }
          demoStepBusy = true;
          try {
            await runDemoStep(stepNum);
          } catch (err) {
            showToast(err.message, "danger");
          } finally {
            demoStepBusy = false;
          }
        });
      }
    }

    const autoplayBtn = document.getElementById("btn-demo-autoplay");
    if (autoplayBtn) {
      autoplayBtn.addEventListener("click", async () => {
        if (demoAutoplayRunning) {
          demoAutoplayCancelled = true;
          autoplayBtn.textContent = "一鍵依序自動演練";
          highlightDemoStep(0, "已停止自動演練，可改由下方單步點選展示。");
          return;
        }
        demoAutoplayRunning = true;
        demoAutoplayCancelled = false;
        autoplayBtn.textContent = "停止自動演練";
        try {
          for (const step of [1, 2, 3, 4]) {
            if (demoAutoplayCancelled) break;
            await runDemoStep(step);
            if (step < 4 && !demoAutoplayCancelled) {
              await new Promise((r) => setTimeout(r, 2200));
            }
          }
          if (!demoAutoplayCancelled) {
            showToast("四步驟展示劇本已演練完成。");
          }
        } catch (err) {
          showToast(`演練中斷：${err.message}`, "danger");
        } finally {
          demoAutoplayRunning = false;
          autoplayBtn.textContent = "一鍵依序自動演練";
        }
      });
    }

    document.getElementById("btn-wr-unpair").addEventListener("click", () => {
      demoAutoplayCancelled = true;
      writeStored(UNPAIRED_GATE_KEY, "1");
      showPairGate();
      showToast("已切回配對頁，可輸入新的 6 位數配對碼。");
    });

    // Auto-pair from QR Code URL (?pair=123456), stripping code from address bar immediately
    const urlParams = new URLSearchParams(window.location.search);
    const qrPairCode = (urlParams.get("pair") || "").replace(/\D/g, "");
    if (urlParams.has("pair")) {
      window.history.replaceState({}, "", window.location.pathname);
    }

    // Boot
    await ensureLabDevice();
    if (/^\d{6}$/.test(qrPairCode)) {
      try {
        const res = await fetch("/api/v2/caregiver/pair", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pairing_code: qrPairCode }),
        });
        const data = await parseApiJson(res);
        writeStored(UNPAIRED_GATE_KEY, "");
        isCaregiverActive = true;
        renderWarRoom(data.overview);
        markSyncedNow();
        connectSSE();
        showToast("已透過掃描圖碼自動連接長輩照護總覽。");
        await refreshLabMedBox();
        return;
      } catch (err) {
        const errEl = document.getElementById("pair-error");
        if (errEl) {
          errEl.textContent = `${err.message} 請重新產生配對圖碼或輸入新的 6 位數配對碼。`;
          errEl.classList.remove("hidden");
        }
        showPairGate();
        await refreshLabMedBox();
        return;
      }
    }
    await Promise.all([tryLoadWarRoomOverview(), refreshLabMedBox()]);

    // PWA Service Worker & install prompt (disabled inside Android WebView bridge)
    const isEmbeddedApp = Boolean(window.AndroidPrint && typeof window.AndroidPrint.printPage === "function");
    if (!isEmbeddedApp && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/dashboard/sw.js", { scope: "/dashboard/" }).catch(() => {});
    }
    const installBtn = document.getElementById("btn-install-pwa");
    let deferredInstallPrompt = null;
    if (!isEmbeddedApp && installBtn) {
      window.addEventListener("beforeinstallprompt", (ev) => {
        ev.preventDefault();
        deferredInstallPrompt = ev;
        installBtn.classList.remove("hidden");
      });
      installBtn.addEventListener("click", async () => {
        if (!deferredInstallPrompt) return;
        deferredInstallPrompt.prompt();
        try {
          await deferredInstallPrompt.userChoice;
        } catch {
          // ignore user dismissal errors
        }
        deferredInstallPrompt = null;
        installBtn.classList.add("hidden");
      });
      window.addEventListener("appinstalled", () => {
        deferredInstallPrompt = null;
        installBtn.classList.add("hidden");
      });
    }
  });
})();
