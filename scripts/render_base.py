#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
渲染 PDF 页面为 PNG 底图（macOS Quartz 原生渲染）。

【重要】本脚本仅限 macOS（依赖系统自带 Quartz 框架），Windows / Linux 不可用。
跨平台用户请直接使用一站式入口 pdf_to_image.py —— 它内置「annots=False
渲染干净底图 + 印章合成」的跨平台缺章修复链路，无需本脚本。

保留本脚本的原因：在个别疑难文件上，Quartz 文字渲染观感与 macOS 预览一致，
可作为 macOS 下的额外兜底方案。

必须用系统 Python 运行（自带 Quartz 框架）：
    /usr/bin/python3 render_base.py <pdf> <outdir> [起始页] [结束页] [DPI]

示例：
    /usr/bin/python3 render_base.py contract.pdf ./base 1 22 150
    → ./base/page_001.png ... ./base/page_022.png
"""
import os
import sys

# ---- Windows 控制台兼容（虽本脚本仅 macOS，但统一处理）----
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import Quartz
import CoreFoundation


def cg_url(path):
    return CoreFoundation.CFURLCreateFromFileSystemRepresentation(
        None, path.encode("utf-8"), len(path.encode("utf-8")), False
    )


def render_page(pdf_path, page_no, out_path, scale):
    """渲染第 page_no 页（1-based）到 out_path。返回 (w, h)。"""
    url = cg_url(pdf_path)
    doc = Quartz.CGPDFDocumentCreateWithURL(url)
    page = Quartz.CGPDFDocumentGetPage(doc, page_no)
    box = Quartz.CGPDFPageGetBoxRect(page, Quartz.kCGPDFMediaBox)
    w = int(box.size.width * scale)
    h = int(box.size.height * scale)
    cs = Quartz.CGColorSpaceCreateDeviceRGB()
    ctx = Quartz.CGBitmapContextCreate(
        None, w, h, 8, 0, cs, Quartz.kCGImageAlphaPremultipliedLast
    )
    Quartz.CGContextSetRGBFillColor(ctx, 1, 1, 1, 1)
    Quartz.CGContextFillRect(ctx, Quartz.CGRectMake(0, 0, w, h))
    Quartz.CGContextScaleCTM(ctx, scale, scale)
    Quartz.CGContextDrawPDFPage(ctx, page)
    img = Quartz.CGBitmapContextCreateImage(ctx)
    dest = Quartz.CGImageDestinationCreateWithURL(cg_url(out_path), "public.png", 1, None)
    Quartz.CGImageDestinationAddImage(dest, img, None)
    Quartz.CGImageDestinationFinalize(dest)
    return w, h


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    pdf = sys.argv[1]
    outdir = sys.argv[2]
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    end = int(sys.argv[4]) if len(sys.argv) > 4 else start
    dpi = float(sys.argv[5]) if len(sys.argv) > 5 else 150.0
    os.makedirs(outdir, exist_ok=True)
    scale = dpi / 72.0
    for p in range(start, end + 1):
        out = os.path.join(outdir, f"page_{p:03d}.png")
        print(f"render p{p} -> {out}")
        render_page(pdf, p, out, scale)
    print("DONE")


if __name__ == "__main__":
    main()
