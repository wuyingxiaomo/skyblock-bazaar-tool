import sys

# PyInstaller cannot discover the page modules through the dynamic import in
# _dispatch_shared_executable(), so keep explicit references for its analyzer.
if False:
    import craft
    import enchant
    import forge


def _dispatch_shared_executable():
    """Use the Bazaar executable as the entry point for every page and worker."""
    if "--worker" in sys.argv:
        from market_worker import main as worker_main
        worker_main()
        raise SystemExit
    if "--page" not in sys.argv:
        return
    index = sys.argv.index("--page")
    page = sys.argv[index + 1] if index + 1 < len(sys.argv) else "bazaar"
    module = {
        "bazaar": None,
        "craft": "craft",
        "forge": "forge",
        "enchant": "enchant",
    }.get(page)
    if module:
        imported = __import__(module)
        imported.main()
    else:
        return
    raise SystemExit


_dispatch_shared_executable()

from market_fields import UNIT_SCALE, filter_market, format_number, sort_market
from filter_panel import FilterPanel
from market_dialogs import api_dialog, shortcut_dialog, shortcut_to_tk
from market_ui import MarketView, default_geometry
from recipe_updater import cleanup_recipe_updates, update_neu_recipes
import tkinter as tk
from tkinter import messagebox, ttk
import json
import os
import queue
from pathlib import Path
import ctypes
import ctypes.wintypes
import threading
import subprocess

from runtime_paths import DATA_DIR, RESOURCE_DIR, SOURCE_DIR, ensure_data_dir

# ===================== 配置区 =====================
APP_DIR = DATA_DIR
SOURCE_APP_DIR = SOURCE_DIR
CONFIG_FILE = os.path.join(APP_DIR, "bazaar_config.json")
DATA_CACHE_FILE = os.path.join(APP_DIR, "bazaar_data.json")
HYPIXEL_API_KEY = ""


def _config_read_path():
    """只读取 bazaar_config 文件夹中的当前配置。"""
    return CONFIG_FILE


def save_api_key(key):
    cfg = {}
    ensure_data_dir()
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r", encoding="utf-8") as file:
            cfg = json.load(file)
        if not isinstance(cfg, dict):
            raise ValueError("配置格式无效")
    cfg["api_key"] = key
    with open(CONFIG_FILE, "w", encoding="utf-8") as file:
        json.dump(cfg, file, ensure_ascii=False, indent=2)


def load_api_key():
    """从 bazaar_config.json 读取 API Key"""
    global HYPIXEL_API_KEY
    config_path = _config_read_path()
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if cfg.get("api_key"):
                HYPIXEL_API_KEY = cfg["api_key"]
                return
        except:
            pass


def open_api_dialog():
    def save(value):
        global HYPIXEL_API_KEY
        save_api_key(value)
        HYPIXEL_API_KEY = value
        status_var.set("本页 API Key 已保存" if value else "本页 API Key 已清除")

    api_dialog(root, HYPIXEL_API_KEY, save)


def open_craft():
    """关闭 Bazaar 界面并打开 Craft 界面。"""
    try:
        command = [sys.executable, "--page", "craft"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "craft.py")]
        subprocess.Popen(command, cwd=APP_DIR)
        root.destroy()
    except Exception as e:
        status_var.set(f"打开 Craft 失败：{e}")


def open_forge():
    """关闭 Bazaar 界面并打开 Forge 界面。"""
    try:
        command = [sys.executable, "--page", "forge"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "forge.py")]
        subprocess.Popen(command, cwd=APP_DIR)
        root.destroy()
    except Exception as e:
        status_var.set(f"打开 Forge 失败：{e}")


def open_enchant():
    """关闭 Bazaar 界面并打开 Enchant 界面。"""
    try:
        command = [sys.executable, "--page", "enchant"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "enchant.py")]
        subprocess.Popen(command, cwd=APP_DIR)
        root.destroy()
    except Exception as e:
        status_var.set(f"打开 Enchant 失败：{e}")

# ==================================================

# 全局状态
sort_key = "pct"
sort_reverse = True
item_data_cache = []
is_topmost = False
search_query = ""

# 全部API字段元数据
col_meta = [
    {"cid": "name", "name": "物品 ID", "is_num": False},
    {"cid": "buy", "name": "收购价", "is_num": True},
    {"cid": "sell", "name": "出售价", "is_num": True},
    {"cid": "margin", "name": "单件差价", "is_num": True},
    {"cid": "pct", "name": "单件利润率 (%)", "is_num": True},
    {"cid": "buyOrders", "name": "收购挂单量", "is_num": True},
    {"cid": "sellOrders", "name": "出售挂单量", "is_num": True},
    {"cid": "vol_buy", "name": "总收购成交量", "is_num": True},
    {"cid": "vol_sell", "name": "总出售成交量", "is_num": True},
    {"cid": "week_buy", "name": "7 日收购成交量", "is_num": True},
    {"cid": "week_sell", "name": "7 日出售成交量", "is_num": True},
]
col_info = []
col_cid_list = [x["cid"] for x in col_meta]
col_name_map = {x["cid"]: x["name"] for x in col_meta}
col_isnum_map = {x["cid"]: x["is_num"] for x in col_meta}

# 控件存储容器
col_var_map = {}
filter_min_map = {}       # 参数面板中的 Entry 控件（仅面板打开时有效）
filter_max_map = {}       # 参数面板中的 Entry 控件（仅面板打开时有效）
unit_combo_map = {}       # 参数面板中的 Combobox 控件（仅面板打开时有效）
filter_min_var_map = {}   # 筛选最低值 StringVar（持久化，与控件无关）
filter_max_var_map = {}   # 筛选最高值 StringVar（持久化，与控件无关）
unit_var_map = {}         # 单位选择 StringVar（持久化，与控件无关）
col_order = []            # 列排列顺序（持久化，可拖拽重排）
col_width_map = {}        # 列宽度（持久化，拖拽调整后保存）
filter_sources = {"bazaar": True, "auction": True}
setting_win_geometry = None  # 参数面板位置大小（持久化）
pw_sash_positions = None    # 参数面板三栏分隔位置（持久化）
panel_scroll = {}           # 参数面板三栏滚动位置（持久化）
panel_col_widths = {"check": 78, "field": 292, "min": 130, "max": 130, "unit": 100}
panel_column_order = ["check", "field", "min", "max", "unit"]
tree_scroll_x = 0           # 主表格横向滚动位置（持久化）
tree_scroll_y = 0           # 主表格纵向滚动位置（持久化）
btn_order = []              # 顶部按钮排列顺序（持久化）
shortcut_map = {"search": "CTRL+F"}  # 按钮快捷键映射（持久化）
shortcut_global = {"search": False}  # 快捷键是否全局（持久化）
recipe_update_running = False
recipe_update_button = None
shortcut_win_geometry = None  # 快捷键设置窗口位置大小（持久化）
search_win_geometry = None     # 搜索窗口位置大小（持久化）
_prev_shortcut_map = {}     # 上一次绑定的快捷键（用于清除旧绑定）
setting_win = None
inner_check = None
inner_filter = None
inner_unit = None
canvas_check = None
canvas_filter = None
canvas_unit = None

def filter_data(raw_list):
    bounds = ((cid, filter_min_var_map[cid].get(), filter_max_var_map[cid].get(), unit_var_map[cid].get())
              for cid in col_cid_list if col_isnum_map[cid])
    return filter_market(raw_list, filter_sources, bounds, has_auction=False)


def open_search_dialog():
    def closed(query, geometry):
        global search_query, search_win_geometry
        search_query, search_win_geometry = query, geometry
        _save_search_geometry(geometry)

    view.search(search_query, search_win_geometry, closed)


def _save_search_geometry(geometry):
    cfg = {}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                value = json.load(f)
                if isinstance(value, dict):
                    cfg = value
        except Exception:
            pass
    cfg["search_win_geometry"] = geometry
    ensure_data_dir()
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def load_cached_data():
    """启动时加载本地缓存数据，若无缓存则返回空列表"""
    if not os.path.exists(DATA_CACHE_FILE):
        return []
    try:
        with open(DATA_CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []

def get_visible_cols():
    vis = []
    for cid in col_order:
        if col_var_map[cid].get():
            vis.append(cid)
    return vis

def apply_filter_sort(save_current_widths=True):
    global item_data_cache, sort_key, sort_reverse
    # 先保存当前列宽（用户可能已拖拽调整），仅在树有数据时保存，避免空树默认宽度覆盖已加载的值
    if save_current_widths and len(tree.get_children()) > 0:
        for cid in col_width_map:
            try:
                col_width_map[cid] = tree.column(cid, "width")
            except tk.TclError:
                pass
    filtered = filter_data(view.candidates(item_data_cache))
    sort_market(filtered, sort_key, sort_reverse)
    units = {cid: var.get() for cid, var in unit_var_map.items()}

    def display(row):
        return [format_number(row[cid], units[cid]) if col_isnum_map[cid] else row[cid]
                for cid in col_cid_list]

    view.render(filtered, len(item_data_cache), bool(item_data_cache), get_visible_cols(),
                col_name_map, col_width_map, units, sort_key, sort_reverse, on_header_click, display)


def on_header_click(col):
    global sort_key, sort_reverse
    if col == sort_key:
        sort_reverse = not sort_reverse
    else:
        sort_key = col
        sort_reverse = True
    apply_filter_sort()

def save_config():
    global sort_key, sort_reverse, tree_scroll_x, tree_scroll_y
    # 保存当前列宽（只读取树中可见列的宽度，不可见列保留原值）
    if len(tree.get_children()) > 0:
        for cid in col_width_map:
            try:
                col_width_map[cid] = tree.column(cid, "width")
            except tk.TclError:
                pass
    try:
        tree_scroll_x = tree.xview()[0]
        tree_scroll_y = tree.yview()[0]
    except:
        pass
    win_w, win_h = root.winfo_width(), root.winfo_height()
    x, y = root.winfo_x(), root.winfo_y()
    cfg = {
        "api_key": HYPIXEL_API_KEY,
        "window": {"w": win_w, "h": win_h, "x": x, "y": y},
        "sort": {"key": sort_key, "reverse": sort_reverse},
        "col_order": col_order,
        "btn_order": btn_order,
        "shortcut_map": dict(shortcut_map),
        "shortcut_global": dict(shortcut_global),
        "shortcut_win_geometry": shortcut_win_geometry,
        "search_win_geometry": search_win_geometry,
        "is_topmost": is_topmost,
        "setting_win_geometry": setting_win_geometry,
        "pw_sash_positions": pw_sash_positions,
        "panel_scroll": panel_scroll,
        "panel_col_widths": dict(panel_col_widths),
        "panel_column_order": list(panel_column_order),
        "tree_scroll_x": tree_scroll_x,
        "tree_scroll_y": tree_scroll_y,
        "columns": {},
        "filter_min": {},
        "filter_max": {},
        "units": {},
        "col_widths": dict(col_width_map),
        "filter_sources": dict(filter_sources)
    }
    for cid in col_cid_list:
        cfg["columns"][cid] = col_var_map[cid].get()
        cfg["filter_min"][cid] = filter_min_var_map[cid].get()
        cfg["filter_max"][cid] = filter_max_var_map[cid].get()
        cfg["units"][cid] = unit_var_map[cid].get()
    ensure_data_dir()
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    status_var.set("配置已保存到 bazaar_config.json")

def load_config():
    global sort_key, sort_reverse, col_order, setting_win_geometry, is_topmost, pw_sash_positions, panel_scroll, panel_col_widths, panel_column_order, filter_sources, search_query
    global tree_scroll_x, tree_scroll_y, shortcut_win_geometry, search_win_geometry
    config_path = _config_read_path()
    if not os.path.exists(config_path):
        _apply_shortcuts()
        status_var.set("无保存配置文件")
        return
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        if cfg.get("search_win_geometry"):
            search_win_geometry = cfg["search_win_geometry"]
        if "window" not in cfg:
            _apply_shortcuts()
            return
        root.geometry(f"{cfg['window']['w']}x{cfg['window']['h']}+{cfg['window']['x']}+{cfg['window']['y']}")
        sort_key = cfg["sort"]["key"]
        sort_reverse = cfg["sort"]["reverse"]
        # 加载列顺序（兼容旧配置）
        if "col_order" in cfg:
            col_order[:] = cfg["col_order"]
        # 加载按钮顺序（自动补全新增的按钮）
        if "btn_order" in cfg:
            # Craft 界面保存时使用 bazaar 作为返回按钮的 ID，回到本界面时映射回 craft
            btn_order[:] = ["craft" if bid == "bazaar" else bid for bid in cfg["btn_order"]]
            # 补全旧配置中缺失的新按钮
            for bid in _default_btn_order:
                if bid not in btn_order:
                    # 在默认位置插入（找到默认位置前一个按钮，插到它后面）
                    def_idx = _default_btn_order.index(bid)
                    if def_idx > 0:
                        prev_bid = _default_btn_order[def_idx - 1]
                        if prev_bid in btn_order:
                            btn_order.insert(btn_order.index(prev_bid) + 1, bid)
                        else:
                            btn_order.append(bid)
                    else:
                        btn_order.insert(0, bid)
            rebuild_button_bar()
        # 加载快捷键
        if "shortcut_map" in cfg:
            shortcut_map.clear()
            shortcut_map.update(cfg["shortcut_map"])
        shortcut_map.setdefault("search", "CTRL+F")
        if "shortcut_global" in cfg:
            shortcut_global.clear()
            shortcut_global.update(cfg["shortcut_global"])
        shortcut_global.setdefault("search", False)
        _apply_shortcuts()
        if "shortcut_win_geometry" in cfg and cfg["shortcut_win_geometry"]:
            shortcut_win_geometry = cfg["shortcut_win_geometry"]
        # 加载列宽（兼容旧配置）
        if "col_widths" in cfg:
            for cid, w in cfg["col_widths"].items():
                col_width_map[cid] = w
        stored_sources = cfg.get("filter_sources", {})
        if isinstance(stored_sources, dict):
            for source in filter_sources:
                if source in stored_sources:
                    filter_sources[source] = bool(stored_sources[source])
        # 加载参数面板位置大小
        if "setting_win_geometry" in cfg and cfg["setting_win_geometry"]:
            setting_win_geometry = cfg["setting_win_geometry"]
        # 加载参数面板三栏分隔位置
        if "pw_sash_positions" in cfg and cfg["pw_sash_positions"]:
            pw_sash_positions = cfg["pw_sash_positions"]
        # 加载参数面板三栏滚动位置
        if "panel_scroll" in cfg and cfg["panel_scroll"]:
            panel_scroll = cfg["panel_scroll"]
        if "panel_col_widths" in cfg and isinstance(cfg["panel_col_widths"], dict):
            for key, width in cfg["panel_col_widths"].items():
                if key in panel_col_widths and isinstance(width, (int, float)):
                    panel_col_widths[key] = width
        if isinstance(cfg.get("panel_column_order"), list):
            panel_column_order[:] = [key for key in cfg["panel_column_order"] if key in panel_col_widths]
            panel_column_order.extend(key for key in panel_col_widths if key not in panel_column_order)
        # 加载主表格滚动位置
        if "tree_scroll_x" in cfg:
            tree_scroll_x = cfg["tree_scroll_x"]
        if "tree_scroll_y" in cfg:
            tree_scroll_y = cfg["tree_scroll_y"]
        # 加载置顶状态
        if "is_topmost" in cfg:
            is_topmost = cfg["is_topmost"]
            root.attributes("-topmost", is_topmost)
            view.toolbar.set_pinned(is_topmost)
        for cid in col_cid_list:
            col_var_map[cid].set(cfg["columns"][cid])
            filter_min_var_map[cid].set(cfg["filter_min"][cid])
            filter_max_var_map[cid].set(cfg["filter_max"][cid])
            # 兼容旧配置中的大写单位 M/B
            u = cfg["units"][cid]
            if u == "M":
                u = "m"
            elif u == "B":
                u = "b"
            unit_var_map[cid].set(u)
        apply_filter_sort(save_current_widths=False)
        # 恢复主表格滚动位置（延迟等待渲染完成）
        _tsx, _tsy = tree_scroll_x, tree_scroll_y
        def _restore_tree_scroll():
            try:
                tree.xview_moveto(_tsx)
                tree.yview_moveto(_tsy)
            except:
                pass
        root.after(200, _restore_tree_scroll)
        status_var.set("已加载保存配置")
    except Exception as e:
        status_var.set(f"加载配置失败:{str(e)}")

def reset_all_default():
    global sort_key, sort_reverse, col_order, is_topmost, pw_sash_positions, panel_scroll, panel_col_widths, panel_column_order, filter_sources
    global tree_scroll_x, tree_scroll_y, btn_order, shortcut_map, shortcut_global
    global setting_win_geometry, shortcut_win_geometry, search_win_geometry, search_query
    sort_key = "pct"
    sort_reverse = True
    filter_sources = {"bazaar": True, "auction": True}
    is_topmost = False
    pw_sash_positions = None
    panel_scroll = {}
    panel_col_widths = {"check": 78, "field": 292, "min": 130, "max": 130, "unit": 100}
    panel_column_order[:] = ["check", "field", "min", "max", "unit"]
    tree_scroll_x = 0
    tree_scroll_y = 0
    btn_order[:] = list(_default_btn_order)
    shortcut_map.clear()
    shortcut_map["search"] = "CTRL+F"
    shortcut_global.clear()
    shortcut_global["search"] = False
    search_query = ""
    _apply_shortcuts()
    setting_win_geometry = None
    shortcut_win_geometry = None
    search_win_geometry = None
    root.attributes("-topmost", False)
    col_order[:] = list(col_cid_list)
    for cid in col_cid_list:
        col_var_map[cid].set(True)
        filter_min_var_map[cid].set("")
        filter_max_var_map[cid].set("")
        unit_var_map[cid].set("默认")
        col_width_map[cid] = _default_widths.get(cid, 95)
    default_geometry(root, 1400, 740)
    rebuild_button_bar()
    apply_filter_sort(save_current_widths=False)
    tree.xview_moveto(0)
    tree.yview_moveto(0)
    status_var.set("已恢复 Bazaar 默认设置")

# ===================== 置顶功能 =====================
def toggle_topmost():
    global is_topmost
    is_topmost = not is_topmost
    root.attributes("-topmost", is_topmost)
    view.toolbar.set_pinned(is_topmost)
    if is_topmost:
        root.lift()

# ===================== 快捷键功能 =====================
# 顶部所有按钮都可以设置快捷键。
_SHORTCUT_ELIGIBLE = [
    "refresh", "refresh_bazaar", "refresh_auction", "param", "save", "load",
    "reset", "search", "update_recipes", "topmost", "shortcut", "craft", "forge", "enchant", "api",
]


def open_shortcut_dialog():
    def applied(geometry):
        global shortcut_win_geometry
        shortcut_win_geometry = geometry
        _apply_shortcuts()
        status_var.set("快捷键已生效。点击「保存设置」可在下次启动时继续使用。")

    shortcut_dialog(root, view.toolbar.items, shortcut_map, shortcut_global, shortcut_win_geometry,
                    _shortcut_to_win32, shortcut_to_tk, applied)


# ===================== 全局热键支持（Windows RegisterHotKey） =====================
_global_hotkey_thread = None
_global_hotkey_stop = threading.Event()

# Windows 常量
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
PM_REMOVE = 0x0001

# 虚拟键码映射
_VK_MAP = {
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73,
    "F5": 0x74, "F6": 0x75, "F7": 0x76, "F8": 0x77,
    "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
    "SPACE": 0x20, "ESCAPE": 0x1B, "RETURN": 0x0D,
    "TAB": 0x09, "BACKSPACE": 0x08, "DELETE": 0x2E,
    "INSERT": 0x2D, "HOME": 0x24, "END": 0x23,
    "PAGE_UP": 0x21, "PAGE_DOWN": 0x22,
    "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
}

def _shortcut_to_win32(s):
    """将快捷键字符串转为 Windows (mod, vk) 元组，失败返回 None"""
    if not s:
        return None
    parts = [p.strip() for p in s.split("+")]
    key = parts[-1].upper()
    modifiers = [p.strip().upper() for p in parts[:-1]]
    # 只允许一个非修饰键
    if len(parts) > 1 and key in ("CTRL", "ALT", "SHIFT"):
        return None
    mod = 0
    for m in modifiers:
        if m == "CTRL":
            mod |= MOD_CONTROL
        elif m == "ALT":
            mod |= MOD_ALT
        elif m == "SHIFT":
            mod |= MOD_SHIFT
        else:
            return None  # 未知修饰键
    mod |= MOD_NOREPEAT
    # 虚拟键码
    if key in _VK_MAP:
        vk = _VK_MAP[key]
    elif len(key) == 1 and key.isalpha():
        vk = ord(key)
    elif len(key) == 1 and key.isdigit():
        vk = ord(key)
    else:
        return None  # 不支持的键
    return (mod, vk)

def _stop_global_hotkey_thread():
    """停止全局热键监听线程"""
    global _global_hotkey_thread
    _global_hotkey_stop.set()
    if _global_hotkey_thread and _global_hotkey_thread.is_alive():
        _global_hotkey_thread.join(timeout=1)
    _global_hotkey_thread = None

def _global_hotkey_worker(hotkeys_to_register):
    """全局热键监听线程：在此线程中注册热键并监听 WM_HOTKEY 消息"""
    # 在此线程中注册热键（WM_HOTKEY 会发到此线程的消息队列）
    registered = {}
    for bid, (mod, vk) in hotkeys_to_register.items():
        hid = hash(bid) & 0x7FFFFFFF
        ok = ctypes.windll.user32.RegisterHotKey(None, hid, mod, vk)
        if ok:
            registered[bid] = hid

    if not registered:
        return

    # 消息循环
    msg = ctypes.wintypes.MSG()
    while not _global_hotkey_stop.is_set():
        # PeekMessageW 在此线程取此线程的 WM_HOTKEY
        if ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
            if msg.message == WM_HOTKEY:
                hotkey_id = msg.wParam
                for bid, hid in registered.items():
                    if hid == hotkey_id:
                        cmd_map = {
                            "refresh": refresh_table,
                            "refresh_bazaar": refresh_bazaar_data,
                            "refresh_auction": refresh_auction_data,
                            "param": open_param_panel,
                            "save": save_config,
                            "load": load_config,
                            "reset": reset_all_default,
                            "topmost": toggle_topmost,
                            "search": open_search_dialog,
                            "update_recipes": update_recipes,
                            "shortcut": open_shortcut_dialog,
                            "craft": open_craft,
                            "forge": open_forge,
                            "enchant": open_enchant,
                            "api": open_api_dialog,
                        }
                        cmd = cmd_map.get(bid)
                        if cmd:
                            root.after(0, cmd)
                        break
            elif msg.message == 0x0012:  # WM_QUIT
                break
        else:
            _global_hotkey_stop.wait(0.05)

    # 线程退出前注销所有热键
    for bid, hid in registered.items():
        try:
            ctypes.windll.user32.UnregisterHotKey(None, hid)
        except:
            pass

def _register_global_hotkeys():
    """收集标记为全局的快捷键，启动监听线程"""
    global _global_hotkey_thread
    _stop_global_hotkey_thread()
    _global_hotkey_stop.clear()

    # 收集需要注册的热键
    hotkeys = {}
    for bid in _SHORTCUT_ELIGIBLE:
        key_str = shortcut_map.get(bid, "")
        is_global = shortcut_global.get(bid, False)
        if not key_str or not is_global:
            continue
        result = _shortcut_to_win32(key_str)
        if not result:
            continue
        hotkeys[bid] = result

    if not hotkeys:
        return

    # 启动监听线程（热键在子线程中注册，WM_HOTKEY 也发到子线程）
    _global_hotkey_thread = threading.Thread(
        target=_global_hotkey_worker,
        args=(hotkeys,),
        daemon=True
    )
    _global_hotkey_thread.start()

# 非修饰键组合的自定义追踪状态
_held_keys = set()           # 当前按住的普通键集合
_combo_bindings = {}         # bid → (prefix_keys, final_key, cmd) 用于非修饰键组合
_combo_listeners_bound = False  # 是否已绑定全局 KeyPress/KeyRelease
_MODIFIER_KEYSYMS = {"SHIFT_L", "SHIFT_R", "CONTROL_L", "CONTROL_R", "ALT_L", "ALT_R"}

def _on_combo_key_press(event):
    """非修饰键组合追踪：按下时记录，匹配则触发"""
    if root.grab_current() or not _combo_bindings:
        return
    key = event.keysym.upper()
    if key in _MODIFIER_KEYSYMS:
        return
    _held_keys.add(key)
    # 检查是否匹配某个非修饰键组合
    _INPUT_WIDGETS_CHECK = (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)
    if isinstance(event.widget, _INPUT_WIDGETS_CHECK):
        return
    for bid, (prefix_keys, final_key, cmd) in _combo_bindings.items():
        if key == final_key and prefix_keys.issubset(_held_keys):
            cmd()
            break

def _on_combo_key_release(event):
    """非修饰键组合追踪：释放时移除"""
    if root.grab_current() or not _combo_bindings:
        return
    key = event.keysym.upper()
    if key in _MODIFIER_KEYSYMS:
        return
    _held_keys.discard(key)

def _apply_shortcuts():
    """应用快捷键绑定到主窗口（局部）+ 注册全局热键"""
    global _prev_shortcut_map, _combo_bindings, _combo_listeners_bound
    # 先清除上一次绑定的局部快捷键
    for bid, old_key in _prev_shortcut_map.items():
        if old_key:
            old_tk = shortcut_to_tk(old_key)
            if old_tk:
                try:
                    root.unbind_all(old_tk)
                except:
                    pass
    # 清除非修饰键组合绑定
    _combo_bindings.clear()
    cmd_map = {
        "refresh": refresh_table,
        "refresh_bazaar": refresh_bazaar_data,
        "refresh_auction": refresh_auction_data,
        "param": open_param_panel,
        "save": save_config,
        "load": load_config,
        "reset": reset_all_default,
        "search": open_search_dialog,
        "update_recipes": update_recipes,
        "topmost": toggle_topmost,
        "shortcut": open_shortcut_dialog,
        "craft": open_craft,
        "forge": open_forge,
        "enchant": open_enchant,
        "api": open_api_dialog,
    }
    _INPUT_WIDGETS = (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)
    for bid in _SHORTCUT_ELIGIBLE:
        key_str = shortcut_map.get(bid, "")
        if not key_str:
            continue
        is_global = shortcut_global.get(bid, False)
        if is_global:
            continue  # 全局快捷键由 RegisterHotKey 处理
        tk_seq = shortcut_to_tk(key_str)
        cmd = cmd_map.get(bid)
        if not cmd:
            continue
        if tk_seq:
            # 标准快捷键（单键或修饰键+键），用 bind_all
            def _make_handler(c):
                def _handler(event):
                    w = event.widget
                    if root.grab_current() or isinstance(w, _INPUT_WIDGETS):
                        return
                    c()
                return _handler
            root.bind_all(tk_seq, _make_handler(cmd))
        else:
            # 非修饰键组合（如 V+B），用自定义按键追踪
            parts = [p.strip().upper() for p in key_str.split("+")]
            # 最后一个是最终触发的键，前面的是需要按住的键
            final_key = parts[-1]
            prefix_keys = set(parts[:-1])
            # 检查是否有非标准修饰键
            _STANDARD_MODS = {"CTRL", "ALT", "SHIFT"}
            real_prefix = set()
            for p in prefix_keys:
                if p in _STANDARD_MODS:
                    pass  # 标准修饰键通过 bind_all 处理更可靠，这里暂不支持混合
                else:
                    real_prefix.add(p)
            if real_prefix:
                _combo_bindings[bid] = (real_prefix, final_key, cmd)

    # 如果有非修饰键组合，确保全局 KeyPress/KeyRelease 追踪已绑定
    if _combo_bindings and not _combo_listeners_bound:
        root.bind_all("<KeyPress>", _on_combo_key_press, add="+")
        root.bind_all("<KeyRelease>", _on_combo_key_release, add="+")
        _combo_listeners_bound = True
    # 如果没有非修饰键组合了，handler 内部会直接 return，无需解绑
    # 记录当前绑定，供下次清除
    _prev_shortcut_map = dict(shortcut_map)
    # 注册全局热键
    _register_global_hotkeys()

# ===================== 右键复制物品 ID / 表头列重排 / 按钮重排 =====================
header_menu_cid = None
btn_menu_bid = None  # 当前右键的按钮ID

def move_col_left():
    global col_order
    idx = col_order.index(header_menu_cid)
    if idx > 0:
        col_order[idx], col_order[idx-1] = col_order[idx-1], col_order[idx]
        apply_filter_sort()

def move_col_right():
    global col_order
    idx = col_order.index(header_menu_cid)
    if idx < len(col_order) - 1:
        col_order[idx], col_order[idx+1] = col_order[idx+1], col_order[idx]
        apply_filter_sort()

def move_btn_left():
    global btn_order
    idx = btn_order.index(btn_menu_bid)
    if idx > 0:
        btn_order[idx], btn_order[idx-1] = btn_order[idx-1], btn_order[idx]
        rebuild_button_bar()

def move_btn_right():
    global btn_order
    idx = btn_order.index(btn_menu_bid)
    if idx < len(btn_order) - 1:
        btn_order[idx], btn_order[idx+1] = btn_order[idx+1], btn_order[idx]
        rebuild_button_bar()

def copy_item_id():
    sel = tree.selection()
    if not sel:
        return
    vis_cols = get_visible_cols()
    if "name" not in vis_cols:
        return
    item_id = tree.set(sel[0], "name")
    # 下划线转空格：ENCHANTED_TITANIUM → ENCHANTED TITANIUM
    item_id = str(item_id).replace("_", " ")
    root.clipboard_clear()
    root.clipboard_append(item_id)
    status_var.set(f"已复制物品名称：{item_id}")

def show_right_menu(event):
    global header_menu_cid
    region = tree.identify_region(event.x, event.y)
    if region == "heading":
        # 右键表头 → 列重排菜单
        col = tree.identify_column(event.x)
        col_idx = int(col[1:]) - 1
        visible = get_visible_cols()
        if col_idx < len(visible):
            header_menu_cid = visible[col_idx]
            header_right_menu.tk_popup(event.x_root, event.y_root)
    else:
        # 右键数据行 → 直接复制物品 ID（不弹菜单，置顶时也能用）
        row = tree.identify_row(event.y)
        if row:
            tree.selection_set(row)
            copy_item_id()

def open_param_panel():
    global setting_win
    if setting_win and setting_win.winfo_exists():
        setting_win.lift()
        return

    def closed(geometry, scroll):
        global setting_win, setting_win_geometry, panel_scroll
        setting_win_geometry, panel_scroll = geometry, scroll
        setting_win = None

    setting_win = FilterPanel(
        root, view.page, names=col_name_map, numeric=col_isnum_map,
        order=col_order, columns=panel_column_order, widths=panel_col_widths,
        fields={"check": col_var_map, "min": filter_min_var_map, "max": filter_max_var_map,
                "unit": unit_var_map},
        sources=filter_sources, scales=UNIT_SCALE, geometry=setting_win_geometry,
        scroll=panel_scroll, refresh=apply_filter_sort,
        on_close=closed,
    )


def load_market_result(source):
    global item_data_cache
    if source in {"bazaar", "all"}:
        item_data_cache = load_cached_data()
    else:
        return
    apply_filter_sort()


def refresh_bazaar_data():
    view.refresh_market("bazaar")


def refresh_auction_data():
    view.refresh_market("auction")


def refresh_table():
    view.refresh_market("all")


def update_recipes(*, cleanup_only=False):
    """Keep the installer alive across page changes without calling Tk from its thread."""
    global recipe_update_running
    if recipe_update_running:
        return
    recipe_update_running = True
    recipe_update_button.config(state=tk.DISABLED)
    status_var.set("正在清理上次配方更新的临时文件…" if cleanup_only else "正在检查配方版本…")
    events = queue.SimpleQueue()

    def report(message):
        events.put(("progress", message))

    def worker(allow_repair):
        try:
            if cleanup_only:
                cleanup_recipe_updates(RESOURCE_DIR)
                events.put(("cleaned", "已检查配方更新临时目录。"))
                return
            result = update_neu_recipes(RESOURCE_DIR, report, allow_repair=allow_repair)
            state = result["state"]
            if state == "current":
                message = "Craft 和 Forge 配方已是最新。"
            elif state == "unverified":
                message = "无法确认本地配方版本，尚未下载。"
            else:
                message = (
                    f"配方已更新：Craft {result['craft_items']:,} 个物品，"
                    f"Forge {result['forge_items']:,} 个物品；旧版和临时文件已清理。"
                )
            events.put((state, message))
        except Exception as exc:
            events.put(("error", f"配方处理未完成：{exc}"))

    def start(allow_repair=False):
        threading.Thread(target=worker, args=(allow_repair,), daemon=False).start()
        root.after(100, poll)

    def poll():
        global recipe_update_running
        while True:
            try:
                state, message = events.get_nowait()
            except queue.Empty:
                root.after(100, poll)
                return
            status_var.set(message)
            if state != "progress":
                break
        if state == "current":
            messagebox.showinfo("更新配方", message, parent=root)
        elif state == "unverified" and messagebox.askyesno(
            "检查配方", "本地缺少版本记录，或配方文件已被修改。\n是否重新下载并替换 Craft 和 Forge 配方？",
            default="no", parent=root,
        ):
            start(allow_repair=True)
            return
        recipe_update_running = False
        recipe_update_button.config(state=tk.NORMAL)

    start()


# ===================== 主窗口初始化 =====================
root = tk.Tk()
root.title("SkyBlock Bazaar 主界面")
default_geometry(root, 1400, 740)

# 初始化勾选布尔变量和筛选/单位的 StringVar
_default_widths = {"name":240, "buy":95, "sell":95, "margin":95, "pct":90,
    "buyOrders":100, "sellOrders":100,
    "vol_buy":120, "vol_sell":120, "week_buy":120, "week_sell":120}
for meta in col_meta:
    cid = meta["cid"]
    col_var_map[cid] = tk.BooleanVar(value=True)
    filter_min_var_map[cid] = tk.StringVar(value="")
    filter_max_var_map[cid] = tk.StringVar(value="")
    unit_var_map[cid] = tk.StringVar(value="默认")
    col_width_map[cid] = _default_widths.get(cid, 95)
col_order = list(col_cid_list)

# 按钮定义：id → (text, command)
_btn_defs = {
    "refresh":  ("刷新全部数据", refresh_table),
    "refresh_bazaar": ("刷新BZ数据", refresh_bazaar_data),
    "refresh_auction": ("刷新AH数据", refresh_auction_data),
    "param":    ("参数设置面板", open_param_panel),
    "save":     ("保存当前设置", save_config),
    "load":     ("加载保存设置", load_config),
    "reset":    ("重置全部默认", reset_all_default),
    "search":   ("搜索", open_search_dialog),
    "update_recipes": ("更新配方", update_recipes),
    "topmost":  ("窗口置顶", toggle_topmost),
    "api":      ("输入api（可选）", open_api_dialog),
    "shortcut": ("快捷键设置", open_shortcut_dialog),
    "craft":    ("Craft", open_craft),
    "forge":    ("Forge", open_forge),
    "enchant":  ("Enchant", open_enchant),
}
_default_btn_order = ["refresh", "refresh_bazaar", "refresh_auction", "param", "save", "load", "reset", "search", "update_recipes", "topmost", "shortcut", "craft", "forge", "enchant", "api"]
if not btn_order:
    btn_order[:] = list(_default_btn_order)

# 按钮右键菜单
btn_right_menu = tk.Menu(root, tearoff=0)
btn_right_menu.add_command(label="← 左移此按钮", command=move_btn_left)
btn_right_menu.add_command(label="→ 右移此按钮", command=move_btn_right)

def _on_btn_right_click(event, bid):
    global btn_menu_bid
    btn_menu_bid = bid
    btn_right_menu.tk_popup(event.x_root, event.y_root)

def rebuild_button_bar():
    global recipe_update_button
    view.toolbar.rebuild(btn_order, _btn_defs, _on_btn_right_click, is_topmost)
    recipe_update_button = view.toolbar.items["update_recipes"]
    if recipe_update_running:
        recipe_update_button.config(state=tk.DISABLED)


status_var = tk.StringVar(value="点击刷新加载数据")
view = MarketView(root, "Bazaar", col_cid_list, status_var, refresh_table, open_param_panel)
tree = view.tree
view.fit_defaults(_default_widths, col_name_map)
col_width_map.update(_default_widths)
rebuild_button_bar()

# 表头右键菜单（列重排）
header_right_menu = tk.Menu(root, tearoff=0)
header_right_menu.add_command(label="← 左移此列", command=move_col_left)
header_right_menu.add_command(label="→ 右移此列", command=move_col_right)

tree.bind("<Button-3>", show_right_menu)

# 启动自动加载配置和数据缓存
ensure_data_dir()
load_api_key()
load_config()
item_data_cache = load_cached_data()
apply_filter_sort(save_current_widths=False)
view.show_loaded(item_data_cache)
view.watch_market(load_market_result)
if any(Path(RESOURCE_DIR).glob(".recipe_update_*")):
    update_recipes(cleanup_only=True)
root.mainloop()
