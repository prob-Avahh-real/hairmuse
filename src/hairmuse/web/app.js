/* HairMuse 前端：表单自测 + 对话 + 结果注入。无构建步骤、无第三方依赖。 */
(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const form = $("#consult-form");
  const errorBox = $("#form-error");
  const submitBtn = $("#submit-btn");
  const resultSection = $("#result");
  const cardBox = $("#card");
  const chatLog = $("#chat-log");
  const chatForm = $("#chat-form");
  const chatInput = $("#chat-input");
  const chatResult = $("#chat-result");
  const watchLink = $("#watch-session");

  let lastMarkdown = "";
  let sessionId = null;

  /* ---------- 顶栏切换 ---------- */
  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      $$(".tab").forEach((t) => {
        t.classList.toggle("is-active", t === tab);
        t.setAttribute("aria-selected", t === tab ? "true" : "false");
      });
      const target = tab.dataset.tab;
      $("#tab-form").hidden = target !== "form";
      $("#tab-chat").hidden = target !== "chat";
      if (target === "chat") {
        chatInput.focus({ preventScroll: true });
      }
    });
  });

  /* ---------- 小工具 ---------- */
  const numberOrNull = (id) => {
    const el = $(id);
    const raw = (el.value || "").trim();
    if (raw === "") return null;
    const value = Number(raw);
    return Number.isFinite(value) ? value : null;
  };

  const checkedValue = (name) => {
    const el = form.querySelector(`input[name="${name}"]:checked`);
    return el ? el.value : "";
  };

  const checkedValues = (name) =>
    $$(`input[name="${name}"]:checked`, form).map((el) => el.value);

  const setRadio = (name, value) => {
    const el = form.querySelector(`input[name="${name}"][value="${value}"]`);
    if (el) el.checked = true;
  };

  const setChecks = (name, values) => {
    $$(`input[name="${name}"]`, form).forEach((el) => {
      el.checked = values.includes(el.value);
    });
  };

  const showError = (message) => {
    errorBox.textContent = message;
    errorBox.hidden = false;
  };

  const clearError = () => {
    errorBox.hidden = true;
    errorBox.textContent = "";
  };

  /* ---------- 选项联动 ---------- */
  const goals = $$('input[name="goals"]', form);
  goals.forEach((el) => {
    el.addEventListener("change", () => {
      const picked = goals.filter((g) => g.checked);
      if (picked.length > 3) {
        picked[0].checked = false;
        showError("目标最多选 3 个，已自动取消最早选中的那个。");
        setTimeout(clearError, 2200);
      }
    });
  });

  const chemical = $$('input[name="chemical"]', form);
  chemical.forEach((el) => {
    el.addEventListener("change", () => {
      if (!el.checked) return;
      if (el.value === "none") {
        chemical.forEach((other) => {
          if (other !== el) other.checked = false;
        });
      } else {
        const none = chemical.find((other) => other.value === "none");
        if (none) none.checked = false;
      }
    });
  });

  const minutes = $("#minutes");
  const minutesOut = $("#minutes-out");
  const renderMinutes = () => {
    minutesOut.textContent = `${minutes.value} 分钟`;
  };
  minutes.addEventListener("input", renderMinutes);
  renderMinutes();

  /* ---------- 表单 → 请求 ---------- */
  function collectProfile() {
    const faceShape = checkedValue("face_shape");
    const payload = {
      texture: checkedValue("texture"),
      density: checkedValue("density"),
      hair_length: checkedValue("hair_length"),
      min_length: $("#min-length").value,
      max_length: $("#max-length").value,
      daily_minutes: Number(minutes.value),
      scalp: checkedValue("scalp"),
      chemical: checkedValues("chemical"),
      goals: checkedValues("goals"),
      occasions: checkedValues("occasions"),
      avoid: checkedValues("avoid"),
    };

    if (faceShape) {
      payload.face_shape = faceShape;
      return payload;
    }

    const length = numberOrNull("#m-length");
    const width = numberOrNull("#m-width");
    const forehead = numberOrNull("#m-forehead");
    const jaw = numberOrNull("#m-jaw");
    if ([length, width, forehead, jaw].some((v) => v === null)) {
      throw new Error("四个测量值要填全；没有软尺就展开「改为自测脸型」。");
    }
    payload.measurements = { length, width, forehead, jaw };
    const angle = numberOrNull("#m-angle");
    if (angle !== null) payload.measurements.jaw_angle = angle;
    return payload;
  }

  function renderResult(data, target) {
    const box = target || cardBox;
    box.innerHTML = data.card_html;
    resultSection.hidden = false;
    lastMarkdown = data.markdown || "";
    resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearError();
    let profile;
    try {
      profile = collectProfile();
    } catch (err) {
      showError(err.message);
      return;
    }
    submitBtn.disabled = true;
    submitBtn.textContent = "正在计算…";
    try {
      const res = await fetch("/api/quick", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        throw new Error(data.reason || "服务返回异常");
      }
      renderResult(data);
      watchLink.href = "/watch";
      if (window.HairMuse && window.HairMuse.onResult) window.HairMuse.onResult(data);
    } catch (err) {
      showError(`生成失败：${err.message}`);
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "生成我的三个方向";
    }
  });

  /* ---------- 示例数据 ---------- */
  $("#sample-btn").addEventListener("click", () => {
    clearError();
    const sample = {
      "#m-length": 19.4,
      "#m-width": 14.2,
      "#m-forehead": 13.1,
      "#m-jaw": 11.4,
      "#m-angle": 116,
    };
    Object.entries(sample).forEach(([id, value]) => {
      $(id).value = value;
    });
    setRadio("face_shape", "");
    setRadio("texture", "straight");
    setRadio("density", "fine");
    setRadio("hair_length", "shoulder");
    setRadio("scalp", "oily");
    $("#min-length").value = "jaw";
    $("#max-length").value = "collarbone";
    minutes.value = "10";
    renderMinutes();
    setChecks("goals", ["显脸小", "好打理"]);
    setChecks("occasions", ["职场", "日常"]);
    setChecks("avoid", ["每天造型", "厚重刘海"]);
    setChecks("chemical", ["dye"]);
    form.requestSubmit();
  });

  /* ---------- 复制 / 打印 ---------- */
  $("#copy-md").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    if (!lastMarkdown) return;
    try {
      await navigator.clipboard.writeText(lastMarkdown);
    } catch (err) {
      const area = document.createElement("textarea");
      area.value = lastMarkdown;
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    const original = button.textContent;
    button.textContent = "已复制";
    setTimeout(() => {
      button.textContent = original;
    }, 1600);
  });

  $("#print-btn").addEventListener("click", () => window.print());

  /* ---------- 对话 ---------- */
  const MISSING_ZH = {
    face: "脸型",
    texture: "发质",
    density: "发量",
    hair_length: "当前长度",
    daily_minutes: "每天打理时间",
  };

  function bubble(text, role) {
    const div = document.createElement("div");
    div.className = `msg ${role}`;
    div.textContent = text;
    chatLog.appendChild(div);
    chatLog.scrollTop = chatLog.scrollHeight;
    return div;
  }

  async function ensureSession() {
    if (sessionId) return sessionId;
    const res = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    const data = await res.json();
    if (!res.ok || !data.ok) throw new Error(data.reason || "无法创建会话");
    sessionId = data.session_id;
    return sessionId;
  }

  chatForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = chatInput.value.trim();
    if (!text) return;
    clearError();
    bubble(text, "user");
    chatInput.value = "";
    chatInput.disabled = true;
    const send = $("#chat-send");
    send.disabled = true;
    send.textContent = "…";
    const thinking = bubble("正在整理你的条件…", "sys");
    try {
      const id = await ensureSession();
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: id, message: text }),
      });
      const data = await res.json().catch(() => ({}));
      thinking.remove();
      if (!res.ok || !data.ok) {
        const hint = data.hint ? `（${data.hint}）` : "";
        throw new Error(`${data.reason || "对话失败"}${hint}`);
      }
      bubble(data.reply || "……", "bot");
      if (data.missing && data.missing.length) {
        const labels = data.missing.map((key) => MISSING_ZH[key] || key);
        bubble(`还缺：${labels.join("、")}。`, "sys");
      }
      if (data.trace && data.trace.length) {
        const seq = [];
        data.trace.forEach((item) => {
          const last = seq[seq.length - 1];
          if (last && last.name === item.tool) last.n += 1;
          else seq.push({ name: item.tool, n: 1 });
        });
        const tools = seq
          .map((item) => (item.n > 1 ? `${item.name} ×${item.n}` : item.name))
          .join(" → ");
        bubble(`工具：${tools}`, "sys");
      }
      if (data.card_html) {
        chatResult.innerHTML = data.card_html;
        watchLink.href = `/watch?session=${encodeURIComponent(data.session_id)}`;
        chatResult.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    } catch (err) {
      thinking.remove();
      bubble(`出错了：${err.message}`, "sys");
      if (String(err.message).includes("llm")) {
        bubble("可以先用上面的「1 分钟自测」，那条路径不需要模型。", "sys");
      }
    } finally {
      chatInput.disabled = false;
      send.disabled = false;
      send.textContent = "发送";
      chatInput.focus();
    }
  });
})();
