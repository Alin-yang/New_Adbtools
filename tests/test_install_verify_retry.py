"""安装结果核对：延迟落盘场景（v5.4.23）

回归的真实事故（TCL 电视 Android 11 + com.tcl.guard）：
    `pm install` / `adb install` 都报 `INSTALL_FAILED_VERIFICATION_FAILURE`，
    但**安装其实已完成**：
      - PackageManager 日志 `Integrity check passed for file:///data/app/vmdl*.tmp`
      - 真正拒绝的是 packageinstaller 的 `PmStrategy`（准入策略层 mAllow=false）
      - PackageInstallerSession `Ignoring abandon after commit relinquished control`
        → 会话已提交，拦截**没有回滚**安装
    报错瞬间查设备状态**查不到**，几十秒后才查得到。
    → 旧实现只核对一次 → 把成功误报成失败。

本测试覆盖：
  ① 核对必须**重试**（不是查一次就下结论）
  ② `dumpsys` 查不到 versionCode 时，用 `pm list packages` 兜底
  ③ versionCode 低于待装版本 → 判定失败（不能误报成功）
  ④ 包名都拿不到 → 明确失败
  ⑤ 安装流程要把核对的重试参数传进去
"""
import sys, os, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import utils
import config

ok = True


def check(name, cond, extra=""):
    global ok
    print(("  PASS  " if cond else "  FAIL  ") + name + (("  -> " + str(extra)) if extra else ""))
    if not cond:
        ok = False


# ── 桩：替换 utils 内部的设备查询 ─────────────────────
_real_version_code = utils.get_installed_version_code
_real_listed = utils._is_package_listed
_real_apk_code = utils.get_apk_version_code
_real_sleep = time.sleep

calls = {"version": 0, "listed": 0, "sleep": 0}


def restore():
    utils.get_installed_version_code = _real_version_code
    utils._is_package_listed = _real_listed
    utils.get_apk_version_code = _real_apk_code
    time.sleep = _real_sleep


def fake_sleep(s):
    calls["sleep"] += 1


# ══════════════════════════════════════════════════════
print("=== 1. 延迟落盘：前 N 次查不到，第 N+1 次查���到 ===")
# ══════════════════════════════════════════════════════
calls.update(version=0, listed=0, sleep=0)
utils.get_apk_version_code = lambda p: 224531
time.sleep = fake_sleep


def version_delayed(pkg, dev=None):
    calls["version"] += 1
    # 前 3 次查不到（设备端还在落盘），第 4 次才可见
    return 224531 if calls["version"] >= 4 else None


utils.get_installed_version_code = version_delayed
utils._is_package_listed = lambda pkg, dev=None: calls["version"] >= 2

ok_res, msg = utils.verify_install_result(
    "x.apk", "com.tcl.qiyiguo", "192.168.0.37:5555", retries=4, retry_delay=3)

check("延迟落盘最终判定为成功", ok_res is True, msg)
check("确实重试了多次（不是查一次就放弃）", calls["version"] >= 4,
      f"version 查询次数={calls['version']}")
check("重试之间有退避等待", calls["sleep"] >= 1, f"sleep 次数={calls['sleep']}")
check("成功信息含包名", "com.tcl.qiyiguo" in msg, msg)

# ══════════════════════════════════════════════════════
print("\n=== 2. dumpsys 查不到 versionCode，但 pm list 里有 → 兜底成功 ===")
# ══════════════════════════════════════════════════════
calls.update(version=0, listed=0, sleep=0)
utils.get_installed_version_code = lambda pkg, dev=None: None
utils._is_package_listed = lambda pkg, dev=None: True

ok_res, msg = utils.verify_install_result(
    "x.apk", "com.tcl.qiyiguo", "192.168.0.37:5555", retries=3, retry_delay=1)
check("list packages 兜底判定成功", ok_res is True, msg)
check("提示里说明了版本号尚未可查", "尚未可查" in msg or "已列出" in msg, msg)

# ══════════════════════════════════════════════════════
print("\n=== 3. 设备上是旧版本（versionCode 更低）→ 必须判失败 ===")
# ══════════════════════════════════════════════════════
calls.update(version=0, listed=0, sleep=0)
utils.get_installed_version_code = lambda pkg, dev=None: 100
utils._is_package_listed = lambda pkg, dev=None: True

ok_res, msg = utils.verify_install_result(
    "x.apk", "com.tcl.qiyiguo", "192.168.0.37:5555", retries=2, retry_delay=1)
check("旧版本不被误判为成功", ok_res is False, msg)
check("失败原因说明了版本号对比", "低于待装" in msg, msg)

# ══════════════════════════════════════════════════════
print("\n=== 4. 完全没装 → 判定失败 ===")
# ══════════════════════════════════════════════════════
calls.update(version=0, listed=0, sleep=0)
utils.get_installed_version_code = lambda pkg, dev=None: None
utils._is_package_listed = lambda pkg, dev=None: False

ok_res, msg = utils.verify_install_result(
    "x.apk", "com.tcl.qiyiguo", "192.168.0.37:5555", retries=2, retry_delay=1)
check("未安装判定失败", ok_res is False, msg)
check("失败原因含「未找到」", "未找到" in msg, msg)

# ══════════════════════════════════════════════════════
print("\n=== 5. 包名拿不到 → 明确失败（不猜） ===")
# ══════════════════════════════════════════════════════
_real_extract = utils.extract_package_name_from_apk
utils.extract_package_name_from_apk = lambda p: None
ok_res, msg = utils.verify_install_result("x.apk", None, "dev", retries=2, retry_delay=1)
check("包名缺失时明确失败", ok_res is False, msg)
check("提示说明无法确定包名", "包名" in msg, msg)
utils.extract_package_name_from_apk = _real_extract

# ══════════════════════════════════════════════════════
print("\n=== 6. 配置项存在且合理 ===")
# ══════════════════════════════════════════════════════
check("有 INSTALL_VERIFY_RETRIES 配置", hasattr(config.Config, "INSTALL_VERIFY_RETRIES"))
check("有 INSTALL_VERIFY_DELAY 配置", hasattr(config.Config, "INSTALL_VERIFY_DELAY"))
check("重试次数 >= 2（否则等于没修）",
      getattr(config.Config, "INSTALL_VERIFY_RETRIES", 0) >= 2,
      getattr(config.Config, "INSTALL_VERIFY_RETRIES", None))
check("退避间隔 >= 1 秒", getattr(config.Config, "INSTALL_VERIFY_DELAY", 0) >= 1,
      getattr(config.Config, "INSTALL_VERIFY_DELAY", None))
check("总核对等待时间在 5~30 秒之间",
      5 <= config.Config.INSTALL_VERIFY_RETRIES * config.Config.INSTALL_VERIFY_DELAY <= 30,
      config.Config.INSTALL_VERIFY_RETRIES * config.Config.INSTALL_VERIFY_DELAY)

# ══════════════════════════════════════════════════════
print("\n=== 7. app.py 调用处传了重试参数 ===")
# ══════════════════════════════════════════════════════
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "app.py"), encoding="utf-8") as f:
    app_src = f.read()

check("app.py 调用 verify_install_result 时传了 retries",
      "retries=Config.INSTALL_VERIFY_RETRIES" in app_src)
check("app.py 调用时传了 retry_delay",
      "retry_delay=Config.INSTALL_VERIFY_DELAY" in app_src)
check("状态提示里说明了会等待",
      "最多等待" in app_src)
check("VERIFICATION_FAILURE 有专门的用户提示",
      "INSTALL_FAILED_VERIFICATION_FAILURE" in app_src and "准入" in app_src)

restore()

print()
print("=" * 60)
print("ALL PASS" if ok else "HAS FAILURES")
print("=" * 60)
sys.exit(0 if ok else 1)
