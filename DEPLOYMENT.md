# 部署与运行说明

## 环境要求

- Python 3.12+
- Windows / Linux / macOS
- 可选：Tesseract OCR（图片知识库入库时）

## 安装

```bash
cd rag-clothing-customer-service
# Windows：若 `python --version` 不是 3.12，请用启动器创建虚拟环境，否则 ensurepip 可能失败
py -3.12 -m venv .venv
# 请用虚拟环境里的 pip 安装（不要直接写 pip：PATH 上的 pip 可能指向旧版 Python）
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

也可双击项目根目录的 `install_deps.bat`（内部使用上述命令）。

若出现 `ProxyError` / `Could not find a version (from versions: none)`：多为系统或 pip 配置了代理但代理不可用。可临时关闭代理环境变量后安装，或指定官方源：

```powershell
$env:HTTP_PROXY=''; $env:HTTPS_PROXY=''; $env:ALL_PROXY=''
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.org/simple
```

若出现 `Ignored the following versions that require a different python version`：说明当前使用的 **`pip` 属于过旧的 Python**。请改用上一节的 `.\.venv\Scripts\python.exe -m pip`，或先执行 `py -3.12 -m venv .venv` 再安装。

## 配置

1. 复制 `env.example` 为 `.env`。
2. 填写 `DASHSCOPE_API_KEY`（与现有 RAG 项目一致）。
3. 生成并填写 `FIELD_ENCRYPTION_KEY`（用户手机号与地址加密存储）。
4. 修改 `ADMIN_PASSWORD` 为强密码。

## 初始化

首次运行前会自动创建 `data/app.db` 并执行 `sql/schema.sql`，并写入演示商品数据（若商品表为空）。

## 运行方式

**唯一入口（FastAPI + 静态 SPA）**：项目根目录执行：

```bash
uvicorn webapp.main:app --reload --host 0.0.0.0 --port 8080
```

浏览器打开 `http://127.0.0.1:8080`。Windows 也可双击 `run_web.bat`。

说明：

- 需配置 `JWT_SECRET`（见 `env.example`）、`FIELD_ENCRYPTION_KEY`、`DASHSCOPE_API_KEY`。
- 用户下单/退货会写入 `admin_messages` 表，并通过 WebSocket `/ws/admin` 推送给已登录的管理员页（支持断线后重连）。
- 智能问答：`POST /api/chat/stream`（SSE），知识类走 RAG **逐字**流式 `token` 事件；其余意图一次返回 `done` 与可选 `modal`（购买/退货确认）。
- 知识库入库（替代原 Streamlit 管理端）：管理员登录后 `POST /api/admin/knowledge/upload`，表单字段 `file`，支持 `.pdf`、`.doc`、`.docx`、`.txt`。

## 管理员操作（浏览器）

1. 在 `.env` 中配置 **`ADMIN_USERNAME`**、**`ADMIN_PASSWORD`**（与 `env.example` 一致）。
2. 启动服务后访问 `http://127.0.0.1:8080`，顶部导航点 **「管理」**，或打开 **`#/admin`**。
3. 输入管理员账号密码登录，进入 **`#/admin/panel`**。
4. **订单与消息**：表格中查看用户下单/退货等通知；可「刷新」「全部已读」；页面保持打开时会通过 WebSocket 自动刷新未读数。
5. **知识库上传**：在「知识库上传」区域选择 `.pdf` / `.doc` / `.docx` / `.txt`，上传结果会显示在下方（成功/跳过/错误说明）。

若需脚本调用知识库接口，请使用管理员登录接口返回的 `token`，请求头：`Authorization: Bearer <token>`。

## 自动化测试

```bash
pytest tests/ -v
```

测试会写入临时 SQLite，并尽量 Mock 大模型调用；完整链路测试需有效 API Key。

## 目录说明

- `app/`：数据库、加密、Agent 路由与订单工具。
- `sql/schema.sql`：业务库建表脚本。
- `chroma_db/`：向量库（与原有 RAG 共用 `config_data.py` 中路径）。
