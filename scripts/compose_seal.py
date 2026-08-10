#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
提取 PDF「数字签名域 /FT /Sig」（如腾讯电子签 Tencent ESS）的红色印章位图，
合成到「干净底图」上，保留电子签章。纯 pypdf + Pillow，跨平台（Win/Mac/Linux）。

背景：电子签章以 Widget 注释（AP 外观流）形式存在，部分渲染器不绘制注释，
导致转图后「公章丢失」。本脚本从 AP/N 的 XObject 中递归提取带 SMask 的 RGB 图像
（即红色印章），按注释 Rect 的像素坐标 alpha_composite 到页面上。

「干净底图」哪里来？（任选其一，全部跨平台）
  A) PyMuPDF：page.get_pixmap(dpi=DPI, annots=False)   ← 推荐，已实测
  B) 其他渲染器导出 PNG 亦可（只要尺寸与 DPI 匹配）

依赖：pypdf, Pillow
用法：
    python compose_seal.py <pdf> <basedir> <outdir> [DPI]

示例：
    python compose_seal.py contract.pdf ./base ./sealed 150
    → ./sealed/page_001.png ...（带红章的页面）

坐标换算：PDF 坐标原点在左下角、y 向上；图像像素原点在左上角、y 向下。
    px_x = pdf_x * scale
    px_y = (页面高 pt - pdf_y) * scale      # 页面高取 MediaBox 高度
"""
import os
import sys

# ---- Windows 控制台兼容：强制 UTF-8 输出 ----
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from pypdf import PdfReader
from PIL import Image


def collect_seal_images(res, seen=None, out=None):
    """递归收集 AP/N Resources 中带 SMask 的 RGB 图像，返回 RGBA 图像列表。"""
    seen = seen or set()
    out = out if out is not None else []
    if not res:
        return out
    xo = res.get("/XObject")
    if not xo:
        return out
    for name in xo:
        try:
            o = xo[name].get_object()
        except Exception:
            continue
        if id(o) in seen:
            continue
        seen.add(id(o))
        sub = o.get("/Subtype")
        if sub == "/Image":
            cs = o.get("/ColorSpace")
            sm = o.get("/SMask")
            try:
                cs_name = str(cs.get_object()) if hasattr(cs, "get_object") else str(cs)
            except Exception:
                cs_name = str(cs)
            if "RGB" in cs_name and sm:
                w, h = o.get("/Width"), o.get("/Height")
                im = Image.frombytes("RGB", (w, h), o.get_data())
                sm_obj = sm.get_object()
                sw, sh = sm_obj.get("/Width"), sm_obj.get("/Height")
                sm_im = Image.frombytes("L", (sw, sh), sm_obj.get_data()).resize((w, h))
                im.putalpha(sm_im)
                out.append(im)
        elif sub == "/Form":
            collect_seal_images(o.get("/Resources"), seen, out)
    return out


def get_page_height_pt(pdf_path, page_no):
    """返回页面 MediaBox 高度（pt）。"""
    r = PdfReader(pdf_path)
    mb = r.pages[page_no - 1].mediabox
    return float(mb.height if mb.height else 792.0)


def get_signature_rects(pdf_path, page_no):
    """返回第 page_no 页所有签名域 Widget 的 Rect 列表（PDF 坐标 pt）。"""
    r = PdfReader(pdf_path)
    page = r.pages[page_no - 1]
    rects = []
    for a in page.get("/Annots", []) or []:
        try:
            o = a.get_object()
            if o.get("/FT") == "/Sig" or o.get("/Subtype") == "/Widget":
                rect = o.get("/Rect")
                if rect:
                    rects.append(tuple(float(v) for v in rect))
        except Exception:
            continue
    return rects


def collect_seals_for_page(pdf_path, page_no):
    """收集第 page_no 页所有签名域的印章，返回 {rect: [RGBA图像, ...]}。"""
    r = PdfReader(pdf_path)
    page = r.pages[page_no - 1]
    seal_rects = {}
    for a in page.get("/Annots", []) or []:
        try:
            obj = a.get_object()
            ap = obj.get("/AP")
            if not ap or "/N" not in ap:
                continue
            rect = tuple(float(v) for v in obj.get("/Rect"))
            imgs = collect_seal_images(ap["/N"].get_object().get("/Resources"))
            if imgs:
                seal_rects[rect] = imgs
        except Exception:
            continue
    return seal_rects


def apply_seals(base_path, seal_rects, dpi, pdf_path=None, page_no=None):
    """把印章贴到底图上，返回合成后的 PIL Image（RGB）。"""
    scale = dpi / 72.0
    page_h_pt = get_page_height_pt(pdf_path, page_no) if pdf_path and page_no else 792.0
    im = Image.open(base_path).convert("RGBA")
    for rect, seals in seal_rects.items():
        x0, y0, x1, y1 = rect
        px0, px1 = x0 * scale, x1 * scale
        py0 = (page_h_pt - y1) * scale
        py1 = (page_h_pt - y0) * scale
        px0, py0, px1, py1 = int(px0), int(py0), int(px1), int(py1)
        pw, ph = px1 - px0, py1 - py0
        if pw <= 0 or ph <= 0:
            continue
        for seal in seals:
            im.alpha_composite(seal.resize((pw, ph), Image.LANCZOS), (px0, py0))
    return im.convert("RGB")


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(1)
    pdf = sys.argv[1]
    basedir = sys.argv[2]
    outdir = sys.argv[3]
    dpi = float(sys.argv[4]) if len(sys.argv) > 4 else 150.0
    os.makedirs(outdir, exist_ok=True)

    r = PdfReader(pdf)
    for pno in range(1, len(r.pages) + 1):
        base_path = os.path.join(basedir, f"page_{pno:03d}.png")
        if not os.path.exists(base_path):
            print(f"skip p{pno}: 底图不存在 {base_path}")
            continue
        seal_rects = collect_seals_for_page(pdf, pno)
        if seal_rects:
            im = apply_seals(base_path, seal_rects, dpi, pdf, pno)
            print(f"p{pno}: 合成 {len(seal_rects)} 个印章域")
        else:
            im = Image.open(base_path)
        out = os.path.join(outdir, f"page_{pno:03d}.png")
        im.convert("RGB").save(out)
    print("DONE")


if __name__ == "__main__":
    main()
