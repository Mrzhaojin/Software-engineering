(() => {
  const chat = document.getElementById("chat");
  const input = document.getElementById("input");
  const sendButton = document.getElementById("send");
  const STORAGE_KEY = "studyagent_session_id";

  let sessionId = localStorage.getItem(STORAGE_KEY);
  if (!sessionId) {
    sessionId = (window.crypto && crypto.randomUUID)
      ? crypto.randomUUID()
      : "s-" + Date.now() + "-" + Math.random().toString(16).slice(2);
    localStorage.setItem(STORAGE_KEY, sessionId);
  }

  let busy = false;

  function scrollToBottom() {
    chat.scrollTop = chat.scrollHeight;
  }

  function addBubble(role, text) {
    const bubble = document.createElement("div");
    bubble.className = "bubble " + role;
    bubble.textContent = text;
    chat.appendChild(bubble);
    scrollToBottom();
    return bubble;
  }

  function addSystem(text) {
    if (!text) return;
    addBubble("system", text);
  }

  function addToolSummary(calls) {
    if (!Array.isArray(calls) || calls.length === 0) return;
    const parts = calls.map((call) => {
      const mark = call.ok ? "✓" : "✗";
      const code = call.error_code ? " (" + call.error_code + ")" : "";
      return call.name + " " + mark + code;
    });
    addSystem("工具调用：" + parts.join(" · "));
  }

  function statusLabel(status) {
    const labels = {
      proposed: "待确认",
      confirmed: "已确认，待写入",
      consumed: "已创建",
      rejected: "已拒绝",
      expired: "已过期",
      superseded: "已作废",
    };
    return labels[status] || status;
  }

  function priorityLabel(priority) {
    return ({ high: "高", medium: "中", low: "低" })[priority] || priority;
  }

  function actionButton(label, className, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    if (className) button.className = className;
    button.addEventListener("click", async () => {
      if (busy) return;
      button.disabled = true;
      try {
        await onClick();
      } finally {
        button.disabled = false;
      }
    });
    return button;
  }

  function renderProposal(proposal) {
    const card = document.createElement("section");
    card.className = "proposal";

    const head = document.createElement("div");
    head.className = "proposal-head";
    const title = document.createElement("div");
    title.className = "proposal-title";
    title.textContent = "待办计划";
    const status = document.createElement("span");
    status.className = "proposal-status";
    status.textContent = statusLabel(proposal.status);
    head.append(title, status);

    const meta = document.createElement("div");
    meta.className = "proposal-meta";
    meta.textContent = "proposal_id: " + proposal.proposal_id
      + " · 到期: " + (proposal.expires_at || "-");

    const list = document.createElement("ul");
    (proposal.items || []).forEach((item) => {
      const payload = item.payload || {};
      const li = document.createElement("li");
      li.textContent = (payload.title || "(无标题)")
        + " · " + (payload.course || "-")
        + " · 截止 " + (payload.due_at || "-")
        + " · 优先级 " + priorityLabel(payload.priority);
      if (item.consumed) li.textContent += "（已处理）";
      list.appendChild(li);
    });

    card.append(head, meta, list);

    if (proposal.status === "proposed") {
      const actions = document.createElement("div");
      actions.className = "proposal-actions";
      actions.append(
        actionButton("确认创建", "primary", () => decide(proposal.proposal_id, "confirm", card)),
        actionButton("拒绝", "danger", () => decide(proposal.proposal_id, "reject", card))
      );
      card.appendChild(actions);
    } else if (proposal.status === "confirmed") {
      const actions = document.createElement("div");
      actions.className = "proposal-actions";
      actions.append(
        actionButton("继续创建", "primary", () => decide(proposal.proposal_id, "execute", card))
      );
      card.appendChild(actions);
    }

    chat.appendChild(card);
    scrollToBottom();
    return card;
  }

  async function postJson(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    let data;
    try {
      data = await response.json();
    } catch {
      data = { ok: false, error: "服务器返回了非 JSON 响应" };
    }
    if (!response.ok) {
      const message = (data && data.error && (data.error.message || data.error)) || "请求失败";
      throw new Error(message);
    }
    if (data && data.ok === false) {
      const message = (data.error && (data.error.message || data.error)) || "请求失败";
      throw new Error(message);
    }
    return data;
  }

  async function decide(proposalId, action, card) {
    if (busy) return;
    busy = true;
    try {
      const endpoint = action === "reject"
        ? "/api/reject"
        : action === "execute"
          ? "/api/execute"
          : "/api/confirm";
      addSystem(action === "reject" ? "已拒绝提案 " + proposalId : "已确认提案 " + proposalId);
      const data = await postJson(endpoint, { session_id: sessionId, proposal_id: proposalId });
      card.remove();
      if (data.reply) addBubble("assistant", data.reply);
      addToolSummary(data.tool_calls);
      if (data.proposal) renderProposal(data.proposal);
    } catch (error) {
      addSystem("操作失败：" + error.message);
    } finally {
      busy = false;
    }
  }

  async function sendMessage() {
    if (busy) return;
    const message = input.value.trim();
    if (!message) return;

    busy = true;
    sendButton.disabled = true;
    input.disabled = true;
    addBubble("user", message);
    input.value = "";

    try {
      const data = await postJson("/api/chat", {
        session_id: sessionId,
        message: message,
      });
      if (data.reply) addBubble("assistant", data.reply);
      addToolSummary(data.tool_calls);
      if (data.proposal) renderProposal(data.proposal);
      if (data.error) addSystem("运行状态：" + data.error);
    } catch (error) {
      addSystem("请求失败：" + error.message);
    } finally {
      busy = false;
      sendButton.disabled = false;
      input.disabled = false;
      input.focus();
    }
  }

  sendButton.addEventListener("click", sendMessage);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  });
  input.focus();
})();
