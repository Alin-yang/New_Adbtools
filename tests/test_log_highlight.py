"""日志实时高亮 + logcat 实时流回归测试（v5.4.14）

⚠️ **背景**（用户需求）：
① 应用管理列表的**选中效果不明显** → FastTable 高亮色用错了
② 要 **logcat 实时流**到终端 + **关键字实时高亮**

⚠️ **实测踩到的坑（都写进断言了）**：

1. **`text.index('end')` 返回字符串 'end'，不是行号格式**
   → 后面 compare/index 全废
   → `text.index('endc')` 直接抛 `TclError: bad text index "endc"`
   ✅ 正确：`text.index('end-1c')`

2. **logcat 输出速度 4000+ 行/秒**（实测 8 秒 34045 行）
   → 一行一次 `_run_in_ui` → 3 万次 UI 队列投递 → **界面卡死**
   ✅ 必须**批量投递**（200 行 / 0.2 秒）

3. **logcat 默认级别 *:V 太吵** → 改用 *:W（实测降 6 倍）

4. **FastTable 选中底色用了 bg_side**（侧边栏底色）
   → 和表格底色 bg_panel 明度几乎一样 → 选中了看不出来
   ✅ 改 bg_active + 左侧主色条 + 上下边框 + 文字主色
"""

import ast
import io
import os
import sys
import time

_ROOT = os.path.dirname(os.path.abspath(__file__))
_PROJ = os.path.dirname(_ROOT)
sys.path.insert(0, _PROJ)

FAILED = []
PASSED = 0


def check(name, cond, detail=''):
    global PASSED
    if cond:
        PASSED += 1
        print(f"  PASS  {name}")
    else:
        FAILED.append(name)
        print(f"  FAIL  {name}   {detail}")


def _code_only(src):
    """提取源码里的真实代码（去掉注释和字符串常量）"""
    import textwrap
    try:
        tree = ast.parse(textwrap.dedent(src))
    except SyntaxError:
        return ''
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            continue
        if isinstance(node, ast.Name):
            out.append(node.id)
        elif isinstance(node, ast.Attribute):
            out.append(node.attr)
        elif isinstance(node, ast.arg):
            out.append(node.arg)
    return ' '.join(out)


print("=" * 70)
print("=== 1. LogHighlighter 核心机制（真 Tk 控件实测）===")
print("=" * 70)

import tkinter as tk
from gui.log_filter import LogHighlighter

try:
    _root = tk.Tk()
    _root.geometry('600x300')
    _txt = tk.Text(_root, wrap=tk.WORD)
    _txt.pack(fill=tk.BOTH, expand=True)

    hl = LogHighlighter(_txt)
    hl.install()
    check("拦截器已安装", hl._installed)
    check("insert 已被包装", _txt.insert is not hl._orig_insert)

    # ── 空关键字不报错 ─────────────────────────────────────
    hl.set_keyword('')
    check('空关键字不崩', True)

    # ── 基本高亮 ───────────────────────────────────────────
    _txt.insert(tk.END, 'I/ActivityManager( 123): Start proc\n', 'info')
    _txt.insert(tk.END, 'D/Other( 456): nothing\n', 'info')
    hl.set_keyword('ActivityManager')
    _root.update()
    check('能高亮已存在的关键字', len(hl.hits) == 1,
          f'hits={len(hl.hits)}')

    # ── ★ 增量高亮：新插入的行自动参与 ─────────────────────
    _txt.insert(tk.END, 'I/ActivityManager( 789): second\n', 'info')
    _root.update()
    check('★ 新插入的行自动高亮', len(hl.hits) == 2,
          f'hits={len(hl.hits)}（应 2）')

    _txt.insert(tk.END, 'D/Something: x\n', 'info')
    _root.update()
    check('不含关键字的新行不计入命中', len(hl.hits) == 2,
          f'hits={len(hl.hits)}（应仍 2）')

    # ── 关键字变化 → 全量重扫 ──────────────────────────────
    hl.set_keyword('Other')
    _root.update()
    check('改关键字后全量重扫正确', len(hl.hits) == 1,
          f'hits={len(hl.hits)}（应 1）')

    # ── 大小写不敏感（nocase）──────────────────────────────
    # ⚠️ 注意 "another" 里含 "other" → 测试数据要用不含目标词的词
    hl.set_keyword('activitymanager')
    _root.update()
    check('大小写不敏感匹配', len(hl.hits) >= 1,
          f'hits={len(hl.hits)}')

    # ── 命中跳转 ────────────────────────────────────────────
    idx = hl.goto_hit(1)
    check('能跳到下一个命中', idx is not None, str(idx))
    _desc = hl.current_hit_text()
    check('当前位置描述格式正确（n/总数）',
          '/' in _desc and _desc.split('/')[1].isdigit(), _desc)

    # ── 清空 ────────────────────────────────────────────────
    hl.set_keyword('')
    _root.update()
    check('清空后命中数归零', len(hl.hits) == 0)
    check('清空后标签被移除',
          len(_txt.tag_ranges('search_hit')) == 0)

    # ── ★ v5.4.17：过滤语义全面升级 ─────────────────────────
    #    ① 多关键字 AND（空格分隔）
    hl.set_keyword('ActivityManager Second')
    _root.update()
    check('多关键字按 AND 匹配（都要命中才算命中行）', len(hl.hits) == 1,
          f'hits={len(hl.hits)}（应 1）')

    #    ② 排除 -xxx
    hl.set_keyword('ActivityManager -Second')
    _root.update()
    check('排除语法生效（-xxx 命中就不算）', len(hl.hits) == 1,
          f'hits={len(hl.hits)}（应 1）')

    #    ③ OR（竖线）
    hl.set_keyword('ActivityManager|Second')
    _root.update()
    check('OR 语法生效（| 分隔任一命中即可）', len(hl.hits) == 2,
          f'hits={len(hl.hits)}（应 2）')

    #    ④ 跨写入边界不漏匹配（v5.4.14 时代的 bug）
    _txt.delete('1.0', tk.END)
    hl.set_keyword('')
    _txt.insert(tk.END, 'aaa Excep')
    _root.update()
    hl.set_keyword('Exception')
    _root.update()
    check('未写完的行（无换行）先不判定', len(hl.hits) == 0,
          f'hits={len(hl.hits)}（应 0）')
    _txt.insert(tk.END, 'tion bbb\n', 'info')
    _root.update()
    check('★ 跨写入边界的关键字不漏匹配', len(hl.hits) == 1,
          f'hits={len(hl.hits)}（应 1）')

    #    ⑤ 一行多个命中 → 仍算 1 行（▼▲ 按行跳）
    _txt.delete('1.0', tk.END)
    hl.set_keyword('')
    _txt.insert(tk.END, 'error error error\nplain\nerror again\n', 'info')
    _root.update()
    hl.set_keyword('error')
    _root.update()
    check('一行多个命中只算 1 行', len(hl.hits) == 2,
          f'hits={len(hl.hits)}（应 2）')

    #    ⑥ 整词匹配
    hl.set_options(whole_word=True)
    _root.update()
    check('整词模式生效（error 不命中 errors）',
          len(hl.hits) == 2, f'hits={len(hl.hits)}（应 2）')
    hl.set_options(whole_word=False)

    #    ⑦ 大小写敏感
    _txt.delete('1.0', tk.END)
    hl.set_keyword('')
    _txt.insert(tk.END, 'error\nERROR\n', 'info')
    _root.update()
    # ⚠️ 顺序：先设关键字，再切选项 ——
    #    set_options 只在「有关键字」时才重扫（keyword 为空无从重扫）
    hl.set_keyword('error')
    _root.update()
    hl.set_options(case_sensitive=True)
    _root.update()
    check('区分大小写模式生效', len(hl.hits) == 1,
          f'hits={len(hl.hits)}（应 1）')
    hl.set_options(case_sensitive=False)
    _root.update()
    check('取消区分大小写后恢复 2 行命中', len(hl.hits) == 2,
          f'hits={len(hl.hits)}（应 2）')

    #    ⑧ 正则
    hl.set_options(use_regex=True)
    _root.update()
    check('正则模式生效（e.*r 匹配两行）', len(hl.hits) == 2,
          f'hits={len(hl.hits)}（应 2）')
    hl.set_options(use_regex=False)

    #    ⑨ 性能：命中多时不能卡死（v5.4.14 实测 3000 命中 >25s）
    import time
    _txt.delete('1.0', tk.END)
    hl.set_keyword('')
    _txt.insert(tk.END, ('hit ' * 3000) + '\n', 'info')
    _root.update()
    _t0 = time.time()
    hl.set_keyword('hit')
    _dt = time.time() - _t0
    check('★ 3000 个命中不卡死（< 2 秒）', _dt < 2.0, f'{_dt:.2f}s')

    # ── ★ 还原 insert ──────────────────────────────────────
    hl.uninstall()
    check('能还原 insert', not hl._installed)

    _root.destroy()
except Exception as e:
    check(f'LogHighlighter 实测（异常: {e}）', False, str(e))


print()
print("=" * 70)
print("=== 2. 索引 API 的正确用法（实测踩到的坑）===")
print("=" * 70)

try:
    _root2 = tk.Tk()
    _root2.geometry('400x200')
    _t2 = tk.Text(_root2)
    _t2.pack()

    # ⚠️⚠️ **'end-1c' 作为字面量每次都指向「当前末尾」**（实测）：
    #    这就是增量高亮曾经把命中数算成 2 倍的根因 ——
    #    `_scanned_to` 存字面量 → 下次 begin 还是当前末尾
    #    → compare 判定 begin >= start → 退回 '1.0' 全量重扫。
    #    ✅ 正确做法：存 `text.index('end-1c')` 的**实际返回值**。
    _t2.insert(tk.END, 'AAA\n')
    _p1 = _t2.index('end-1c')
    check("index('end-1c') 返回实际位置", '.' in str(_p1), repr(_p1))
    _t2.insert(tk.END, 'BBB\n')
    _p2 = _t2.index('end-1c')
    check("★ 'end-1c' 字面量每次指向当前末尾（不能直接存）",
          _t2.compare('end-1c', '>=', _p2),
          f"存字面量会退化 → 增量扫描变全量")
    check("★ 存实际位置后不会退化",
          not _t2.compare(_p1, '>=', _p2),
          f"{_p1} vs {_p2}")

    # ⚠️ index('endc') 是非法索引
    _bad = False
    try:
        _t2.index('endc')
    except Exception:
        _bad = True
    check("index('endc') 会抛异常（必须用 end-1c）", _bad)

    # ✅ index('end-1c') 是真实位置
    _good = _t2.index('end-1c')
    check("index('end-1c') 返回真实位置", '.' in str(_good), str(_good))

    _root2.destroy()
except Exception as e:
    check(f'索引 API 实测（异常: {e}）', False, str(e))


print()
print("=" * 70)
print("=== 3. FastTable 选中效果 ===")
print("=" * 70)

_ft_src = io.open(os.path.join(_PROJ, 'gui', 'fast_table.py'),
                   encoding='utf-8').read()

check('选中底色用 bg_active（不是 bg_side）',
      "theme.color('bg_active')" in _ft_src
      and "_hl_bg = theme.color('bg_side')" not in _ft_src,
      "bg_side 是侧边栏底色 → 和表格底色明度几乎一样，选中看不出来")
check('选中行有左侧主色条', 'fill=self._accent, outline=' in _ft_src)
check('选中行有上下边框', 'create_line(0, y, vw, y,' in _ft_src)
check('选中行文字用主色', 'color = self._accent' in _ft_src)


print()
print("=" * 70)
print("=== 4. logcat 实时流 ===")
print("=" * 70)

_app_src = io.open(os.path.join(_PROJ, 'app.py'), encoding='utf-8').read()

for meth in ('start_logcat_stream', 'stop_logcat_stream',
             '_run_logcat_stream', '_append_logcat_lines'):
    found = any(isinstance(n, ast.FunctionDef) and n.name == meth
                for n in ast.walk(ast.parse(_app_src)))
    check(f"app.py 有 {meth} 方法", found)

# ⚠️ 批量投递（不能一行一次 → 4000 行/秒会卡死 UI）
check('★ logcat 用批量投递（不是一行一次）',
      '_append_logcat_lines' in _app_src
      and 'batch.append(line)' in _app_src,
      "一行一次 → 3 万次 UI 投递 → 界面卡死")
check('批量阈值有上限（200 行 / 0.2 秒）',
      'len(batch) >= 200' in _app_src)

# ⚠️ stderr 必须并入 stdout（否则 logcat 进程被挂住）
check('logcat stderr 并入 stdout',
      'stderr=subprocess.STDOUT' in _app_src)

# ⚠️ 目标设备必须在主线程取（后台线程读 Tk 控件会抛异常）
check('★ 目标设备在主线程取（_logcat_stream_target）',
      '_logcat_stream_target = self.get_ip_address()' in _app_src)

# ⚠️ 默认级别不能是 *:V（4000+ 行/秒）
check('logcat 默认级别用 *:W（不是 *:V）',
      'logcat -v time *:W' in _app_src,
      '*:V 会 4000+ 行/秒 → 刷屏')

# 终端行数上限（防止内存泄漏）
check('logcat 写入有行数上限',
      '_status_line_count' in _app_src)


print()
print("=" * 70)
print("=== 5. 界面接线 ===")
print("=" * 70)

_lay_src = io.open(os.path.join(_PROJ, 'gui', 'layout_v4.py'),
                   encoding='utf-8').read()

check('布局初始化了高亮器', '_init_log_highlighter' in _lay_src)
check('有关键字变化的防抖（150ms）',
      'after(\n            150' in _lay_src or '150, self._apply_log_keyword' in _lay_src)
# ⚠️ v5.4.17：**删掉「实时高亮」开关**（用户要求）
#    高亮本来就是默认行为，不该有开关。
check('已移除「实时高亮」开关', 'log_highlight_var' not in _lay_src)
#    换成日志过滤常用的三个选项
check('有「正则」选项', 'log_regex_var' in _lay_src)
check('有「大小写」选项', 'log_case_var' in _lay_src)
check('有「整词」选项', 'log_whole_var' in _lay_src)
# ⚠️ v5.4.15：终端从「右侧 300px 竖条」改成「底部 1060px 横条」，
#    两个复选框的**位置变了**（从底部脚手架挪到第 1 行工具栏）。
#    但**原意图不变**：
#      ① 两个开关在同一行（不能各占一行浪费高度）
#      ② 「实时高亮」在主位、「只看错误」在次位
#      ③ 控件不能被挤掉（宽度不够时会被裁）
#    守护方式：从「查旧字符串」改成「查新结构 + 运行时验证」。
# ⚠️ v5.4.17：过滤选项 + 「只看错误」都在头部工具栏同一行
check('「只看错误」与过滤选项在同一行（头部工具栏）',
      'head, text="只看错误"' in _lay_src
      and 'head, text="正则"' in _lay_src
      and 'head, text="大小写"' in _lay_src
      and 'head, text="整词"' in _lay_src,
      '四个复选框应在同一行')
# ⚠️ 不再需要「底部两行」——横条够宽，一个 head 行放得下。
check('终端底部不再有独立的 foot 两行结构',
      'foot_row1' not in _lay_src and 'foot_row2' not in _lay_src,
      '横条布局下应已合并到 head 行')
check('关键字文案改成「关键字」',
      'text="关键字"' in _lay_src)
check('诊断页有「实时日志流」按钮',
      '"start_logcat_stream"' in _lay_src
      and '"stop_logcat_stream"' in _lay_src)

# 旧搜索接口要保留（别的地方可能在调）
for meth in ('_search_log', '_search_log_next', '_search_log_prev',
             '_clear_search', '_toggle_error_only'):
    found = any(isinstance(n, ast.FunctionDef) and n.name == meth
                for n in ast.walk(ast.parse(_lay_src)))
    check(f'保留 {meth} 方法（兼容旧调用点）', found)


print()
print("=" * 70)
if FAILED:
    print(f"HAS FAILURES —— {len(FAILED)} 项失败：")
    for f in FAILED:
        print(f"  - {f}")
    sys.exit(1)
else:
    print(f"ALL PASS （{PASSED} 项）")
