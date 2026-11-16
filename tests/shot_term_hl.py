"""截终端高亮效果（开发辅助）"""
import sys
import os
import time

sys.path.insert(0, r'D:\Projects\New_Adbtools')
import tkinter as tk
from app import ADBToolApp
from gui import layout_v4 as layout

root = tk.Tk()
root.geometry('1180x820+30+30')
app = ADBToolApp(root, layout)
for _ in range(5):
    root.update_idletasks(); root.update()
lay = app.layout_instance

# 展开终端（只在折叠时才展开）
if getattr(lay, '_terminal_collapsed', False):
    lay._toggle_terminal()
for _ in range(8):
    root.update_idletasks(); root.update()

# 灌一些日志（模拟 logcat 流入）
for i in range(12):
    app.status_text.insert(
        tk.END,
        f'11-16 16:20:1{i}.592 E/mali_winsys( 2615): invalidate private_data!\n',
        'error')
for i in range(6):
    app.status_text.insert(
        tk.END,
        f'11-16 16:20:2{i}.101 W/ContextImpl( 3129): Calling a method\n',
        'warning')
app.status_text.insert(
    tk.END,
    '11-16 16:20:30.220 I/ActivityManager( 2424): Start proc com.demo\n', 'info')
for _ in range(8):
    root.update_idletasks(); root.update()

# 设关键字
app.log_search_var.set('mali_winsys')
for _ in range(25):
    root.update_idletasks(); root.update(); time.sleep(0.05)
hl = lay._log_hl
print('命中:', len(hl.hits), '计数:', app.log_search_count.cget('text'))

for _ in range(12):
    root.update(); time.sleep(0.03)

import ctypes
import ctypes.wintypes
import struct
import zlib
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
rect = ctypes.wintypes.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(rect))
w, h = rect.right - rect.left, rect.bottom - rect.top
hdc = user32.GetWindowDC(hwnd)
mdc = gdi32.CreateCompatibleDC(hdc)
bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
gdi32.SelectObject(mdc, bmp)
gdi32.BitBlt(mdc, 0, 0, w, h, hdc, 0, 0, 0x00CC0020)


class BIH(ctypes.Structure):
    _fields_ = [("biSize", ctypes.wintypes.DWORD),
                ("biWidth", ctypes.wintypes.LONG),
                ("biHeight", ctypes.wintypes.LONG),
                ("biPlanes", ctypes.wintypes.WORD),
                ("biBitCount", ctypes.wintypes.WORD),
                ("biCompression", ctypes.wintypes.DWORD),
                ("biSizeImage", ctypes.wintypes.DWORD),
                ("biXPelsPerMeter", ctypes.wintypes.LONG),
                ("biYPelsPerMeter", ctypes.wintypes.LONG),
                ("biClrUsed", ctypes.wintypes.DWORD),
                ("biClrImportant", ctypes.wintypes.DWORD)]


bi = BIH()
bi.biSize = ctypes.sizeof(BIH)
bi.biWidth = w
bi.biHeight = -h
bi.biPlanes = 1
bi.biBitCount = 32
bi.biCompression = 0
buf = ctypes.create_string_buffer(w * h * 4)
gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
raw = bytearray()
for y in range(h):
    raw.append(0)
    row = buf[y * w * 4:(y + 1) * w * 4]
    for x in range(w):
        raw += bytes((row[x * 4 + 2], row[x * 4 + 1], row[x * 4]))


def chunk(tag, data):
    c = struct.pack('>I', len(data)) + tag + data
    return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)


png = (b'\x89PNG\r\n\x1a\n'
       + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
       + chunk(b'IDAT', zlib.compress(bytes(raw), 6))
       + chunk(b'IEND', b''))
out = r'D:\Projects\New_Adbtools\tests\_shots_v4\term_hl.png'
open(out, 'wb').write(png)
print('saved', out)
root.destroy()
