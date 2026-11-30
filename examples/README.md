# 真实导出样例

这些文件由本仓当前 SQLite 数据库的核验单 `CHK-MICRO-2027-R2` 导出，不是手写：

```powershell
uv run python -m grant_binder seed
uv run python -m grant_binder export --out-dir examples
```

| 文件 | 说明 |
| --- | --- |
| `check.json` | 核验单摘要、申请版本、计数 |
| `submission-manifest.csv` | 11 列逐项清单：材料、类型、适用条件、负责人、截止、状态、目录、文件、说明 |
| `submission-checklist.md` | 人读核对表与待处理项 |
| `grant-binder-CHK-MICRO-2027-R2.zip` | 可直接打开的提交目录，含编号文件夹、真实附件、缺件/待核验说明、manifest.json、CSV、Markdown |
| `SHA256SUMS.txt` | 上述文件的 SHA-256 |

核验结论：**7 项应提交：3 项齐套、2 项缺件、2 项待核实；1 项可选未交。**

ZIP 的根目录是 `APP-MICRO-2027_通知 v2 · 延长截止并补充场地证明_r2/`；A04、A06 没有附件，因此目录内是 `_缺件说明.txt`，不是静默空文件夹。
