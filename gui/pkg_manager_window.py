"""应用管理窗口（v5.4.13）

⚠️ **为什么要有这个窗口**（真机实测 XGIMI TV / Android 8.0）：

Android 的「卸载」有两套语义，预装应用尤其麻烦：

| 操作 | 第三方应用 | 系统应用（预装，遥控器删不掉） |
|---|---|---|
| 遥控器/设置里卸载 | 可删 | ❌ 删不掉（只有「停用」/「卸载更新」） |
| `adb uninstall <pkg>` | 真删 | ❌ `DELETE_FAILED_INTERNAL_ERROR` |
| `pm uninstall --user 0 <pkg>` | 真删 | ✅ 只对当前用户卸载，APK 留在系统分区 |

而且**装完可能"看不见"**：
`pm uninstall --user 0` → `adb install -r`（返回 Success）→
应用列表里没有、也打不开（user 0 的卸载标记没清）。

本窗口提供：
  ① 应用列表（**标注已安装 / 已卸载(仅用户态)**）
  ② 卸载（自动分派系统/第三方 + 危险包二次确认 + 结果复查）
  ③ 恢复安装（install-existing）
  ④ 修复可见性（治「装成功但不出现」）

⚠️ **状态判定全部走 modules/pkg_manager.py** —— 卸载、恢复、体检、
   列表共用同一份判定，避免「UI 说了、实际没做」。
"""

import tkinter as tk
from tkinter import ttk
from tkinter import messagebox

from gui.fast_table import FastTable
from gui.theme import FONT_UI, FONT_MONO, FS_MD, FS_SM, FS_XS

# 状态 → 颜色键
_STATUS_COLORS = {
    '已安装': 'fg',
    '已安装(系统应用)': 'fg',
    '已安装(系统应用更新版)': 'fg',
    '已卸载(仅用户态)': 'warning',
    '未找到': 'fg_dim',
}


class PackageManagerWindow:
    """应用管理窗口"""

    def __init__(self, app, target_device=None):
        self.app = app
        self.theme = app._ui_theme
        self.target_device = target_device or app.get_ip_address()
        self._rows = []            # [(pkg, PackageInfo), ...]
        self._selected_pkg = None

        self.win = tk.Toplevel(app.root)
        self.win.title("应用管理")
        self.win.geometry("920x600")
        self.win.transient(app.root)
        self.win.minsize(760, 460)

        self._build()
        self._center()
        self.refresh()

    # ------------------------------------------------------------------
    def _t(self, key, default=''):
        return self.theme.color(key)

    def _center(self):
        try:
            self.win.update_idletasks()
            w = self.win.winfo_width()
            h = self.win.winfo_height()
            x = self.app.root.winfo_rootx() + (self.app.root.winfo_width() - w) // 2
            y = self.app.root.winfo_rooty() + (self.app.root.winfo_height() - h) // 2
            self.win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        except Exception:
            pass

    # ------------------------------------------------------------------
    def _build(self):
        bg = self._t('bg_app')
        panel = self._t('bg_panel')
        line = self._t('line')

        # ── 顶部信息条 ───────────────────────────────────────
        head = tk.Frame(self.win, bg=panel)
        head.pack(fill=tk.X, padx=12, pady=(10, 6))

        self.info_label = tk.Label(
            head, text="正在读取应用列表...", font=(FONT_UI, FS_SM),
            bg=panel, fg=self._t('fg_dim'), anchor=tk.W)
        self.info_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Button(head, text="刷新列表", command=self.refresh,
                   style='Secondary.TButton', width=10).pack(side=tk.RIGHT)

        # ── 过滤 ─────────────────────────────────────────────
        filt = tk.Frame(self.win, bg=bg)
        filt.pack(fill=tk.X, padx=12, pady=(0, 6))

        tk.Label(filt, text="过滤", font=(FONT_UI, FS_SM),
                 bg=bg, fg=self._t('fg_dim')).pack(side=tk.LEFT)

        # ⚠️ 用**普通 tk.Button 做成分段按钮**，不用 ttk.Radiobutton：
        #    ttk 的 Radiobutton 在 clam 主题下深色底会文字截断，
        #    而且主题里没有它的样式 → 配色不受控。
        self._filter_btns = {}
        for label in ('全部', '已安装', '已卸载', '系统应用'):
            btn = tk.Button(
                filt, text=label, font=(FONT_UI, FS_SM),
                bg=self._t('btn'), fg=self._t('btn_fg'),
                activebackground=self._t('btn_hover'),
                activeforeground=self._t('btn_fg'),
                relief='flat', bd=0, padx=10, pady=3,
                highlightthickness=0, cursor='hand2',
                command=lambda v=label: self._set_filter(v))
            btn.pack(side=tk.LEFT, padx=(8, 0))
            self._filter_btns[label] = btn
        self._filter_value = '全部'

        self.search_var = tk.StringVar()
        self.search_var.trace_add('write', lambda *a: self._apply_filter())
        entry = tk.Entry(filt, textvariable=self.search_var, width=24,
                         font=(FONT_UI, FS_SM), bg=self._t('bg_panel'),
                         fg=self._t('fg'), insertbackground=self._t('fg'),
                         relief='flat', bd=0,
                         highlightthickness=1,
                         highlightbackground=self._t('line'),
                         highlightcolor=self._t('accent'))
        entry.pack(side=tk.RIGHT, ipady=3)

        tk.Label(filt, text="搜索包名", font=(FONT_UI, FS_SM),
                 bg=bg, fg=self._t('fg_dim')).pack(side=tk.RIGHT, padx=(0, 6))

        # ── 应用列表 ─────────────────────────────────────────
        list_wrap = tk.Frame(self.win, bg=bg)
        list_wrap.pack(fill=tk.BOTH, expand=True, padx=12)

        cols = [('pkg', '包名', 290, 'l'),
                ('ver', '版本', 130, 'l'),
                ('kind', '类型', 100, 'l'),
                ('status', '状态', 165, 'l')]
        self.table = FastTable(list_wrap, columns=cols, theme=self.theme,
                                font_family=FONT_MONO, on_select=self._on_select)
        self.table.pack(fill=tk.BOTH, expand=True)

        # ── 选中信息 ─────────────────────────────────────────
        sel = tk.Frame(self.win, bg=panel)
        sel.pack(fill=tk.X, padx=12, pady=(6, 0))
        self.sel_label = tk.Label(
            sel, text="未选中应用", font=(FONT_UI, FS_SM),
            bg=panel, fg=self._t('fg_dim'), anchor=tk.W)
        self.sel_label.pack(fill=tk.X)

        # ── 操作按钮 ─────────────────────────────────────────
        ops = tk.Frame(self.win, bg=bg)
        ops.pack(fill=tk.X, padx=12, pady=(8, 12))

        # ⚠️ 用 ActionDanger.TButton（和主界面面板里的按钮同一套样式）——
        #    Danger.TButton 是给顶栏小控件用的，底色偏淡，在弹窗里不显眼。
        ttk.Button(ops, text="卸载", command=self.on_uninstall,
                   style='ActionDanger.TButton', width=12).pack(side=tk.LEFT)
        ttk.Button(ops, text="恢复安装", command=self.on_restore,
                   style='Action.TButton', width=12).pack(side=tk.LEFT,
                                                         padx=(8, 0))
        ttk.Button(ops, text="修复可见性", command=self.on_fix_visibility,
                   style='Action.TButton', width=12).pack(side=tk.LEFT,
                                                         padx=(8, 0))

        self.hint_label = tk.Label(
            ops, text="", font=(FONT_UI, FS_XS),
            bg=bg, fg=self._t('fg_dim'), anchor=tk.W)
        self.hint_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(12, 0))

        # ⚠️ 必须在**所有控件建好之后**才刷新表格：
        #    _apply_filter 会用 self.table / self.search_var，
        #    提前调会 AttributeError。
        self._set_filter('全部')

    # ------------------------------------------------------------------
    # 数据
    # ------------------------------------------------------------------
    def refresh(self):
        """重新拉取应用列表"""
        self.info_label.configure(text="正在读取应用列表...")
        self.win.update_idletasks()
        try:
            from modules import pkg_manager as PM
            names = PM.list_packages(True, self.target_device)
            states = PM.query_installed_states(names, self.target_device)
        except Exception as e:
            self.info_label.configure(text=f"读取失败: {e}")
            return

        self._rows = []
        for name in names:
            info = states.get(name)
            if info is None:
                info = PM.PackageInfo(name, found=True, installed=True)
            self._rows.append((name, info))

        self._apply_filter()

    def _set_filter(self, value):
        """切换过滤条件（分段按钮）"""
        self._filter_value = value
        for label, btn in self._filter_btns.items():
            if label == value:
                btn.configure(bg=self._t('accent'),
                              fg=self._t('bg_app'))
            else:
                btn.configure(bg=self._t('btn'),
                              fg=self._t('btn_fg'))
        self._apply_filter()

    def _apply_filter(self):
        """按过滤条件刷新表格"""
        mode = self._filter_value
        kw = self.search_var.get().strip().lower()

        rows = []
        for name, info in self._rows:
            if mode == '已安装' and not info.installed:
                continue
            if mode == '已卸载' and info.installed:
                continue
            if mode == '系统应用' and not info.is_system:
                continue
            if kw and kw not in name.lower():
                continue
            # ⚠️ 版本号可能异常长（如 `movin.classicblue`）→
            #    不截断会顶到「类型」列，把整张表搞乱。
            ver = info.version_name or '--'
            if len(ver) > 14:
                ver = ver[:13] + '…'
            rows.append((name, [
                name,
                ver,
                ('系统应用' if info.is_system else '第三方'),
                info.status_text,
            ]))

        self.table.set_rows(rows)

        n_all = len(self._rows)
        n_uninstalled = sum(1 for _n, i in self._rows if not i.installed)
        self.info_label.configure(
            text=f'共 {n_all} 个应用'
                 f'（已卸载(仅用户态) {n_uninstalled} 个）'
                 f' · 当前显示 {len(rows)} 个')
        self._update_buttons()

    def _update_buttons(self):
        """选中项变化时更新提示"""
        if not self._selected_pkg:
            self.sel_label.configure(text="未选中应用")
            self.hint_label.configure(text="")
            return

        info = self._info_of(self._selected_pkg)
        if info is None:
            self.sel_label.configure(text="未选中应用")
            return

        parts = [f"已选中: {info.pkg}"]
        if info.version_name:
            parts.append(f"版本 {info.version_name}")
        if info.code_path:
            parts.append(f"路径 {info.code_path}")
        self.sel_label.configure(text='  |  '.join(parts))

        # 按状态给操作提示
        if not info.installed:
            self.hint_label.configure(
                text="该应用对当前用户未安装 → 可点「恢复安装」或「修复可见性」",
                fg=self._t('warning'))
        elif info.is_system:
            self.hint_label.configure(
                text="系统应用：卸载只对当前用户生效（APK 保留，可恢复）",
                fg=self._t('fg_dim'))
        else:
            self.hint_label.configure(
                text="第三方应用：卸载会真正删除 APK 和数据",
                fg=self._t('fg_dim'))

    def _info_of(self, pkg):
        for name, info in self._rows:
            if name == pkg:
                return info
        return None

    def _on_select(self, key):
        self._selected_pkg = key
        self._update_buttons()

    # ------------------------------------------------------------------
    # 操作
    # ------------------------------------------------------------------
    def _run_action(self, title, func):
        """在后台执行一个包操作，完成后回主线程更新"""
        pkg = self._selected_pkg
        if not pkg:
            messagebox.showinfo("提示", "请先选择一个应用", parent=self.win)
            return

        self.hint_label.configure(text=f"正在{title}...", fg=self._t('fg_dim'))
        self.win.update_idletasks()

        def _work():
            from modules import pkg_manager as PM
            try:
                ok, detail = func(pkg, self.target_device)
            except Exception as e:
                ok, detail = False, f"操作失败: {e}"
            self.app._run_in_ui(lambda: self._on_action_done(title, ok, detail))

        self.app.run_in_background(_work)

    def _on_action_done(self, title, ok, detail):
        self.hint_label.configure(
            text=detail, fg=self._t('fg') if ok else self._t('error'))
        if ok:
            self.refresh()
        else:
            messagebox.showwarning(f"{title}失败", detail, parent=self.win)

    def on_uninstall(self):
        """卸载（自动分派系统/第三方 + 危险包二次确认）"""
        pkg = self._selected_pkg
        if not pkg:
            messagebox.showinfo("提示", "请先选择一个应用", parent=self.win)
            return

        from modules.pkg_manager import is_dangerous_package
        info = self._info_of(pkg)
        is_sys = info.is_system if info else False

        msg = f"确定要卸载这个应用吗？\n\n包名: {pkg}"
        if is_sys:
            msg += ("\n\n这是系统应用：\n"
                    "  · 只对当前用户(user 0)卸载\n"
                    "  · APK 仍保留在系统分区，可随时恢复\n"
                    "  · 不需要 root")
        else:
            msg += ("\n\n这是第三方应用：\n"
                    "  · APK 和应用数据会被**真正删除**\n"
                    "  · 卸载后需要重新安装 APK")

        if is_dangerous_package(pkg):
            msg += ("\n\n⚠️ 高危警告\n"
                    "这是系统核心组件，卸载后可能导致：\n"
                    "  · 桌面无法进入 / 状态栏消失\n"
                    "  · 无法安装其他应用 / 输入法不可用\n"
                    "  · 设备需要恢复出厂设置才能修复\n\n确定继续吗？")
            ok = messagebox.askyesno("⚠️ 确认卸载（高危）", msg,
                                      icon="warning", parent=self.win)
        else:
            ok = messagebox.askyesno("确认卸载", msg, icon="warning",
                                      parent=self.win)

        if not ok:
            return

        from modules import pkg_manager as PM
        self._run_action("卸载", PM.uninstall_package)

    def on_restore(self):
        """恢复安装（install-existing）"""
        from modules import pkg_manager as PM
        self._run_action("恢复", PM.install_existing)

    def on_fix_visibility(self):
        """修复可见性（治「装成功但不出现」）"""
        from modules import pkg_manager as PM
        self._run_action("修复", PM.fix_user0_visibility)
