"""产品配置：文案、字段、样例和主题只在这里改。"""

PRODUCT = {
  "name": "Grant Binder",
  "scope": "local",
  "slug": "grant-binder",
  "pkg": "grant_binder",
  "cn": "申报材料册",
  "kicker": "条件、时限与附件齐套",
  "headline": "截止还有几天，缺的是哪一件材料。",
  "deck": "把申报通知拆成条件、负责人和附件；版本变化保留旧确认，缺件与最早截止一起排。",
  "action": "检查材料齐套",
  "steps": [
    "导入申报条件",
    "关联负责人和附件",
    "导出材料目录"
  ],
  "fields": [
    {
      "name": "reqs",
      "label": "条件（req,required,owner,section,deadline）",
      "rows": 8
    },
    {
      "name": "files",
      "label": "附件（req,file）",
      "rows": 8
    },
    {
      "name": "as_of",
      "label": "核对日期",
      "rows": 1
    }
  ],
  "sample": {
    "reqs": "req,required,owner,section,deadline\nR1,yes,小林,3,2026-12-05\nR2,yes,阿禾,3,2026-12-05\nR3,yes,小林,4,2026-12-05\nR4,no,老周,5,2026-12-12\nR5,yes,阿禾,5,2026-12-05\nR6,yes,小林,6,2026-12-05",
    "files": "req,file\nR1,章程.pdf\nR3,项目书.docx\nR5,场地证明.pdf",
    "as_of": "2026-11-28"
  },
  "theme": {
    "bg": "#f2eee5",
    "surface": "#fffdf7",
    "ink": "#2e2c25",
    "muted": "#726d60",
    "line": "#dbd2c2",
    "accent": "#335d73",
    "accent2": "#a46a27",
    "radius": "6px",
    "font": "system-ui, sans-serif",
    "serif": "Georgia, serif"
  },
  "layout": "split"
}
