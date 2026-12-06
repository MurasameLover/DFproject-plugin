#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
键位插件 —— 东方绯想天 / 东方非想天则 (th105 / th123)
======================================================

功能
----
  * 图形界面里点一下、敲一下键，就能改 1P / 2P 的键位；
  * 改完**立即生效**（直接写游戏进程内存），游戏不用重启；
  * 同时写回机签文件（Profile1P.dat / profile1p.pf 等），下次启动依然有效；
  * 支持「保持生效」：游戏重载存档后自动把键位写回去；
  * 命令行模式：--dump / --bind / --watch。

原理（已实测核对）
-----------------
游戏用 DirectInput 扫描码 (DIK_*) 存键位，不是虚拟键码。
  1P 机签文件前 13 个 dword 是键位表，2P 同理。
  例如 Profile1P.dat 开头：
      ff 00 00 00   (未绑定)
      c8 00 00 00   = DIK_UP    = 200
      d0 00 00 00   = DIK_DOWN  = 208
      cb 00 00 00   = DIK_LEFT  = 203
      cd 00 00 00   = DIK_RIGHT = 205
      2c 00 00 00   = DIK_Z     = 44
      ...
  同一份表被加载进进程固定地址（该 exe 未启用 ASLR）：
      1P 键位表  0x885988
      2P 键位表  0x886174
      13 个 dword，每个 4 字节。

用法
----
  python keybind.py                       打开图形界面
  python keybind.py --dump                打印当前 1P/2P 键位
  python keybind.py --bind 5=DIK_A        把第 6 个键位改成 A
  python keybind.py --watch               后台保持生效（无界面）

注意
----
修改游戏文件前会先备份到 KeyBind/backups/，可随时手动还原。
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import shutil
import sys
import threading
import time

# ==========================================================================
# DirectInput 扫描码表（摘自 Windows SDK dinput.h，已逐项核对）
# ==========================================================================

DIK_NAMES: dict[int, str] = {
    0x01: "Esc", 0x02: "1", 0x03: "2", 0x04: "3", 0x05: "4", 0x06: "5",
    0x07: "6", 0x08: "7", 0x09: "8", 0x0A: "9", 0x0B: "0", 0x0C: "-",
    0x0D: "=", 0x0E: "Backspace", 0x0F: "Tab",
    0x10: "Q", 0x11: "W", 0x12: "E", 0x13: "R", 0x14: "T", 0x15: "Y",
    0x16: "U", 0x17: "I", 0x18: "O", 0x19: "P", 0x1A: "[", 0x1B: "]",
    0x1C: "Enter", 0x1D: "L-Ctrl", 0x1E: "A", 0x1F: "S", 0x20: "D",
    0x21: "F", 0x22: "G", 0x23: "H", 0x24: "J", 0x25: "K", 0x26: "L",
    0x27: ";", 0x28: "'", 0x29: "`", 0x2A: "L-Shift", 0x2B: "\\",
    0x2C: "Z", 0x2D: "X", 0x2E: "C", 0x2F: "V", 0x30: "B", 0x31: "N",
    0x32: "M", 0x33: ",", 0x34: ".", 0x35: "/", 0x36: "R-Shift",
    0x37: "Num *", 0x38: "L-Alt", 0x39: "Space", 0x3A: "CapsLock",
    0x3B: "F1", 0x3C: "F2", 0x3D: "F3", 0x3E: "F4", 0x3F: "F5",
    0x40: "F6", 0x41: "F7", 0x42: "F8", 0x43: "F9", 0x44: "F10",
    0x45: "NumLock", 0x46: "ScrollLock",
    0x47: "Num 7", 0x48: "Num 8", 0x49: "Num 9", 0x4A: "Num -",
    0x4B: "Num 4", 0x4C: "Num 5", 0x4D: "Num 6", 0x4E: "Num +",
    0x4F: "Num 1", 0x50: "Num 2", 0x51: "Num 3", 0x52: "Num 0",
    0x53: "Num .",
    0x56: "OEM 102", 0x57: "F11", 0x58: "F12",
    0x64: "F13", 0x65: "F14", 0x66: "F15",
    0x70: "Kana", 0x73: "Convert", 0x75: "NoConvert", 0x7D: "Yen",
    0x87: "Num =", 0x90: "PrevTrack", 0x91: "At", 0x92: "Colon",
    0x94: "Kanji", 0x9C: "Num Enter", 0x9D: "R-Ctrl",
    0xA0: "Mute", 0xA2: "Play/Pause", 0xA4: "Stop", 0xAE: "Vol Down",
    0xB0: "Vol Up", 0xB2: "Web Home",
    0xC7: "Home", 0xC8: "↑ Up", 0xC9: "PageUp",
    0xCB: "← Left", 0xCD: "→ Right", 0xCF: "End",
    0xD0: "↓ Down", 0xD1: "PageDown", 0xD2: "Insert", 0xD3: "Delete",
    0xDB: "L-Win", 0xDC: "R-Win", 0xDD: "Menu",
}

NAME_TO_DIK: dict[str, int] = {name.lower(): code for code, name in DIK_NAMES.items()}
# 常见别名
for alias, code in {
    "left": 0xCB, "right": 0xCD, "up": 0xC8, "down": 0xD0,
    "lctrl": 0x1D, "rctrl": 0x9D, "lshift": 0x2A, "rshift": 0x36,
    "lalt": 0x38, "ralt": 0xB4, "space": 0x39, "spacebar": 0x39,
    "enter": 0x1C, "esc": 0x01, "backspace": 0x0E,
    "numpad1": 0x4F, "numpad2": 0x50, "numpad3": 0x51,
    "numpad4": 0x4B, "numpad5": 0x4C, "numpad6": 0x4D,
    "numpad7": 0x47, "numpad8": 0x48, "numpad9": 0x49,
    "numpad0": 0x52, "ctrl": 0x1D, "shift": 0x2A, "alt": 0x38,
}.items():
    NAME_TO_DIK.setdefault(alias, code)


def dik_name(code: int) -> str:
    if code in DIK_NAMES:
        return DIK_NAMES[code]
    if code in (0, 0xFF):
        return "（未绑定）"
    return "0x%02X" % code


# ==========================================================================
# 布局常量
# ==========================================================================

SLOT_COUNT = 13
# 槽位含义来源：Touhou Wiki / Giant Bomb / 百度百科 / poppypls 的键位说明，
# 与机签文件里的默认值逐项对应（1P 默认 Z/X/C/A/S/D，2P 默认小键盘 1~6）。
SLOT_LABELS = [
    "备用 1", "↑ 上", "↓ 下", "← 左", "→ 右",
    "A 打撃", "B 弱射撃", "C 強射撃", "D 飛翔",
    "A+B 卡切换", "B+C 卡使用", "暂停", "备用 2",
]
SLOT_HINTS = [
    "备用槽（默认未绑定）。下+上可超级跳，上升途中擦弹。",
    "方向键上：移动 / 跳跃（↓ 后 ↑ = 超级跳）",
    "方向键下：移动 / 蹲下",
    "方向键左：移动",
    "方向键右：移动",
    "打撃 / 近身攻击（手柄 A 键，默认 Z）。配方向键可出各种通常技。",
    "弱射撃 / 轻弹幕（手柄 B 键，默认 X）。可连发，常用于牵制。",
    "強射撃 / 重弹幕（手柄 C 键，默认 C）。威力大，作用因角色而异。",
    "飛翔 / 擦弹冲刺（手柄 D 键，默认 A）。空中按方向可自由飞行并擦弹，消耗灵力。",
    "切换符卡（手柄 A+B，默认 S）。切换手牌里的符卡。",
    "使用符卡（手柄 B+C，默认 D）。发动当前的系统/技能/符卡。",
    "暂停 / 菜单（默认 Q）。",
    "备用槽（默认未绑定）。",
]

# 给 README / --dump 用的简短说明
SLOT_BRIEF = [
    "备用槽", "上移/跳跃", "下移/蹲", "左移", "右移",
    "打撃（近身攻击）", "弱射撃（轻弹幕）", "強射撃（重弹幕）",
    "飛翔（擦弹冲刺）", "切换符卡", "使用符卡", "暂停", "备用槽",
]

DEFAULT_1P = [0xFF, 0xC8, 0xD0, 0xCB, 0xCD, 0x2C, 0x2D, 0x2E,
              0x1E, 0x1F, 0x20, 0x10, 0x00]
DEFAULT_2P = [0xFF, 0xC8, 0xD0, 0xCB, 0xCD, 0x4F, 0x50, 0x51,
              0x4B, 0x4C, 0x4D, 0x10, 0x00]

# 进程内固定地址（th123.exe v1.10 / 未启用 ASLR，已实测核对）
#
# 关键：游戏里有**两份**键位表，只改 profile 那份界面会变但战斗不生效。
#   1) profile 里的表（0x885988 / 0x886174）—— 键位设置界面显示用的
#   2) CInputManagerEx 对象里的表（0x88568C）—— 战斗输入真正轮询用的
#      FUN_00409ca0 用 LEA EBX,[ECX+4] 把 13 个键位复制到对象 +4 处，
#      0x885688 是该对象 vtable(0x84744C)，+4 即 0x88568C。
# 因此 apply_live 必须**同时**写这两处，否则游戏里不生效。
MEM_KEY_TABLES = {"1P": 0x885988, "2P": 0x886174}

# CInputManagerEx 对象（vtable=0x84744C），其 +4 是运行时实际使用的键位表。
# 游戏里有多个这样的对象：进入不同场景/对战时会重新初始化不同的表。
# 实测到的对象（0x885xxx 属 1P 区，0x886xxx 属 2P 区）：
INPUT_MANAGER_VTABLE = 0x84744C
INPUT_MANAGER_OBJECTS = {
    "1P": [0x885688, 0x885700, 0x885768, 0x885918],
    "2P": [0x886104],
}
PROFILE_DIR_NAME = "profile"
PROFILE_FILES = ("Profile1P.dat", "Profile2P.dat", "profile1p.pf", "profile2p.pf")

HERE = os.path.dirname(os.path.abspath(__file__))


def _find_game_root(start: str) -> str:
    """从插件所在目录向上找含 th123 子目录的游戏根目录。

    正常用法是把 KeyBind 文件夹和 th123 并排放在同一层，此时第一层就能找到。
    多向上找几层是为了容错（例如把仓库整个下载下来、多套了一层目录）。
    """
    cur = start
    for _ in range(4):
        if os.path.isdir(os.path.join(cur, "th123")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.dirname(start)   # 找不到就用默认：插件目录的上一级


GAME_ROOT = _find_game_root(HERE)
TH123_DIR = os.path.join(GAME_ROOT, "th123")
PROFILE_DIR = os.path.join(TH123_DIR, PROFILE_DIR_NAME)
BACKUP_DIR = os.path.join(HERE, "backups")
CONFIG_PATH = os.path.join(HERE, "keybind.json")

# ==========================================================================
# Windows API
# ==========================================================================

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008

k32.OpenProcess.restype = wintypes.HANDLE
k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                   ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]


class ProcessMemory:
    def __init__(self, pid: int):
        self.pid = pid
        self.handle = k32.OpenProcess(
            PROCESS_QUERY_INFORMATION | PROCESS_VM_READ |
            PROCESS_VM_WRITE | PROCESS_VM_OPERATION, False, pid)
        if not self.handle:
            raise OSError("OpenProcess 失败 (Windows 错误 %d)" % ctypes.get_last_error())

    def close(self):
        if self.handle:
            k32.CloseHandle(self.handle)
            self.handle = None

    @property
    def ok(self) -> bool:
        return bool(self.handle)

    def read(self, address: int, size: int) -> bytes:
        buf = (ctypes.c_ubyte * size)()
        got = ctypes.c_size_t(0)
        if not k32.ReadProcessMemory(self.handle, ctypes.c_void_p(address),
                                     buf, size, ctypes.byref(got)) or got.value != size:
            raise OSError("读取 0x%X 失败 (Windows 错误 %d)"
                          % (address, ctypes.get_last_error()))
        return bytes(buf)

    def write(self, address: int, data: bytes):
        buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        put = ctypes.c_size_t(0)
        if not k32.WriteProcessMemory(self.handle, ctypes.c_void_p(address),
                                      buf, len(data), ctypes.byref(put)) or put.value != len(data):
            raise OSError("写入 0x%X 失败 (Windows 错误 %d)"
                          % (address, ctypes.get_last_error()))

    def read_keys(self, who: str) -> list[int]:
        raw = self.read(MEM_KEY_TABLES[who], SLOT_COUNT * 4)
        return [int.from_bytes(raw[i * 4:i * 4 + 4], "little") for i in range(SLOT_COUNT)]

    def write_keys(self, who: str, values: list[int]):
        blob = b"".join(int(v & 0xFFFFFFFF).to_bytes(4, "little") for v in values)
        self.write(MEM_KEY_TABLES[who], blob)


def find_game_pid(name: str = "th123.exe"):
    import subprocess
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % name,
                          "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = [p.strip('" ') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == name.lower():
            try:
                return int(parts[1])
            except ValueError:
                pass
    return None


# 这些虚拟键在 DirectInput 里是"扩展键"，DIK 码 = 扫描码 | 0x80。
# MapVirtualKeyW 只给基础扫描码（例如 Up 返回 0x48），不会自动加扩展位，
# 而游戏用的是 DIK_UP=0xC8，所以必须自己加上。
EXTENDED_VKS = {
    0x21, 0x22, 0x23, 0x24,             # PageUp/Down, End, Home
    0x25, 0x26, 0x27, 0x28,             # Left/Up/Right/Down
    0x2D, 0x2E,                         # Insert, Delete
    0x5B, 0x5C, 0x5D,                   # LWin, RWin, Apps
    0x6F,                               # numpad Divide
    0xA3, 0xA5,                         # RCtrl, RAlt
}


def vk_to_dik(vk: int) -> int:
    """Windows 虚拟键码 -> DirectInput 扫描码 (DIK_*)。"""
    MAPVK_VK_TO_VSC = 0
    scan = u32.MapVirtualKeyW(ctypes.c_uint(vk), ctypes.c_uint(MAPVK_VK_TO_VSC))
    if not scan:
        return 0
    scan &= 0xFF
    if vk in EXTENDED_VKS:
        scan |= 0x80
    return scan


def dik_to_vk(dik: int) -> int:
    """DirectInput 扫描码 -> Windows 虚拟键码（用于模拟按键）。"""
    if dik & 0x80:
        scan = (dik & 0x7F) | 0xE000
    else:
        scan = dik
    return u32.MapVirtualKeyW(ctypes.c_uint(scan), ctypes.c_uint(1))  # MAPVK_VSC_TO_VK_EX


# ==========================================================================
# 机签文件读写（持久化）
# ==========================================================================

def profile_path(filename: str) -> str:
    return os.path.join(PROFILE_DIR, filename)


def read_active_profiles(exe_name: str = "th123.exe") -> dict[str, str]:
    """Read which .pf/.dat files the game actually uses for 1P/2P.

    th123.exe reads config123.dat; th105.exe reads config.dat.  Each holds
    two length-prefixed profile names at the start: 1P then 2P.
    Falling back to the conventional names keeps older installs working.
    """
    cfg = "config123.dat" if "123" in exe_name else "config.dat"
    path = os.path.join(TH123_DIR, cfg)
    result = {"1P": "Profile1P.dat", "2P": "Profile2P.dat"}
    try:
        with open(path, "rb") as f:
            data = f.read()
        if len(data) < 8:
            return result
        off = 4
        names = []
        for _ in range(2):
            if off + 4 > len(data):
                break
            length = int.from_bytes(data[off:off + 4], "little")
            off += 4
            if length <= 0 or length > 260 or off + length > len(data):
                break
            name = data[off:off + length].decode("ascii", "ignore").strip("\0")
            off += length
            names.append(name)
        if len(names) >= 1 and names[0]:
            result["1P"] = names[0]
        if len(names) >= 2 and names[1]:
            result["2P"] = names[1]
    except OSError:
        pass
    return result


def read_profile_keys(filename: str):
    path = profile_path(filename)
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        head = f.read(SLOT_COUNT * 4)
    if len(head) < SLOT_COUNT * 4:
        return None
    return [int.from_bytes(head[i * 4:i * 4 + 4], "little") for i in range(SLOT_COUNT)]


def looks_like_keys(values) -> bool:
    if not values or len(values) != SLOT_COUNT:
        return False
    for v in values:
        if not (v in (0, 0xFF) or 1 <= v <= 0xDD):
            return False
    return True


def backup_file(path: str, tag: str = "") -> str | None:
    if not os.path.exists(path):
        return None
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = ("-" + tag) if tag else ""
    dst = os.path.join(BACKUP_DIR, os.path.basename(path) + "." + stamp + suffix + ".bak")
    n = 1
    while os.path.exists(dst):
        dst = os.path.join(BACKUP_DIR, "%s.%s%s-%d.bak"
                           % (os.path.basename(path), stamp, suffix, n))
        n += 1
    shutil.copy2(path, dst)
    return dst


def write_profile_keys(filename: str, values: list[int], make_backup: bool = True) -> bool:
    """把键位表写进机签文件开头。返回是否成功。"""
    path = profile_path(filename)
    if not os.path.exists(path):
        return False
    if make_backup:
        backup_file(path)
    blob = b"".join(int(v & 0xFFFFFFFF).to_bytes(4, "little") for v in values)
    with open(path, "r+b") as f:
        f.seek(0)
        f.write(blob)
    return True


def save_all_profiles(bindings: dict, make_backup: bool = True,
                      players=("1P", "2P"), exe_name: str = "th123.exe") -> list[str]:
    """把 1P/2P 键位写进**游戏实际使用的**机签文件。

    bindings 既可以是一份完整配置（含 "bindings" 键），也可以直接是
    {"1P": [...], "2P": [...]}。
    """
    written = []
    values_by_player = bindings.get("bindings", bindings)
    active = read_active_profiles(exe_name)
    for who in players:
        values = values_by_player[who]
        # 写游戏当前使用的那个文件（例如 config123.dat 指向 Ameame.pf）
        for filename in (active[who],):
            if write_profile_keys(filename, values, make_backup):
                written.append(filename)
    return written


# ==========================================================================
# 配置
# ==========================================================================

def default_config() -> dict:
    return {
        "bindings": {"1P": list(DEFAULT_1P), "2P": list(DEFAULT_2P)},
        "enforce": True,
        "auto_load_profile": True,
    }


def load_config(exe_name: str = "th123.exe") -> dict:
    cfg = default_config()
    active = read_active_profiles(exe_name)
    if not os.path.exists(CONFIG_PATH):
        # 首次运行：从游戏**实际使用**的机签读取，让界面一开始显示真实值
        for who in ("1P", "2P"):
            vals = read_profile_keys(active[who])
            if looks_like_keys(vals):
                cfg["bindings"][who] = vals
        return cfg
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        for who in ("1P", "2P"):
            vals = data.get("bindings", {}).get(who)
            if looks_like_keys(vals):
                cfg["bindings"][who] = list(vals)
        if cfg.get("auto_load_profile", True):
            for who in ("1P", "2P"):
                vals = read_profile_keys(active[who])
                if looks_like_keys(vals):
                    cfg["bindings"][who] = vals
        cfg["enforce"] = bool(data.get("enforce", True))
    except Exception as exc:
        print("[keybind] 配置读取失败，使用默认值: %s" % exc, file=sys.stderr)
    return cfg


def save_config(cfg: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ==========================================================================
# 核心控制器
# ==========================================================================

class KeyBind:
    def __init__(self, exe_name: str = "th123.exe"):
        self.exe_name = exe_name
        self.mem: ProcessMemory | None = None
        self.pid: int | None = None

    def attach(self) -> bool:
        pid = find_game_pid(self.exe_name)
        if pid is None:
            return False
        try:
            mem = ProcessMemory(pid)
        except OSError:
            return False
        if self.mem:
            self.mem.close()
        self.mem, self.pid = mem, pid
        return True

    def detach(self):
        if self.mem:
            self.mem.close()
        self.mem, self.pid = None, None

    @property
    def attached(self) -> bool:
        return self.mem is not None and self.mem.ok

    def read_live(self, who: str):
        if not self.attached:
            return None
        try:
            return self.mem.read_keys(who)
        except OSError:
            self.detach()
            return None

    def _input_objects(self, who: str):
        """Find the live CInputManagerEx objects for this player (vtable check)."""
        result = []
        if not self.attached:
            return result
        for obj in INPUT_MANAGER_OBJECTS.get(who, []):
            try:
                if int.from_bytes(self.mem.read(obj, 4), "little") == INPUT_MANAGER_VTABLE:
                    result.append(obj)
            except OSError:
                pass
        return result

    def apply_live(self, who: str, values: list[int]) -> bool:
        if not self.attached:
            return False
        try:
            values = list(values)
            blob = b"".join(v.to_bytes(4, "little") for v in values)
            # 1) 写 profile 表（键位设置界面 / 存档用）
            if self.mem.read_keys(who) != values:
                self.mem.write_keys(who, values)
            # 2) 写所有 CInputManagerEx 运行时表（战斗输入真正读的地方）。
            #    每个玩家可能有多个对象，进入不同场景会初始化不同的表，
            #    必须全部写，否则战斗时读到的还是默认键位。
            for obj in self._input_objects(who):
                self.mem.write(obj + 4, blob)
            ok1 = self.mem.read_keys(who) == values
            ok2 = all(
                self.mem.read(obj + 4, 52) == blob
                for obj in self._input_objects(who))
            return ok1 or ok2
        except OSError:
            self.detach()
            return False

    def read_input_table(self, who: str = "1P"):
        """Read the primary input-manager table for a player (for display/debug)."""
        if not self.attached:
            return None
        objs = self._input_objects(who)
        if not objs:
            return None
        try:
            b = self.mem.read(objs[0] + 4, 52)
            return [int.from_bytes(b[i:i+4], "little") for i in range(0, 52, 4)]
        except OSError:
            return None

    def apply_all(self, cfg: dict) -> dict[str, bool]:
        return {who: self.apply_live(who, cfg["bindings"][who]) for who in ("1P", "2P")}


# ==========================================================================
# 命令行
# ==========================================================================

def cmd_dump(kb: KeyBind) -> int:
    cfg = load_config(kb.exe_name)
    active = read_active_profiles(kb.exe_name)
    print("游戏当前使用的机签: 1P=%s  2P=%s" % (active["1P"], active["2P"]))
    print("机签文件中的键位：")
    for who in ("1P", "2P"):
        print("\n  %s" % who)
        filename = active[who]
        vals = read_profile_keys(filename)
        if vals and looks_like_keys(vals):
            print("    %-16s %s" % (filename, " ".join("%02X" % v for v in vals)))
        vals = cfg["bindings"][who]
        for i, code in enumerate(vals):
            print("    [%2d] %-12s %-12s  0x%02X  %s"
                  % (i, SLOT_LABELS[i], dik_name(code), code, SLOT_HINTS[i]))
    if kb.attach():
        print("\n游戏内存中的键位 (pid %d)：" % kb.pid)
        for who in ("1P", "2P"):
            vals = kb.read_live(who)
            print("  %s @0x%08X  %s" % (who, MEM_KEY_TABLES[who],
                                        " ".join("%02X" % v for v in vals) if vals else "读取失败"))
        kb.detach()
    else:
        print("\n游戏未运行，跳过内存读取。")
    return 0


def parse_key(text: str):
    text = text.strip()
    low = text.lower()
    if low in NAME_TO_DIK:
        return NAME_TO_DIK[low]
    if low.startswith("dik_") and low[4:] in NAME_TO_DIK:
        return NAME_TO_DIK[low[4:]]
    try:
        v = int(text, 0)
        if 0 <= v <= 0xFF:
            return v
    except ValueError:
        pass
    return None


def cmd_bind(kb: KeyBind, spec: str) -> int:
    """格式：槽号=键名，例如  5=A 或 5=0x2c"""
    if "=" not in spec:
        print("格式应为 槽号=键名，例如：5=A   或   5=Z")
        return 2
    idx_s, key_s = spec.split("=", 1)
    try:
        idx = int(idx_s.strip())
    except ValueError:
        print("槽号必须是数字（0-12）")
        return 2
    if not (0 <= idx < SLOT_COUNT):
        print("槽号必须在 0-12 之间")
        return 2
    code = parse_key(key_s)
    if code is None:
        print("不认识的键名: %s（可用 Z / X / A / Up / Num1 / 0x2c 等）" % key_s)
        return 2

    cfg = load_config(kb.exe_name)
    who = "1P"  # 命令行默认改 1P
    vals = list(cfg["bindings"][who])
    vals[idx] = code
    cfg["bindings"][who] = vals
    save_config(cfg)
    written = save_all_profiles(cfg, players=(who,), exe_name=kb.exe_name)
    if kb.attach():
        kb.apply_live(who, vals)
        kb.detach()
    print("已把 %s 的第 %d 个键位改成 %s (DIK 0x%02X)" % (who, idx, dik_name(code), code))
    print("已写入机签文件: %s" % ", ".join(written))
    return 0


def cmd_watch(kb: KeyBind) -> int:
    cfg = load_config(kb.exe_name)
    print("[keybind] 等待 %s …" % kb.exe_name)
    while True:
        try:
            if not kb.attached and kb.attach():
                print("[keybind] 已连接 pid %d" % kb.pid)
            if kb.attached and cfg.get("enforce", True):
                kb.apply_all(cfg)
        except Exception:
            pass
        time.sleep(0.5)


# ==========================================================================
# 图形界面
# ==========================================================================

def run_gui(kb: KeyBind) -> int:
    import tkinter as tk
    from tkinter import ttk, messagebox

    cfg = load_config(kb.exe_name)
    root = tk.Tk()
    root.title("键位插件 · 东方非想天则 / 绯想天")
    root.geometry("800x620")

    who = tk.StringVar(value="1P")
    status = tk.StringVar(value="游戏未连接")
    info = tk.StringVar(value="选中一行 → 点「设置选中键位」→ 直接敲键，立即生效。")
    capturing = {"on": False}

    top = ttk.Frame(root, padding=8)
    top.pack(fill="x")
    ttk.Label(top, textvariable=status).pack(side="left")
    ttk.Button(top, text="连接 / 重新连接", command=lambda: do_attach()).pack(side="right")

    bar = ttk.Frame(root, padding=(8, 0, 8, 4))
    bar.pack(fill="x")
    ttk.Radiobutton(bar, text="1P", variable=who, value="1P",
                    command=lambda: refresh()).pack(side="left")
    ttk.Radiobutton(bar, text="2P", variable=who, value="2P",
                    command=lambda: refresh()).pack(side="left", padx=8)
    enforce_var = tk.BooleanVar(value=cfg.get("enforce", True))
    ttk.Checkbutton(bar, text="保持生效", variable=enforce_var,
                    command=lambda: (cfg.__setitem__("enforce", enforce_var.get()),
                                     save_config(cfg))).pack(side="left", padx=12)

    tree = ttk.Treeview(root, columns=("idx", "name", "key", "code", "hint"),
                        show="headings", height=14, selectmode="browse")
    for col, text, width in (("idx", "#", 45), ("name", "动作", 110),
                             ("key", "当前按键", 130), ("code", "DIK", 70),
                             ("hint", "说明", 280)):
        tree.heading(col, text=text)
        tree.column(col, width=width, anchor="center" if col != "hint" else "w")
    tree.pack(fill="both", expand=True, padx=8, pady=4)
    tree.bind("<Key>", lambda e: on_tree_key(e))
    tree.bind("<Escape>", lambda e: cancel_capture())

    # 选中某行时，在下面详细解释这个键位的游戏内作用
    detail = tk.StringVar(value="")
    detail_box = ttk.LabelFrame(root, text="选中键位的作用", padding=8)
    detail_box.pack(fill="x", padx=8, pady=(0, 4))
    ttk.Label(detail_box, textvariable=detail, wraplength=760,
              justify="left").pack(fill="x")

    btns = ttk.Frame(root, padding=8)
    btns.pack(fill="x")
    ttk.Button(btns, text="设置选中键位", command=lambda: start_capture()).pack(side="left")
    ttk.Button(btns, text="写入游戏(立即生效)",
               command=lambda: apply_live_all()).pack(side="left", padx=6)
    ttk.Button(btns, text="写入机签(永久保存)",
               command=lambda: save_profiles()).pack(side="left")
    ttk.Button(btns, text="恢复默认", command=lambda: reset_defaults()).pack(side="left", padx=6)
    ttk.Button(btns, text="保存配置", command=lambda: (save_config(cfg),
               info.set("已保存到 %s" % CONFIG_PATH))).pack(side="left")

    ttk.Label(root, textvariable=info, padding=(8, 0, 8, 6)).pack(fill="x")

    # ---------------- 界面逻辑 ------------------------------------------
    def current() -> str:
        return who.get()

    def refresh():
        tree.delete(*tree.get_children())
        vals = cfg["bindings"][current()]
        for i, code in enumerate(vals):
            tree.insert("", "end", iid=str(i),
                        values=(i, SLOT_LABELS[i], dik_name(code),
                                "0x%02X" % code, SLOT_HINTS[i]))
        if tree.get_children():
            tree.selection_set("0")
        on_select()

    def on_select(_=None):
        sel = tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        code = cfg["bindings"][current()][idx]
        detail.set("[%d] %s  —  当前按键：%s (0x%02X)\n%s"
                   % (idx, SLOT_LABELS[idx], dik_name(code), code, SLOT_HINTS[idx]))

    tree.bind("<<TreeviewSelect>>", lambda e: on_select())

    def do_attach():
        if kb.attach():
            status.set("已连接 %s (pid %d)" % (kb.exe_name, kb.pid))
            # 游戏里读到什么就显示什么
            for w in ("1P", "2P"):
                live = kb.read_live(w)
                if live and looks_like_keys(live):
                    cfg["bindings"][w] = live
            refresh()
            info.set("已读取游戏内存中的当前键位。")
        else:
            status.set("未找到 %s，请先启动游戏" % kb.exe_name)

    def start_capture():
        if not tree.selection():
            return
        capturing["on"] = True
        status.set("请直接敲一个键…（Esc 取消）")
        tree.focus_set()

    def cancel_capture():
        capturing["on"] = False
        status.set("已取消")

    def on_tree_key(event):
        if not capturing["on"]:
            return
        capturing["on"] = False
        status.set("已连接" if kb.attached else "游戏未连接")
        code = vk_to_dik(event.keycode)
        if not code:
            info.set("这个键无法识别为 DIK 码，请换一个键。")
            return
        sel = tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        who = current()
        vals = list(cfg["bindings"][who])
        vals[idx] = code
        cfg["bindings"][who] = vals
        # 关键：必须先写机签文件，再写游戏内存，最后保存配置。
        # 后台同步线程以机签文件为准，若文件没更新，改键会在几秒后被"还原"。
        written = save_all_profiles(cfg, players=(who,), exe_name=kb.exe_name)
        save_config(cfg)
        apply_live_all()
        refresh()
        info.set("第 %d 个键位 → %s (DIK 0x%02X)，已写入游戏并写回机签文件: %s"
                 % (idx, dik_name(code), code, ", ".join(written)))

    def apply_live_all():
        if not kb.attached and not kb.attach():
            info.set("游戏未运行，只保存了配置；启动游戏后会自动写入。")
            return
        results = kb.apply_all(cfg)
        if all(results.values()):
            status.set("已写入游戏内存")
        else:
            info.set("部分写入失败，请点「连接 / 重新连接」后重试。")

    def save_profiles():
        written = save_all_profiles(cfg, exe_name=kb.exe_name)
        info.set("已写入机签文件: %s（原文件已备份到 backups/）" % ", ".join(written))

    def reset_defaults():
        cfg["bindings"][current()] = list(DEFAULT_1P if current() == "1P" else DEFAULT_2P)
        refresh()
        apply_live_all()
        save_profiles()

    refresh()

    # 后台：自动连接 + 保持生效
    # 注意：不要再周期性从机签文件"反向同步"覆盖 cfg。
    # 插件一启动就把内存里的键位读进 cfg 了；之后 cfg 是唯一事实来源，
    # 由插件写文件、写游戏，而不是被文件覆盖。否则你刚改的键会被旧文件还原。
    stop = threading.Event()

    def worker():
        while not stop.is_set():
            try:
                if not kb.attached and kb.attach():
                    root.after(0, lambda: status.set("已连接 %s (pid %d)"
                                                     % (kb.exe_name, kb.pid)))
                if kb.attached and enforce_var.get():
                    kb.apply_all(cfg)
            except Exception:
                pass
            stop.wait(0.5)

    t = threading.Thread(target=worker, daemon=True)
    t.start()

    def on_close():
        stop.set()
        kb.detach()
        save_config(cfg)
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()
    return 0


# ==========================================================================

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="键位插件 · 东方非想天则")
    ap.add_argument("--exe", default="th123.exe", help="目标进程名（默认 th123.exe）")
    ap.add_argument("--dump", action="store_true", help="打印当前键位")
    ap.add_argument("--bind", metavar="槽号=键名", help="改键位，例如 5=A")
    ap.add_argument("--watch", action="store_true", help="后台保持生效（无界面）")
    args = ap.parse_args(argv)

    kb = KeyBind(args.exe)
    if args.dump:
        return cmd_dump(kb)
    if args.bind:
        return cmd_bind(kb, args.bind)
    if args.watch:
        return cmd_watch(kb)
    return run_gui(kb)


if __name__ == "__main__":
    sys.exit(main())
