"""产品配置：文案、样例、主题和字段只在这里改。"""

from __future__ import annotations

from typing import Any

PRODUCT: dict[str, Any] = {
    "name": "Grant Binder",
    "version": "0.1.13",
    "scope": "local",
    "slug": "grant-binder",
    "repo": "grant-binder",
    "pkg": "grant_binder",
    "cn": "申报材料册",
    "kicker": "通知版本 · 条件适用 · 缺件与截止",
    "headline": "截止还有几天，缺的是哪一件材料。",
    "deck": "把申报通知拆成条款、负责人和附件；版本变化保留旧确认，按本次计划生成可打开的提交目录。",
    "action": "检查材料齐套",
    "steps": ["导入通知并确认版本", "逐项关联负责人和附件", "生成实际提交目录"],
    "fields": [
        {"name": "reqs", "label": "条件（req,required,owner,section,deadline）", "rows": 8},
        {"name": "files", "label": "附件（req,file）", "rows": 8},
        {"name": "as_of", "label": "核对日期", "rows": 1},
    ],
    "ai_fields": [
        {"name": "title", "label": "通知标题"},
        {"name": "funder", "label": "资助方"},
        {"name": "version_label", "label": "版本说明"},
        {"name": "deadline_date", "label": "截止日期"},
        {"name": "deadline_time", "label": "截止时间"},
        {"name": "deadline_tz", "label": "截止时区"},
        {"name": "requirements_text", "label": "条款 CSV"},
        {"name": "source_text", "label": "通知原文"},
    ],
    "sample": {
        "reqs": (
            "req,required,owner,section,deadline\n"
            "R1,yes,小林,3,2026-12-05\n"
            "R2,yes,阿禾,3,2026-12-05\n"
            "R3,yes,小林,4,2026-12-05\n"
            "R4,no,老周,5,2026-12-12\n"
            "R5,yes,阿禾,5,2026-12-05\n"
            "R6,yes,小林,6,2026-12-05"
        ),
        "files": "req,file\nR1,章程.pdf\nR3,项目书.docx\nR5,场地证明.pdf",
        "as_of": "2026-11-28",
    },
    "sample_notice": (
        "滨江市社区文化基金会 2027 年度社区文化微光计划申报通知（修订版 v2）。\n"
        "一、申报主体：在本市登记满一年的社区文化类社会组织；首次申请与续期申请分别标注。\n"
        "二、截止时间：2026 年 12 月 22 日 17:00（北京时间，UTC+8）。\n"
        "三、必备材料：主体资格证明、上年度活动报告（含决算）、项目计划书、预算明细。\n"
        "四、场地使用证明：需覆盖本次项目执行期；自有场地提交产权证明，租赁场地提交租期覆盖声明。\n"
        "五、首次申请者另交首次申请声明；有合作单位的另交合作意向书；活动照片为可选项。\n"
        "六、所有材料按线上系统目录编号上传，文件名为「材料编号_材料名称」。\n"
    ),
    "sample_call": {
        "title": "2027 社区文化微光计划",
        "funder": "滨江市社区文化基金会",
        "version_label": "通知 v3 · 草稿",
        "deadline_date": "2026-12-22",
        "deadline_time": "17:00",
        "deadline_tz": "Asia/Shanghai",
        "source_text": "",
        "requirements_text": (
            "code,title,section,requirement_type,applies_to,due_at,owner,source_quote,source_location\n"
            "A01,主体资格证明,资格材料,required,all,2026-12-15,林岚,申报主体：在本市登记满一年的社区文化类社会组织。,通知 v2 · 第一条\n"
            "A02,上年度活动报告,运营材料,required,all,2026-12-16,周沐,必备材料：上年度活动报告（含决算）。,通知 v2 · 第三条\n"
            "A04,预算明细,财务材料,required,all,2026-12-17,陈禾,必备材料：预算明细。,通知 v2 · 第三条"
        ),
    },
    "theme": {
        "bg": "#f2ede3",
        "surface": "#fffcf5",
        "ink": "#24302c",
        "muted": "#6d7068",
        "line": "#d6c9b7",
        "accent": "#1f5750",
        "accent2": "#b25a32",
        "radius": "4px",
        "font": "system-ui, -apple-system, 'Segoe UI', sans-serif",
        "serif": "Georgia, 'Noto Serif SC', serif",
    },
    "layout": "binder",
}
