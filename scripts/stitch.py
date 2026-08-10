#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把多张图片垂直拼接成一张长图，支持按页码从渲染目录选页。跨平台（Win/Mac/Linux）。

两种模式：
A) 直接给文件列表：
    python stitch.py 输出.jpg 图1.png 图2.png ... [--quality 90]

B) 从渲染目录按页码选页（配合 render_with_mupdf.py / pdf_to_image.py 的输出）：
    python stitch.py 输出.jpg ./pdf_out --pages "1,3,5-8" [--quality 90] [--margin 20]

选项:
  --pages "1,3,5-8"  只拼指定页（逗号/连字符/空格分隔），需搭配渲染输出目录
  --margin N         页与页之间加 N 像素白条（默认 0，无间隔；备案材料建议 0）
  --quality N        JPEG 质量 1-100（默认 90；微信等平台 ≤10MB，超限降 85/80）

注意：输出固定为 JPEG（平台上传最通用）。微信要求单文件 ≤10MB。
"""
import argparse
import os
import re
import sys

# ---- Windows 控制台兼容：强制 UTF-8 输出 ----
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from PIL import Image


def parse_pages(spec, max_page):
    """解析 '1,3,5-8' 为页码列表"""
    pages = []
    for part in re.split(r"[,\s]+", spec.strip()):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.extend(range(int(a), int(b) + 1))
        else:
            pages.append(int(part))
    return [p for p in pages if 1 <= p <= max_page]


def main():
    ap = argparse.ArgumentParser(description="图片垂直拼接长图")
    ap.add_argument("out", help="输出 JPG 路径")
    ap.add_argument("inputs", nargs="+", help="图片文件列表 或 渲染输出目录(配 --pages)")
    ap.add_argument("--pages", default=None, help='页码选择，如 "1,3,5-8"')
    ap.add_argument("--margin", type=int, default=0, help="页间白条像素(默认0)")
    ap.add_argument("--quality", type=int, default=90)
    args = ap.parse_args()

    # 模式 B：传入的是渲染输出目录（有 --pages 选页；没有则自动拼全部页）
    if len(args.inputs) == 1 and os.path.isdir(args.inputs[0]):
        d = args.inputs[0]
        # 探测目录里的页文件（自动排除 _sealbase 等子目录与输出长图）
        files = [f for f in os.listdir(d)
                 if re.match(r"^page_\d+\.(png|jpg|jpeg|webp)$", f, re.I)]
        if not files:
            print(f"错误：目录 {d} 中未找到 page_XXX.png/jpg/webp 页文件")
            sys.exit(1)
        files.sort(key=lambda f: int(re.match(r"^page_(\d+)\.", f, re.I).group(1)))
        if args.pages is not None:
            pages = parse_pages(args.pages, max_page=len(files))
            keep = set(pages)
            paths = [os.path.join(d, f) for f in files
                     if int(re.match(r"^page_(\d+)\.", f, re.I).group(1)) in keep]
            if not paths:
                print(f"错误：目录 {d} 中未找到页码 {args.pages} 对应的页文件")
                sys.exit(1)
            print(f"按页码选择: {pages} -> {len(paths)} 张")
        else:
            paths = [os.path.join(d, f) for f in files]
            print(f"目录模式: 共 {len(files)} 页全部拼接")
        in_paths = paths
    else:
        in_paths = args.inputs

    if not in_paths:
        print("错误：没有可拼接的图片")
        sys.exit(1)

    # ---- 图片文件校验：逐个检查存在且可读（权限/损坏给友好提示）----
    bad = [p for p in in_paths if not os.path.exists(p)]
    if bad:
        print(f"错误：以下图片文件不存在：{bad[0]}")
        print("解决：检查文件是否被移动/删除，或重新渲染后再拼接。")
        sys.exit(1)
    try:
        pages_img = [Image.open(p).convert("RGB") for p in in_paths]
    except Exception as e:
        print(f"错误：无法读取图片（文件损坏或权限不足？）: {e}")
        sys.exit(1)
    max_w = max(p.width for p in pages_img)
    resized = []
    for p in pages_img:
        if p.width != max_w:
            h = round(p.height * max_w / p.width)
            p = p.resize((max_w, h), Image.LANCZOS)
        resized.append(p)

    total_h = sum(p.height for p in resized) + args.margin * (len(resized) - 1)
    canvas = Image.new("RGB", (max_w, total_h), "white")
    y = 0
    for p in resized:
        canvas.paste(p, (0, y))
        y += p.height + args.margin
    canvas.save(args.out, "JPEG", quality=args.quality)
    size_mb = os.path.getsize(args.out) / 1024 / 1024
    print(f"输出: {args.out} {canvas.size} {size_mb:.2f} MB")
    if size_mb > 10:
        print("WARNING: 超过 10MB，请降 --quality（85/80）或减少页数")

if __name__ == "__main__":
    main()
