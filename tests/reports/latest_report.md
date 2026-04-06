# 智能服装客服系统 — 综合测试报告

## 测试环境

- 生成时间：2026-04-01T12:58:00
- Python 解释器：`D:\python_study\venv\Scripts\python.exe`
- 工作目录：`D:\RAG_Program\rag-clothing-customer-service`

## pytest 输出

```
exit_code=0
```

### stdout

```
============================= test session starts =============================
platform win32 -- Python 3.12.6, pytest-9.0.2, pluggy-1.6.0 -- D:\python_study\venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: D:\RAG_Program\rag-clothing-customer-service
configfile: pyproject.toml
plugins: anyio-3.7.1, langsmith-0.7.17, asyncio-0.21.1
asyncio: mode=Mode.STRICT
collecting ... collected 5 items

tests/test_repos.py::test_register_and_place_order PASSED                [ 20%]
tests/test_repos.py::test_return_order PASSED                            [ 40%]
tests/test_repos.py::test_stock_insufficient PASSED                      [ 60%]
tests/test_router_mock.py::test_junk_path_returns_polite PASSED          [ 80%]
tests/test_router_mock.py::test_recommend_path PASSED                    [100%]

============================== 5 passed in 3.02s ==============================

```

### stderr

```

```

## 指标说明（提示词对照）

| 指标 | 说明 | 验证方式 |
|------|------|----------|
| 问题回答准确率 | ≥90% | 需人工标注评测集 + 线上抽样 |
| 分类准确率 | ≥95% | 需标注意图集 + 混淆矩阵 |
| 模型响应速度 | ≤3s | 本仓库 `RouterResult.elapsed_ms` 可统计 |
| 工具调用成功率 | ≥99% | 订单工具在 `tests/test_repos.py` 覆盖事务路径 |
| 用户数据安全性 | 敏感字段加密 | `FieldCrypto` + bcrypt，无明文入库 |

## 异常与优化建议

- 若未配置有效 `DASHSCOPE_API_KEY`，分类与 Agent 调用会失败（HTTP 401）。
- 生产环境建议：独立密钥管理、HTTPS、限流、审计日志与定期备份 `data/app.db`。

