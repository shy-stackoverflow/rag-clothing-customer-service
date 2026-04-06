# 一次性脚本：合并新版 Chat 组件到 app.js
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
path = ROOT / "webapp" / "static" / "js" / "app.js"
t = path.read_text(encoding="utf-8")
start = t.index("  const Chat = {")
end = t.index("  const Profile = {")

NEW_CHAT = r"""  const Chat = {
    template: `
      <div class="chat-page">
        <aside class="chat-sessions">
          <div class="chat-sessions-head">
            <h4>会话记录</h4>
            <button type="button" class="btn btn-sm" @click="newSession">＋ 新建</button>
          </div>
          <ul class="session-list">
            <li
              v-for="s in sessions"
              :key="s.session_id"
              :class="sessionItemClass(s.session_id)"
              @click="switchSession(s.session_id)"
            >
              <span class="session-title">{{ s.title }}</span>
              <button type="button" class="session-del" @click.stop="deleteSession(s.session_id)" title="删除">×</button>
            </li>
          </ul>
          <p v-if="!sessions.length" class="muted session-empty">暂无会话，点新建开始</p>
        </aside>
        <div class="chat-main-col">
          <div class="card chat-wrap">
            <h3 style="margin-top:0">智能问答 <span class="muted session-hint">{{ shortSid }}</span></h3>
            <div class="chat-msgs" ref="box">
              <div v-for="(m,i) in msgs" :key="i" :class="['msg', m.role]">
                <div class="bubble" v-html="m.html"></div>
                <div v-if="m.chips && m.chips.length" class="chips">
                  <button v-for="c in m.chips" :key="c" class="chip" @click="send(c)">{{ c }}</button>
                </div>
              </div>
            </div>
            <div class="chat-input-row">
              <input v-model="input" placeholder="输入消息…" @keyup.enter="send(input)" />
              <button class="btn" :disabled="loading" @click="send(input)">发送</button>
            </div>
          </div>
        </div>
        <aside class="chat-orders">
          <h4>我的订单</h4>
          <button type="button" class="btn btn-ghost btn-block" @click="loadOrders">刷新订单</button>
          <div v-if="!orders.length" class="muted">暂无订单</div>
          <div v-for="o in orders" :key="o.order_id" class="order-line">
            <div><strong>#{{ o.order_id }}</strong> {{ o.product_name }}</div>
            <div class="muted">×{{ o.quantity }} · ¥{{ Number(o.amount).toFixed(2) }} · {{ o.status }}</div>
          </div>
          <a href="#/profile?tab=orders" class="order-more">全部订单 →</a>
        </aside>
        <div v-if="modalPurchase" class="modal-mask" @click.self="modalPurchase=null">
          <div class="modal-box">
            <h3>确认购买</h3>
            <p>{{ modalPurchase.product_name }} × {{ modalPurchase.quantity }}</p>
            <p>单价 ¥{{ modalPurchase.unit_price?.toFixed(2) }}，合计 <strong>¥{{ modalPurchase.total_amount?.toFixed(2) }}</strong></p>
            <label>收货地址</label>
            <select v-model="addrId">
              <option :value="null">请选择</option>
              <option v-for="a in modalPurchase.addresses" :key="a.address_id" :value="a.address_id">
                {{ a.receiver_name }} {{ a.detail }}
              </option>
            </select>
            <div class="modal-actions">
              <button class="btn btn-ghost" @click="modalPurchase=null">取消</button>
              <button class="btn" @click="confirmPurchase">确认支付</button>
            </div>
          </div>
        </div>
        <div v-if="modalReturn" class="modal-mask" @click.self="modalReturn=null">
          <div class="modal-box">
            <h3>确认退货</h3>
            <p>订单 {{ modalReturn.order_id }} — {{ modalReturn.product_name }} × {{ modalReturn.quantity }}</p>
            <p>退款约 <strong>¥{{ modalReturn.refund_amount?.toFixed(2) }}</strong>（退回钱包）</p>
            <div class="modal-actions">
              <button class="btn btn-ghost" @click="modalReturn=null">取消</button>
              <button class="btn btn-danger" @click="confirmReturn">确认退货</button>
            </div>
          </div>
        </div>
      </div>`,
    setup() {
      const msgs = ref([]);
      const sessions = ref([]);
      const orders = ref([]);
      const input = ref("");
      const loading = ref(false);
      const box = ref(null);
      const sessionId = ref("s_init");
      const modalPurchase = ref(null);
      const modalReturn = ref(null);
      const addrId = ref(null);

      const shortSid = computed(() => {
        const s = sessionId.value || "";
        return s.length > 22 ? s.slice(0, 20) + "…" : s;
      });

      const sessionItemClass = (sid) => {
        return ["session-item", sid === sessionId.value ? "active" : ""];
      };

      const scrollBottom = () => {
        requestAnimationFrame(() => {
          if (box.value) box.value.scrollTop = box.value.scrollHeight;
        });
      };

      const refreshSessions = async () => {
        const { data } = await axios.get("/api/chat/sessions");
        sessions.value = data.sessions || [];
      };

      const loadOrders = async () => {
        try {
          const { data } = await axios.get("/api/user/orders");
          orders.value = (data.orders || []).slice(0, 20);
        } catch (e) {
          orders.value = [];
        }
      };

      const loadMessages = async () => {
        const { data } = await axios.get(
          "/api/chat/sessions/" + encodeURIComponent(sessionId.value) + "/messages"
        );
        const list = data.messages || [];
        if (!list.length) {
          msgs.value = [
            {
              role: "bot",
              html: marked.parse(WELCOME),
              chips: ["查看订单", "去店铺逛逛", "你是谁"],
            },
          ];
        } else {
          msgs.value = list.map((m) => ({
            role: m.role === "assistant" ? "bot" : "user",
            html: marked.parse(m.content),
            chips: [],
          }));
        }
        nextTick(scrollBottom);
      };

      const newSession = async () => {
        const sid =
          "s_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 11);
        await axios.post("/api/chat/sessions", { session_id: sid, title: "新会话" });
        sessionId.value = sid;
        localStorage.setItem("last_chat_session_id", sid);
        await refreshSessions();
        msgs.value = [
          {
            role: "bot",
            html: marked.parse(WELCOME),
            chips: ["查看订单", "去店铺逛逛", "你是谁"],
          },
        ];
        nextTick(scrollBottom);
      };

      const switchSession = async (sid) => {
        sessionId.value = sid;
        localStorage.setItem("last_chat_session_id", sid);
        await loadMessages();
      };

      const deleteSession = async (sid) => {
        if (!confirm("删除该会话？消息将一并删除。")) return;
        await axios.delete("/api/chat/sessions/" + encodeURIComponent(sid));
        await refreshSessions();
        if (sessionId.value === sid) {
          if (sessions.value.length) {
            await switchSession(sessions.value[0].session_id);
          } else {
            await newSession();
          }
        }
      };

      const persistAssistant = async (markdown) => {
        try {
          await axios.post(
            "/api/chat/sessions/" + encodeURIComponent(sessionId.value) + "/messages",
            { role: "assistant", content: markdown || " " }
          );
          await refreshSessions();
        } catch (e) {
          console.warn("persist assistant", e);
        }
      };

      onMounted(async () => {
        if (!token()) {
          window.location.hash = "#/login";
          return;
        }
        await refreshSessions();
        await loadOrders();
        const last = localStorage.getItem("last_chat_session_id");
        let sid =
          last && sessions.value.some((s) => s.session_id === last)
            ? last
            : sessions.value.length
              ? sessions.value[0].session_id
              : null;
        if (!sid) {
          await newSession();
        } else {
          sessionId.value = sid;
          await loadMessages();
        }
        const prefill = sessionStorage.getItem("prefill_buy");
        if (prefill) {
          sessionStorage.removeItem("prefill_buy");
          nextTick(() => send(prefill));
        }
      });

      const send = async (text) => {
        text = (text || "").trim();
        if (!text || loading.value) return;
        loading.value = true;
        try {
          await axios.post(
            "/api/chat/sessions/" + encodeURIComponent(sessionId.value) + "/messages",
            { role: "user", content: text }
          );
        } catch (e) {
          console.warn("persist user", e);
        }
        await refreshSessions();
        msgs.value.push({ role: "user", html: marked.parse(text) });
        input.value = "";
        scrollBottom();
        let bot = { role: "bot", html: "", chips: [] };
        msgs.value.push(bot);
        const idx = msgs.value.length - 1;
        let acc = "";
        try {
          const res = await fetch("/api/chat/stream", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: "Bearer " + token(),
            },
            body: JSON.stringify({ message: text, session_id: sessionId.value }),
          });
          const reader = res.body.getReader();
          const dec = new TextDecoder();
          let buffer = "";
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += dec.decode(value, { stream: true });
            const parts = buffer.split("\n\n");
            buffer = parts.pop() || "";
            for (const block of parts) {
              const line = block.trim();
              if (!line.startsWith("data:")) continue;
              const json = JSON.parse(line.replace(/^data:\s*/, ""));
              if (json.type === "token" && json.content) {
                acc += json.content;
                msgs.value[idx] = { ...bot, html: marked.parse(acc) };
                scrollBottom();
              }
              if (json.type === "done") {
                if (json.answer) acc = json.answer;
                msgs.value[idx] = {
                  role: "bot",
                  html: marked.parse(acc || " "),
                  chips: json.suggested_replies || [],
                };
                if (json.modal && json.modal.kind === "purchase") {
                  modalPurchase.value = json.modal;
                  addrId.value =
                    json.modal.addresses && json.modal.addresses.length
                      ? json.modal.addresses[0].address_id
                      : null;
                }
                if (json.modal && json.modal.kind === "return") {
                  modalReturn.value = json.modal;
                }
                scrollBottom();
              }
            }
          }
          await persistAssistant(acc);
        } catch (e) {
          msgs.value[idx] = { role: "bot", html: "<p>请求失败</p>", chips: [] };
        } finally {
          loading.value = false;
        }
      };

      const confirmPurchase = async () => {
        if (!modalPurchase.value) return;
        try {
          const { data } = await axios.post("/api/order/confirm", {
            product_id: modalPurchase.value.product_id,
            quantity: modalPurchase.value.quantity,
            address_id: addrId.value,
          });
          modalPurchase.value = null;
          const line = "✅ " + data.message;
          msgs.value.push({
            role: "bot",
            html: marked.parse(line),
            chips: ["继续购物", "刷新订单"],
          });
          await axios.post(
            "/api/chat/sessions/" + encodeURIComponent(sessionId.value) + "/messages",
            { role: "assistant", content: line }
          );
          await refreshSessions();
          await loadOrders();
        } catch (e) {
          alert(e.response?.data?.detail || e);
        }
      };

      const confirmReturn = async () => {
        if (!modalReturn.value) return;
        try {
          const { data } = await axios.post("/api/return/confirm", {
            order_id: modalReturn.value.order_id,
          });
          modalReturn.value = null;
          const line = "✅ " + data.message;
          msgs.value.push({ role: "bot", html: marked.parse(line), chips: [] });
          await axios.post(
            "/api/chat/sessions/" + encodeURIComponent(sessionId.value) + "/messages",
            { role: "assistant", content: line }
          );
          await refreshSessions();
          await loadOrders();
        } catch (e) {
          alert(e.response?.data?.detail || e);
        }
      };

      return {
        msgs,
        sessions,
        orders,
        sessionId,
        shortSid,
        sessionItemClass,
        input,
        loading,
        box,
        send,
        newSession,
        switchSession,
        deleteSession,
        loadOrders,
        modalPurchase,
        modalReturn,
        addrId,
        confirmPurchase,
        confirmReturn,
      };
    },
  };

"""

path.write_text(t[:start] + NEW_CHAT + t[end:], encoding="utf-8")
print("patched", path)
