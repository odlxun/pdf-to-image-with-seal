# PDF 电子签章转图技术笔记（跨平台版）

## 一、问题根源：为什么普通转图会丢公章

电子签章（腾讯电子签 Tencent ESS、e签宝、法大大等）生成的 PDF 中，
「章」通常以 **Widget 注释**（`/Annots` 中 `/Subtype /Widget`、`/FT /Sig` 数字签名域）形式存在，
章位图放在注释的 **AP（Appearance）外观流**（`/AP >> /N`）里，属于注释层，不是页面内容流。

绝大多数渲染器（pypdfium2、PDFium、poppler 默认设置等）**不绘制注释层**，
所以转出的图片里公章消失——**这不是文件损坏，是渲染器没画注释**。

- pypdfium2 `render()`：不绘制 Widget AP（其 `draw_forms`/`draw_annots` 参数在该版本不受支持）
- 部分文件在部分渲染器下，签名域 AP 也可能画不出（依赖 AP 嵌套结构）

## 二、诊断方法（先判断 PDF 是否带隐藏电子签章）

### 2.1 用 PyMuPDF 快速判断（跨平台，推荐）

```python
import pymupdf
doc = pymupdf.open("合同.pdf")
for i in range(doc.page_count):
    for w in doc[i].widgets() or []:
        if "sig" in (w.field_type_string or "").lower():
            print(f"p{i+1}: 签名域 {w.field_type_string} rect={w.rect}")
```

### 2.2 用 pypdf 看 AP 结构（跨平台，诊断用）

```python
from pypdf import PdfReader
r = PdfReader("合同.pdf")
for i, p in enumerate(r.pages):
    for a in p.get("/Annots", []) or []:
        o = a.get_object()
        if o.get("/FT") == "/Sig" or o.get("/Subtype") == "/Widget":
            print(f"p{i+1}: FT={o.get('/FT')} AP存在={o.get('/AP') is not None} Rect={o.get('/Rect')}")
```

输出示例（企查查 seal PDF）：
```
p1: FT=/Sig AP存在=True Rect=[606.65, 200, 612, 319.07]   # 页面最右缘骑缝章（宽仅 5.35pt）
p22: FT=/Sig AP存在=True Rect=[...]                        # 大公章
```

AP 结构（腾讯 ESS 案例）：`AP/N` 是 Form（BBox=Rect 尺寸），内容流 `Do /FRM` →
FRM Form 内 `Do /n0`（Gray 灰度层）`Do /n2`（**RGB 红色印章，带 SMask 软遮罩**）。

## 三、正确解法（跨平台，v2.0.0 起为唯一主链路）

两步走，**全程 Python（pymupdf + pypdf + Pillow），Win/Mac/Linux 通用**：

1. **渲染干净底图**：`page.get_pixmap(dpi=DPI, annots=False)`
   - 实测（PyMuPDF 1.28）：`annots=False` 渲染结果红色像素 = 0（章不画出来），
     与 `annots=True`（默认带章）同尺寸同内容 → 完美的"无章底图"来源
2. **提取印章 + alpha_composite 合成**（`scripts/compose_seal.py`）
   - 递归遍历每个签名域 `AP/N` 的 `Resources/XObject`，找到「RGB + 带 SMask」的图像
   - 应用 SMask 得到 RGBA（透明背景的红色印章）
   - 按注释 `Rect` 的像素坐标贴回页面

3. **一站式入口 `scripts/pdf_to_image.py`** 自动串联：
   - 默认 `annots=True` 渲染（99% 文件直接带章，无需任何操作）
   - 对「有签名域的页」做**签名域区域红检**：区域内有红色 → 章在，跳过；
     区域内无红色 → 自动走上面两步补章
   - 全部完成后可选 `--stitch` 拼长图

> 校验基准（2026-08-10 实测，企查查 seal 样本）：
> 直接渲染 vs 补章合成，22 页全部页「有无印章」判断一致，印章红色像素量级相当
> （如 p1 骑缝章直接渲染区域红检 110、合成补章 33~34 采样点）。

### macOS Quartz 方案（v1.x 遗留，仅 macOS 可选兜底）

`scripts/render_base.py`（Quartz + ImageIO，与预览 App 同引擎）仍保留，
个别疑难文件在 macOS 下可用它渲染底图再合成。**Windows / Linux 完全不需要它。**

## 四、坐标换算（关键，容易错）

PDF 坐标：原点**左下角**，y 向上；图像像素：原点**左上角**，y 向下。

```
scale = DPI / 72.0          # 150 DPI → 2.0833
px_x = pdf_x * scale
px_y = (页面高 pt - pdf_y) * scale      # 页面高取 MediaBox 高度（如 792pt）
```

示例：Rect=[87.16, 260.68, 207.16, 380.68]，页高 792pt，scale=2.0833
→ 像素区域 x: 181~431，y: (792-380.68)*2.0833 ≈ 857 ~ (792-260.68)*2.0833 ≈ 1107

## 五、验证方法（无图也能确认章在不在）

### 5.1 全页红检（粗略，窄骑缝章会漏检）

```python
def red_pixel_count(img_path, threshold=150):
    im = Image.open(img_path).convert("RGB"); px = im.load(); w, h = im.size
    return sum(1 for yy in range(0, h, max(1,min(w,h)//150))
               for xx in range(0, w, max(1,min(w,h)//150))
               if (lambda c: c[0] > 150 and c[1] < 110 and c[2] < 110)(px[xx, yy]))
```

### 5.2 签名域区域红检（推荐，窄骑缝章也能准确检出）

**踩坑记录（2026-08-10）：** 骑缝章 Rect 宽仅 5.35pt（150DPI 下 ≈ 8px），
全页采样步长稍大就一个红点都采不到（实测 p1 全页采样 0，区域红检 110）。
所以「是否有章」必须以**签名域矩形区域内**的红检为准。

```python
def region_red_count(img_path, sig_rects, dpi, page_h_pt):
    im = Image.open(img_path).convert("RGB"); px = im.load()
    scale = dpi / 72.0; total = 0
    for (x0, y0, x1, y1) in sig_rects:
        px0, px1 = int(x0*scale), int(x1*scale)
        py0, py1 = int((page_h_pt-y1)*scale), int((page_h_pt-y0)*scale)
        step = max(1, min(px1-px0, py1-py0)//40)
        for y in range(py0, py1, step):
            for x in range(px0, px1, step):
                r,g,b = px[x,y]
                if r>150 and g<110 and b<110: total += 1
    return total
```

对照：底图（annots=False）区域红检=0；带章渲染/补章合成后 >0。

## 六、踩坑记录

- pypdfium2 提取图像时 `ColorSpace` 可能是 `NameObject`，需 `get_object()` 解析；`str()` 后判断 `"RGB" in cs`
- AP 里同尺寸常有两张图：Gray（灰度层/阴影）+ RGB（彩章），**只取 RGB + SMask 那张**
- 骑缝章 Rect 可能在页面最右缘（x≈612pt），贴图后只是窄条，正常
- SMask 尺寸可能与图像不同，需 `resize` 对齐
- JPEG 输出若 >10M（微信上限），降 `--quality` 到 85/80
- **PyMuPDF `Pixmap.save` 不支持 WebP**（格式列表无 webp）→ webp 输出须走 Pillow 转存
- **Windows 控制台 GBK 编码**：脚本统一加了 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`，
  否则中文/emoji 打印会 UnicodeEncodeError（这也是 v2.0.0 去掉 emoji 提示的原因）
- 网信办算法备案公示类 PDF 通常 1 页无签名域，直接渲染即可，无需合成
- iCloud/Mobile Documents 路径在沙箱环境下读取会被 SIGKILL（访问 `~/Library/Mobile Documents`
  下的文件时），需先拷贝到普通目录再处理
