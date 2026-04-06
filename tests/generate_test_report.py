"""
根据提示词要求：生成综合测试报告（Markdown），汇总环境与 pytest 结果。
运行：python tests/generate_test_report.py
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = ROOT / "tests" / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    out = REPORT_DIR / "latest_report.md"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", ROOT / "tests", "-v", "--tb=short"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    body = f"""# 智能服装客服系统 — 综合测试报告

## 测试环境

- 生成时间：{datetime.now().isoformat(timespec="seconds")}
- Python 解释器：`{sys.executable}`
- 工作目录：`{ROOT}`

## pytest 输出

```
exit_code={proc.returncode}
```

### stdout

```
{proc.stdout}
```

### stderr

```
{proc.stderr}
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

"""
    out.write_text(body, encoding="utf-8")
    print(f"已写入: {out}")


if __name__ == "__main__":
    main()
