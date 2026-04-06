/* global Vue, VueRouter, axios, marked */
(function () {
  const { createApp, ref, computed, onMounted, watch, nextTick } = Vue;

  const token = () => localStorage.getItem("token");
  const setToken = (t) => {
    if (t) localStorage.setItem("token", t);
    else localStorage.removeItem("token");
  };

  axios.interceptors.request.use((cfg) => {
    const url = cfg.url || "";
    if (url.startsWith("/api/admin")) {
      const at = localStorage.getItem("admin_token");
      if (at) cfg.headers.Authorization = "Bearer " + at;
    } else if (token()) {
      cfg.headers.Authorization = "Bearer " + token();
    }
    return cfg;
  });

  const WELCOME =
    "您好！我是**衣智服装智能客服**，可以为您解答穿搭与面料问题，并协助下单、查单与售后。\n\n" +
    "试试问我：「休闲T恤怎么洗护？」或点击下面快捷入口。";

  const Login = {
    template: `
      <div class="auth-page">
        <div class="container" style="max-width:400px">
          <div class="card">
            <h2>用户登录</h2>
            <input v-model="username" placeholder="用户名" />
            <input v-model="password" type="password" placeholder="密码" />
            <button class="btn" @click="go">登录</button>
            <p class="muted">没有账号？<router-link to="/register">去注册</router-link></p>
            <p class="muted">管理员请 <router-link to="/admin">进入管理端登录</router-link></p>
            <p v-if="err" style="color:#dc2626">{{ err }}</p>
          </div>
        </div>
      </div>`,
    setup() {
      const username = ref("");
      const password = ref("");
      const err = ref("");
      const go = async () => {
        err.value = "";
        try {
          const { data } = await axios.post("/api/auth/login", {
            username: username.value,
            password: password.value,
          });
          setToken(data.token);
          localStorage.setItem("user_id", String(data.user_id));
          const back = sessionStorage.getItem("post_login_redirect");
          if (back) {
            sessionStorage.removeItem("post_login_redirect");
            window.location.hash = back.startsWith("#") ? back : "#" + back;
          } else {
            window.location.hash = "#/chat";
          }
        } catch (e) {
          err.value = e.response?.data?.detail || String(e);
        }
      };
      return { username, password, err, go };
    },
  };

  const Register = {
    template: `
      <div class="auth-page">
        <div class="container" style="max-width:400px">
        <div class="card">
          <h2>注册</h2>
          <input v-model="username" placeholder="用户名" />
          <input v-model="password" type="password" placeholder="密码" />
          <input v-model="phone" placeholder="手机号（选填）" />
          <button class="btn" @click="go">注册</button>
          <p><router-link to="/login">返回登录</router-link></p>
          <p v-if="err" style="color:#dc2626">{{ err }}</p>
        </div>
        </div>
      </div>`,
    setup() {
      const username = ref("");
      const password = ref("");
      const phone = ref("");
      const err = ref("");
      const go = async () => {
        err.value = "";
        try {
          const { data } = await axios.post("/api/auth/register", {
            username: username.value,
            password: password.value,
            phone: phone.value || null,
          });
          setToken(data.token);
          localStorage.setItem("user_id", String(data.user_id));
          const back = sessionStorage.getItem("post_login_redirect");
          if (back) {
            sessionStorage.removeItem("post_login_redirect");
            window.location.hash = back.startsWith("#") ? back : "#" + back;
          } else {
            window.location.hash = "#/chat";
          }
        } catch (e) {
          err.value = e.response?.data?.detail || String(e);
        }
      };
      return { username, password, phone, err, go };
    },
  };

  const Chat = {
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

  const Profile = {
    template: `
      <div class="container">
        <div class="card">
          <h2>个人中心</h2>
          <div class="tabs">
            <button :class="['tab', tab==='info' && 'active']" @click="tab='info'">信息</button>
            <button :class="['tab', tab==='orders' && 'active']" @click="tab='orders'">订单</button>
            <button :class="['tab', tab==='wallet' && 'active']" @click="tab='wallet'">钱包</button>
            <button :class="['tab', tab==='addr' && 'active']" @click="tab='addr'">地址</button>
          </div>
          <div v-if="tab==='info' && profile">
            <p>用户名 {{ profile.username }}</p>
            <p>手机 {{ profile.phone_masked }}</p>
            <p>注册 {{ profile.created_at }}</p>
          </div>
          <div v-if="tab==='orders'">
            <table class="data">
              <tr><th>订单</th><th>商品</th><th>数量</th><th>金额</th><th>状态</th><th>时间</th></tr>
              <tr v-for="o in orders" :key="o.order_id">
                <td>{{ o.order_id }}</td><td>{{ o.product_name }}</td><td>{{ o.quantity }}</td>
                <td>{{ Number(o.amount).toFixed(2) }}</td><td>{{ o.status }}</td><td>{{ o.created_at }}</td>
              </tr>
            </table>
          </div>
          <div v-if="tab==='wallet'">
            <p>余额：<strong>¥{{ bal.toFixed(2) }}</strong></p>
            <input type="number" v-model.number="chargeAmt" placeholder="充值金额" />
            <button class="btn" @click="recharge">充值</button>
          </div>
          <div v-if="tab==='addr'">
            <div v-for="a in addresses" :key="a.address_id" class="card" style="padding:0.75rem">
              {{ a.receiver_name }} {{ a.phone }} — {{ a.province }}{{ a.city }}{{ a.detail }}
              <span v-if="a.is_default" class="muted">[默认]</span>
            </div>
            <h4>新增地址</h4>
            <input v-model="form.receiver_name" placeholder="姓名" />
            <input v-model="form.phone" placeholder="电话" />
            <input v-model="form.detail" placeholder="详细地址" />
            <button class="btn" @click="addAddr">保存</button>
          </div>
        </div>
      </div>`,
    setup() {
      const tab = ref(
        new URLSearchParams(window.location.hash.split("?")[1] || "").get("tab") || "info"
      );
      const profile = ref(null);
      const orders = ref([]);
      const bal = ref(0);
      const chargeAmt = ref(100);
      const addresses = ref([]);
      const form = ref({ receiver_name: "", phone: "", detail: "" });
      const load = async () => {
        const { data: p } = await axios.get("/api/user/profile");
        profile.value = p;
        const { data: o } = await axios.get("/api/user/orders");
        orders.value = o.orders;
        const { data: w } = await axios.get("/api/user/wallet");
        bal.value = w.balance;
        const { data: ad } = await axios.get("/api/user/addresses");
        addresses.value = ad.addresses;
      };
      onMounted(load);
      const recharge = async () => {
        await axios.post("/api/user/wallet/recharge", { amount: chargeAmt.value });
        const { data: w } = await axios.get("/api/user/wallet");
        bal.value = w.balance;
      };
      const addAddr = async () => {
        await axios.post("/api/user/addresses", {
          receiver_name: form.value.receiver_name,
          phone: form.value.phone,
          province: "",
          city: "",
          district: "",
          detail: form.value.detail,
          is_default: addresses.value.length === 0 ? 1 : 0,
        });
        const { data: ad } = await axios.get("/api/user/addresses");
        addresses.value = ad.addresses;
      };
      return {
        tab,
        profile,
        orders,
        bal,
        chargeAmt,
        addresses,
        form,
        recharge,
        addAddr,
      };
    },
  };

  const Shop = {
    template: `
      <div class="container">
        <h2>店铺</h2>
        <div class="grid-products">
          <div v-for="p in items" :key="p.product_id" :class="['product-card', !p.in_stock && 'disabled']">
            <img :src="p.image_url || placeholder" @error="e=>e.target.src=placeholder" alt="" />
            <div class="body">
              <div>{{ p.name }}</div>
              <div class="price">¥{{ p.price }}</div>
              <div class="muted">{{ p.in_stock ? '有货' : '缺货' }}</div>
              <button class="btn" :disabled="!p.in_stock" @click="openBuy(p)">立即购买</button>
            </div>
          </div>
        </div>
        <p class="muted">第 {{ page }} 页，共 {{ total }} 件</p>
        <button class="btn btn-ghost" :disabled="page<=1" @click="page--; load()">上一页</button>
        <button class="btn btn-ghost" :disabled="page*pageSize>=total" @click="page++; load()">下一页</button>

        <div v-if="buyModal" class="modal-mask" @click.self="closeBuy">
          <div class="modal-box">
            <h3>确认订单</h3>
            <p><strong>{{ buyModal.name }}</strong> 单价 ¥{{ buyModal.price }}</p>
            <label>数量</label>
            <input type="number" v-model.number="buyQty" min="1" @input="schedulePreview" />
            <p v-if="previewError" style="color:#dc2626;font-size:0.9rem">{{ previewError }}</p>
            <div v-if="loadingPreview" class="muted">加载预览…</div>
            <template v-else-if="preview && preview.ok">
              <p>合计 <strong>¥{{ preview.data.total_amount?.toFixed(2) }}</strong> · 钱包余额 ¥{{ preview.data.wallet_balance?.toFixed(2) }}</p>
              <p v-if="!preview.data.can_pay" style="color:#b45309">余额不足，请先到「我的 → 钱包」充值。</p>
              <label>收货地址</label>
              <select v-model.number="addrId">
                <option :value="null" disabled>请选择地址</option>
                <option v-for="a in preview.data.addresses" :key="a.address_id" :value="a.address_id">
                  {{ a.receiver_name }} {{ a.detail }}
                </option>
              </select>
              <p v-if="!preview.data.addresses || !preview.data.addresses.length" class="muted">未填地址也可下单；需要邮寄请到「我的 → 地址」添加。</p>
              <div class="modal-actions">
                <button type="button" class="btn btn-ghost" @click="closeBuy">取消</button>
                <button type="button" class="btn" :disabled="!canSubmitBuy" @click="submitBuy">确认支付</button>
              </div>
            </template>
          </div>
        </div>
      </div>`,
    setup() {
      const items = ref([]);
      const page = ref(1);
      const pageSize = 12;
      const total = ref(0);
      const buyModal = ref(null);
      const buyQty = ref(1);
      const preview = ref(null);
      const previewError = ref("");
      const loadingPreview = ref(false);
      const addrId = ref(null);
      let previewTimer = null;

      const placeholder =
        "data:image/svg+xml," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="160"><rect fill="#e2e8f0" width="200" height="160"/><text x="50" y="85" fill="#64748b">暂无图片</text></svg>');
      const load = async () => {
        const { data } = await axios.get("/api/products", {
          params: { page: page.value, page_size: pageSize },
        });
        items.value = data.items;
        total.value = data.total;
      };
      onMounted(load);

      const canSubmitBuy = computed(() => {
        if (!preview.value || !preview.value.ok) return false;
        const d = preview.value.data;
        return d.can_pay && buyQty.value >= 1;
      });

      const fetchPreview = async () => {
        if (!buyModal.value) return;
        loadingPreview.value = true;
        previewError.value = "";
        try {
          const { data } = await axios.get("/api/order/preview", {
            params: {
              product_id: buyModal.value.product_id,
              quantity: buyQty.value,
            },
          });
          preview.value = data;
          if (data.ok && data.data.addresses && data.data.addresses.length) {
            addrId.value = data.data.addresses[0].address_id;
          } else {
            addrId.value = null;
          }
        } catch (e) {
          previewError.value =
            (e.response && e.response.data && e.response.data.detail) || String(e);
          preview.value = { ok: false };
        } finally {
          loadingPreview.value = false;
        }
      };

      const schedulePreview = () => {
        if (previewTimer) clearTimeout(previewTimer);
        previewTimer = setTimeout(fetchPreview, 350);
      };

      const openBuy = async (p) => {
        if (!token()) {
          sessionStorage.setItem("post_login_redirect", "#/shop");
          window.location.hash = "#/login";
          return;
        }
        buyModal.value = p;
        buyQty.value = 1;
        preview.value = null;
        previewError.value = "";
        await fetchPreview();
      };

      const closeBuy = () => {
        buyModal.value = null;
        preview.value = null;
        previewError.value = "";
      };

      const submitBuy = async () => {
        if (!buyModal.value || !preview.value || !preview.value.ok) return;
        try {
          const { data } = await axios.post("/api/order/confirm", {
            product_id: buyModal.value.product_id,
            quantity: buyQty.value,
            address_id: addrId.value,
          });
          alert(data.message);
          closeBuy();
          load();
        } catch (e) {
          const d = e.response && e.response.data && e.response.data.detail;
          alert(Array.isArray(d) ? JSON.stringify(d) : d || String(e));
        }
      };

      watch(buyQty, () => {
        if (buyModal.value) schedulePreview();
      });

      return {
        items,
        page,
        pageSize,
        total,
        load,
        placeholder,
        buyModal,
        buyQty,
        preview,
        previewError,
        loadingPreview,
        addrId,
        openBuy,
        closeBuy,
        submitBuy,
        schedulePreview,
        canSubmitBuy,
      };
    },
  };

  const AdminLogin = {
    template: `
      <div class="auth-page">
        <div class="container" style="max-width:400px">
          <div class="card">
            <h2>管理员登录</h2>
            <p class="muted">此入口仅供后台管理，与普通用户账号无关。</p>
            <input v-model="username" placeholder="管理员账号" />
            <input v-model="password" type="password" placeholder="密码" />
            <button class="btn" @click="go">进入管理后台</button>
            <p class="muted"><router-link to="/login">返回用户登录</router-link></p>
            <p v-if="err" style="color:#dc2626">{{ err }}</p>
          </div>
        </div>
      </div>`,
    setup() {
      const username = ref("");
      const password = ref("");
      const err = ref("");
      const go = async () => {
        err.value = "";
        try {
          const { data } = await axios.post("/api/auth/admin/login", {
            username: username.value,
            password: password.value,
          });
          localStorage.setItem("admin_token", data.token);
          window.location.hash = "#/admin/panel";
        } catch (e) {
          err.value = e.response?.data?.detail || String(e);
        }
      };
      return { username, password, err, go };
    },
  };

  const AdminShell = {
    template: `
      <div class="admin-shell">
        <nav class="topnav admin-topnav">
          <span class="brand">衣智 · 管理后台</span>
          <div>
            <a class="btn btn-ghost" href="/#/shop" target="_blank" rel="noopener noreferrer">查看店铺</a>
            <span class="muted" style="margin-right:0.75rem">已登录管理员</span>
            <button type="button" class="btn btn-ghost" @click="logout">退出登录</button>
          </div>
        </nav>
        <router-view />
      </div>`,
    setup() {
      const logout = () => {
        localStorage.removeItem("admin_token");
        window.location.hash = "#/admin";
      };
      return { logout };
    },
  };

  const AdminPanel = {
    template: `
      <div class="container admin-panel-inner">
        <div class="tabs" style="margin-bottom:1rem">
          <button type="button" :class="['tab', tab === 'msg' && 'active']" @click="tab = 'msg'">
            订单与消息 <span v-if="unread" class="badge-count-inline">{{ unread }}</span>
          </button>
          <button type="button" :class="['tab', tab === 'kb' && 'active']" @click="tab = 'kb'">知识库更新</button>
          <button type="button" :class="['tab', tab === 'stock' && 'active']" @click="openStock">仓库库存</button>
        </div>

        <div v-show="tab === 'msg'" class="card">
          <h2 style="margin-top:0">订单与系统消息</h2>
          <button class="btn btn-ghost" @click="load">刷新</button>
          <button class="btn" @click="markRead">全部已读</button>
          <table class="data" style="margin-top:1rem">
            <tr><th>时间</th><th>类型</th><th>用户</th><th>订单</th><th>商品</th><th>数量</th><th>金额</th></tr>
            <tr v-for="m in messages" :key="m.message_id">
              <td>{{ m.created_at }}</td><td>{{ m.type }}</td><td>{{ m.username }}</td>
              <td>{{ m.order_id }}</td><td>{{ m.product_name }}</td><td>{{ m.quantity }}</td><td>{{ m.amount }}</td>
            </tr>
          </table>
        </div>

        <div v-show="tab === 'kb'" class="card">
          <h2 style="margin-top:0">知识库更新</h2>
          <p class="muted">上传 PDF、Word（.doc / .docx）、纯文本 .txt，写入向量库后智能问答即可检索。</p>
          <input type="file" accept=".pdf,.doc,.docx,.txt" @change="uploadKb" :disabled="kbUploading" />
          <p v-if="kbMsg" style="margin-top:0.75rem; white-space:pre-wrap">{{ kbMsg }}</p>
        </div>

        <div v-show="tab === 'stock'" class="card">
          <h2 style="margin-top:0">仓库库存</h2>
          <p class="muted">修改单价与库存数量后点击「保存」；底部可新增商品。</p>
          <table class="data">
            <tr>
              <th>ID</th><th>名称</th><th>品类</th><th>单价</th><th>库存</th><th></th>
            </tr>
            <tr v-for="p in products" :key="p.product_id">
              <td>{{ p.product_id }}</td>
              <td><input v-model="p.name" class="table-input" /></td>
              <td><input v-model="p.category" class="table-input" /></td>
              <td><input v-model.number="p.editPrice" type="number" step="0.01" class="table-input narrow" /></td>
              <td><input v-model.number="p.editStock" type="number" min="0" class="table-input narrow" /></td>
              <td><button type="button" class="btn btn-sm" @click="saveProduct(p)">保存</button></td>
            </tr>
          </table>
          <h3>新增商品</h3>
          <div class="grid-form">
            <input v-model="newP.name" placeholder="名称" />
            <input v-model="newP.category" placeholder="品类" />
            <input v-model.number="newP.price" type="number" step="0.01" placeholder="单价" />
            <input v-model.number="newP.stock" type="number" min="0" placeholder="库存" />
          </div>
          <textarea v-model="newP.description" placeholder="描述（选填）" rows="2" style="width:100%;margin-top:0.5rem"></textarea>
          <div class="new-product-image" style="margin-top:0.75rem">
            <p class="muted" style="margin:0 0 0.35rem">商品主图（选填，jpg / png / webp / gif，最大 8MB）</p>
            <input ref="newImageInput" type="file" accept="image/jpeg,image/png,image/webp,image/gif" @change="onNewImage" />
            <div v-if="newImagePreview" class="img-preview-wrap" style="margin-top:0.5rem">
              <img :src="newImagePreview" alt="预览" class="admin-preview-img" />
              <button type="button" class="btn btn-ghost btn-sm" @click="clearNewImage">清除图片</button>
            </div>
          </div>
          <button type="button" class="btn" style="margin-top:0.5rem" @click="createProduct" :disabled="stockBusy">新增</button>
        </div>
      </div>`,
    setup() {
      const tab = ref("msg");
      const messages = ref([]);
      const unread = ref(0);
      const kbMsg = ref("");
      const kbUploading = ref(false);
      const products = ref([]);
      const stockBusy = ref(false);
      const newP = ref({ name: "", category: "", price: "", stock: "", description: "" });
      const newImageInput = ref(null);
      const newImageFile = ref(null);
      const newImagePreview = ref("");
      let ws;

      const load = async () => {
        const { data } = await axios.get("/api/admin/messages");
        messages.value = data.messages;
        unread.value = data.unread;
      };
      const markRead = async () => {
        await axios.post("/api/admin/messages/read", {});
        load();
      };
      const uploadKb = async (e) => {
        const input = e.target;
        const file = input.files && input.files[0];
        if (!file) return;
        kbUploading.value = true;
        kbMsg.value = "";
        const fd = new FormData();
        fd.append("file", file);
        try {
          const { data } = await axios.post("/api/admin/knowledge/upload", fd, {
            headers: { "Content-Type": "multipart/form-data" },
          });
          kbMsg.value = data.message || "完成";
        } catch (err) {
          const d = err.response?.data?.detail;
          kbMsg.value = Array.isArray(d) ? JSON.stringify(d) : d || String(err);
        } finally {
          kbUploading.value = false;
          input.value = "";
        }
      };
      const loadStock = async () => {
        stockBusy.value = true;
        try {
          const { data } = await axios.get("/api/admin/products");
          products.value = (data.items || []).map((x) => ({
            ...x,
            editPrice: x.price,
            editStock: x.inv_qty != null ? x.inv_qty : x.stock,
          }));
        } finally {
          stockBusy.value = false;
        }
      };
      const openStock = () => {
        tab.value = "stock";
        loadStock();
      };
      const saveProduct = async (p) => {
        try {
          await axios.put("/api/admin/products/" + p.product_id, {
            name: p.name,
            category: p.category || "",
            price: Number(p.editPrice),
            description: p.description || "",
            stock: Math.max(0, Number(p.editStock) || 0),
            image: p.image || null,
          });
          alert("已保存");
          loadStock();
        } catch (e) {
          alert(e.response?.data?.detail || e);
        }
      };
      const onNewImage = (e) => {
        const input = e.target;
        const file = input.files && input.files[0];
        if (!file) return;
        if (newImagePreview.value) URL.revokeObjectURL(newImagePreview.value);
        newImageFile.value = file;
        newImagePreview.value = URL.createObjectURL(file);
      };
      const clearNewImage = () => {
        if (newImagePreview.value) URL.revokeObjectURL(newImagePreview.value);
        newImagePreview.value = "";
        newImageFile.value = null;
        if (newImageInput.value) newImageInput.value.value = "";
      };
      const createProduct = async () => {
        if (!newP.value.name || !newP.value.price) {
          alert("请填写名称与单价");
          return;
        }
        stockBusy.value = true;
        try {
          let imageUrl = null;
          if (newImageFile.value) {
            const fd = new FormData();
            fd.append("file", newImageFile.value);
            const { data: up } = await axios.post("/api/admin/products/upload-image", fd, {
              headers: { "Content-Type": "multipart/form-data" },
            });
            imageUrl = up.url;
          }
          await axios.post("/api/admin/products", {
            name: newP.value.name,
            category: newP.value.category || "",
            price: Number(newP.value.price),
            description: newP.value.description || "",
            stock: Math.max(0, Number(newP.value.stock) || 0),
            image: imageUrl,
          });
          newP.value = { name: "", category: "", price: "", stock: "", description: "" };
          clearNewImage();
          alert("已新增");
          loadStock();
        } catch (e) {
          alert(e.response?.data?.detail || e);
        } finally {
          stockBusy.value = false;
        }
      };
      const connectWs = () => {
        const t = localStorage.getItem("admin_token");
        if (!t) return;
        const proto = location.protocol === "https:" ? "wss" : "ws";
        ws = new WebSocket(proto + "://" + location.host + "/ws/admin?token=" + encodeURIComponent(t));
        ws.onclose = () => setTimeout(connectWs, 3000);
        ws.onmessage = () => load();
      };
      onMounted(() => {
        load();
        connectWs();
      });
      return {
        tab,
        messages,
        unread,
        load,
        markRead,
        kbMsg,
        kbUploading,
        uploadKb,
        products,
        stockBusy,
        newP,
        newImageInput,
        newImagePreview,
        onNewImage,
        clearNewImage,
        loadStock,
        openStock,
        saveProduct,
        createProduct,
      };
    },
  };

  const Layout = {
    template: `
      <div>
        <nav class="topnav">
          <span class="brand">衣智服装客服</span>
          <div>
            <router-link to="/chat">问答</router-link>
            <router-link to="/shop">店铺</router-link>
            <router-link to="/profile">我的</router-link>
            <router-link v-if="!loggedIn" to="/login">登录</router-link>
            <a v-else href="#" class="nav-logout" @click.prevent="doLogout">退出登录</a>
          </div>
        </nav>
        <router-view />
      </div>`,
    setup() {
      const loggedIn = computed(() => !!token());
      const doLogout = () => {
        setToken(null);
        localStorage.removeItem("user_id");
        window.location.hash = "#/login";
      };
      return { loggedIn, doLogout };
    },
  };

  const routes = [
    { path: "/login", component: Login },
    { path: "/register", component: Register },
    { path: "/admin", component: AdminLogin },
    {
      path: "/admin/panel",
      component: AdminShell,
      children: [{ path: "", component: AdminPanel }],
    },
    {
      path: "/",
      component: Layout,
      children: [
        { path: "", redirect: { name: "chat" } },
        { path: "chat", name: "chat", component: Chat },
        { path: "profile", component: Profile },
        { path: "shop", component: Shop },
      ],
    },
  ];

  const router = VueRouter.createRouter({
    history: VueRouter.createWebHashHistory(),
    routes,
  });

  router.beforeEach((to, _from, next) => {
    if (to.path === "/admin/panel" || to.path.startsWith("/admin/panel")) {
      if (!localStorage.getItem("admin_token")) {
        next({ path: "/admin" });
        return;
      }
    }
    next();
  });

  const app = createApp({ template: "<router-view />" });
  app.use(router);
  app.mount("#app");
})();
