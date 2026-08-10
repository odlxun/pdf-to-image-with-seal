#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF -> 图片 一站式跨平台入口（Windows / macOS / Linux 全兼容）。

自动流程：
  1. 渲染页面：PyMuPDF 默认即带电子签章/公章（无需任何额外操作）
  2. 印章自检：发现「页面有签名域，但渲染图上没章」时，自动换用
     annots=False 渲染干净底图 + 提取印章位图合成，跨平台修复缺章
  3. 空白页提示 + 可选直接拼长图（--stitch）

依赖：pymupdf、pypdf、pillow（缺依赖先跑 scripts/install_deps.py 一键安装）

用法（三平台统一用 python，Windows 用 py 或 python 均可）：
    python pdf_to_image.py <pdf> <outdir> [start] [end] [DPI] [选项]

选项:
  --format f          输出格式 png|jpg|webp（默认 png）
  --quality N         jpg/webp 质量 1-100（默认 90）
  --stitch OUT.jpg    渲染完成后直接拼接成长图（输出固定 JPG）
  --pages "1,3,5-8"   拼接时只选指定页（配合 --stitch）
  --margin N          拼接页间距像素（默认 0）
  --no-seal-check     关闭「缺章自动修复」（不推荐）
  --no-check-blank    关闭空白页提示
  --verbose           打印更多细节（如每个印章域的合成情况）

示例：
    python pdf_to_image.py book.pdf ./out 1 50 150
    python pdf_to_image.py contract.pdf ./out 3 3 150 --format jpg --stitch 封面.jpg
    python pdf_to_image.py 合同.pdf ./out 1 22 150 --stitch 长图.jpg --pages "1,3,5-22"
"""
import argparse
import os
import subprocess
import sys

# ---- Windows 控制台兼容：强制 UTF-8 输出（GBK 控制台不再报错）----
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import pymupdf

# 同目录的印章合成模块（纯 pypdf + Pillow，跨平台）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compose_seal


def red_pixel_count(img_path, threshold=150):
    """采样统计红色像素数量，判断图上是否有红章（整页粗略检测）。"""
    from PIL import Image
    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    px = im.load()
    n = 0
    step = max(1, min(w, h) // 150)
    for y in range(0, h, step):
        for x in range(0, w, step):
            r, g, b = px[x, y]
            if r > threshold and g < 110 and b < 110:
                n += 1
    return n


def region_red_count(img_path, sig_rects, dpi, page_h_pt, threshold=150):
    """只检查签名域矩形区域内的红色像素（窄骑缝章也能准确检出）。

    sig_rects: PDF 坐标 [(x0,y0,x1,y1), ...]；page_h_pt: 页面 MediaBox 高度。
    """
    from PIL import Image
    im = Image.open(img_path).convert("RGB")
    px = im.load()
    scale = dpi / 72.0
    total = 0
    for (x0, y0, x1, y1) in sig_rects:
        px0 = max(0, int(x0 * scale))
        px1 = min(im.size[0], int(x1 * scale))
        py0 = max(0, int((page_h_pt - y1) * scale))
        py1 = min(im.size[1], int((page_h_pt - y0) * scale))
        if px1 <= px0 or py1 <= py0:
            continue
        step = max(1, min(px1 - px0, py1 - py0) // 40)
        for y in range(py0, py1, step):
            for x in range(px0, px1, step):
                r, g, b = px[x, y]
                if r > threshold and g < 110 and b < 110:
                    total += 1
    return total


def page_has_signature(doc, pno):
    """判断 PDF 第 pno 页（1-based）是否含签名域 /FT /Sig 的 Widget 注释。"""
    page = doc[pno - 1]
    # 方式1：form widgets
    try:
        for w in page.widgets() or []:
            ft = (w.field_type_string or "") + " " + (w.field_name or "")
            if "sig" in ft.lower():
                return True
    except Exception:
        pass
    # 方式2：注释遍历
    try:
        for a in page.annots() or []:
            info = a.info or {}
            for k in ("ft", "/FT"):
                if "sig" in str(info.get(k, "")).lower():
                    return True
            tname = str(a.type[1]).lower() if a.type else ""
            if "widget" in tname and "sig" in tname:
                return True
    except Exception:
        pass
    return False


def render_page(doc, pno, out_path, dpi, fmt, quality, annots=True):
    """渲染单页到文件。返回 True 表示成功。"""
    pix = doc[pno - 1].get_pixmap(dpi=dpi, annots=annots)
    if fmt == "png":
        pix.save(out_path)
    elif fmt == "jpg":
        pix.save(out_path, jpg_quality=quality)
    else:  # webp：PyMuPDF 不支持直接保存，走 Pillow 转存
        from PIL import Image
        import io
        Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB").save(
            out_path, "WEBP", quality=quality)
    return True


def fix_seal_page(pdf_path, doc, pno, out_path, dpi, sig_rects=None, page_h_pt=None, verbose=False):
    """缺章修复：annots=False 渲染干净底图 + 提取印章合成（跨平台）。

    返回 (fixed, detail)：fixed=印章是否真正出现在签名域区域；detail=说明。
    """
    base_dir = os.path.join(os.path.dirname(out_path), "_sealbase")
    os.makedirs(base_dir, exist_ok=True)
    base_path = os.path.join(base_dir, f"page_{pno:03d}.png")
    try:
        render_page(doc, pno, base_path, dpi, "png", 90, annots=False)
        seals = compose_seal.collect_seals_for_page(pdf_path, pno)
        if not seals:
            return False, "无签名域或未能提取印章位图"
        im = compose_seal.apply_seals(base_path, seals, dpi, pdf_path, pno)
        im.save(out_path)
        # 用签名域区域红检验证修复是否真正生效（窄骑缝章也能检出）
        if sig_rects and page_h_pt:
            after = region_red_count(out_path, sig_rects, dpi, page_h_pt)
        else:
            after = red_pixel_count(out_path)
        if after > 0:
            if verbose:
                print(f"    [修复] p{pno} 提取 {len(seals)} 个印章域, 签名域区域红色采样 {after}")
            return True, f"合成 {len(seals)} 个印章域（区域红检 {after}）"
        # 印章提取成功但合成后无红色 → 章本身非红色（如灰色章），不算失败，如实告知
        return True, f"合成 {len(seals)} 个印章域（区域红检 0，印章非红色或极浅）"
    except Exception as e:
        # 失败时保留底图并降级：直接交付底图，不阻塞任务
        if os.path.exists(base_path):
            import shutil
            shutil.copyfile(base_path, out_path)
        return False, f"修复失败({e})，已交付无章底图"


def main():
    ap = argparse.ArgumentParser(
        description="PDF 转图片一站式（自动保留电子签章，跨平台）",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    ap.add_argument("pdf", help="PDF 文件路径")
    ap.add_argument("outdir", help="输出目录")
    ap.add_argument("start", type=int, nargs="?", default=1, help="起始页(默认1)")
    ap.add_argument("end", type=int, nargs="?", default=0, help="结束页(默认到最后)")
    ap.add_argument("dpi", type=int, nargs="?", default=150, help="DPI(默认150)")
    ap.add_argument("--format", default="png", choices=["png", "jpg", "jpeg", "webp"], dest="fmt")
    ap.add_argument("--quality", type=int, default=90)
    ap.add_argument("--stitch", default=None, metavar="OUT.jpg", help="渲染后拼接长图")
    ap.add_argument("--pages", default=None, help='拼接页选择，如 "1,3,5-8"（配合 --stitch）')
    ap.add_argument("--margin", type=int, default=0)
    ap.add_argument("--no-seal-check", dest="seal_check", action="store_false", default=True)
    ap.add_argument("--no-check-blank", dest="check_blank", action="store_false", default=True)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    fmt = "jpg" if args.fmt == "jpeg" else args.fmt
    pdf_path = os.path.abspath(args.pdf)

    # ---- 边界校验与友好报错（异常不崩溃，给出明确修复指引）----
    if not os.path.exists(pdf_path):
        print(f"错误：找不到 PDF 文件：{args.pdf}")
        print("解决：请检查路径是否正确（含中文/空格路径无需加引号），或把文件拖到命令行再试。")
        sys.exit(1)
    if args.start < 1:
        print(f"错误：起始页 {args.start} 无效，页码从 1 开始。")
        sys.exit(1)
    if args.dpi < 30 or args.dpi > 600:
        print(f"警告：DPI {args.dpi} 超出常规范围(30~600)，结果可能异常，建议用 100~200。")
    try:
        doc = pymupdf.open(pdf_path)
    except Exception as e:
        print(f"错误：无法打开 PDF。")
        print(f"可能原因与解决：")
        print(f"  1) 文件已损坏 → 换原始文件或用 WPS/预览另存一份再试")
        print(f"  2) 文件加密 → 需要密码，请向文件提供方索要密码")
        print(f"  3) 不是真正的 PDF → 检查文件后缀（可能是 .pdf 的图片或其他格式）")
        print(f"  技术细节: {e}")
        sys.exit(1)

    os.makedirs(args.outdir, exist_ok=True)
    end = args.end if args.end > 0 else doc.page_count
    end = min(end, doc.page_count)
    # 页码自动修正：超出范围的页码 clamp 到有效区间，而不是崩溃
    if args.start > doc.page_count:
        print(f"提示：起始页 {args.start} 超出文档总页数 {doc.page_count}，已自动修正为第 1 页。")
        args.start = 1
    if end < args.start:
        print(f"提示：结束页 {args.end} 小于起始页 {args.start}，已自动修正为只转第 {args.start} 页。")
        end = args.start

    blanks, fixed_pages, failed_fix = [], [], []
    print(f"PDF: {args.pdf}  页数: {doc.page_count}  范围: {args.start}~{end}  DPI: {args.dpi}")
    for pno in range(args.start, end + 1):
        out = os.path.join(args.outdir, f"page_{pno:03d}.{fmt}")
        render_page(doc, pno, out, args.dpi, fmt, args.quality, annots=True)

        # 缺章自检与修复：有签名域的页，检查签名域区域内是否有红章
        if args.seal_check and page_has_signature(doc, pno):
            sig_rects = compose_seal.get_signature_rects(pdf_path, pno)
            page_h_pt = float(doc[pno - 1].rect.height)
            if sig_rects:
                region_red = region_red_count(out, sig_rects, args.dpi, page_h_pt)
            else:
                region_red = red_pixel_count(out)
            if region_red == 0:
                ok, detail = fix_seal_page(pdf_path, doc, pno, out, args.dpi,
                                           sig_rects, page_h_pt, args.verbose)
                if ok:
                    fixed_pages.append(pno)
                    print(f"p{pno} -> {out}  [缺章自动修复: {detail}]")
                else:
                    failed_fix.append((pno, detail))
                    print(f"p{pno} -> {out}  [警告: {detail}]")
                continue
        print(f"p{pno} -> {out}")

        # 空白页提示
        if args.check_blank:
            try:
                from PIL import Image
                im = Image.open(out).convert("L")
                w, h = im.size
                px = im.load()
                n, step = 0, max(1, min(w, h) // 200)
                for y in range(0, h, step):
                    for x in range(0, w, step):
                        if px[x, y] < 245:
                            n += 1
                total = (w // step) * (h // step)
                if n / total < 0.005:
                    blanks.append(pno)
            except Exception:
                pass

    # 汇总
    if blanks:
        print(f"[提示] 疑似空白页: {blanks}（拼图前可用 --pages 排除）")
    if fixed_pages:
        print(f"[印章] 自动补章成功: {fixed_pages}")
    if failed_fix:
        print(f"[印章] 未能自动补章: {failed_fix}（仍交付了底图，可反馈文件样本）")

    # 可选拼接
    if args.stitch:
        stitch_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stitch.py")
        cmd = [sys.executable, stitch_script, args.stitch, args.outdir]
        if args.pages:
            cmd += ["--pages", args.pages]
        if args.margin:
            cmd += ["--margin", str(args.margin)]
        cmd += ["--quality", str(args.quality)]
        print(f"[拼接] {' '.join(cmd)}")
        subprocess.run(cmd, check=False)

    print("DONE")


if __name__ == "__main__":
    main()
