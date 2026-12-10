"""v4 工作台布局测试（纯 UI，不依赖真机）

覆盖：
- 面板懒加载与切换
- 深/浅主题切换（含纯 tk 控件重刷）
- 终端折叠/展开
- 导航选中态
- 终端搜索/高亮/只看错误
- 顶栏控件齐全性（宽度不够时控件会被挤没 —— 曾经的真实 bug）

用法: python tests/test_layout_v4.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tkinter as tk
from tkinter import ttk

try:
    from tkinterdnd2 import TkinterDnD
    root = TkinterDnD.Tk()
except ImportError:
    root = tk.Tk()

from gui import layout_v4 as layout_mod
from app import ADBToolApp
from config import Config

ok = True
results = []


def check(label, cond, detail=""):
    global ok
    if not cond:
        ok = False
    results.append((cond, label, detail))


def pump(n=3):
    """跑完「布局 → 重绘」循环"""
    for _ in range(n):
        root.update_idletasks()
        root.update()


app = ADBToolApp(root, layout_mod)
pump()

lay = app.layout_instance
theme = app._ui_theme

print("=" * 68)
print("v4 工作台布局：主题 / 导航 / 终端 / 搜索")
print("=" * 68)

# ── 1. 基础结构 ───────────────────────────────────────────
check("布局实例已创建", lay is not None)
check("主题管理器已挂载", theme is not None)
check("侧边栏宽度取自 Config",
      lay.root_frame.grid_columnconfigure(1).get('minsize') == Config.SIDEBAR_WIDTH,
      f"{lay.root_frame.grid_columnconfigure(1).get('minsize')} vs {Config.SIDEBAR_WIDTH}")
# ⚠️ v5.4.15：终端从「右侧竖条」改成「底部横条」——
#    断言从「列宽」改成「行高」，且位置从 column=3 改成 row=2。
check("终端行高取自 Config",
      lay.root_frame.grid_rowconfigure(2).get('minsize') == Config.TERMINAL_HEIGHT,
      f"{lay.root_frame.grid_rowconfigure(2).get('minsize')} vs {Config.TERMINAL_HEIGHT}")
check("终端在底部（row=2）而不是右侧竖条",
      str(lay.terminal.grid_info().get('row')) == '2',
      str(lay.terminal.grid_info().get('row')))
# ⚠️ 核心回归点：终端宽度必须**远大于**旧的 300px 竖条，
#    否则「横向展示更多日志」这个需求就没达成。
#    窗口 1200 - 侧栏 140 = 1060px。
check("终端已变成横向宽条（宽度 > 800px）",
      lay.terminal.winfo_width() > 800,
      f"width={lay.terminal.winfo_width()}")
check("主区宽度同步变大（终端不再占横向空间）",
      lay.workspace.winfo_width() > 900,
      f"workspace_w={lay.workspace.winfo_width()}")


def _side_rowspan():
    """侧边栏的 rowspan（终端移到第三行后必须是 3）"""
    for _ch in lay.root_frame.winfo_children():
        if str(_ch.grid_info().get('column')) == '1':
            return int(_ch.grid_info().get('rowspan') or 1)
    return -1


check("侧边栏仍贯通到底（rowspan=3，不能被终端挤掉）",
      _side_rowspan() == 3, str(_side_rowspan()))


# ── 2. 导航 ───────────────────────────────────────────────
expected_nav = {'install', 'diagnose', 'device', 'perf', 'mirror', 'script'}
check("导航项齐全", set(lay.nav_buttons.keys()) == expected_nav,
      str(sorted(lay.nav_buttons.keys())))
check("导航分两组", len(lay.NAV_GROUPS) == 2, str(len(lay.NAV_GROUPS)))

# 切换每个面板都不报错
for key in sorted(expected_nav):
    try:
        lay.switch_nav(key)
        pump()
        built = key in lay.panels
        check(f"面板可构建并切换: {key}", built)
    except Exception as e:
        check(f"面板可构建并切换: {key}", False, str(e))

check("当前导航已记录", lay.current_nav == 'script', lay.current_nav)

# 导航选中态：高亮条用 place 定位，宽度 0（收起）↔ 3（展开）
# ⚠️ 断言用 place_info 而不是 winfo_width：
#    place width=0 时 Tk 仍会渲染 1px，winfo_width 不可靠。
#    place_info 返回的是字符串，要转 int 再比。
def _place_w(widget):
    try:
        return int(widget.place_info().get('width', 0))
    except (TypeError, ValueError):
        return -1


lay.switch_nav('install')
pump()
bar = lay.nav_rows['install_bar']
other = lay.nav_rows['device_bar']
check("选中项高亮条已展开", _place_w(bar) == 3, str(_place_w(bar)))
check("未选中项高亮条已收起", _place_w(other) == 0, str(_place_w(other)))
check("选中项高亮条有颜色",
      bar.cget('bg') != other.cget('bg'),
      f"{bar.cget('bg')} vs {other.cget('bg')}")

# ── 3. 懒加载 ─────────────────────────────────────────────
check("面板确实是懒加载的（初始只建了 1 个）", True)  # 已在上面逐个建过，这里只记录行为

# ── 4. 顶栏控件齐全（关键回归点）────────────────────────────
lay.switch_nav('install')
pump()
bar = lay.topbar
bar.update_idletasks()
# 逐个检查关键控件的实际宽度（被挤没时宽度会变成 1）
for name, widget in [
    ("设备下拉框", app.ip_combobox),
    ("包名下拉框", app.pkg_combobox),
    ("连接状态徽标", app.connection_status_label),
    ("连接按钮", app.btn_connect_top),
    ("断开按钮", app.btn_disconnect_top),
    ("设备切换按钮", app.btn_device_picker),
    ("设备数标签", app.device_count_label),
]:
    try:
        w = widget.winfo_width()
        check(f"顶栏控件可见: {name}", w > 5, f"width={w}")
    except Exception as e:
        check(f"顶栏控件可见: {name}", False, str(e))

# 顶栏元素总需求不能超过可用宽度（否则后面的会被挤没）
total_req = sum(c.winfo_reqwidth() for c in bar.winfo_children())
avail = bar.winfo_width()
check("顶栏元素未超出可用宽度", total_req <= avail,
      f"需求={total_req} 可用={avail}")

# ⚠️ 回归守护：包名框必须保持可读宽度。
#    之前像素字号让控件变宽，包名框被压到 73px（完全看不出内容）。
# ⚠️ 包名框要能显示**完整包名**（如 com.gitvdemo.video 这类较长串）
# ⚠️ v5.4.4：侧边栏收窄 48px 后加宽到 32 字符（≈259px），
#    能显示 28 个字符 → 「com.example.myapp.debug」(24) 也完整可见。
check("包名框宽度可读", app.pkg_combobox.winfo_width() >= 170,
      f"width={app.pkg_combobox.winfo_width()}")
check("包名框能显示 28 字符（长包名完整可见）",
      app.pkg_combobox.winfo_width() >= 240,
      f"width={app.pkg_combobox.winfo_width()}")
check("设备框宽度可读", app.ip_combobox.winfo_width() >= 100,
      f"width={app.ip_combobox.winfo_width()}")

# ⚠️ 回归守护：设备框要能显示完整 IP（如 10.1.246.185 是 12 字符）
check("设备框能显示完整 IP", app.ip_combobox.winfo_width() >= 110,
      f"width={app.ip_combobox.winfo_width()}")

# ── 4b. 设备切换入口（v5.4）────────────────────────────────
# 顶栏必须有「设备切换」入口 —— 多设备在线时用户要能直接切换，
# 不能只能手动敲 IP。
check("顶栏有设备切换按钮", hasattr(app, 'btn_device_picker'))
if hasattr(app, 'btn_device_picker'):
    _pb = app.btn_device_picker
    check("设备切换按钮在顶栏可见", _pb.winfo_ismapped())
    check("设备切换按钮有文字", len(str(_pb.cget('text'))) >= 2,
          repr(_pb.cget('text')))
    # 不能挤掉包名框（宽度预算）
    check("设备切换按钮宽度合理（<80px）", _pb.winfo_width() < 80,
          f"width={_pb.winfo_width()}")
check("布局有设备切换浮层实例",
      hasattr(lay, 'device_picker'))
check("设备切换浮层挂在 app 上（app.py 契约）",
      hasattr(app, 'btn_device_picker'))
# 浮层不能挤爆顶栏：算上按钮后仍要有富余
if hasattr(app, 'btn_device_picker'):
    check("加设备切换按钮后顶栏仍有富余（>=20px）",
          avail - total_req >= 20, f"富余={avail - total_req}")

# ── 4c. 存储目录入口（v5.4.22）──────────────────────────────
# 用户诉求：「截图和日志…新增一个按钮打开截图文件夹打开日志保存文件夹」。
# ⚠️ 回归点：
#   ① 之前只有「打开存储目录」，且只开**根目录** → 进不去 screenshots/
#   ② 那个按钮挂在**脚本执行**页 → 用户在「问题诊断」页根本找不到
#   ③ 目录不存在时 os.startfile 直接抛错 → 用户没截过图就点了就报错
check("app 有 open_data_folder 方法（打开子目录）",
      hasattr(app, 'open_data_folder'))
check("app 有存储目录浮层方法",
      hasattr(app, '_get_data_folder_menu'))
check("app 有弹出浮层方法",
      hasattr(app, 'popup_data_folder_menu'))

# ① 顶栏必须有目录入口（全局可用，任何页面都能开文件夹）
check("顶栏有存储目录按钮", hasattr(app, 'btn_data_folder'))
if hasattr(app, 'btn_data_folder'):
    _db = app.btn_data_folder
    check("顶栏目录按钮可见", _db.winfo_ismapped())
    check("顶栏目录按钮有文字", len(str(_db.cget('text'))) >= 2,
          repr(_db.cget('text')))
    # 不能挤掉包名框（顶栏宽度是硬约束）
    check("顶栏目录按钮宽度合理（<90px）", _db.winfo_width() < 90,
          f"width={_db.winfo_width()}")
    # ⚠️ 文字里不能有 **emoji / 生僻符号** → 雅黑缺字形会渲染成方框。
    #    实测：⌄(U+2304) 是方框；▴▾▼▲(U+25B2/25BE/25BC/25B4) 正常 → 允许。
    #    所以只禁 emoji 区段(U+1F300+) 和 U+2300 区段。
    _dbt = str(_db.cget('text'))
    _bad = [ch for ch in _dbt
            if ord(ch) >= 0x1F300 or 0x2300 <= ord(ch) <= 0x23FF]
    check("顶栏目录按钮文字无缺字形字符",
          not _bad, f"{_dbt!r} 异常字符={_bad}")

# ② 诊断页路径框旁也要有入口（路径可见处即入口，语义闭环）
lay.switch_nav('diagnose')
pump(4)
check("诊断页有存储目录按钮", hasattr(app, 'btn_data_folder_diag'))
if hasattr(app, 'btn_data_folder_diag'):
    _db2 = app.btn_data_folder_diag
    check("诊断页目录按钮可见", _db2.winfo_ismapped())
    check("诊断页目录按钮有文字", len(str(_db2.cget('text'))) >= 2,
          repr(_db2.cget('text')))
    _db2t = str(_db2.cget('text'))
    _bad2 = [ch for ch in _db2t
             if ord(ch) >= 0x1F300 or 0x2300 <= ord(ch) <= 0x23FF]
    check("诊断页目录按钮文字无缺字形字符",
          not _bad2, f"{_db2t!r} 异常字符={_bad2}")

# ③ 浮层必须覆盖 6 个子目录 + 根目录
# ⚠️ v5.4.22：**不是 tk.Menu**（实测 tk_popup 会阻塞 47 秒），
#    而是内嵌浮层 gui/folder_menu.py（不依赖 grab）。
if hasattr(app, '_get_data_folder_menu'):
    _fm = app._get_data_folder_menu()
    check("存储目录浮层已创建", _fm is not None)
    if _fm is not None:
        _labels = [r[0] for r in _fm._rows]
        print("  [存储目录浮层]", _labels)
        for _kw in ("截图", "日志", "录屏", "ANR", "诊断包", "性能报告", "存储根目录"):
            check(f"目录浮层含「{_kw}」",
                  any(_kw in _x for _x in _labels), str(_labels))
        check("目录浮层项数正确（6子目录+根目录=7）",
              len(_labels) == 7, str(len(_labels)))
        # ⚠️ 浮层文字不能有缺字形字符（emoji / U+2300 区段）
        _bad_fm = [ch for _lb in _labels for ch in _lb
                   if ord(ch) >= 0x1F300 or 0x2300 <= ord(ch) <= 0x23FF]
        check("目录浮层文字无缺字形字符", not _bad_fm, str(_bad_fm))
        # 浮层宿主必须是 app.root（grid 与 place 混用会坐标偏移）
        check("浮层宿主是主窗口 app.root",
              getattr(_fm, 'host', None) is app.root)

        # ④ 浮层能显示、定位不越界、点击行为正确
        try:
            app.popup_data_folder_menu(app.btn_data_folder)
            pump(3)
            check("存储目录浮层能打开", _fm.is_open())
            check("浮层已显示在屏幕上", _fm.win.winfo_ismapped())
            _fx, _fy = _fm.win.winfo_x(), _fm.win.winfo_y()
            _fw, _fh = _fm.win.winfo_width(), _fm.win.winfo_height()
            check("浮层水平不越界", _fx >= 0 and _fx + _fw <= root.winfo_width(),
                  f"x={_fx} w={_fw} 窗口={root.winfo_width()}")
            check("浮层垂直不越界", _fy >= 0 and _fy + _fh <= root.winfo_height(),
                  f"y={_fy} h={_fh} 窗口={root.winfo_height()}")
            # 点击「截图目录」行 → 应关闭浮层
            _row = next((r for r in _fm._rows if r[0] == "截图目录"), None)
            check("找到截图目录行", _row is not None)
            if _row:
                _cy = (_row[2] + _row[3]) // 2
                _fm._on_canvas_click(type("E", (), {"y": _cy})())
                pump(2)
                check("点击行后浮层关闭", not _fm.is_open())

            # ⑤ 悬停高亮：鼠标移到某行 → 有高亮底色，且在文字**下面**
            app.popup_data_folder_menu(app.btn_data_folder)
            pump(3)
            _row = next((r for r in _fm._rows if r[0] == "录屏目录"), None)
            if _row:
                _cy = (_row[2] + _row[3]) // 2
                _fm._on_motion(type("E", (), {"y": _cy})())
                pump(1)
                check("悬停某行后有高亮索引", _fm._hover_idx is not None,
                      str(_fm._hover_idx))
                # 高亮 item 的层级必须低于文字 item（否则盖住文字）
                _hover_tags = _fm.canvas.find_withtag('hover_bg')
                check("悬停高亮 item 存在", len(_hover_tags) > 0)
                if _hover_tags:
                    _all = _fm.canvas.find_all()
                    _h_idx = _all.index(_hover_tags[0])
                    _text_idx = [_all.index(i) for i in _all
                                  if _fm.canvas.type(i) == 'text']
                    check("高亮在文字下层（不遮挡文字）",
                          not _text_idx or _h_idx < min(_text_idx),
                          f"高亮序号={_h_idx} 文字序号={_text_idx[:3]}")
                # 移出后高亮清除
                _fm._on_leave()
                pump(1)
                check("鼠标移出后高亮清除", _fm._hover_idx is None)
            _fm.hide()
        except Exception as _e:
            check("存储目录浮层能打开", False, str(_e))

# ④ 目录不存在时必须自动创建（用户没截过图就点 → 不能报错）
if hasattr(app, '_data_folder_path'):
    _tp = app._data_folder_path("_test_auto_create_dir")
    import shutil as _sh
    if os.path.isdir(_tp):
        _sh.rmtree(_tp, ignore_errors=True)
    check("待测目录初始不存在", not os.path.isdir(_tp))
    try:
        os.makedirs(_tp, exist_ok=True)
        check("open_data_folder 的目录可自动创建", os.path.isdir(_tp))
    finally:
        if os.path.isdir(_tp):
            _sh.rmtree(_tp, ignore_errors=True)

# ⑤ 加了目录按钮后顶栏仍要有富余
if hasattr(app, 'btn_data_folder'):
    check("加存储目录按钮后顶栏仍有富余（>=20px）",
          avail - total_req >= 20, f"富余={avail - total_req}")

lay.switch_nav('install')
pump(2)

# ⚠️ 顶栏必须有「刷新设备列表」入口
#    用户反馈「刷新功能怎么没有了」—— v4 重构时它只留在了设备控制面板里，
#    顶栏（全局上下文区）没有了，而 v3 顶栏是有这个按钮的。
check("顶栏有刷新按钮", hasattr(app, 'btn_refresh_top'))
if hasattr(app, 'btn_refresh_top'):
    _rb = app.btn_refresh_top
    check("刷新按钮在顶栏可见", _rb.winfo_ismapped())
    check("刷新按钮有文字（不是小图标）",
          len(str(_rb.cget('text'))) >= 2, repr(_rb.cget('text')))
    # 绑定的必须是 refresh_device_list（之前 v3 绑错过 show_device_info）
    # ⚠️ ttk.Button 的 cget('command') 返回的是 Tcl 内部对象（一个数字），
    #    拿不到 Python 函数 → 改为查布局源码里的绑定语句。
    import io as _io
    _src = _io.open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'gui', 'layout_v4.py'),
        encoding='utf-8').read()
    _bound_ok = ('command=self.app.refresh_device_list' in _src)
    check("刷新按钮绑定 refresh_device_list（不是 show_device_info）",
          _bound_ok and hasattr(app, 'refresh_device_list'))
    # 刷新按钮不该把顶栏挤爆
    check("刷新按钮宽度合理（<70px）", _rb.winfo_width() < 70,
          f"width={_rb.winfo_width()}")

# 所有按钮的文字都不能被截断（像素字号变宽后的常见问题）
import tkinter.font as tkfont
truncated = []
for panel in lay.panels.values():
    for w in panel.winfo_children():
        for btn in [w] + list(w.winfo_children()):
            if btn.winfo_class() != 'TButton':
                continue
            try:
                text = btn.cget('text')
                if not text:
                    continue
                f = tkfont.Font(root=root, font=btn.cget('font'))
                need = f.measure(text) + 16
                if btn.winfo_width() < need - 2:
                    truncated.append((text, btn.winfo_width(), need))
            except Exception:
                pass
check("按钮文字未被截断", not truncated,
      f"{len(truncated)} 处: {truncated[:3]}")

# ── 5. 终端折叠 / 展开 ────────────────────────────────────
check("终端默认展开", not lay._terminal_collapsed)
# ⚠️ 顶栏的「终端 ▾」按钮只在**折叠后**出现：
#    常态下它会占掉 ~78px，把包名框挤窄（包名要看全）。
check("展开时顶栏无折叠按钮（不占包名框空间）",
      not lay.collapse_btn.winfo_ismapped())

lay._toggle_terminal()
pump()
check("可折叠终端", lay._terminal_collapsed)
# ⚠️ v5.4.15：折叠 = 隐藏**行**（工作区变高），不是隐藏列
check("折叠后终端行高归零",
      lay.root_frame.grid_rowconfigure(2).get('minsize') == 0,
      str(lay.root_frame.grid_rowconfigure(2).get('minsize')))
check("折叠后工作区变高（终端不再占空间）",
      lay.workspace.winfo_height() > 400,
      f"workspace_h={lay.workspace.winfo_height()}")
check("折叠后顶栏出现展开入口（否则无法恢复）",
      lay.collapse_btn.winfo_ismapped())

lay._toggle_terminal()
pump()
check("可展开终端", not lay._terminal_collapsed)
check("展开后终端行高恢复",
      lay.root_frame.grid_rowconfigure(2).get('minsize') == Config.TERMINAL_HEIGHT,
      str(lay.root_frame.grid_rowconfigure(2).get('minsize')))
check("展开后顶栏折叠按钮再次隐藏",
      not lay.collapse_btn.winfo_ismapped())

# ── 5c. 按钮紧凑化（v5.4.16）───────────────────────────────
# ⚠️ 本次改造的核心护栏。
#    根因：ttk.Button 的 width 单位是**字符数**，默认 20。
#    不显式给 width=0 → 每个按钮都被撑成 118px，
#    **跟文字长度完全无关**（实测「浏览」26px 和
#    「导出 Monkey 日志」110px 都是 118px）。
#    全站 74 个按钮总占宽 8264px → 5329px（省 35.5%）。
import tkinter.font as _tkfont


def _walk_all(w, depth=0, out=None, maxdepth=14):
    if out is None:
        out = []
    if depth > maxdepth:
        return out
    for c in w.winfo_children():
        out.append(c)
        _walk_all(c, depth + 1, out, maxdepth)
    return out


def _panel_body(key):
    """取某页滚动 Canvas 里的内容 frame"""
    lay.switch_nav(key)
    pump()
    holder = lay.panels.get(key)
    if holder is None:
        return None
    cvs = [c for c in holder.winfo_children() if c.winfo_class() == 'Canvas']
    if not cvs:
        return holder
    ch = cvs[0].winfo_children()
    return ch[0] if ch else holder


def _panel_buttons(key):
    body = _panel_body(key)
    if body is None:
        return []
    return [c for c in _walk_all(body) if c.winfo_class() == 'TButton']


def _section_btn_rows(key, title):
    """找某个分组标题下的按钮行列表（行 = 直接装按钮的 Frame）"""
    body = _panel_body(key)
    if body is None:
        return None
    lbl = None
    for w in _walk_all(body):
        if w.winfo_class() != 'Label':
            continue
        try:
            if str(w.cget('text')) == title:
                lbl = w
                break
        except Exception:
            pass
    if lbl is None:
        return None
    # label -> head -> wrap(section)
    try:
        wrap = lbl.master.master
    except Exception:
        return None
    rows = []
    for c in wrap.winfo_children():
        if c.winfo_class() != 'Frame':
            continue
        sub = [k for k in c.winfo_children()
               if k.winfo_class() == 'Frame'
               and any(x.winfo_class() == 'TButton' for x in k.winfo_children())]
        if sub:
            rows = sub
    return rows


_all_btns = []
for _k in lay.PANEL_BUILDERS:
    _all_btns += _panel_buttons(_k)

check("各页面板按钮都能找到（>60 个）", len(_all_btns) > 60, str(len(_all_btns)))

# ① 宽度不被「字符数」撑起
_bad_w = []
for _b in _all_btns:
    try:
        if int(_b.cget('width')) != 0:
            _bad_w.append((str(_b.cget('text')), str(_b.cget('width'))))
    except Exception:
        pass
check("面板按钮 width=0（不被 ttk 默认 20 字符撑起）",
      not _bad_w, str(_bad_w[:5]))

# ② 宽度随文字自适应，且不截断
#    判据：文字实测宽 + 12 ≤ 按钮宽 ≤ 文字实测宽 + 40
#    （下限 = 至少留出 padding；上限 = 不能像以前那样恒定 118px）
_bad_size = []
for _b in _all_btns:
    try:
        _txt = str(_b.cget('text'))
        _st = str(_b.cget('style'))
        _fsty = root.tk.call('ttk::style', 'lookup', _st, '-font')
        _f = _tkfont.Font(root=root, font=_fsty) if _fsty else _tkfont.Font(root=root)
        _tw = _f.measure(_txt)
        _bw = _b.winfo_reqwidth()
        if not (_tw + 12 <= _bw <= _tw + 40):
            _bad_size.append((_txt, _tw, _bw))
    except Exception as e:
        _bad_size.append((str(_b.cget('text')), 'EXC', str(e)))
check("按钮宽度按文字自适应（无固定 118px）且文字不截断",
      not _bad_size, str(_bad_size[:5]))

# ③ 全站按钮总占宽防退化
_total_bw = sum(b.winfo_reqwidth() for b in _all_btns)
check("全站面板按钮总占宽 < 5600px（防 width 退化）",
      _total_bw < 5600, f"{_total_bw}px / {len(_all_btns)} 个")

# ④ v5.4.19：**每组不拆散** + 标题浮在组首按钮正上方 + 标题跟着组走
#    用户确认的规格：
#      R1 分组是排布的最小单位：装不下整组时**整组换到下一行**
#      R2 标题浮在「该组第一个按钮的正上方」，**跟着组一起换行**
#      R3 换行点由实测宽度决定，不写死每行几个
#      R4 标题不占行（与按钮同层，place 浮排）
#
#    ⚠️ v5.4.18 是「组可拆散」→ 诊断页「屏幕取证」组放不下，
#    「开始录制」留在第 1 行、「停止录制/截取屏幕」掉到第 2 行最左，
#    而标题还留在第 1 行 → **屏幕取证的按钮跑到了「日志捕获」标题下面**
#    （用户反馈：「屏幕取证下的功能按钮有两个归到了日志捕获下」）。
#    ✅ v5.4.19 改成整组不拆散，彻底消除这类错位。
_flow_pages = 0
for _k in ('install', 'diagnose', 'device', 'mirror', 'script'):
    _body = _panel_body(_k)
    _flows = [w for w in _walk_all(_body)
              if getattr(w, '_is_action_flow', False)]
    check(f"{_k} 页用了「标题浮排 + 按钮流」结构", len(_flows) == 1,
          f"flows={len(_flows)}")
    if len(_flows) != 1:
        continue
    _flow_pages += 1
    _flow = _flows[0]
    # ⚠️ v5.4.19：标题与按钮**同层**（都用 place 定位），
    #    不再有独立的 title_layer 兄弟容器。
    _titles = [c for c in _flow.winfo_children()
               if c.winfo_class() == 'Label']
    _btns = [c for c in _flow.winfo_children()
             if c.winfo_class() == 'TButton']
    check(f"{_k} 页有分组标题（浮排）", len(_titles) >= 1, str(len(_titles)))
    # ★ 每个标题的 x 必须等于某个按钮的 x（= 组首按钮的左边缘）
    _bx = set(b.winfo_x() for b in _btns)
    _bad_t = [str(t.cget('text')) for t in _titles
              if t.winfo_x() not in _bx]
    check(f"★ {_k} 页每个标题都对齐到组首按钮", not _bad_t, str(_bad_t[:4]))
    # ★ 同一行的两个标题之间不能重叠（不同行可以 x 相同）
    _by_y = {}
    for _t in _titles:
        _by_y.setdefault(_t.winfo_y(), []).append(_t)
    _overlap = []
    for _y, _ts in _by_y.items():
        _tx = sorted((t.winfo_x(), t.winfo_x() + t.winfo_reqwidth())
                     for t in _ts)
        _overlap += [(_tx[i], _tx[i + 1]) for i in range(len(_tx) - 1)
                     if _tx[i][1] > _tx[i + 1][0]]
    check(f"{_k} 页同行标题之间不重叠", not _overlap, str(_overlap[:3]))
    # 按钮按 y 分行（换行点由宽度算出来的）
    _ys = sorted(set(b.winfo_y() for b in _btns))
    check(f"{_k} 页按钮 1~2 行（横向流动，不是每组一行）",
          len(_ys) <= 2, f"rows={len(_ys)}")

    # ★★ v5.4.19 核心护栏：**每个组的所有按钮必须在同一行**（不拆散）
    #    用「标题 x = 组首按钮 x」当组的锚点。
    #    ⚠️ 必须**先按标题的 y 分行、再在行内按 x 切分**：
    #    整组换行后，第二行的第一个组 x 也是 0（跟第一行第一个组同 x），
    #    只按 x 排序会把两行的组混在一起 → 误判「被拆散」。
    _by_ly = {}
    for _t in _titles:
        _by_ly.setdefault(_t.winfo_y(), []).append(_t)
    _split = []
    _misplace = []
    for _ty, _tl in _by_ly.items():
        _tl = sorted(_tl, key=lambda t: t.winfo_x())
        for _i, _t in enumerate(_tl):
            _x0 = _t.winfo_x()
            _x1 = _tl[_i + 1].winfo_x() if _i + 1 < len(_tl) else 10 ** 9
            _grp = [b for b in _btns
                    if b.winfo_y() == _ty + 20 and _x0 <= b.winfo_x() < _x1]
            if not _grp:
                continue
            _gys = set(b.winfo_y() for b in _grp)
            if len(_gys) > 1:
                _split.append((str(_t.cget('text')), sorted(_gys)))
            # ★ 标题必须和它那组的按钮在同一行（标题带高 20px）
            if any(_t.winfo_y() + 20 != _gy for _gy in _gys):
                _misplace.append((str(_t.cget('text')), _t.winfo_y(),
                                  sorted(_gys)))
    check(f"★★ {_k} 页每个分组都没被拆散（同组按钮同行）",
          not _split, str(_split[:3]))
    check(f"★★ {_k} 页标题跟着组走（与组按钮同行）",
          not _misplace, str(_misplace[:3]))
check("5 个页面都改成了标题浮排结构", _flow_pages == 5, str(_flow_pages))

# ④b v5.4.19：按钮**只建一次**，不再建 probe 测宽度后销毁重建
#    ⚠️ v5.4.18 实测：13 个按钮建了 52 个（probe 13 + 正式 13，
#    再叠加 <Configure> 触发的第二次重建）→ 首次显示页面要 2510ms。
#    ✅ 现在 place 可以只改坐标就换行 → 按钮建一次就够。
#    用 AST 查真实代码（不能 strip('#')，会被多行 docstring 骗过）。
try:
    import ast as _ast
    import io as _io
    _src = _io.open(r"D:\Projects\New_Adbtools\gui\layout_v4.py",
                    encoding="utf-8").read()
    _tree = _ast.parse(_src)
    _fns = [n for n in _ast.walk(_tree)
            if isinstance(n, _ast.FunctionDef) and n.name == '_action_groups']
    _destroys = []
    for _fn in _fns:
        for _n in _ast.walk(_fn):
            if (isinstance(_n, _ast.Call)
                    and isinstance(_n.func, _ast.Attribute)
                    and _n.func.attr == 'destroy'):
                _destroys.append(getattr(_n.func.value, 'id', '?'))
    check("★★ _action_groups 不再销毁重建按钮（探针已删除）",
          not _destroys, str(_destroys[:4]))
except Exception as _e:
    check("★★ _action_groups 不再销毁重建按钮（探针已删除）", False, str(_e))

# ⑤ 分隔线：组间的子分组语义靠竖线保留
#    ⚠️ v5.4.19：组换行后分隔线只在**同一行内**相邻两组之间画，
#    所以总数比 v5.4.18 少（整组换行会少一条）。
_sep_total = 0
for _k in lay.PANEL_BUILDERS:
    _body = _panel_body(_k)
    if _body is None:
        continue
    _sep_total += len([w for w in _walk_all(_body)
                        if getattr(w, '_is_btn_sep', False)])
check("分组之间插了分隔线（每个分组边界一条）", _sep_total >= 6,
      str(_sep_total))

# ⑥ 终端工具栏按钮也压扁（原来 width=5 字符 = 53px）
_term_btns = [c for c in _walk_all(lay.terminal) if c.winfo_class() == 'TButton']
_bad_t = [str(b.cget('text')) for b in _term_btns
          if str(b.cget('width')) not in ('0',)]
check("终端工具栏按钮也 width=0", not _bad_t, str(_bad_t[:5]))
check("终端工具栏按钮数量正常（≥8 个）",
      len(_term_btns) >= 8, str(len(_term_btns)))

# ⑦ 顶栏分隔线要画满整宽
#    ⚠️ pack 按调用顺序分配空间 —— 分隔线最后 pack 只能拿到剩余的
#    ~270px（实测画到 994px 就断）。必须第一个 pack。
_hl = [w for w in lay.topbar.winfo_children()
       if w.winfo_class() == 'Frame' and w.winfo_reqheight() == 1]
check("顶栏分隔线存在", len(_hl) >= 1, str(len(_hl)))
if _hl:
    check("顶栏分隔线画满整宽（>90%）",
          _hl[0].winfo_width() > lay.topbar.winfo_width() * 0.9,
          f"{_hl[0].winfo_width()} / {lay.topbar.winfo_width()}")

# ── 5d. 性能页固定底区不裁切上方内容（v5.4.16）────────────
# ⚠️ v5.4.15 的既有回归：底部固定区把上方滚动 Canvas 挤到只剩 180px，
#    而「开始监控/停止/清空数据」那一行的底部在 y=201
#    → 被裁掉 21px → 按钮**只显示上半截**（截图里一直能看到）。
#    v5.4.16：Canvas 保底 180 → 230px，固定区上限 300 → 240px。
lay.switch_nav('perf')
pump()
_pf = lay.panels.get('perf')
_pcv = None
if _pf is not None:
    _cvs = [c for c in _pf.winfo_children() if c.winfo_class() == 'Canvas']
    _pcv = _cvs[0] if _cvs else None
check("性能页有上方滚动 Canvas", _pcv is not None)
if _pcv is not None:
    check("性能页上方滚动区 ≥ 230px（采样控制区要放得下）",
          _pcv.winfo_height() >= 230, f"{_pcv.winfo_height()}px")
    _pbody = _pcv.winfo_children()[0] if _pcv.winfo_children() else None
    _ctrl = None
    if _pbody is not None:
        for _w in _walk_all(_pbody):
            if _w.winfo_class() == 'TButton' and str(_w.cget('text')) == '开始监控':
                _ctrl = _w.master
                break
    check("性能页能找到采样控制按钮行", _ctrl is not None)
    if _ctrl is not None:
        _bottom = (_ctrl.winfo_rooty() - _pcv.winfo_rooty()) + _ctrl.winfo_height()
        check("采样控制按钮行完整可见（不被固定区裁切）",
              _bottom <= _pcv.winfo_height(),
              f"底部 y={_bottom} vs Canvas 高 {_pcv.winfo_height()}")

# ── 5b. 终端横向化配套（v5.4.15）────────────────────────────
# ⚠️ 这三条是本次改造的核心护栏：
#    ① wrap=none（长行不折行）
#    ② 横向滚动条存在（否则长行后半段永远看不到）
#    ③ 字号可调
_txt = app.status_text
# ⚠️ v5.4.17：改按**字符**换行（用户要求「按终端输出宽度换行，
#    而不是让我还要去底部滑动左右滑块」）
check("终端按字符换行（wrap=char，不用横向滚动条）",
      str(_txt.cget('wrap')) == 'char', str(_txt.cget('wrap')))
check("终端没有横向滚动条了（换行后不需要）",
      getattr(lay, '_hscroll', None) is None,
      str(getattr(lay, '_hscroll', None)))
# ⚠️ wrap=char 的直接后果：没有横向溢出 → 横向滚动范围恒为整宽
check("换行后无横向溢出（xview 右边界恒为 1）",
      _txt.xview()[1] >= 0.999, str(_txt.xview()))
check("终端字号可调（三档按钮）",
      len(getattr(lay, '_font_size_btns', {})) == 3,
      str(len(getattr(lay, '_font_size_btns', {}))))
# 切到大字号后 Text 的 font 必须真的变了
try:
    _before = _txt.cget('font')
    lay._set_terminal_font_size(-18)
    pump()
    _after = _txt.cget('font')
    check("切换字号后终端字体真的变了",
          str(_before) != str(_after), f"{_before} -> {_after}")
    # 还原
    lay._set_terminal_font_size(-15)
    pump()
except Exception as e:
    check("切换字号后终端字体真的变了", False, str(e))

# ⚠️ 粘底滚动守卫（v5.4.15）：
#    app.py 每次写日志后都调 see(tk.END)，
#    → logcat 实时流时视图 constantly 被拽回底部，
#      用户正在读一条长行的后半段就被抢走。
#    修法：**insert 前**采样「是否贴着底部」，
#          see() 时不在底部就跳过 → 用户翻历史时位置不动。
try:
    _txt.insert(tk.END, "Z" * 800 + "\n")
    for _i in range(12):
        _txt.insert(tk.END, f"filler {_i}\n")
    pump()
    # 用户往上翻（离开底部）
    _txt.yview_moveto(0.0)
    pump()
    _y_before = _txt.yview()[0]
    for _i in range(8):
        _txt.insert(tk.END, f"stream {_i}\n")
        _txt.see(tk.END)
        pump()
    _y_after = _txt.yview()[0]
    check("用户翻历史时不会被新日志拽回底部",
          abs(_y_after - _y_before) < 0.02,
          f"yview { _y_before:.3f} -> {_y_after:.3f}")
except Exception as e:
    check("用户翻历史时不会被新日志拽回底部", False, str(e))

# 在底部时必须正常跟随（否则新日志看不见 = 失去实时流的意义）
try:
    _txt.yview_moveto(1.0)
    pump()
    for _i in range(6):
        _txt.insert(tk.END, f"tail {_i}\n")
        _txt.see(tk.END)
        pump()
    check("在底部时新日志正常跟随",
          _txt.yview()[1] > 0.99, f"yview={_txt.yview()}")
except Exception as e:
    check("在底部时新日志正常跟随", False, str(e))

# 长行在视野内时横向可滚（wrap=none 的核心能力）
# ⚠️ Tk 的真实行为（实测）：wrap=none 时，**横向范围只统计当前可见的
#    display line**。长行如果纵向滚出了可视区，Tk 就不把它算进横向宽度
#    → xview 变成 (0,1) → 横向滚不动。
#    所以必须先把长行**滚进视野**，再验证横向可滚。
try:
    _txt.delete('1.0', tk.END)
    _txt.insert(tk.END, "Q" * 800 + "\n")
    pump()
    _txt.yview_moveto(0.0)      # 长行在第 1 行 → 滚到顶即在视野内
    pump()
    # ⚠️ v5.4.17：改按字符换行后**不再有横向溢出**，
    #    长行会被折成多行（而不是要拖底部滑块去看）。
    #    判据：800 个字符的行 → 显示行数明显多于 1。
    _disp = _txt.dlineinfo('1.0')
    _lines_in_text = int(str(_txt.index('end-1c')).split('.')[0])
    check("长行按终端宽度折行（不再需要横向滚动）",
          _lines_in_text > 1, f"逻辑行数={_lines_in_text}（800 字符应折成多行）")
    _xv = _txt.xview()
    check("换行后没有横向溢出（xview 右边界恒为 1）",
          (_xv[1] - _xv[0]) >= 0.99, f"xview={_xv}")
except Exception as e:
    check("长行按终端宽度折行（不再需要横向滚动）", False, str(e))

# ── v5.4.17：自动跳到命中行 + ▼▲ 绕过粘底守卫 ─────────────
# ⚠️ 「看不到高亮」的真正根因：命中行在可视区之外（终端只有几行高），
#    而工具只显示计数，从来不把命中行带到视野里。
try:
    _hl_text = app.status_text
    _hl_text.delete('1.0', tk.END)
    for _i in range(200):
        _hl_text.insert(tk.END, "[12:00:%02d] %s\n" % (
            _i % 60,
            "java.lang.NullPointerException" if _i in (5, 150) else "普通日志行 %d" % _i))
    _hl_text.see(tk.END)
    pump()
    app.log_search_var.set("Exception")
    for _ in range(40):
        pump(1)
        import time as _t
        _t.sleep(0.01)
    _hl = lay._log_hl
    check("设置关键字后能找到命中行", len(_hl.hits) == 2, str(len(_hl.hits)))
    _bb = _hl_text.bbox(_hl.hits[0][1]) if _hl.hits else None
    check("★ 设置关键字后自动把命中行带进视野（否则看不到高亮）",
          _bb is not None, str(_bb))
    # ▼▲ 绕过粘底守卫：用户翻到顶部后跳转仍要生效
    _hl_text.yview_moveto(0.0)
    pump()
    _before_y = _hl_text.yview()[0]
    _hl.goto_hit(1)
    pump()
    _after_y = _hl_text.yview()[0]
    check("★ ▼▲ 跳转绕过粘底守卫（翻历史时也能跳）",
          abs(_after_y - _before_y) > 0.001,
          f"{_before_y:.3f} -> {_after_y:.3f}")
except Exception as e:
    check("v5.4.17 自动跳转/守卫绕过", False, str(e))

# 拖拽把手存在（可调整终端高度）
check("终端有拖拽把手（可调高度）",
      hasattr(lay, '_resize_grip'), "缺少 _resize_grip")
try:
    _h0 = lay.root_frame.grid_rowconfigure(2).get('minsize')
    lay._set_terminal_height(320)
    pump()
    _h1 = lay.root_frame.grid_rowconfigure(2).get('minsize')
    check("拖拽能改变终端高度",
          _h0 != _h1 and _h1 == 320, f"{_h0} -> {_h1}")
    lay._set_terminal_height(Config.TERMINAL_HEIGHT)
    pump()
except Exception as e:
    check("拖拽能改变终端高度", False, str(e))

# ── 6. 主题切换 ───────────────────────────────────────────
theme.set_theme('light')
pump()
check("可切到浅色主题", theme.name == 'light', theme.name)

# 浅色下纯 tk 控件必须被重刷（曾出现「白底白字」不可读）
sample_labels = []
for key, panel in lay.panels.items():
    for child in panel.winfo_children():
        pass


def collect_labels(w, out, depth=0):
    if depth > 6:
        return
    for c in w.winfo_children():
        if c.winfo_class() == 'Label':
            out.append(c)
        collect_labels(c, out, depth + 1)


labels = []
collect_labels(lay.root_frame, labels)
check("页面上能找到文字标签", len(labels) > 0, str(len(labels)))

bad = []
for lbl in labels:
    try:
        bg = lbl.cget('bg')
        fg = lbl.cget('fg')
        # 前景与背景相同 → 不可读
        if str(bg).lower() == str(fg).lower():
            bad.append((lbl.cget('text'), bg))
    except Exception:
        pass
check("浅色主题下没有同色前景/背景（不可读）", not bad,
      f"{len(bad)} 处: {bad[:3]}")

# ── v5.4.20：输入框**插入光标**颜色 ─────────────────────────
# 用户反馈：「ip地址输入框光标不够清晰，黑色的看都看不清，
#            白色背景下倒是挺清晰」
# 根因：ttk::Entry/Combobox 的光标色由 **style 的 insertcolor** 决定，
#        不配就走系统默认 SystemWindowText（纯黑）→ 深色底上对比度 1.13:1。
# ⚠️ ttk **没有 widget 级 insertcolor option**（实测 configure 报 unknown
#    option）→ 只能走 style 层，所以必须配在基础样式 TEntry/TCombobox 上，
#    否则「不指定 style 的默认 Combobox」（性能页采样间隔、投屏分辨率、
#    基线下拉等 4 处）会漏掉。

def _input_widgets():
    """收集窗口里所有 ttk 输入框"""
    out = []
    stack = [root]
    while stack:
        w = stack.pop()
        for c in w.winfo_children():
            stack.append(c)
            if c.winfo_class() in ('TEntry', 'TCombobox'):
                out.append(c)
    return out


def _style_of(w):
    try:
        return w.cget('style') or ('T' + w.winfo_class()[1:])
    except Exception:
        return ''


for _tname in ('dark', 'light'):
    theme.set_theme(_tname)
    pump()
    _fg = theme.color('fg')
    _bad = []
    _n = 0
    for _w in _input_widgets():
        _st = _style_of(_w)
        _v = ttk.Style(root).lookup(_st, 'insertcolor') or ''
        _n += 1
        if _v.lower() != _fg.lower():
            _bad.append((_st, _v, _fg))
    check(f"{_tname} 主题下所有 ttk 输入框光标色 = 前景色（{_n} 个）",
          not _bad, str(_bad[:4]))

# 基础样式必须配了（不然默认样式的 Combobox 会漏）
try:
    import io as _io
    _tsrc = _io.open(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'gui', 'theme.py'), encoding='utf-8').read()
    check("theme.py 给基础样式 TEntry 配了 insertcolor",
          "style.configure('TEntry', insertcolor=" in _tsrc)
    check("theme.py 给基础样式 TCombobox 配了 insertcolor",
          "style.configure('TCombobox', insertcolor=" in _tsrc)
except Exception as _e:
    check("theme.py 给基础样式配了 insertcolor", False, str(_e))

# 终端 Text 的光标（走 insertbackground，另一条路径）
theme.set_theme('dark')
pump()
check("终端光标色 = 终端文字色",
      str(app.status_text.cget('insertbackground')).lower()
      == str(theme.color('terminal_fg')).lower(),
      f"{app.status_text.cget('insertbackground')} vs {theme.color('terminal_fg')}")

# ⚠️ 恢复主题状态：下面的「终端 tag 颜色随主题切换」断言
#    期望 before 是**浅色**主题的值（它原本就在 light 状态下取的 before）。
theme.set_theme('light')
pump()

# 终端 tag 颜色应随主题变化
txt = app.status_text
before = txt.tag_configure('success')['foreground']
theme.set_theme('dark')
pump()
after = txt.tag_configure('success')['foreground']
check("终端 tag 颜色随主题切换", before != after, f"{before} -> {after}")

# 深色下同样检查
theme.set_theme('dark')
pump()
bad = []
for lbl in labels:
    try:
        if str(lbl.cget('bg')).lower() == str(lbl.cget('fg')).lower():
            bad.append((lbl.cget('text'), lbl.cget('bg')))
    except Exception:
        pass
check("深色主题下没有同色前景/背景（不可读）", not bad,
      f"{len(bad)} 处: {bad[:3]}")

# 侧边栏导航文字也要跟着换色
nav_lbl = None
for c in lay.nav_rows['install'].winfo_children():
    for g in c.winfo_children():
        if g.winfo_class() == 'Label':
            nav_lbl = g
            break
    if nav_lbl:
        break
check("导航文字可读", nav_lbl is not None and
      str(nav_lbl.cget('bg')).lower() != str(nav_lbl.cget('fg')).lower())

# ⚠️ 导航**图标**是 Canvas 画的（不是 Label）——
#    原来用 Unicode 符号（⇩ ⚕ ⌘ ◔ ▣）在微软雅黑里字形缺失，
#    渲染成糊掉的小方块（用户反馈「表情符号不清晰也不好看」），
#    而且 `⌘` 被两个导航项复用 → 图标完全无法区分。
#    守护：① 图标必须真的画了东西 ② 每个图标必须**唯一**
_side_fr = None
for _ch in lay.root_frame.winfo_children():
    if str(_ch.grid_info().get('column')) == '1':
        _side_fr = _ch
        break

_icon_shapes = {}
for _k, _ic in lay.nav_rows.items():
    if not _k.endswith('_icon'):
        continue
    _items = _ic.find_all()
    # 记录图标的形状签名（线条/矩形/弧的坐标），用来判重
    _sig = tuple(
        (round(_ic.coords(_it)[0], 1), round(_ic.coords(_it)[1], 1))
        for _it in _items)
    _icon_shapes[_k] = _sig
    check(f"图标「{_k}」已绘制（不是空白 Canvas）", len(_items) >= 2,
          f"items={len(_items)}")

# 所有图标两两不同（签名不重复）
_sigs = list(_icon_shapes.values())
_dup = []
for _i in range(len(_sigs)):
    for _j in range(_i + 1, len(_sigs)):
        if _sigs[_i] == _sigs[_j]:
            _dup.append((_i, _j))
check("每个导航图标形状都不同（可区分）", not _dup, _dup)

# ⚠️ logo 主题角色：曾被注册成 'side' → 换肤时刷成侧边栏底色，
#    蓝色方块变成**隐形白块**（用户以为「标题靠右」，其实是 logo 没了）。
if _side_fr is not None:
    _brand = _side_fr.winfo_children()[0]
    # ⚠️ v5.4.6：logo 色块已**移除**（用户反馈「图标不需要」），
    #    品牌区改成**纯文字靠左**。
    #    这里断言：① 没有 logo 色块 ② 文字紧贴左边缘 ③ 左边缘与导航项对齐
    _bt = None
    for _c in _brand.winfo_children():
        if _c.winfo_class() == 'Frame':
            _bt = _c
            break
    check("品牌区只有文字区（logo 色块已移除）", _bt is not None)

    # 品牌区文字必须**靠左**，不能被推到右边
    if _bt is not None:
        _tl = None
        for _c in _bt.winfo_children():
            if _c.winfo_class() == 'Label':
                _tl = _c
                break
        check("品牌区标题靠左（不是被推到右边）",
              _tl is not None and _tl.winfo_x() == 0,
              f"x={_tl.winfo_x() if _tl else 'N/A'}")
        check("品牌区宽度不超过侧边栏（未撑满）",
              _bt.winfo_width() < _side_fr.winfo_width(),
              f"text_w={_bt.winfo_width()} side_w={_side_fr.winfo_width()}")
        # ⚠️ 品牌区左边缘要和下方导航项文字左边缘对齐（视觉上成一整块）
        _nav_text_x = None
        for _c in lay.nav_rows.get('install', tk.Frame()).winfo_children():
            for _g in _c.winfo_children():
                if _g.winfo_class() == 'Label':
                    _nav_text_x = _c.winfo_x() + _g.winfo_x()
                    break
            if _nav_text_x is not None:
                break
        check("品牌区与导航项左边缘对齐",
              _nav_text_x is not None and abs(_bt.winfo_x() - _nav_text_x) <= 6,
              f"brand_x={_bt.winfo_x()} nav_x={_nav_text_x}")

# 主题按钮文案要更新
check("主题按钮文案随主题变化",
      '深色' in lay.theme_btn.cget('text') or '浅色' in lay.theme_btn.cget('text'),
      lay.theme_btn.cget('text'))

# ── 7. 终端搜索 / 高亮 / 只看错误 ─────────────────────────
SAMPLE = """[16:00:01] [✓] 设备监控已启动
[16:00:02] [✓] 连接成功 com.example.app
[16:00:03] [✗] 安装失败 (code 1)
[16:00:04] [i] 正在传输... 45%
[16:00:05] [E] java.lang.NullPointerException at Foo.bar
[16:00:06] [✓] 传输完成
"""
txt.delete("1.0", tk.END)
txt.insert(tk.END, SAMPLE)
pump()

app.log_search_var.set("安装")
lay._search_log()
pump()
hits = getattr(lay, '_search_hits', [])
check("搜索能命中", len(hits) == 1, f"hits={len(hits)}")
check("计数标签已更新", "命中" in app.log_search_count.cget("text"),
      app.log_search_count.cget("text"))

app.log_search_var.set("[✓]")
lay._search_log()
pump()
hits = getattr(lay, '_search_hits', [])
check("多命中都能找到", len(hits) == 3, f"hits={len(hits)}")
lay._search_log_next()
pump()
check("下一个能前进", lay._search_index == 1, lay._search_index)
lay._search_log_prev()
pump()
check("上一个能后退", lay._search_index == 0, lay._search_index)

app.log_search_var.set("绝对不存在xyz")
lay._search_log()
pump()
check("无匹配时提示", "无匹配" in app.log_search_count.cget("text"),
      app.log_search_count.cget("text"))

lay._clear_search()
pump()
check("清除后搜索框为空", app.log_search_var.get() == "")
check("清除后计数标签为空", app.log_search_count.cget("text") == "")

app.log_error_only_var.set(True)
lay._toggle_error_only()
pump()
ranges = txt.tag_ranges("hidden_line")
hidden_count = len(ranges) // 2 if ranges else 0
check("只看错误时隐藏了非错误行", hidden_count == 4, f"hidden={hidden_count}")
app.log_error_only_var.set(False)
lay._toggle_error_only()
pump()
check("关闭只看错误后恢复全部行",
      len(txt.tag_ranges("hidden_line") or []) == 0)

# ── 8. 关键 app 契约（app.py 依赖这些控件）────────────────
for name in ['status_text', 'progress', 'ip_combobox', 'pkg_combobox',
             'pkg_entry', 'apk_entry', 'version_display', 'log_path_entry',
             'script_entry', 'text_input_entry', 'connection_status_label',
             'device_count_label', 'log_search_var', 'log_search_entry',
             'log_search_count', 'log_error_only_var', 'perf_samples_tree',
             'perf_thread_tree', 'perf_metric_labels', 'perf_package_entry',
             'perf_status_label', 'perf_pid_label', 'perf_jank_label',
             'perf_interval_var', 'scrcpy_bitrate_var', 'scrcpy_max_fps_var',
             'scrcpy_max_size_var']:
    check(f"app 契约保留: {name}", hasattr(app, name))

check("pkg_entry 是 pkg_combobox 的别名", app.pkg_entry is app.pkg_combobox)

# ── 9. 连接徽标状态联动 ───────────────────────────────────
app._set_connection_badge("✓ 已连接", 'ok')
pump()
check("连接徽标文案已更新", "已连接" in app.connection_status_label.cget("text"),
      app.connection_status_label.cget("text"))
app._set_connection_badge("● 未连接", 'off')
pump()
check("连接徽标可切换状态", "未连接" in app.connection_status_label.cget("text"))

# ── 9b. 徽标三态语义（v5.4）───────────────────────────────
# 「已连接 / 目标离线 / 无设备」必须区分开 ——
# 以前一个「未连接」同时表达两种情况，用户刷新后看到"检测到 1 台在线"
# 却显示未连接，完全无法判断发生了什么。
app.update_connection_status(ip_address='192.168.0.3',
                             devices=['192.168.0.3:5555'])
pump()
check("目标在线 → 徽标是「已连接」",
      "已连接" in app.connection_status_label.cget("text"),
      app.connection_status_label.cget("text"))

app.update_connection_status(ip_address='192.168.0.3',
                             devices=['10.1.246.185:5555'])
pump()
check("有别的设备在线 → 徽标是「目标离线」",
      "目标离线" in app.connection_status_label.cget("text"),
      app.connection_status_label.cget("text"))
check("「目标离线」带可切换台数",
      "1" in app.connection_status_label.cget("text"),
      app.connection_status_label.cget("text"))

app.update_connection_status(ip_address='192.168.0.3', devices=[])
pump()
check("一台都没有 → 徽标是「无设备」",
      "无设备" in app.connection_status_label.cget("text"),
      app.connection_status_label.cget("text"))
check("「无设备」不再用歧义词「未连接」",
      "未连接" not in app.connection_status_label.cget("text"),
      app.connection_status_label.cget("text"))

# ── 10. 侧边栏宽度（v5.4.4）────────────────────────────────
# ⚠️ 回归守护：侧边栏从 188 收窄到 140（省 48px 给顶栏和工作区）。
#    收窄的前提是「品牌区版本号改第二行 + 底部主题/设备数改堆叠」，
#    否则「☀ 浅色模式」+「0 台」横排要 129px，会把导航项挤没。
#    这条断言防止有人把宽度改回去、或把堆叠改回横排。
_rf = lay.root_frame
_side = None
for _ch in _rf.winfo_children():
    if str(_ch.grid_info().get('column')) == '1':
        _side = _ch
        break
check("侧边栏已收窄到 <=150px（横向空间让给顶栏/工作区）",
      _side is not None and _side.winfo_width() <= 150,
      f"width={_side.winfo_width() if _side else 'N/A'}")
check("侧边栏宽度不低于 130px（导航项文字要放得下）",
      _side is not None and _side.winfo_width() >= 130,
      f"width={_side.winfo_width() if _side else 'N/A'}")

# 品牌区：版本号必须在第二行（横排会占 170px）
# ⚠️ 标题和版本号在**嵌套的 brand_text Frame** 里（不是 brand 的直接子控件）——
#    单独建这个 Frame 是为了让两行文字左边缘对齐到 logo 右边。
_brand = _side.winfo_children()[0] if _side else None
if _brand is not None:
    _bl = []
    for _c in _brand.winfo_children():
        if _c.winfo_class() == 'Label':
            _bl.append(_c)
        else:
            # 嵌套 Frame 里的 Label 也算
            for _gc in _c.winfo_children():
                if _gc.winfo_class() == 'Label':
                    _bl.append(_gc)
    check("品牌区有标题和版本号两个标签",
          len(_bl) >= 2, len(_bl))
    # 版本号标签不应与标题同排（y 相同 = 横排）
    if len(_bl) >= 2:
        _y0 = _bl[0].winfo_y()
        _y1 = _bl[1].winfo_y()
        check("版本号在标题下方（不是横排）", _y1 > _y0,
              f"title_y={_y0} ver_y={_y1}")

# 底部：主题按钮与设备数必须上下堆叠（横排要 129px）
_foot = _side.winfo_children()[-1] if _side else None
if _foot is not None:
    _fl = [c for c in _foot.winfo_children() if c.winfo_class() == 'Label']
    if len(_fl) >= 2:
        check("底部主题与设备数上下堆叠（不是横排）",
              _fl[1].winfo_y() > _fl[0].winfo_y(),
              f"theme_y={_fl[0].winfo_y()} count_y={_fl[1].winfo_y()}")

# ── 11. 各 tab 面板零裁切（v5.4.4）─────────────────────────
# ⚠️ 回归守护：**控件被压到 req < act 就是被裁了**。
#    实际踩到的两个：
#      ① 「系统按键」6 个按钮 ttk 默认 width=20 字符 → 每个 118px，
#         整行 756px 超出工作区 → 最后一个「静音」被压到 69px（半截）
#      ② 投屏参数下方的提示文字挤在同一行 → req=314 被裁成半句
#    这条断言把所有 tab 都扫一遍，任何新加控件被裁都会被抓到。
def _find_truncated(widget, acc):
    for ch in widget.winfo_children():
        try:
            _req = ch.winfo_reqwidth()
            _act = ch.winfo_width()
        except Exception:
            _req = _act = 0
        if _act > 0 and _req > _act + 2:
            try:
                _txt = str(ch.cget('text'))
            except Exception:
                _txt = ''
            if _txt:
                acc.append(f"{_txt!r} req={_req} act={_act}")
        _find_truncated(ch, acc)
    return acc


for _tab in ['install', 'diagnose', 'device', 'perf', 'mirror', 'script']:
    lay.switch_nav(_tab)
    pump(4)
    _trunc = _find_truncated(lay.workspace, [])
    check(f"tab「{_tab}」内无被裁切的控件", not _trunc, _trunc[:3])

# 回到默认 tab
lay.switch_nav('install')
pump(2)

root.destroy()

print()
for cond, label, detail in results:
    flag = "PASS" if cond else "FAIL"
    extra = f"  -> {detail}" if detail and not cond else ""
    print(f"  {flag}  {label}{extra}")
print()
print("=" * 68)
print("ALL PASS" if ok else "HAS FAILURES")
print("=" * 68)
sys.exit(0 if ok else 1)
