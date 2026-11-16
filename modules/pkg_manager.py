"""包管理：应用状态查询与卸载/恢复

⚠️ **为什么需要这个模块**（v5.4.13，真机实测发现）：

Android 有**两套完全不同的「卸载」语义**，搞混会出大问题：

| 命令 | 第三方应用 | 系统应用（预装） |
|---|---|---|
| `adb uninstall <pkg>` | 真正删除 APK | ❌ 失败 `DELETE_FAILED_INTERNAL_ERROR` |
| `pm uninstall --user 0 <pkg>` | 真正删除 APK | ✅ Success（只标记 user0 未安装，APK 留在 /system） |

**用户实测到的「装成功但列表里没有」**，根因就是这两套语义打架：

1. `pm uninstall --user 0 com.xgimi.video` → 标记 user 0 未安装
   （APK 还在 /system，codePath 不变）
2. 再 `adb install -r xxx.apk` → 返回 **Success**，
   codePath 变成 /data/app/...，flags 多了 `UPDATED_SYSTEM_APP`
   （APK 确实装进去了）
3. **但 user 0 的卸载标记没被清除** —— 因为从 PackageManager 视角看
   「这应用已经装过了，你只是更新了它」
   → `installed=false` → 不在 `pm list packages` 里
   → launcher 解析不到 → 应用列表里根本没有、也打不开

✅ 修复手段：`cmd package install-existing --user 0 <pkg>`
   （Android 8.0 的 `pm` **没有** `install-existing` 子命令，必须走 `cmd`）

⚠️ **状态判定必须集中在这里**：卸载、恢复、装后体检、应用列表
   都要用同一份「installed 状态」判定 —— 否则又会出现
   「UI 说了、实际没做」（和 v5.4.9 的连接判定、v5.4.11 的基线保存同类）。
"""

import re
import subprocess
from typing import Dict, List, Optional, Tuple

# 危险包名关键词（命中则二次确认 + 明确警告）
#
# ⚠️ 这些应用卸了可能导致电视变砖（桌面/输入框/设置/配对服务…）
#    不硬性阻止（用户有权限，工具不该替用户做决定），
#    但必须把风险说清楚。
DANGEROUS_KEYWORDS = (
    'launcher',        # 桌面（卸了进不去主界面）
    'systemui',        # 系统 UI（状态栏/导航栏）
    'settings',        # 设置
    'phone',           # 电话
    'inputmethod',     # 输入法
    'ime',             # 输入法（部分厂商后缀）
    'packageinstaller',# 安装器（装不了新应用）
    'provision',       # 开机引导
    'permission',      # 权限控制器
    'storage',         # 存储提供者
    'bluetooth',
    'wifi',
    'vending',         # Play 商店
    'bootwizard',      # 开机向导
    'setupwizard',
    'certinstaller',
    'defaultcontainer',
)


# ----------------------------------------------------------------------
# 判定一个包名是否「危险」
# ----------------------------------------------------------------------
def is_dangerous_package(pkg: str) -> bool:
    """包名是否命中危险名单

    Args:
        pkg: 包名

    Returns:
        True = 命中（需要二次确认 + 风险警告）
    """
    if not pkg:
        return False
    low = pkg.lower()
    return any(k in low for k in DANGEROUS_KEYWORDS)


# ----------------------------------------------------------------------
# 设备 SDK 版本
# ----------------------------------------------------------------------
def get_sdk_version(target_device: Optional[str] = None) -> Optional[int]:
    """取设备的 SDK 版本（Android API level）

    ⚠️ 为什么需要：恢复安装的命令在 Android 8.0 上必须走
       `cmd package install-existing`（`pm` 没有这个子命令），
       Android 7 以下才用 `pm install-existing`。

    Returns:
        API level（如 26）；取不到返回 None
    """
    cmd = 'adb'
    if target_device:
        cmd += f' -s {target_device}'
    cmd += ' shell getprop ro.build.version.sdk'
    try:
        r = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=10)
        out = (r.stdout or b'').decode('utf-8', errors='ignore').strip()
        out = out.splitlines()[-1].strip() if out else ''
        if out.isdigit():
            return int(out)
    except Exception:
        pass
    return None


# ----------------------------------------------------------------------
# 包属性查询
# ----------------------------------------------------------------------
class PackageInfo:
    """一个包的状态信息

    Attributes:
        pkg: 包名
        installed: 对 user 0 是否已安装（**核心字段**）
        is_system: 是否系统应用（含 UPDATED_SYSTEM_APP）
        is_updated_system: 是否「系统应用的更新版」
        code_path: 安装路径
        version_name: 版本名
        flags_raw: flags 原始串
        found: 是否在设备上找到这个包
    """

    __slots__ = ('pkg', 'installed', 'is_system', 'is_updated_system',
                 'code_path', 'version_name', 'flags_raw', 'found')

    def __init__(self, pkg: str, installed: bool = False,
                 is_system: bool = False, is_updated_system: bool = False,
                 code_path: str = '', version_name: str = '',
                 flags_raw: str = '', found: bool = False):
        self.pkg = pkg
        self.installed = installed
        self.is_system = is_system
        self.is_updated_system = is_updated_system
        self.code_path = code_path
        self.version_name = version_name
        self.flags_raw = flags_raw
        self.found = found

    @property
    def is_system_only(self) -> bool:
        """是否「纯系统应用」（APK 在 /system 或 /vendor，且不是更新版）"""
        return (self.is_system and not self.is_updated_system
                and (self.code_path.startswith('/system')
                     or self.code_path.startswith('/vendor')))

    @property
    def status_text(self) -> str:
        """给用户看的状态描述"""
        if not self.found:
            return '未找到'
        if not self.installed:
            return '已卸载(仅用户态)'
        if self.is_updated_system:
            return '已安装(系统应用更新版)'
        if self.is_system:
            return '已安装(系统应用)'
        return '已安装'

    def __repr__(self):
        return (f'<PackageInfo {self.pkg} installed={self.installed} '
                f'system={self.is_system} code={self.code_path}>')


def _shell(cmd: str, target_device: Optional[str] = None,
           timeout: int = 25) -> str:
    """跑一条 adb shell 命令，返回合并后的输出"""
    full = 'adb'
    if target_device:
        full += f' -s {target_device}'
    full += f' shell "{cmd}"'
    try:
        r = subprocess.run(full, shell=True, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
        return ((r.stdout or b'').decode('utf-8', errors='ignore')
                + (r.stderr or b'').decode('utf-8', errors='ignore'))
    except Exception:
        return ''


def query_package(pkg: str, target_device: Optional[str] = None) -> PackageInfo:
    """查单个包的完整状态

    ⚠️ **判定 installed 的关键**：必须解析 `dumpsys package <pkg>` 里的
       `User 0: ... installed=true/false` 那一行。
       - 不能用 `pm list packages`（默认只列 installed=true 的，看不到）
       - 不能用 `pm list packages -u` 后判断有没有（-u 把所有都列出来，
         分不清状态）
       - 不能用 `adb -s X get-state`（那是设备状态，不是包状态）

    Returns:
        PackageInfo（找不到时 found=False）
    """
    info = PackageInfo(pkg)
    if not pkg:
        return info

    out = _shell(f'dumpsys package {pkg}', target_device, timeout=30)
    if not out.strip():
        return info
    # 「Packages:」是总览段，后面是每个包的详情
    if 'Unable to find package' in out or 'Failure' in out[:200]:
        return info

    info.found = True

    # ── codePath（可能多个：更新版在 /data/app，原版在 /system）──
    paths = re.findall(r'codePath=(\S+)', out)
    if paths:
        # 优先取 /data/app 的（更新版），否则第一个
        data_paths = [p for p in paths if p.startswith('/data/app')]
        info.code_path = data_paths[0] if data_paths else paths[0]

    # ── flags ──
    m = re.search(r'flags=\[([^\]]*)\]', out)
    if m:
        info.flags_raw = m.group(1)
        info.is_system = 'SYSTEM' in info.flags_raw
        info.is_updated_system = 'UPDATED_SYSTEM_APP' in info.flags_raw

    # ── versionName ──
    m = re.search(r'versionName=(\S+)', out)
    if m:
        info.version_name = m.group(1)

    # ── ★ user 0 的 installed 状态（核心）──
    # dumpsys 里可能有多个 User N 段，取 User 0 的
    um = re.search(r'User 0:(.*?)(?=\n\s*User \d+:|\n\s*Package \[|\Z)',
                   out, re.S)
    if um:
        seg = um.group(1)
        im = re.search(r'installed=(\w+)', seg)
        if im:
            info.installed = (im.group(1) == 'true')
    else:
        # 老格式：没有 User 0 段时，退回看有没有 installed= 字段
        im = re.search(r'installed=(\w+)', out)
        if im:
            info.installed = (im.group(1) == 'true')
        else:
            # 兜底：能查到详情就算已安装
            info.installed = True

    return info


# ----------------------------------------------------------------------
# 批量查询
# ----------------------------------------------------------------------
def list_packages(include_uninstalled: bool = True,
                  target_device: Optional[str] = None
                  ) -> List[str]:
    """列出包名

    Args:
        include_uninstalled: True → 加 `-u`，包含「已卸载(仅用户态)」的包
            （⚠️ 默认的 `pm list packages` **只列 installed=true 的**，
            看不到用户态卸载的那些）
        target_device: 目标设备

    Returns:
        包名列表
    """
    cmd = 'pm list packages'
    if include_uninstalled:
        cmd += ' -u'
    out = _shell(cmd, target_device, timeout=30)
    pkgs = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith('package:'):
            name = line[len('package:'):].strip()
            if name:
                pkgs.append(name)
    return pkgs


def query_installed_states(pkg_names: List[str],
                           target_device: Optional[str] = None
                           ) -> Dict[str, PackageInfo]:
    """批量查多个包的 user 0 安装状态

    ⚠️ **性能**（v5.4.6 的教训）：逐包 `dumpsys package <pkg>` 是 N 条命令
       （300 个包 = 90 秒）。所以这里用**一条** `dumpsys package packages`
       拿全部（几百 KB，0.5 秒），再逐个解析。

    Returns:
        {包名: PackageInfo}
    """
    result: Dict[str, PackageInfo] = {}
    if not pkg_names:
        return result

    out = _shell('dumpsys package packages', target_device, timeout=60)
    if not out.strip():
        return result

    want = set(pkg_names)
    # 按包段落切分（每段以 "Package [xxx] (" 开头）
    for seg in re.split(r'(?=Package \[)', out):
        if not seg.startswith('Package ['):
            continue
        m = re.match(r'Package \[([^\]]+)\]', seg)
        if not m:
            continue
        name = m.group(1)
        if name not in want:
            continue

        info = PackageInfo(name, found=True)
        paths = re.findall(r'codePath=(\S+)', seg)
        if paths:
            data_paths = [p for p in paths if p.startswith('/data/app')]
            info.code_path = data_paths[0] if data_paths else paths[0]
        fm = re.search(r'flags=\[([^\]]*)\]', seg)
        if fm:
            info.flags_raw = fm.group(1)
            info.is_system = 'SYSTEM' in info.flags_raw
            info.is_updated_system = 'UPDATED_SYSTEM_APP' in info.flags_raw
        vm = re.search(r'versionName=(\S+)', seg)
        if vm:
            info.version_name = vm.group(1)

        um = re.search(r'User 0:(.*?)(?=\n\s*User \d+:|\n\s*Package \[|\Z)',
                       seg, re.S)
        seg_user0 = um.group(1) if um else seg
        im = re.search(r'installed=(\w+)', seg_user0)
        info.installed = (im.group(1) == 'true') if im else True
        result[name] = info

    # 没在输出里找到的 → 未找到
    for name in pkg_names:
        if name not in result:
            result[name] = PackageInfo(name, found=False)

    return result


# ----------------------------------------------------------------------
# 卸载 / 恢复
# ----------------------------------------------------------------------
def uninstall_package(pkg: str, target_device: Optional[str] = None,
                      timeout: int = 60) -> Tuple[bool, str]:
    """卸载一个包（**自动分派系统应用 / 第三方应用**）

    ⚠️ **为什么必须分派**（真机实测）：
       - 第三方应用：`adb uninstall` → 真删 APK
       - 系统应用  ：`adb uninstall` → `DELETE_FAILED_INTERNAL_ERROR`（失败）
                     `pm uninstall --user 0` → Success（只标记 user0 未安装）

       所以对系统应用必须用 `pm uninstall --user 0`。

    ⚠️ **不要用 `adb uninstall` 判断成败**：它对系统应用会返回
       `Failure [...]`，但如果命令封装层只看「命令是否执行成功」，
       就会误报成功。

    Returns:
        (是否成功, 说明文字)
    """
    info = query_package(pkg, target_device)
    if not info.found:
        return False, f'未找到应用: {pkg}'

    if info.is_system:
        # ★ 系统应用 → pm uninstall --user 0
        out = _shell(f'pm uninstall --user 0 {pkg}', target_device, timeout)
        out = out.strip()
        if 'Success' not in out:
            return False, f'卸载失败: {out[:200] or "(无输出)"}'
        # ★ 验证：user 0 的 installed 必须变成 false
        after = query_package(pkg, target_device)
        if after.installed:
            return False, ('卸载命令返回 Success，但复查发现应用对当前用户'
                           '仍然处于已安装状态（可能有其他用户仍在使用）')
        return True, ('已卸载（仅当前用户，APK 仍保留在系统分区，'
                      '可随时恢复）')

    # 第三方应用 → adb uninstall（真删）
    full = 'adb'
    if target_device:
        full += f' -s {target_device}'
    full += f' uninstall {pkg}'
    try:
        r = subprocess.run(full, shell=True, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=timeout)
        out = ((r.stdout or b'').decode('utf-8', errors='ignore')
               + (r.stderr or b'').decode('utf-8', errors='ignore')).strip()
    except Exception as e:
        return False, f'卸载失败: {e}'

    if 'Success' not in out:
        return False, f'卸载失败: {out[:200] or "(无输出)"}'

    # 验证：包应该查不到了，或 installed=false
    after = query_package(pkg, target_device)
    if after.found and after.installed:
        return False, ('卸载命令返回 Success，但复查发现应用仍然处于'
                       '已安装状态')
    return True, '已卸载'


def install_existing(pkg: str, target_device: Optional[str] = None,
                     timeout: int = 60) -> Tuple[bool, str]:
    """恢复一个「用户态卸载」的包（install-existing）

    ⚠️ **命令要按 SDK 版本选**（真机实测）：
       - Android 8.0 (SDK 26)：`pm` **没有** `install-existing` 子命令
         → 必须用 `cmd package install-existing --user 0 <pkg>`
       - 更老的版本：`pm install-existing --user 0 <pkg>`

    ⚠️ 什么时候需要它：
       - 系统应用被 `pm uninstall --user 0` 卸载后要恢复
       - **「装成功但列表里没有」的修复**（用户态标记没清）

    ⚠️⚠️ **重要限制：恢复的是「系统原版」，不是「更新版」**（真机实测）：
       实测 com.gitvjimi.video：
         - 更新版 14.4.0 在 /data/app/com.gitvjimi.video-xxx/
         - 系统原版 10.8.0 在 /vendor/priv-app/QiyiVideo
       执行 install-existing 后：
         - codePath → /vendor/priv-app/QiyiVideo
         - versionName → **10.8.0**（不是 14.4.0！）
         - 且 **/data/app 里的 14.4.0 被清掉了**
       → 也就是说：**如果之前装过更新版，恢复后版本会退回系统原版**。
         要用新版本，得**再装一次 APK**（此时 user 0 标记已清，
         安装会正常生效并出现在列表里）。

    Returns:
        (是否成功, 说明文字)
    """
    sdk = get_sdk_version(target_device)
    if sdk is not None and sdk >= 24:
        cmd = f'cmd package install-existing --user 0 {pkg}'
    else:
        cmd = f'pm install-existing --user 0 {pkg}'

    out = _shell(cmd, target_device, timeout).strip()
    low = out.lower()
    if 'installed for user' in low or 'success' in low:
        # 验证
        after = query_package(pkg, target_device)
        if after.installed:
            # ⚠️ 提醒：恢复的是系统原版，之前的更新版可能已丢失
            if after.is_updated_system:
                return True, '已恢复（对当前用户重新启用）'
            return True, ('已恢复（对当前用户重新启用）\n'
                          '注意：恢复的是系统分区里的原版，'
                          '若之前装过更新版，需要重新安装 APK')
        return False, f'命令返回成功，但复查仍为未安装状态: {out[:150]}'
    if 'unknown command' in low or 'not found' in low or 'usage' in low:
        return False, (f'设备不支持 install-existing（SDK {sdk}）: '
                       f'{out[:150]}')
    return False, f'恢复失败: {out[:200] or "(无输出)"}'


def fix_user0_visibility(pkg: str, target_device: Optional[str] = None,
                          timeout: int = 60) -> Tuple[bool, str]:
    """修复「APK 已安装但对 user 0 未安装」

    ⚠️ 这就是用户遇到的「装成功但不出现」的解药：
       APK 装进去了（/data/app/...，UPDATED_SYSTEM_APP），
       但 user 0 的卸载标记没清 → 列表里没有、打不开。

    Returns:
        (是否成功, 说明文字)
    """
    info = query_package(pkg, target_device)
    if not info.found:
        return False, f'未找到应用: {pkg}'
    if info.installed:
        return True, '该应用对当前用户已是已安装状态，无需修复'

    ok, msg = install_existing(pkg, target_device, timeout)
    if ok:
        return True, ('已修复可见性 —— 该应用现在会出现在应用列表中'
                      '（此前 APK 已安装但对当前用户处于未安装状态）')
    return False, msg


# ----------------------------------------------------------------------
# 装后体检
# ----------------------------------------------------------------------
def post_install_check(pkg: str, target_device: Optional[str] = None
                       ) -> Tuple[bool, str, bool]:
    """安装完成后体检：确认应用对当前用户**真的可见**

    ⚠️ **为什么需要**（v5.4.13，真机实测）：
       `adb install -r` 返回 Success **不代表用户能看到这个应用**。
       复现：
         1. `pm uninstall --user 0 <pkg>` → 标记 user 0 未安装
         2. `adb install -r <apk>` → 返回 **Success**
            codePath 变成 /data/app/...，flags 多了 UPDATED_SYSTEM_APP
         3. **但 `installed` 仍是 false** → 不在应用列表、launcher 解析不到
            → 用户看到「装成功了」，实际列表里没有、也打不开

       根因：卸载标记在 /data/system/users/0/package-restrictions.xml，
       `adb install` 不会清它（PM 视角是「更新已有应用」）。

    ⚠️ 和 `verify_install_result` 的区别：
       那个查 **versionCode**（装没装上），这个查 **user 0 可见性**
       （装上了但用户能不能用）—— **两个都要查，缺一不可**。

    Returns:
        (是否可见, 说明文字, 是否需要修复)
        - 可见   → (True,  "应用已安装且对当前用户可见", False)
        - 不可见 → (False, "…", True)   ← 需要 install-existing 修复
    """
    if not pkg:
        return True, '', False

    info = query_package(pkg, target_device)
    if not info.found:
        return True, '', False

    if info.installed:
        return True, '', False

    return False, (
        '⚠️ APK 已安装，但该应用对当前用户(user 0)处于**未安装**状态\n'
        f'  包名: {pkg}\n'
        f'  原因: 之前用 `pm uninstall --user 0` 卸载过，卸载标记还在\n'
        '        （/data/system/users/0/package-restrictions.xml）\n'
        '  表现: 应用列表里看不到这个应用，也打不开\n'
        '  解决: 点「修复可见性」（= install-existing --user 0）\n'
        '        ⚠️ 修复后运行的是系统分区里的原版，'
        '如需新版请重新安装 APK'
    ), True
