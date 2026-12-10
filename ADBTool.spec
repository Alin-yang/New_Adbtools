# -*- mode: python ; coding: utf-8 -*-
#
# ADB Tool PyInstaller SPEC文件
# 自动生成，包含tkinterdnd2库的必要文件

import os
from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

# 动态收集 tkinterdnd2 的 tkdnd 二进制（兼容任意 Python 安装路径，不再硬编码 D:/python）
tkdnd_binaries = []
try:
    import tkinterdnd2
    _tkdnd_dir = os.path.join(os.path.dirname(tkinterdnd2.__file__), 'tkdnd')
    if os.path.isdir(_tkdnd_dir):
        for _root, _dirs, _files in os.walk(_tkdnd_dir):
            for _f in _files:
                _src = os.path.join(_root, _f)
                _rel = os.path.relpath(_root, _tkdnd_dir)
                _dst = 'tkinterdnd2/tkdnd' if _rel == '.' else os.path.join('tkinterdnd2/tkdnd', _rel).replace('\\', '/')
                tkdnd_binaries.append((_src, _dst))
except ImportError:
    # 未安装 tkinterdnd2 时静默；后续 hiddenimports 会在运行时暴露问题
    pass

# 收集 scrcpy 目录下的所有文件
scrcpy_dir = 'tools/scrcpy'
scrcpy_files = []
if os.path.exists(scrcpy_dir):
    for root, dirs, files in os.walk(scrcpy_dir):
        for file in files:
            full_path = os.path.join(root, file)
            # 计算相对路径
            rel_path = os.path.relpath(full_path, scrcpy_dir)
            dest_dir = os.path.join('tools/scrcpy', os.path.dirname(rel_path))
            scrcpy_files.append((full_path, dest_dir))

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=tkdnd_binaries,
    datas=[
        ('gui', 'gui'),
        ('modules', 'modules'),
        ('config.py', '.'),
        ('decorators.py', '.'),
        ('utils.py', '.'),
        ('cache_manager.py', '.'),
        ('device_monitor.py', '.'),
        ('adaptive_cache.py', '.'),
    ] + scrcpy_files,  # 添加 scrcpy 文件
    hiddenimports=[
        'tkinterdnd2',
        'tkinterdnd2.TkinterDnD',
        # ⚠️ 性能监控 v5 的新模块必须显式列出：
        #    `from modules import perf_scenario as S` 这类**包内导入**
        #    PyInstaller 的静态分析有时抓不全，漏掉会在运行时才报
        #    "No module named perf_scenario"。datas 里的 ('modules','modules')
        #    只是把 .py 文件带过去，不等于被 PYZ 收录为可 import 模块。
        'modules.perf_locator',
        'modules.perf_parsers',
        'modules.perf_collector',
        'modules.perf_analysis',
        'modules.perf_chart',
        'modules.perf_report',
        'modules.perf_baseline',
        'modules.perf_scenario',
        # ⚠️ v5.4 设备切换浮层（gui/device_picker.py）
        #    同样是「数据文件带过去了但没被 PYZ 收录」的坑，
        #    漏掉会在运行时才报 "No module named gui.device_picker"。
        'gui.device_picker',
        # ⚠️ v5.4.22 存储目录下拉浮层（gui/folder_menu.py）—— 同上，必须显式列出来
        #    漏掉会在运行时才报 "No module named gui.folder_menu"。
        'gui.folder_menu',
        # ⚠️ v5.4.5 导航图标（gui/nav_icons.py）—— 同上，必须显式列出来
        'gui.nav_icons',
        # ⚠️ v5.4.8 日志错误聚类 + 分析结果窗口
        #    app.py 里是**函数体内** import（延迟加载，失败不拖垮启动），
        #    PyInstaller 静态分析抓不到 → 必须显式列出
        'modules.log_analyzer',
        'gui.log_analysis_window',
        # ⚠️ v5.4.11 性能页虚拟化表格（Canvas 绘制，滚动不重绘全表）
        'gui.fast_table',
        # ⚠️ v5.4.13 包管理（应用卸载/恢复/可见性修复 + 应用管理窗口）
        #    app.py 里是**函数体内** import（延迟加载），
        #    PyInstaller 静态分析抓不到 → 必须显式列出
        'modules.pkg_manager',
        'gui.pkg_manager_window',
        # ⚠️ v5.4.14 日志关键字实时高亮（insert 拦截器）
        'gui.log_filter',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='ADBTool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=False,
)
