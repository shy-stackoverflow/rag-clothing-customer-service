# RAG 服装客服系统

## 项目简介

RAG 服装客服系统是一个基于检索增强生成（Retrieval-Augmented Generation, RAG）技术的智能客服解决方案，专门针对服装行业的客户服务需求。该系统能够基于知识库中的信息，为用户提供关于服装尺码、洗涤养护、颜色选择等方面的专业回答。

## 核心功能

- **智能问答**：基于知识库内容回答用户关于服装的各种问题
- **多模态支持**：支持图片分析和处理，能够识别服装图片并提取相关信息
- **知识库管理**：支持上传、删除和管理各类文档（TXT、PDF、Word、图片）
- **会话管理**：支持多会话、会话历史记录和切换
- **向量库管理**：提供向量库内容查看和交互式查询测试功能

## 技术栈

- **Web 框架**：FastAPI（唯一入口）+ Vue 3 CDN 单页应用
- **后端服务**：Python
- **向量数据库**：ChromaDB
- **嵌入模型**：DashScope Embeddings
- **语言模型**：DashScope ChatTongyi (通义千问)
- **多模态模型**：DashScope Qwen3.5-Plus
- **RAG框架**：LangChain
- **OCR工具**：Tesseract

## 快速开始

### 环境要求

- Python 3.7+
- DashScope API 密钥（用于嵌入和模型调用）
- Tesseract OCR（用于图片文字识别，可选）

### 安装步骤

1. **克隆项目**
   ```bash
   git clone <repository-url>
   cd rag-clothing-customer-service
   ```

2. **安装依赖**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. **配置环境变量**：复制 `env.example` 为 `.env`，填写 `DASHSCOPE_API_KEY`；企业版功能需配置 `FIELD_ENCRYPTION_KEY` 与管理员密码。

## 企业级智能客服（升级后）

在原有 RAG 问答基础上，新增：

- **意图分类**：服装知识 / 订单相关 / 无关内容分流
- **订单工具**：下单、退货、基于历史的推荐、订单状态查询（SQLite + 事务）
- **用户端 / 管理端**：统一通过 FastAPI Web（`uvicorn webapp.main:app`）；知识库上传使用 `POST /api/admin/knowledge/upload`
- **数据安全**：密码 bcrypt；手机号与地址 Fernet 加密

详细部署与运行见 [DEPLOYMENT.md](DEPLOYMENT.md)。

### Web 全栈（功能改进版）

- 启动：`uvicorn webapp.main:app --host 0.0.0.0 --port 8080` 或 `run_web.bat`
- 前端：Vue 3 + Vue Router（CDN），路由 `#/chat`、`#/shop`、`#/profile` 等
- 能力：个人中心（订单/钱包/地址）、店铺分页、SSE **逐字**流式问答、购买/退货确认弹窗、管理员消息与 WebSocket 提醒
