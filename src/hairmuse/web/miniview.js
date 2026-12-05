/* miniview.js — 手机/平板端「下滑收起 → 小窗弹到右下角」。
 *
 * 策略表驱动：新增一种可收起内容 = 在 sources 加一项，手势与动画主循环不动。
 * source = { host, ghostEl, isCurrent, onMinimized, onRestored, miniTitle, miniText, miniFoot }
 *
 * 手势：页面在顶部（或内滚区已到顶）继续下滑超过阈值 → 宿主内容以幽灵快照
 * FLIP 飞到右下角小窗；轻点小窗反向展开恢复。桌面无触摸不启用，无 source 时手势静默。
 */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const THRESHOLD = 90; // 触发收起所需的下滑距离（px）
  const TOUCH = "ontouchstart" in window || navigator.maxTouchPoints > 0;
  const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const mini = $("#miniview");
  const miniTitle = $("#miniview-title");
  const miniText = $("#miniview-text");
  const miniFoot = $("#miniview-foot");
  const pull = $("#mv-pull");
  const hint = $("#mv-hint");
  const tab = (name) => $(`.tab[data-tab="${name}"]`);

  let lastResult = null;
  let active = null; // 当前小窗对应的 source
  let busy = false; // 动画期间拒绝重入

  /* ---------- 小窗文案（每种 source 一条提取规则） ---------- */
  function chatSnippet() {
    const log = $("#chat-log");
    if (!log) return "还没有消息";
    const msgs = Array.from(log.querySelectorAll(".msg")).filter(
      (m) => !m.classList.contains("sys") || /正在整理|出错了/.test(m.textContent)
    );
    const last = msgs[msgs.length - 1];
    if (!last) return "还没有消息";
    if (last.textContent.includes("正在整理")) return "缪斯正在回复…";
    const text = last.textContent.replace(/\s+/g, " ").trim();
    return text.length > 54 ? text.slice(0, 54) + "…" : text;
  }

  function resultSnippet() {
    if (!lastResult) return "";
    const matches = (lastResult.result && lastResult.result.matches) || [];
    const top = matches[0];
    if (!top) return "";
    const alts = matches.slice(1, 3).map((m) => m.name).filter(Boolean);
    const line = `主推 ${top.name} · ${top.score} 分`;
    return alts.length ? `${line}；备选 ${alts.join(" / ")}` : line;
  }

  const sources = {
    result: {
      id: "result",
      host: () => $("#result"),
      ghostEl: () => $("#card"),
      isCurrent: () => !$("#result").hidden && $("#card").innerHTML.trim() !== "",
      onMinimized: () => {},
      onRestored: () => {},
      miniTitle: () => "你的方案",
      miniText: resultSnippet,
      miniFoot: () => "轻点展开",
    },
    chat: {
      id: "chat",
      host: () => $("#tab-chat"),
      ghostEl: () => $("#tab-chat .chat-panel"),
      isCurrent: () => tab("chat").classList.contains("is-active") && !$("#tab-chat").hidden,
      onMinimized: () => {
        if (!tab("form").classList.contains("is-active")) tab("form").click();
      },
      onRestored: () => {
        if (!tab("chat").classList.contains("is-active")) tab("chat").click();
      },
      miniTitle: () => "和缪斯聊",
      miniText: chatSnippet,
      miniFoot: () => (chatSnippet() === "缪斯正在回复…" ? "对话持续中" : "轻点展开"),
    },
  };

  function currentSource() {
    if (sources.chat.isCurrent()) return sources.chat; // 聊天是活动内容，优先
    if (sources.result.isCurrent()) return sources.result;
    return null;
  }

  /* ---------- 小窗渲染 ---------- */
  function setMiniContent(source) {
    miniTitle.textContent = source.miniTitle();
    miniText.textContent = source.miniText();
    miniFoot.textContent = source.miniFoot();
    mini.classList.toggle("is-live", miniText.textContent === "缪斯正在回复…");
  }

  function updateHint() {
    if (!hint || !TOUCH) {
      if (hint) hint.hidden = true;
      return;
    }
    hint.hidden = !(
      !active &&
      sources.result.isCurrent() &&
      tab("form").classList.contains("is-active")
    );
  }

  function instantRestore() {
    const source = active;
    if (!source) return;
    active = null;
    mini.hidden = true;
    source.host().classList.remove("is-minimized");
    source.onRestored();
    updateHint();
  }

  /* ---------- 收起 / 恢复动画 ---------- */
  function minimize(source) {
    if (busy) return;
    if (active) {
      if (active === source) return;
      instantRestore();
    }
    const host = source.host();
    const ghostEl = source.ghostEl();
    if (!host || !ghostEl) return;
    setMiniContent(source);
    mini.hidden = false;
    const src = ghostEl.getBoundingClientRect();
    const dst = mini.getBoundingClientRect();
    host.classList.add("is-minimized");
    source.onMinimized();
    active = source;
    updateHint();
    if (REDUCED || !src.width || !dst.width) return;

    busy = true;
    const ghost = ghostEl.cloneNode(true);
    ghost.classList.add("mv-ghost");
    ghost.style.cssText =
      "position:fixed;z-index:60;top:" + src.top + "px;left:" + src.left + "px;" +
      "width:" + src.width + "px;height:" + src.height + "px;" +
      "overflow:hidden;pointer-events:none;margin:0;transform:none;";
    document.body.appendChild(ghost);
    const dx = dst.left - src.left;
    const dy = dst.top - src.top;
    const sx = dst.width / src.width;
    const sy = dst.height / src.height;
    requestAnimationFrame(() => {
      ghost.style.transition = "transform .26s cubic-bezier(.22,.9,.3,1)";
      ghost.style.transformOrigin = "0 0";
      ghost.style.transform = "translate(" + dx + "px," + dy + "px) scale(" + sx + "," + sy + ")";
    });
    const done = () => { ghost.remove(); busy = false; };
    ghost.addEventListener("transitionend", done, { once: true });
    setTimeout(done, 450); // 兜底：transitionend 被吞时也要收尾
  }

  function restore() {
    if (!active || busy) return;
    const source = active;
    const host = source.host();
    if (!host) return;
    const src = mini.getBoundingClientRect(); // 先量小窗，再隐藏
    mini.hidden = true;
    active = null;
    source.onRestored();
    host.scrollIntoView({ behavior: "auto", block: "start" });
    host.classList.remove("is-minimized");
    const dst = host.getBoundingClientRect();
    updateHint();
    if (REDUCED || !src.width || !dst.width) return;

    busy = true;
    host.style.setProperty("--mv-dx", src.left - dst.left + "px");
    host.style.setProperty("--mv-dy", src.top - dst.top + "px");
    host.style.setProperty("--mv-s", String(src.width / dst.width));
    host.classList.add("mv-restore");
    const done = () => {
      host.classList.remove("mv-restore");
      ["--mv-dx", "--mv-dy", "--mv-s"].forEach((v) => host.style.removeProperty(v));
      busy = false;
    };
    host.addEventListener("animationend", done, { once: true });
    setTimeout(done, 450);
  }

  /* ---------- 手势：顶部下滑收起 ---------- */
  let gesture = null;

  function endPull() {
    gesture = null;
    pull.classList.remove("is-dragging", "is-armed");
    pull.style.transform = "";
    pull.style.opacity = "";
    pull.textContent = "↓ 下滑收起为小窗";
  }

  function insideScrollable(el) {
    for (let n = el; n && n !== document.documentElement; n = n.parentElement) {
      if (n.scrollTop > 0) return true;
    }
    return false;
  }

  document.addEventListener(
    "touchstart",
    (e) => {
      gesture = null;
      if (!TOUCH || e.touches.length !== 1) return;
      if (active || !currentSource()) return;
      if (window.scrollY > 1) return;
      if (insideScrollable(e.target)) return;
      const t = e.touches[0];
      gesture = { y: t.clientY, x: t.clientX, dy: 0, dx: 0, armed: false, live: false };
    },
    { passive: true }
  );

  document.addEventListener(
    "touchmove",
    (e) => {
      if (!gesture) return;
      const t = e.touches[0];
      gesture.dy = t.clientY - gesture.y;
      gesture.dx = t.clientX - gesture.x;
      if (gesture.dy <= 0) {
        // 向上滑：交还原生滚动
        if (!gesture.live) { gesture = null; return; }
        endPull();
        return;
      }
      if (Math.abs(gesture.dx) > Math.abs(gesture.dy) * 1.2) {
        // 横向意图：放弃
        if (!gesture.live) { gesture = null; return; }
        endPull();
        return;
      }
      e.preventDefault(); // 阻止下拉刷新 / 橡皮筋回弹
      if (!gesture.live) {
        gesture.live = true;
        pull.classList.add("is-dragging");
      }
      const clamped = Math.min(gesture.dy, 150);
      pull.style.transform = "translate(-50%, " + (clamped * 0.55 - 72) + "px)";
      pull.style.opacity = String(Math.min(1, clamped / 50));
      const armed = gesture.dy >= THRESHOLD;
      if (armed !== gesture.armed) {
        gesture.armed = armed;
        pull.classList.toggle("is-armed", armed);
        pull.textContent = armed ? "松手弹出小窗" : "↓ 下滑收起为小窗";
      }
    },
    { passive: false }
  );

  document.addEventListener("touchend", () => {
    if (!gesture) return;
    const source = currentSource();
    const armed = gesture.armed;
    endPull();
    if (armed && source) minimize(source);
  });
  document.addEventListener("touchcancel", endPull);

  /* ---------- 交互 ---------- */
  mini.addEventListener("click", restore);
  if (hint) {
    hint.addEventListener("click", () => {
      const source = currentSource();
      if (source) minimize(source);
    });
  }

  // 点开被收起的那个模式 tab → 展开小窗（捕获阶段，先于 app.js 的 tab 切换）
  document.addEventListener(
    "click",
    (e) => {
      const t = e.target && e.target.closest ? e.target.closest(".tab") : null;
      if (t) {
        if (active && active.id === t.dataset.tab) restore();
        updateHint();
      }
    },
    true
  );

  // 对话进行中实时同步小窗文案
  const log = $("#chat-log");
  if (log) {
    new MutationObserver(() => {
      if (active === sources.chat) setMiniContent(sources.chat);
    }).observe(log, { childList: true, characterData: true, subtree: true });
  }

  /* ---------- 与 app.js 的边界：新结果到达 ---------- */
  window.HairMuse = window.HairMuse || {};
  window.HairMuse.onResult = (data) => {
    lastResult = data || null;
    updateHint();
    const apply = () => {
      if (active === sources.result) {
        if (busy) { setTimeout(apply, 120); return; }
        restore(); // 新方案 → 展开看新卡
      }
    };
    apply();
  };

  if (TOUCH) updateHint();
})();
