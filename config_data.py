import os

md5_path = "./md5.text"

# Chroma
collection_name = "rag"
persist_directory = "./chroma_db"

# 会话历史存储路径
chat_history_path = "./chat_history"

# 图片存储路径
image_storage_path = "./image_storage"

# splitter
chunk_size = 500
chunk_overlap = 100
separators = [
    "\n\n",    # 段落分隔
    "\n",      # 行分隔
    "。",      # 中文句号
    "！",      # 中文感叹号
    "？",      # 中文问号
    ". ",      # 英文句号+空格
    "! ",      # 英文感叹号+空格
    "? ",      # 英文问号+空格
    ".",       # 英文句号
    "!",       # 英文感叹号
    "?",       # 英文问号
    " ",       # 空格
    ""         # 字符
]

# 向量检索返回的文档条数（命名历史兼容：原 similarity_threshold 实为 top-k）
retrieve_top_k = 4
similarity_threshold = 2  # 已弃用，请使用 retrieve_top_k；保留以免旧代码引用报错

# 合并后的检索查询最大字符数（过长会增加嵌入耗时）
retrieval_query_max_chars = 1200

# 模型配置
embedding_model_name = "text-embedding-v4"
# 主模型：RAG 知识问答生成、订单 Agent（工具调用与多轮对话）。可用环境变量 CHAT_MODEL 覆盖。
chat_model_name = os.getenv("CHAT_MODEL", "qwen3-max")
# 轻量模型：主意图、订单子意图、参数抽取、Query 改写等仅结构化输出场景。可用 CHAT_MODEL_LIGHT 覆盖。
chat_model_light_name = os.getenv("CHAT_MODEL_LIGHT", "qwen-turbo")