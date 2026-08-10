#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
用 PyMuPDF (mupdf) 渲染 PDF 页面为图片 —— 底层渲染脚本，跨平台（Win/Mac/Linux）。

能力：
- 整份 PDF 转图片（每页一张）
- 截取任意页/页范围转单图（如「把第 3 页转成一张图片」）
- 自动保留电子签章/公章（默认渲染即含 Widget AP，无需额外处理）
- 输出 PNG / JPG / WebP 任选
- 空白页检测（渲染时提示疑似空白页，方便拼图前剔除）

注意：如需「缺章自动检测 + 自动补章」，请使用同目录的一站式入口
    pdf_to_image.py（渲染时发现签名域但图上无章，会自动换 annots=False
    底图 + 印章合成修复，全程跨平台）。

依赖：pymupdf、pillow（缺依赖先跑 scripts/install_deps.py）
用法：
    python render_with_mupdf.py <pdf> <outdir> [start] [end] [DPI] [选项]

选项:
  --format f    输出格式 png|jpg|webp（默认 png）
  --quality N   jpg/webp 质量 1-100（默认 90）
  --check-blank 检测疑似空白页并提示（默认开启，--no-check-blank 关闭）

示例：
    python render_with_mupdf.py book.pdf ./out 1 50 150              # 整份转 PNG
    python render_with_mupdf.py contract.pdf ./out 3 3 150 --format jpg   # 只截第3页转JPG
    python render_with_mupdf.py slides.pdf ./out 1 20 200 --format webp   # 转 WebP
"""
import argparse
import os
import sys

# ---- Windows 控制台兼容：强制 UTF-8 输出 ----
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import pymupdf


def is_blank(path, threshold=0.005):
    """粗略空白页检测：非白像素占比 < 0.5% 视为疑似空白。"""
    from PIL import Image
    im = Image.open(path).convert("L")
    w, h = im.size
    px = im.load()
    n = 0
    step = max(1, min(w, h) // 200)
    for y in range(0, h, step):
        for x in range(0, w, step):
            if px[x, y] < 245:
                n += 1
    total = (w // step) * (h // step)
    return n / total < threshold


def main():
    ap = argparse.ArgumentParser(description="PDF 渲染为图片（保留电子签章）")
    ap.add_argument("pdf", help="PDF 文件路径")
    ap.add_argument("outdir", help="输出目录")
    ap.add_argument("start", type=int, nargs="?", default=1, help="起始页(默认1)")
    ap.add_argument("end", type=int, nargs="?", default=0, help="结束页(默认到最后)")
    ap.add_argument("dpi", type=int, nargs="?", default=150, help="DPI(默认150)")
    ap.add_argument("--format", default="png", choices=["png", "jpg", "jpeg", "webp"])
    ap.add_argument("--quality", type=int, default=90)
    ap.add_argument("--check-blank", dest="check_blank", action="store_true", default=True)
    ap.add_argument("--no-check-blank", dest="check_blank", action="store_false")
    args = ap.parse_args()

    fmt = "jpg" if args.format == "jpeg" else args.format

    # ---- 边界校验与友好报错（异常不崩溃，给出明确修复指引）----
    if not os.path.exists(args.pdf):
        print(f"错误：找不到 PDF 文件：{args.pdf}")
        print("解决：请检查路径是否正确（含中文/空格路径无需加引号），或把文件拖到命令行再试。")
        sys.exit(1)
    if args.start < 1:
        print(f"错误：起始页 {args.start} 无效，页码从 1 开始。")
        sys.exit(1)
    if args.dpi < 30 or args.dpi > 600:
        print(f"警告：DPI {args.dpi} 超出常规范围(30~600)，结果可能异常，建议用 100~200。")
    try:
        doc = pymupdf.open(args.pdf)
    except Exception as e:
        print(f"错误：无法打开 PDF。")
        print(f"可能原因与解决：")
        print(f"  1) 文件已损坏 → 换原始文件或用 WPS/预览另存一份再试")
        print(f"  2) 文件加密 → 需要密码，请向文件提供方索要密码")
        print(f"  3) 不是真正的 PDF → 检查文件后缀（可能是 .pdf 的图片或其他格式）")
        print(f"  技术细节: {e}")
        sys.exit(1)

    end = args.end if args.end > 0 else doc.page_count
    end = min(end, doc.page_count)
    # 页码自动修正：超出范围的页码 clamp 到有效区间，而不是崩溃
    if args.start > doc.page_count:
        print(f"提示：起始页 {args.start} 超出文档总页数 {doc.page_count}，已自动修正为第 1 页。")
        args.start = 1
    if end < args.start:
        print(f"提示：结束页 {args.end} 小于起始页 {args.start}，已自动修正为只转第 {args.start} 页。")
        end = args.start

    os.makedirs(args.outdir, exist_ok=True)
    blanks = []
    for pno in range(args.start, end + 1):
        pix = doc[pno - 1].get_pixmap(dpi=args.dpi)
        out = os.path.join(args.outdir, f"page_{pno:03d}.{fmt}")
        if fmt == "png":
            pix.save(out)
        elif fmt == "jpg":
            pix.save(out, jpg_quality=args.quality)
        else:  # webp：PyMuPDF 不支持直接保存，走 Pillow 转存
            from PIL import Image
            import io
            Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB").save(
                out, "WEBP", quality=args.quality)
        if args.check_blank and is_blank(out):
            blanks.append(pno)
        print(f"p{pno} -> {out}")
    if blanks:
        print(f"[提示] 疑似空白页: {blanks}（拼图前可剔除）")
    print("DONE")


if __name__ == "__main__":
    main()
