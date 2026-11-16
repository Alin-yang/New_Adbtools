"""日志实时关键字筛选（v5.4.14）

⚠️ **要解决的问题**：
用户要在终端里实时看 logcat 流，并按关键字实时高亮。

现有能力的局限（v5.4.8 做的）：
- 搜索是 `text.search()` 找命中 → `tag_add` 高亮 → `see()` 跳转，
  **必须按回车才触发**，**新进来的日志不参与高亮**
- logcat 只写磁盘文件，**不流入终端**

⚠️ **本模块的核心设计**：

**① 用 insert 拦截器，不改 29 处调用点**
   app.py 里有 29 处直接 `status_text.insert(...)`。
   全部改成新入口风险太大（改漏一处就漏日志），
   所以改成**包装 status_text.insert**：
   所有写入自动经过统一处理 → 不会漏。

**② 增量高亮**
   Tk 的 Text 标签是**绑定在文本位置上的**，插入新文本不会破坏已有标签。
   所以：
   - 关键字变化 → 清掉旧标签 + 全量重扫
   - 新内容进来 → **只扫新增的那一段**（增量）
   → logcat 高速输出时也不会因为反复全量扫描而卡顿

**③ 高亮而非隐藏**
   用户明确要「高亮」（不是过滤掉不匹配的行）——
   这样上下文还在，能看清错误前后发生了什么。
"""

import tkinter as tk
from typing import Callable, List, Optional, Tuple


class LogHighlighter:
    """终端日志的关键字实时高亮器

    用法：
        hl = LogHighlighter(text_widget, theme)
        hl.install()                     # 装 insert 拦截器
        hl.set_keyword('Exception')      # 设置关键字 → 全量重扫
        hl.uninstall()                   # 还原

    Attributes:
        text: 被包装的 tk.Text
        keyword: 当前关键字（空 = 不高亮）
        hits: 命中位置列表 [(start, end), ...]
        hit_index: 当前命中的下标（▼▲ 跳转用）
    """

    def __init__(self, text_widget, theme=None):
        self.text = text_widget
        self.theme = theme
        self.keyword = ''
        self.hits: List[Tuple[str, str]] = []
        self.hit_index = 0
        self._orig_insert = None
        self._installed = False
        # ⚠️ v5.4.14：实时高亮总开关（关掉 = 只保留手动查找）
        self.enabled = True
        # 回调：命中数变化时通知外部更新 UI
        self.on_hits_changed: Optional[Callable[[int], None]] = None
        # ★ 上次扫描到的位置（全量重扫后更新，增量时用它定位新增段）
        self._scanned_to = '1.0'

    # ------------------------------------------------------------------
    # 安装 / 卸载拦截器
    # ------------------------------------------------------------------
    def install(self):
        """包装 status_text.insert，让所有写入自动经过高亮处理"""
        if self._installed:
            return
        self._orig_insert = self.text.insert
        orig = self._orig_insert

        def _insert(index, chars='', *args, **kwargs):
            """拦截版 insert —— 写完立刻对新增内容做高亮"""
            orig(index, chars, *args, **kwargs)
            # ⚠️ 只有追加到末尾才需要增量处理
            #    （其它位置的插入极少发生，保守起见走全量）
            try:
                if index in (tk.END, 'end'):
                    self._highlight_new(chars)
                else:
                    self.rescan()
            except Exception:
                # 高亮失败绝不能影响日志写入
                pass

        self.text.insert = _insert
        self._installed = True

    def uninstall(self):
        """还原 insert"""
        if not self._installed:
            return
        try:
            self.text.insert = self._orig_insert
        except Exception:
            pass
        self._installed = False

    # ------------------------------------------------------------------
    # 关键字
    # ------------------------------------------------------------------
    def set_keyword(self, keyword: str):
        """设置关键字（全量重扫）

        ⚠️ enabled=False（用户关了「实时高亮」）→ 只记关键字，
           不做扫描（保持终端干净，等用户按回车手动触发）。
        """
        kw = (keyword or '').strip()
        self.keyword = kw
        if not kw:
            self.clear_highlights()
            return
        if not self.enabled:
            # 关闭状态 → 清掉旧高亮，等手动触发
            try:
                self.text.tag_remove('search_hit', '1.0', tk.END)
                self.text.tag_remove('search_hit_current', '1.0', tk.END)
            except Exception:
                pass
            self.hits = []
            self._scanned_to = '1.0'
            return
        self.rescan()

    def clear_highlights(self):
        """清掉所有高亮（关键字为空时）"""
        try:
            self.text.tag_remove('search_hit', '1.0', tk.END)
            self.text.tag_remove('search_hit_current', '1.0', tk.END)
        except Exception:
            pass
        self.hits = []
        self.hit_index = 0
        self._scanned_to = '1.0'
        self._notify(0)

    def rescan(self):
        """全量重扫（关键字变化时用）"""
        self.keyword = (self.keyword or '').strip()
        if not self.keyword or not self.enabled:
            self.clear_highlights()
            return
        try:
            self.text.tag_remove('search_hit', '1.0', tk.END)
            self.text.tag_remove('search_hit_current', '1.0', tk.END)
        except Exception:
            pass
        self.hits = []
        self._scanned_to = '1.0'
        # ⚠️ 结束位置取**实际位置**（不是字面量 'end-1c'）
        try:
            _end = self.text.index('end-1c')
        except Exception:
            _end = 'end-1c'
        self._highlight_range('1.0', _end)

    # ------------------------------------------------------------------
    # 增量高亮
    # ------------------------------------------------------------------
    def _highlight_new(self, chars: str):
        """对**新写入**的内容做高亮（增量）

        ⚠️ Tk 的 Text 标签绑定在文本位置上 → 插入新文本不影响已有标签，
           所以只要扫「新增的那一段」就行。
        """
        if not self.keyword or not self.enabled:
            return
        # ⚠️ **必须用 `end-1c` 拿真实位置**：
        #    `index('end')` 返回字符串 'end'（不是行号格式），
        #    后面 compare/index 全会报错；
        #    `index('endc')` 是非法索引（TclError: bad text index "endc"）。
        try:
            start = self.text.index('end-1c')
        except Exception:
            return
        begin = self._scanned_to
        try:
            if self.text.compare(begin, '>=', start):
                begin = '1.0'
        except Exception:
            begin = '1.0'
        self._highlight_range(begin, start)

    def _highlight_range(self, begin: str, end: str):
        """在 [begin, end) 区间里找关键字并打标签

        ⚠️ **begin 直接用扫描位置，不要退到 linestart**：
           退到行首会**重复扫描上一行** → 命中数翻倍
           （实测：应为 2 处，实际 3 处）。
           跨行匹配的情况：关键字本身不含换行（日志关键字不会），
           所以不需要退到行首。
        """
        kw = self.keyword
        if not kw:
            return
        text = self.text
        try:
            pos = begin
            while True:
                pos = text.search(kw, pos, stopindex=end, nocase=True)
                if not pos:
                    break
                try:
                    if text.compare(pos, '>=', end):
                        break
                except Exception:
                    break
                epos = f'{pos}+{len(kw)}c'
                text.tag_add('search_hit', pos, epos)
                self.hits.append((pos, epos))
                pos = epos
                # ⚠️ 命中数上限：logcat 高速流时同一关键字可能命中上万次
                #    （实测 5263 处 / 8 秒）→ hits 列表无限增长会吃内存。
                #    超限后停止记录（但标签还在，不影响显示效果）。
                if len(self.hits) > 5000:
                    break
        except Exception:
            pass
        # 更新扫描位置
        # ⚠️⚠️ **必须存「实际位置」，不能存字面量 'end-1c'**：
        #    'end-1c' 是 Tk 的**特殊标记**，不是固定位置 ——
        #    每次访问都指向**当前**末尾。
        #    存字面量 → 下次增量时 begin 还是当前末尾
        #    → compare 判定 begin >= start → 退回 '1.0' **全量重扫**
        #    → 命中数翻倍（实测 2 处变 3 处）。
        try:
            self._scanned_to = text.index('end-1c')
        except Exception:
            pass
        self._notify(len(self.hits))

    def _notify(self, count: int):
        if self.on_hits_changed:
            try:
                self.on_hits_changed(count)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # 命中跳转（▼▲ 按钮）
    # ------------------------------------------------------------------
    def goto_hit(self, delta: int = 1):
        """跳到下一个/上一个命中

        Args:
            delta: +1 下一个，-1 上一个
        """
        if not self.hits:
            self.rescan()
            if not self.hits:
                return None
        try:
            self.text.tag_remove('search_hit_current', '1.0', tk.END)
            self.hit_index = (self.hit_index + delta) % len(self.hits)
            pos, end = self.hits[self.hit_index]
            self.text.tag_add('search_hit_current', pos, end)
            self.text.see(pos)
            return self.hit_index
        except Exception:
            return None

    def current_hit_text(self) -> str:
        """当前命中的位置描述（如 3/12）"""
        if not self.hits:
            return ''
        return f'{self.hit_index + 1}/{len(self.hits)}'
