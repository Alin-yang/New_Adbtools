"""
配置管理模块
统一管理应用的所有配置参数，避免硬编码
"""
import os

class Config:
    """应用配置类"""
    
    # 默认路径配置
    DEFAULT_LOG_PATH = "D:\\adbtool_log\\logs"
    DEFAULT_ANR_PATH = "D:\\adbtool_log\\anr_files"
    DEFAULT_SCREENSHOT_PATH = "D:\\adbtool_log\\screenshots"
    DEFAULT_RECORD_PATH = "D:\\adbtool_log\\records"
    
    @staticmethod
    def get_actual_path(default_path):
        """获取实际路径，如果D盘存在则使用D:\adbtool_log，否则使用当前目录"""
        import os
        if os.path.exists("D:\\") and default_path.startswith("D:\\adbtool_log"):
            # 如果是D:\adbtool_log开头的路径且D盘存在，则使用原路径
            base_path = "D:\\adbtool_log"
            subfolder = os.path.relpath(default_path, "D:\\adbtool_log")
            return os.path.join(base_path, subfolder)
        else:
            # 否则使用当前目录下的同名子目录
            base_path = os.getcwd()
            if default_path.startswith("D:\\adbtool_log"):
                subfolder = os.path.relpath(default_path, "D:\\adbtool_log")
                return os.path.join(base_path, subfolder)
            else:
                return default_path
    
    # 性能优化的缓存配置
    CACHE_TIMEOUT = 180  # 减少缓存超时时间到 3 分钟
    DEVICE_CACHE_TIMEOUT = 3  # 设备连接状态缓存超时减少到 3 秒
    MAX_CACHE_SIZE = 50  # 减少最大缓存条目数
    CACHE_CLEANUP_INTERVAL = 120  # 增加清理间隔到 2 分钟
        
    # 设备监控配置
    DEVICE_MONITOR_INTERVAL = 3  # 设备监控检查间隔（秒）
    DEVICE_MONITOR_ENABLED = True  # 默认启用设备监控
    # 连续多少次空快照才判定「设备真的断开」（去抖，防止 adb 查询抖动造成误报）
    DEVICE_DISCONNECT_STREAK = 3
    # 设备列表查询（adb devices）超时时间（秒）
    DEVICE_QUERY_TIMEOUT = 5
    
    # IP历史记录配置
    MAX_IP_HISTORY = 10  # 最大IP历史记录数
    IP_HISTORY_FILE = "ip_history.txt"
    # 设备信息缓存（IP → 型号/系统版本）
    # ⚠️ 为什么要持久化：离线设备查不到 getprop，
    #    但用户切设备时要知道「这个 IP 是哪台机器」。
    #    在线时拉一次型号存下来，之后离线了也能显示。
    DEVICE_INFO_FILE = "device_info.json"
    
    # 包名历史记录配置
    MAX_PKG_HISTORY = 10  # 最大包名历史记录数（保留最近10个）
    PKG_HISTORY_FILE = "pkg_history.txt"
    
    # 界面配置
    # ── v4 布局（默认）────────────────────────────────────────────
    # v4 是「左侧导航 + 工作区 + 底部终端横条」的三段式：
    #   侧栏 140 + 工作区 ~1060，终端横条**跨整宽**贴在窗口底部。
    # 高度 680：性能页要放「采样控制 + 6 张指标卡 + 明细表(9行) + 线程表(7行)」，
    #   680 能完整放下；再矮就需要滚动，工作区会显得局促。
    # 终端可折叠（Ctrl+B），折叠后工作区**纵向**铺满（横向一直就是满的）。
    WINDOW_GEOMETRY = "1200x680"
    MIN_WINDOW_SIZE = (1024, 580)
    # 终端面板的默认**高度**（v5.4.15：终端从右侧竖条改为底部横条）
    # ⚠️ v5.4.15 之前是 TERMINAL_WIDTH=300（右侧竖条宽度），
    #    用户反馈「输出框太窄，横向展示不了更多日志」→ 改成底部横条。
    #    现在终端高度与主区宽度**不再此消彼长**（横条占的是高度不是宽度），
    #    但高度会挤占工作区 → 所以给默认值 + 允许拖拽调整。
    #
    # ⚠️ 默认值 **180**（不是 240）：
    #    窗口 680 - 顶栏 46 - 终端 180 = 工作区 454px，
    #    性能页要放「固定区(两个表格) 300px + 上方滚动区 180px」= 480px。
    #    终端给 240 时工作区只剩 394px → 上方内容被挤到几乎看不见（实测回归）。
    #    用户要的是**横向**空间，不是纵向 → 默认给矮一点，需要时拖高。
    TERMINAL_HEIGHT = 240
    # 终端高度拖拽的上下限
    TERMINAL_MIN_HEIGHT = 120
    TERMINAL_MAX_HEIGHT = 520
    # 左侧导航栏宽度
    # ⚠️ v5.4.4 从 188 收窄到 140：
    #    实测侧边栏各元素的需求宽度 ——
    #      导航项   = 图标(14) + 文字(52) + padx(16) ≈ 100px
    #      品牌区   = 「ADB Tool」(78) + padx(23) ≈ 101px（版本号已改第二行）
    #      底部     = 「☀ 浅色模式」(74) + padx(16) ≈ 90px（设备数已改堆叠）
    #    之前 188px 里有 ~90px 是「ADB Tool」+「v5.4.3」横排浪费掉的，
    #    而导航项实际只需要 100px。省下的 48px 全给顶栏和工作区。
    SIDEBAR_WIDTH = 140

    # 应用版本号（标题栏显示，与 README 版本历史保持一致）
    # v4.0 = 界面完全重构（工作台布局 + 深/浅主题系统）
    # v4.1 = 字体锐化（DPI 感知 + 像素字号）+ 按钮可见性 + 对比度调校
    # v4.2 = 顶栏精简（去掉重复折叠按钮）+ 包名框加宽
    # v5.0 = 性能监控模块完全重写（口径修正 + 测试报告 + 场景阈值）
    # v5.1 = 修复实时刷新失效（UI 队列泵改为常驻，主线程启动）
    # v5.2 = 修复精简 ROM / 慢设备上的安装失败（busybox 回退、动态超时、
    #        pm install 心跳、Success 即时判定）
    # v5.3 = 顶栏恢复「刷新」按钮 + 压缩连接/断开按钮宽度 + 修两处失效测试
    APP_VERSION = "5.4.23"

    # 进度条配置
    PROGRESS_BAR_LENGTH = 150
    
    # 性能优化的线程池配置
    MIN_THREAD_WORKERS = 3  # 增加最小线程数
    MAX_THREAD_WORKERS = 8   # 减少最大线程数避免过度竞争
    THREAD_WORKERS_RATIO = 4  # 调整任务数/工作线程数比例
    
    # 文件操作配置
    MAX_INSTALL_RETRIES = 2  # 减少安装重试次数
    FILE_OPERATION_TIMEOUT = 20  # 减少文件操作超时时间

    # 安装配置
    INSTALL_TIMEOUT = 900        # 单次安装最长耗时（秒），15 分钟
    INSTALL_RETRIES = 2          # 安装失败后的重试次数
    INSTALL_REMOTE_TMP = "/data/local/tmp/_adbtool_install.apk"  # 设备端临时 APK 路径
    INSTALL_HEARTBEAT = 10       # 安装过程无输出时的心跳提示间隔（秒）

    # ⚠️⚠️ 安装后的**状态核对**必须退避重试（v5.4.23，TCL 实测踩出来的）
    #    TCL ROM（Android 11 + com.tcl.guard）上 `pm install` /
    #    `adb install` 会报 INSTALL_FAILED_VERIFICATION_FAILURE，
    #    但安装**其实已经完成** —— PackageManager 报 "Integrity check passed"，
    #    真正拒绝的是 packageinstaller 的 PmStrategy（准入策略），
    #    而 PackageInstallerSession 明确说
    #    "Ignoring abandon after commit relinquished control"
    #    → 会话已提交，拦截**没有回滚**安装。
    #    报错瞬间查设备状态查不到，几十秒后才查得到。
    #    → 只查一次会把成功误报成失败。
    #    默认 4 次 × 3 秒 = 最多等 12 秒。
    INSTALL_VERIFY_RETRIES = 4   # 状态核对的重试次数
    INSTALL_VERIFY_DELAY = 3     # 每次核对之间的间隔（秒）

    # ⚠️ 安装超时必须**按文件大小动态估算**，固定值在慢设备上必然超时。
    #    实测康佳电视（Android 5.1.1，CPU/存储都慢）：
    #      36 MB APK → adb push 约 36 秒 → pm install 约 195 秒（！）
    #    而早期版本的 push 超时只有 15 秒 → 必然误判失败，
    #    且残留的 push 进程还在跑，与后续 adb install 抢同一个文件，
    #    报出 "remote Is a directory" 这种看不懂的错误。
    #
    #    估算口径（保守）：
    #      传输：按 300 KB/s 折算（下限 120 秒，上限 900 秒）
    #      设备端安装：按 100 KB/s 折算（下限 180 秒，上限 1200 秒）
    INSTALL_PUSH_SPEED_KBPS = 300
    INSTALL_PUSH_MIN_TIMEOUT = 120
    INSTALL_PUSH_MAX_TIMEOUT = 900
    # ⚠️ 设备端安装比传输慢得多：实测同一台康佳电视上同一个 36MB APK，
    #    pm install 有时 195 秒、有时 429 秒还没返回（ROM 收尾慢）。
    #    这里按 60 KB/s 折算，比传输保守得多，宁可多等也不要误判失败。
    INSTALL_PM_SPEED_KBPS = 60
    INSTALL_PM_MIN_TIMEOUT = 240
    INSTALL_PM_MAX_TIMEOUT = 1500

    @classmethod
    def install_push_timeout(cls, apk_size: int) -> int:
        """按 APK 大小估算 push 超时（秒）"""
        est = int(apk_size / 1024 / cls.INSTALL_PUSH_SPEED_KBPS) + 30
        return max(cls.INSTALL_PUSH_MIN_TIMEOUT,
                   min(cls.INSTALL_PUSH_MAX_TIMEOUT, est))

    @classmethod
    def install_pm_timeout(cls, apk_size: int) -> int:
        """按 APK 大小估算设备端 pm install 超时（秒）"""
        est = int(apk_size / 1024 / cls.INSTALL_PM_SPEED_KBPS) + 60
        return max(cls.INSTALL_PM_MIN_TIMEOUT,
                   min(cls.INSTALL_PM_MAX_TIMEOUT, est))
    
    # 性能优化的ADB命令配置
    ADB_COMMAND_TIMEOUT = 15  # 减少ADB命令超时时间
    MAX_ADB_RETRIES = 2  # 减少ADB命令最大重试次数
    
    # 国际化配置（仅保留中文）
    DEFAULT_LANGUAGE = "zh"
    
    @classmethod
    def get_history_file_path(cls, app_instance=None) -> str:
        """获取IP历史记录文件的完整路径（存储到日志路径下的history目录）
        
        Args:
            app_instance: 应用实例，用于获取用户定义的日志路径
        """
        from utils import get_user_defined_log_path
        log_path = get_user_defined_log_path(app_instance)
        history_dir = os.path.join(log_path, "history")
        return os.path.join(history_dir, cls.IP_HISTORY_FILE)
    
    @classmethod
    def get_pkg_history_file_path(cls, app_instance=None) -> str:
        """获取包名历史记录文件的完整路径（存储到日志路径下的history目录）
        
        Args:
            app_instance: 应用实例，用于获取用户定义的日志路径
        """
        from utils import get_user_defined_log_path
        log_path = get_user_defined_log_path(app_instance)
        history_dir = os.path.join(log_path, "history")
        return os.path.join(history_dir, cls.PKG_HISTORY_FILE)

    @classmethod
    def get_device_info_file_path(cls, app_instance=None) -> str:
        """获取设备信息缓存文件的完整路径（IP → 型号/系统版本）

        ⚠️ 离线设备查不到 getprop，只能靠之前在线时缓存下来的信息 ——
           否则切换设备时只看到 IP，看不出是哪台机器。

        Args:
            app_instance: 应用实例，用于获取用户定义的日志路径
        """
        from utils import get_user_defined_log_path
        log_path = get_user_defined_log_path(app_instance)
        history_dir = os.path.join(log_path, "history")
        return os.path.join(history_dir, cls.DEVICE_INFO_FILE)

    # 性能监控告警配置（连续超阈值若干次才告警，避免毛刺误报）
    PERF_ALERT_CPU_PERCENT = 80   # 进程 CPU% 告警线（多核设备可比 100% 高）
    PERF_ALERT_MEM_MB = 800       # PSS 内存(MB) 告警线
    PERF_ALERT_STREAK = 3         # 连续多少次采样超阈值才触发告警

    # 投屏配置
    SCRCPY_PATH = "tools\\scrcpy\\scrcpy.exe"  # scrcpy 可执行文件路径
    SCRCPY_BITRATE = "8M"  # 默认码率
    SCRCPY_MAX_SIZE = "1920"  # 最大尺寸
    SCRCPY_MAX_FPS = "30"  # 最大帧率

    # 投屏参数可选项（用户在「投屏」Tab 里选）
    # ⚠️ 之前这三个值写死在代码里，投屏卡顿/模糊时用户唯一能做的
    #    就是改代码重新打包 —— 没有任何自救手段。
    SCRCPY_BITRATE_OPTIONS = ["2M", "4M", "8M", "16M", "24M"]
    SCRCPY_MAX_SIZE_OPTIONS = ["720", "1080", "1440", "1920", "0"]  # 0 = 保持原始分辨率
    SCRCPY_MAX_FPS_OPTIONS = ["15", "24", "30", "60"]
    SCRCPY_SIZE_LABELS = {
        "720": "720p (标清)",
        "1080": "1080p (全高清)",
        "1440": "1440p (2K)",
        "1920": "1920 (全高清以上)",
        "0": "原始分辨率 (不缩放)",
    }
    
    @classmethod
    def ensure_directories(cls, app_instance=None) -> None:
        """确保所有必要的目录都存在
        
        Args:
            app_instance: 应用实例，用于获取用户定义的日志路径
        """
        from utils import get_user_defined_log_path
        log_path = get_user_defined_log_path(app_instance)
        history_dir = os.path.join(log_path, "history")  # 历史数据专用目录
        
        directories = [
            cls.get_actual_path(cls.DEFAULT_LOG_PATH),
            cls.get_actual_path(cls.DEFAULT_ANR_PATH),
            cls.get_actual_path(cls.DEFAULT_SCREENSHOT_PATH),
            cls.get_actual_path(cls.DEFAULT_RECORD_PATH),
            log_path,  # 用户定义的日志路径
            history_dir,  # 历史数据目录（存放IP和包名历史文件）
            "tools\\scrcpy"  # scrcpy 工具目录
        ]
        for directory in directories:
            os.makedirs(directory, exist_ok=True)

# 中文界面文本配置
UI_TEXTS = {
    "window_title": "ADB Tool",
    "ip_label": "IP 地址:",
    "package_label": "应用包名:",
    "apk_label": "APK 文件:",
    "log_path_label": "数据存储路径:",
    "browse_apk": "选择安装包路径",
    "browse_log": "选择数据存储路径",
    "connect_adb": "连接 ADB",
    "disconnect_adb": "断开所有ADB连接",
    "show_help": "查看使用说明",
    "force_install": "强制安装apk",
    "uninstall": "卸载当前包名应用",
    "package_list": "获取已安装应用包名列表",
    "clear_cache": "清除应用缓存",
    "root_device": "获取Root权限",
    "pull_anr": "导出ANR文件",
    "remount": "重新挂载分区",
    "get_version": "获取当前包名版本号",
    "reboot": "重启设备",
    "android_version": "获取Android版本号",
    "log_clear": "清除日志缓存",
    "get_package_name": "获取当前打开应用包名",
    "screencap": "截取当前屏幕",
    "get_serial": "获取设备串号",
    "start_logcat": "启动日志捕获",
    "stop_logcat": "停止日志捕获",
    "kill_process": "终止当前包名所有进程",
    "get_package_path": "获取当前包名应用安装路径",
    "show_commands": "功能按键原始执行命令",
}