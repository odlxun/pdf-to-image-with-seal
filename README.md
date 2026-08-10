# pdf-to-image-with-seal

PDF 转图片全能工具：整份转、截取单页、按页拼接长图、保留电子签章公章、缺章自动修复、控制文件大小。

**跨平台**：Windows / macOS / Linux 三平台通用，全程只用 Python（pymupdf + pypdf + Pillow），无系统独占依赖。

## 快速上手

```bash
# 1. 装依赖（只需一次）
python scripts/install_deps.py

# 2. 转图（示例：整份转 + 拼长图）
python scripts/pdf_to_image.py 合同.pdf ./out 1 22 150 --stitch 长图.jpg
```

## 能力一览

| 能力 | 说明 |
|---|---|
| 整份/单页/多页转图 | 页码范围自由截取，PNG/JPG/WebP 任选 |
| 拼接长图 | 全部页或指定页（`--pages "1,3,5-8"`）垂直拼接 |
| 保留公章 | 电子签章/红章/骑缝章自动保留 |
| 缺章自动修复 | 渲染后自检签名域，缺章自动补章（三平台通用） |
| 体积控制 | 拼接超 10MB 自动提示，降质可再压 |
| 空白页检测 | 自动提示疑似空白页 |

## 文件结构

```
pdf-to-image-with-seal/
├── SKILL.md                     # 使用文档（AI 技能主入口）
├── README.md                    # 本文件
├── scripts/
│   ├── pdf_to_image.py          # 一站式入口（推荐）
│   ├── render_with_mupdf.py     # 底层渲染
│   ├── compose_seal.py          # 印章提取与合成
│   ├── stitch.py                # 拼接长图
│   ├── install_deps.py          # 一键装依赖
│   └── render_base.py           # macOS 可选兜底（仅 Mac）
└── references/
    └── tech-notes.md            # 技术笔记与踩坑记录
```

## 说明

- 加密 PDF 需要密码（不破解）
- 损坏 PDF 会给出修复指引，不会崩溃
- 页码输错会自动修正
- 完全本地运行，不联网、不上传文件、不覆盖源 PDF

作者：老勋AI · v2.1.0
