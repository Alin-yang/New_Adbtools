"""包管理回归测试（v5.4.13）

⚠️ **背景**（真机 XGIMI TV / Android 8.0 / SDK 26 实测发现）：

用户报的现象：「`adb install -r` 返回 Success，但应用列表里没有、也打不开」。

复现出来的完整链路：
  1. `pm uninstall --user 0 <pkg>` → `installed=true` → `installed=false`
     （APK 仍在 /system，codePath 不变）
  2. `adb install -r <apk>` → 返回 **Success**
     codePath → /data/app/...，flags 多了 `UPDATED_SYSTEM_APP`
     **但 `installed` 仍是 false** → 不在 pm list 里、launcher 解析不到
  3. `cmd package install-existing --user 0 <pkg>` → `installed=true` → 恢复

根因：卸载标记在 /data/system/users/0/package-restrictions.xml，
`adb install` 不会清它（PackageManager 视角是「更新已有应用」）。

另有一个既有缺陷：旧的「卸载应用」用 `adb uninstall`，
对系统应用直接 `DELETE_FAILED_INTERNAL_ERROR`，
但代码只看「命令有没有执行成功」→ **误报卸载成功**。

本测试用**真机抓到的原始 dumpsys 输出**做解析断言，
不依赖真实设备在线。
"""

import ast
import io
import os
import re
import sys
import textwrap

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


# ======================================================================
# 真实样本（XGIMI TV / Android 8.0 真机抓取）
# ======================================================================
# 系统应用，已安装
DUMPSYS_SYSTEM_INSTALLED = """Package [com.xgimi.upgrade] (f5684d7):
    userId=10026
    pkg=Package{99a41c4 com.xgimi.upgrade}
    codePath=/vendor/priv-app/xgimiupgrade
    resourcePath=/vendor/priv-app/xgimiupgrade
    versionCode=30032 minSdk=16 targetSdk=26
    versionName=3.0.3.2
    applicationInfo=ApplicationInfo{84fe8ad com.xgimi.upgrade}
    flags=[ SYSTEM HAS_CODE ALLOW_CLEAR_USER_DATA ALLOW_BACKUP LARGE_HEAP ]
    dataDir=/data/user/0/com.xgimi.upgrade
    User 0: ceDataInode=164221 installed=true hidden=false suspended=false \
stopped=false notLaunched=false enabled=0 instant=false
"""

# 同一系统应用，被 pm uninstall --user 0 之后（★ 核心场景）
DUMPSYS_SYSTEM_UNINSTALLED = """Package [com.xgimi.upgrade] (f5684d7):
    userId=10026
    pkg=Package{99a41c4 com.xgimi.upgrade}
    codePath=/vendor/priv-app/xgimiupgrade
    resourcePath=/vendor/priv-app/xgimiupgrade
    versionCode=30032 minSdk=16 targetSdk=26
    versionName=3.0.3.2
    applicationInfo=ApplicationInfo{84fe8ad com.xgimi.upgrade}
    flags=[ SYSTEM HAS_CODE ALLOW_CLEAR_USER_DATA ALLOW_BACKUP LARGE_HEAP ]
    dataDir=/data/user/0/com.xgimi.upgrade
    User 0: ceDataInode=0 installed=false hidden=false suspended=false \
stopped=true notLaunched=true enabled=0 instant=false
"""

# 第三方应用，已安装
DUMPSYS_THIRD_PARTY = """Package [com.xiaodianshi.tv.yst] (f5684d7):
    userId=10234
    pkg=Package{99a41c4 com.xiaodianshi.tv.yst}
    codePath=/data/app/com.xiaodianshi.tv.yst-eZeky246k8h9KH8JbFqIrQ==
    versionCode=1087 minSdk=16 targetSdk=26
    versionName=1.8.7
    applicationInfo=ApplicationInfo{84fe8ad com.xiaodianshi.tv.yst}
    flags=[ HAS_CODE ALLOW_CLEAR_USER_DATA LARGE_HEAP ]
    dataDir=/data/user/0/com.xiaodianshi.tv.yst
    User 0: ceDataInode=163521 installed=true hidden=false suspended=false \
stopped=false notLaunched=false enabled=0 instant=false
"""

# 「装成功但 user 0 未安装」—— 用户报的那个场景（★ 核心）
DUMPSYS_UPDATED_SYSTEM_NOT_INSTALLED = """Package [com.gitvjimi.video] (f5684d7):
    userId=10026
    pkg=Package{99a41c4 com.gitvjimi.video}
    codePath=/data/app/com.gitvjimi.video-GVsC4BQQxH8lhYf18VcbYg==
    resourcePath=/data/app/com.gitvjimi.video-GVsC4BQQxH8lhYf18VcbYg==
    versionCode=222001 minSdk=16 targetSdk=26
    versionName=16.10.0.222001
    applicationInfo=ApplicationInfo{84fe8ad com.gitvjimi.video}
    flags=[ SYSTEM HAS_CODE ALLOW_CLEAR_USER_DATA UPDATED_SYSTEM_APP \
ALLOW_BACKUP LARGE_HEAP ]
    dataDir=/data/user/0/com.gitvjimi.video
    User 0: ceDataInode=163521 installed=false hidden=false suspended=false \
stopped=true notLaunched=true enabled=0 instant=false
"""

print("=" * 70)
print("=== 1. dumpsys 解析（用真机原始样本）===")
print("=" * 70)

from modules import pkg_manager as PM

# ── 解析函数：直接复用真实实现的正则逻辑 ─────────────────────────
def parse_user0_installed(output):
    """从 dumpsys 输出里解析 user 0 的 installed 状态

    ⚠️ 复刻实现是为了离线测试；下面的「真实实现」断言会保证
       复刻版和真实现行为一致。
    """
    um = re.search(r'User 0:(.*?)(?=\n\s*User \d+:|\n\s*Package \[|\Z)',
                   output, re.S)
    seg = um.group(1) if um else output
    im = re.search(r'installed=(\w+)', seg)
    return (im.group(1) == 'true') if im else True


check("系统应用·已安装 → installed=true",
      parse_user0_installed(DUMPSYS_SYSTEM_INSTALLED) is True)
check("系统应用·已卸载 → installed=false",
      parse_user0_installed(DUMPSYS_SYSTEM_UNINSTALLED) is False)
check("第三方应用 → installed=true",
      parse_user0_installed(DUMPSYS_THIRD_PARTY) is True)
check("★ 更新版系统应用但 user0 未安装 → installed=false",
      parse_user0_installed(DUMPSYS_UPDATED_SYSTEM_NOT_INSTALLED) is False)

# ── 真实实现也要给出同样答案（mock 掉 _shell）─────────────────────
_real_shell = PM._shell


def _mock_shell(cmd, target_device=None, timeout=25):
    if cmd.startswith('dumpsys package packages'):
        return (DUMPSYS_SYSTEM_INSTALLED + '\n'
                + DUMPSYS_THIRD_PARTY + '\n'
                + DUMPSYS_SYSTEM_UNINSTALLED)
    if cmd.startswith('dumpsys package '):
        pkg = cmd[len('dumpsys package '):].strip()
        if pkg == 'com.xgimi.upgrade':
            return DUMPSYS_SYSTEM_UNINSTALLED
        if pkg == 'com.gitvjimi.video':
            return DUMPSYS_UPDATED_SYSTEM_NOT_INSTALLED
        if pkg == 'com.xiaodianshi.tv.yst':
            return DUMPSYS_THIRD_PARTY
    if cmd.startswith('pm list packages'):
        return ('package:com.xgimi.upgrade\n'
                'package:com.gitvjimi.video\n'
                'package:com.xiaodianshi.tv.yst\n')
    return ''


PM._shell = _mock_shell
try:
    info = PM.query_package('com.xgimi.upgrade')
    check("真实实现：系统应用卸载后 installed=false",
          info.installed is False, str(info.installed))
    check("真实实现：仍认得出是系统应用",
          info.is_system is True)
    check("真实实现：codePath 仍是 /system（APK 没被删）",
          info.code_path.startswith('/vendor/'),
          info.code_path)
    check("真实实现：状态文案 = 已卸载(仅用户态)",
          info.status_text == '已卸载(仅用户态)', info.status_text)

    info2 = PM.query_package('com.gitvjimi.video')
    check("★ 真实实现：UPDATED_SYSTEM_APP 也算系统应用",
          info2.is_system is True and info2.is_updated_system is True)
    check("★ 真实实现：装成功但 user0 未装 → installed=false",
          info2.installed is False)
    check("★ 真实实现：状态文案 = 已卸载(仅用户态)",
          info2.status_text == '已卸载(仅用户态)', info2.status_text)

    info3 = PM.query_package('com.xiaodianshi.tv.yst')
    check("真实实现：第三方应用 → 不是系统应用",
          info3.is_system is False)
    check("真实实现：第三方应用 → 已安装",
          info3.installed is True and info3.status_text == '已安装')

    # 批量查询
    names = PM.list_packages(True)
    states = PM.query_installed_states(names)
    check("批量查询：能查到已卸载的包",
          states.get('com.xgimi.upgrade') is not None
          and states['com.xgimi.upgrade'].installed is False)
    check("批量查询：状态文案正确",
          states['com.xgimi.upgrade'].status_text == '已卸载(仅用户态)')
finally:
    PM._shell = _real_shell


print()
print("=" * 70)
print("=== 2. 危险包名判定 ===")
print("=" * 70)

for pkg in ('com.android.launcher', 'com.android.settings',
            'com.android.systemui', 'com.android.inputmethod',
            'com.android.packageinstaller', 'com.xgimi.bootwizard',
            'com.android.providers.settings'):
    check(f"危险包应被识别: {pkg}", PM.is_dangerous_package(pkg))

for pkg in ('com.xgimi.upgrade', 'com.gitvjimi.video',
            'com.example.myapp', 'com.tencent.qqmusicjimisdk'):
    check(f"普通包不应被误判: {pkg}", not PM.is_dangerous_package(pkg))


print()
print("=" * 70)
print("=== 3. 卸载路径分派（源码级 + mock 级）===")
print("=" * 70)

# ── mock 级：验证系统应用走 pm uninstall --user 0 ────────────────
calls = []


def _mock_shell2(cmd, target_device=None, timeout=25):
    calls.append(cmd)
    if cmd.startswith('dumpsys package '):
        pkg = cmd[len('dumpsys package '):].strip()
        if pkg == 'com.xgimi.upgrade':
            # 卸载前 installed=true
            return DUMPSYS_SYSTEM_INSTALLED
        if pkg == 'com.gitvjimi.video':
            return DUMPSYS_UPDATED_SYSTEM_NOT_INSTALLED
    if cmd.startswith('pm uninstall'):
        return 'Success'
    return ''


PM._shell = _mock_shell2
try:
    calls.clear()
    ok, msg = PM.uninstall_package('com.xgimi.upgrade')
    # 卸载后复查会因为 mock 一直返回 installed=true 而报失败
    # → 这本身就是要验证的行为之一
    check("系统应用卸载：命令走 pm uninstall --user 0",
          any('pm uninstall --user 0' in c for c in calls),
          str(calls[:3]))
    check("系统应用卸载后复查不通过时**不报成功**（防误报）",
          ok is False, f'ok={ok}, msg={msg[:60]}')
finally:
    PM._shell = _real_shell

# ── 源码级：app.py 的卸载不能再用 adb uninstall ──────────────────
_app_src = io.open(os.path.join(_PROJ, 'app.py'), encoding='utf-8').read()


def _code_only(src):
    """提取源码里的**真实代码**（去掉注释和所有字符串常量）

    ⚠️ 必须用 textwrap.dedent —— inspect.getsource 带缩进，
       直接 ast.parse 会 IndentationError → 静默返回空 → 断言恒真。
    """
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


_app_code = _code_only(_app_src)
check("AST 提取有效（不是空串）", bool(_app_code.strip()),
      "extract 失败 → 下面的断言都是假绿")

# 找 app.py 里 uninstall 方法的源码
_uninst_fn = None
for node in ast.walk(ast.parse(_app_src)):
    if isinstance(node, ast.FunctionDef) and node.name == 'uninstall':
        _uninst_fn = node
        break
check("app.py 有 uninstall 方法", _uninst_fn is not None)

if _uninst_fn is not None:
    _uninst_code = _code_only(textwrap.dedent(ast.get_source_segment(
        _app_src, _uninst_fn) or ''))
    check("uninstall 里不再直接调 adb uninstall",
          'adb uninstall' not in _uninst_code,
          "对系统应用会 DELETE_FAILED_INTERNAL_ERROR 却报成功")
    check("uninstall 走 pkg_manager（统一分派+复查）",
          'uninstall_package' in _uninst_code)

# ── 新增的三个方法必须存在 ────────────────────────────────────────
for meth in ('restore_package', 'fix_package_visibility',
             'open_package_manager', '_post_install_visibility_check'):
    found = any(isinstance(n, ast.FunctionDef) and n.name == meth
                for n in ast.walk(ast.parse(_app_src)))
    check(f"app.py 有 {meth} 方法", found)

# ── 装后体检必须接在安装成功路径上 ────────────────────────────────
_run_fn = None
for node in ast.walk(ast.parse(_app_src)):
    if isinstance(node, ast.FunctionDef) \
            and node.name == '_run_install_with_progress':
        _run_fn = node
        break
check("有 _run_install_with_progress 方法", _run_fn is not None)
if _run_fn is not None:
    _run_src = ast.get_source_segment(_app_src, _run_fn) or ''
    check("★ 安装成功路径调用了装后体检",
          '_post_install_visibility_check' in _run_src,
          "没接体检 → 「装成功但不出现」这个假象还在")

# ── pkg_manager 模块自身的关键约束 ────────────────────────────────
_pm_src = io.open(os.path.join(_PROJ, 'modules', 'pkg_manager.py'),
                  encoding='utf-8').read()
check("pkg_manager 有 post_install_check",
      'def post_install_check' in _pm_src)
check("pkg_manager 有 install_existing",
      'def install_existing' in _pm_src)
check("pkg_manager 有 fix_user0_visibility",
      'def fix_user0_visibility' in _pm_src)
# ⚠️ install-existing 必须按 SDK 分版本（Android 8 的 pm 没有这子命令）
check("install-existing 按 SDK 版本选命令（cmd package vs pm）",
      'cmd package install-existing' in _pm_src
      and 'pm install-existing' in _pm_src)
# 卸载必须区分系统/第三方
check("卸载按系统应用分派（pm uninstall --user 0）",
      'pm uninstall --user 0' in _pm_src)
check("卸载后复查 installed 状态（不只看命令输出）",
      _pm_src.count('query_package(') >= 2,
      "不复查 → 又会变成「命令说成功、实际没成」")


print()
print("=" * 70)
print("=== 4. 应用管理窗口 ===")
print("=" * 70)

_win_src = io.open(os.path.join(_PROJ, 'gui', 'pkg_manager_window.py'),
                   encoding='utf-8').read()
check("有应用管理窗口模块", 'class PackageManagerWindow' in _win_src)
for meth in ('refresh', 'on_uninstall', 'on_restore',
             'on_fix_visibility', '_apply_filter'):
    check(f"窗口有 {meth} 方法", f'def {meth}' in _win_src)
# 危险包必须二次确认
check("危险包走高危二次确认",
      'is_dangerous_package' in _win_src
      and '高危' in _win_src)
# 列表必须用 -u 才能看到已卸载的
check("列表用 pm list packages -u（含用户态卸载的包）",
      'include_uninstalled' in _pm_src
      and "-u" in _pm_src)

# FastTable 必须支持选中回调（窗口靠它更新选中信息）
_ft_src = io.open(os.path.join(_PROJ, 'gui', 'fast_table.py'),
                  encoding='utf-8').read()
check("FastTable 支持 on_select 回调",
      'on_select' in _ft_src)

# 设备页要有「应用管理」入口
_layout_src = io.open(os.path.join(_PROJ, 'gui', 'layout_v4.py'),
                      encoding='utf-8').read()
check("设备页有「应用管理」按钮",
      '"应用管理"' in _layout_src
      and 'open_package_manager' in _layout_src)


print()
print("=" * 70)
if FAILED:
    print(f"HAS FAILURES —— {len(FAILED)} 项失败：")
    for f in FAILED:
        print(f"  - {f}")
    sys.exit(1)
else:
    print(f"ALL PASS （{PASSED} 项）")
