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

- **前端框架**：Streamlit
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
"# rag-clothing-customer-service" 
