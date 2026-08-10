#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一键安装本技能所需依赖（跨平台 Win/Mac/Linux）。

用法：
    python install_deps.py          # 安装/升级到当前 Python 环境
    python install_deps.py --check  # 只检查缺不缺，不安装

依赖：
  - pymupdf   渲染引擎（主力，跨平台，默认渲染即带电子签章）
  - pypdf     读取 PDF 结构（提取签名域印章）
  - pillow    图像处理（拼接、印章合成、空白页检测）
"""
import importlib
import subprocess
import sys

DEPS = ["pymupdf", "pypdf", "pillow"]
# pip 包名 -> import 模块名（pillow 的模块名是 PIL）
MODULES = {"pymupdf": "pymupdf", "pypdf": "pypdf", "pillow": "PIL"}


def check() -> list:
    missing = []
    for name in DEPS:
        try:
            importlib.import_module(MODULES[name])
            print(f"  [OK] {name}")
        except Exception:
            print(f"  [缺] {name}")
            missing.append(name)
    return missing


def main():
    args = sys.argv[1:]
    if "--check" in args:
        missing = check()
        print("依赖齐全" if not missing else f"缺少: {', '.join(missing)}，请运行 python install_deps.py")
        sys.exit(0 if not missing else 1)

    print("安装/升级依赖:", ", ".join(DEPS))
    print("使用 Python:", sys.executable)
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade"] + DEPS
    print("运行:", " ".join(cmd))
    rc = subprocess.call(cmd)
    if rc == 0:
        print("DONE: 依赖安装完成")
    else:
        print(f"ERROR: pip 返回码 {rc}（如遇网络问题，可换国内镜像：pip install -i https://pypi.tuna.tsinghua.edu.cn/simple pymupdf pypdf pillow）")
    sys.exit(rc)


if __name__ == "__main__":
    main()
