"""存储目录下拉浮层（v5.4.22）

**为什么不用 tk.Menu**：
   实测（Windows）`tk.Menu.tk_popup()` / `post()` 都会进入 **嵌套 grab 循环**，
   最小复现里 `tk_popup` 阻塞了 **47 秒**才返回（连 `unpost()` 都不解除 grab，
   必须 `grab_release()`）。在无头/自动化环境里更会直接超时。
   → 用 tk.Menu 有「点开菜单后界面卡住」的风险，**不能用在按钮回调里**。

   ✅ 本模块改用**内嵌浮层**（Frame + place），
      与 `gui/device_picker.py` 同一套思路，不依赖任何 grab。

**关键约束（都来自 device_picker 的实测教训）**：
   ① 宿主必须是 `app.root`（主窗口本身）：
      root_frame 内部用 grid 管理列，grid 与 place 混用 → 坐标打架（实测偏 50px）。
   ② 坐标要**逐级累加 winfo_x()/winfo_y()**：
      锚点按钮在顶栏（bar）里，bar 在 root_frame 里（grid），
      root_frame 在 root 里（pack）→ 逐级相加才是相对 root 客户区的位置。
      ⚠️ `winfo_rootx()` 差值是错的（屏幕坐标 vs 客户区坐标，差一个边框宽度）。
   ③ **只在打开时定位一次**：内嵌浮层跟着主窗口自动移动，
      移动时重算会取到「还没移动到位」的中间态 → 放偏。
   ④ 纯 Canvas 绘制列表：改 item 比重建控件快，且不受 ttk 样式影响。

**不在本模块里放 Unicode 图标**：雅黑缺字形会渲染成方框（⌄ 实测是方框）。
"""
import tkinter as tk

# 浮层尺寸
POPUP_WIDTH = 232
ROW_HEIGHT = 32
HEADER_HEIGHT = 38
PADDING = 6


class FolderMenu:
    """存储目录快捷入口浮层

    Usage:
        fm = FolderMenu(app, theme, anchor_button, app.root)
        fm.toggle()          # 切换显示
    """

    def __init__(self, app, theme, anchor, host):
        self.app = app
        self.theme = theme
        self.anchor = anchor
        self.host = host            # 必须是 app.root
        self.win = None
        self.canvas = None
        self._rows = []             # [(标签, 子目录, y0, y1)]
        self._bg = theme.color('bg_elev')
        self._fg = theme.color('fg')
        self._dim = theme.color('fg_dim')
        self._accent = theme.color('accent')
        self._hover = theme.color('bg_hover')
        self._line = theme.color('line')
        self._open = False
        # ⚠️ **创建时就填充列表**：菜单项不应依赖「是否显示过」。
        #    否则浮层还没打开时去查 _rows 会拿到空列表。
        self._refresh_items()

    # ------------------------------------------------------------------
    # 显示 / 隐藏
    # ------------------------------------------------------------------
    def is_open(self) -> bool:
        return self._open

    def toggle(self):
        if self._open:
            self.hide()
        else:
            self.show()

    def show(self):
        """显示浮层（定位一次 → 绘制 → 置顶）"""
        if self.win is None or not self.win.winfo_exists():
            self._build()
        self._refresh_items()
        self._place()
        self.win.place(x=self._x, y=self._y,
                       width=POPUP_WIDTH, height=self._height)
        self.win.lift()
        self._open = True
        self._render()

    def hide(self):
        if self.win is not None and self.win.winfo_exists():
            try:
                self.win.place_forget()
            except Exception:
                pass
        self._open = False

    # ------------------------------------------------------------------
    # 构建
    # ------------------------------------------------------------------
    def _build(self):
        """创建浮层（**只建一次**，后续只改 Canvas item）"""
        self.win = tk.Frame(self.host, bg=self._bg,
                            highlightthickness=1,
                            highlightbackground=self._line)
        self.canvas = tk.Canvas(self.win, bg=self._bg,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        # 点击画布空白处关闭
        self.canvas.bind('<Button-1>', self._on_canvas_click)
        # 悬停高亮（让用户知道哪一行会响应点击）
        self.canvas.bind('<Motion>', self._on_motion)
        self.canvas.bind('<Leave>', self._on_leave)
        # 窗口失去焦点也关闭（点别处时浮层不至于赖着不走）
        try:
            self.host.bind('<Button-1>', self._on_host_click, add='+')
        except Exception:
            pass

    def _refresh_items(self):
        """重建菜单项列表（含文件数）"""
        items = list(self.app.DATA_FOLDER_ITEMS)
        self._rows = []
        y = HEADER_HEIGHT
        for label, sub, ext in items:
            n = self.app._count_data_folder_files(sub, ext)
            self._rows.append((label, sub, y, y + ROW_HEIGHT))
            y += ROW_HEIGHT
        # 分隔线 + 存储根目录
        self._sep_y = y
        y += 9
        self._rows.append(("存储根目录", "", y, y + ROW_HEIGHT))
        y += ROW_HEIGHT
        self._height = y + PADDING

    # ------------------------------------------------------------------
    # 定位
    # ------------------------------------------------------------------
    def _offset_in_host(self, widget):
        """逐级累加 winfo_x()/winfo_y() → 相对 host 客户区的坐标

        ⚠️ **上溯父容器要用 `w.master`**（Tkinter 内置属性，直接给控件对象）：
           - `winfo_master()` 在 Python 侧**不存在**（AttributeError）
           - `winfo_parent()` 返回的是**字符串路径名**，不是控件对象
             → 对它调 winfo_x() 会报 "'str' object has no attribute 'winfo_x'"
           ✅ `w.master` 才是控件对象（与 device_picker 的实现一致）。
        """
        x = y = 0
        w = widget
        try:
            while w is not None and w is not self.host:
                x += w.winfo_x()
                y += w.winfo_y()
                w = w.master
        except Exception:
            pass
        return x, y

    def _place(self):
        """定位浮层到锚点按钮下方（**只算一次**）"""
        try:
            self.host.update_idletasks()
            self.anchor.update_idletasks()
            ax, ay = self._offset_in_host(self.anchor)
            ah = self.anchor.winfo_height()
            host_w = self.host.winfo_width()
            host_h = self.host.winfo_height()

            width = POPUP_WIDTH
            # 右对齐到按钮右边缘（按钮在顶栏最右，右对齐才不越界）
            x = ax + self.anchor.winfo_width() - width
            if x + width > host_w - 4:
                x = host_w - width - 4
            x = max(4, x)

            y = ay + ah + 2
            # 下方空间不够 → 往上弹
            if y + self._height > host_h - 4:
                y = max(4, ay - self._height - 2)

            self._x, self._y = x, y
        except Exception:
            self._x, self._y = 4, 4

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------
    def _render(self):
        """用 Canvas 画出列表（**改 item，不重建控件**）"""
        c = self.canvas
        c.delete('all')
        w = POPUP_WIDTH

        # 标题栏
        c.create_text(14, HEADER_HEIGHT // 2, anchor=tk.W,
                      text="存储目录", fill=self._dim,
                      font=('微软雅黑 UI', 9))
        # 标题与列表之间的分隔线（视觉分组）
        c.create_line(10, HEADER_HEIGHT - 1, w - 10, HEADER_HEIGHT - 1,
                      fill=self._line)

        # 每一行
        for label, sub, y0, y1 in self._rows:
            # 文件数
            try:
                n = self.app._count_data_folder_files(
                    sub, dict((l, e) for l, s, e in self.app.DATA_FOLDER_ITEMS).get(label))
            except Exception:
                n = 0
            if label == "存储根目录":
                count_txt = ""
            else:
                count_txt = f"({n})"

            c.create_text(14, (y0 + y1) // 2, anchor=tk.W,
                          text=label, fill=self._fg,
                          font=('微软雅黑 UI', 9))
            if count_txt:
                c.create_text(w - 14, (y0 + y1) // 2, anchor=tk.E,
                              text=count_txt, fill=self._dim,
                              font=('微软雅黑 UI', 9))

        # 分隔线
        c.create_line(10, self._sep_y + 4, w - 10, self._sep_y + 4,
                      fill=self._line)

    # ------------------------------------------------------------------
    # 悬停高亮
    # ------------------------------------------------------------------
    def _row_at(self, y):
        """y 坐标落在哪一行上（没有则 None）"""
        for label, sub, y0, y1 in self._rows:
            if y0 <= y < y1:
                return (label, sub, y0, y1)
        return None

    def _on_motion(self, event):
        """鼠标移动 → 高亮所在行"""
        row = self._row_at(event.y)
        new_idx = None
        if row:
            for i, r in enumerate(self._rows):
                if r[0] == row[0]:
                    new_idx = i
                    break
        if new_idx == getattr(self, '_hover_idx', None):
            return
        self._hover_idx = new_idx
        self._paint_hover()

    def _paint_hover(self):
        """重画悬停底色（只改这一个 item，不重建整张画布）"""
        c = self.canvas
        tag = 'hover_bg'
        c.delete(tag)
        idx = getattr(self, '_hover_idx', None)
        if idx is None:
            return
        label, sub, y0, y1 = self._rows[idx]
        # ⚠️ 用 **bg_hover**（比 bg_elev 更亮的悬停专用色），
        #    不用 accent（主色）—— 主色当底色会压掉行文字的对比度。
        c.create_rectangle(4, y0 + 1, POPUP_WIDTH - 4, y1 - 1,
                           fill=self._hover, outline='',
                           tags=(tag,))
        # ⚠️ **高亮矩形必须画在文字下面**：
        #    Canvas item 后创建的在上层 → 矩形会盖住行文字。
        #    lower() 把这一项移到所有 item 之下。
        c.tag_lower(tag)

    def _on_leave(self, event=None):
        """鼠标移出 → 清除高亮"""
        if getattr(self, '_hover_idx', None) is not None:
            self._hover_idx = None
            self._paint_hover()

    # ------------------------------------------------------------------
    # 交互
    # ------------------------------------------------------------------
    def _on_canvas_click(self, event):
        """点击某一行 → 打开对应目录"""
        y = event.y
        for label, sub, y0, y1 in self._rows:
            if y0 <= y < y1:
                self.hide()
                self.app.open_data_folder(sub, label)
                return
        # 点空白 → 关闭
        self.hide()

    def _on_host_click(self, event):
        """点击浮层外部 → 关闭"""
        if not self._open:
            return
        try:
            w = event.widget
            if self.win is not None and w is not self.win:
                # 是本浮层内部的子控件？
                anc = w
                inside = False
                while anc is not None:
                    if anc is self.win:
                        inside = True
                        break
                    # ⚠️ Python 侧只有 master 属性能拿到控件对象
                    anc = getattr(anc, 'master', None)
                if not inside:
                    self.hide()
        except Exception:
            pass
