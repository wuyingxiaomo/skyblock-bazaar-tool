import ctypes
import ctypes.wintypes
import json
import math
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk

from auction import build_bin_index, lookup_bin
from market_fields import UNIT_SCALE, filter_market, format_number, sort_market
from filter_panel import FilterPanel
from market_dialogs import api_dialog, shortcut_dialog, shortcut_to_tk
from market_ui import MarketView, default_geometry
from runtime_paths import DATA_DIR, RESOURCE_DIR, SOURCE_DIR, ensure_data_dir


APP_DIR = DATA_DIR
SOURCE_APP_DIR = SOURCE_DIR
CONFIG_FILE = os.path.join(APP_DIR, "forge_config.json")
DATA_CACHE_FILE = os.path.join(APP_DIR, "bazaar_data.json")
RECIPE_DIR = os.path.join(RESOURCE_DIR, "forge_recipe")
COL_META = [
    ("name", "物品 ID", False),
    ("item_buy", "物品收购价", True),
    ("item_sell", "物品出售价", True),
    ("item_ah", "AH 最低一口价", True),
    ("recipe", "锻造材料", False),
    ("mat_buy", "材料收购价", True),
    ("mat_sell", "材料出售价", True),
    ("buy_mat_buy", "收购价 − 材料收购价", True),
    ("buy_mat_sell", "收购价 − 材料出售价", True),
    ("sell_mat_buy", "出售价 − 材料收购价", True),
    ("sell_mat_sell", "出售价 − 材料出售价", True),
    ("hour_buy_mat_buy", "时利润 · 收购−材料收购", True),
    ("hour_buy_mat_sell", "时利润 · 收购−材料出售", True),
    ("hour_sell_mat_buy", "时利润 · 出售−材料收购", True),
    ("hour_sell_mat_sell", "时利润 · 出售−材料出售", True),
    ("rate_buy_mat_buy", "利润率 · 收购−材料收购 (%)", True),
    ("rate_buy_mat_sell", "利润率 · 收购−材料出售 (%)", True),
    ("rate_sell_mat_buy", "利润率 · 出售−材料收购 (%)", True),
    ("rate_sell_mat_sell", "利润率 · 出售−材料出售 (%)", True),
    ("duration", "锻造时间", True),
    ("item_buyOrders", "物品收购挂单量", True),
    ("item_sellOrders", "物品出售挂单量", True),
    ("item_vol_buy", "物品总收购成交量", True),
    ("item_vol_sell", "物品总出售成交量", True),
    ("item_week_buy", "物品 7 日收购成交量", True),
    ("item_week_sell", "物品 7 日出售成交量", True),
    ("mat_buyOrders", "材料收购订单数（合计）", True),
    ("mat_sellOrders", "材料出售订单数（合计）", True),
    ("mat_vol_buy", "材料总收购量（各材料合计）", True),
    ("mat_vol_sell", "材料总出售量（各材料合计）", True),
    ("mat_week_buy", "材料 7 日收购量（各材料合计）", True),
    ("mat_week_sell", "材料 7 日出售量（各材料合计）", True),
    ("mat_craft_buy", "材料可制作数量（收购量）", True),
    ("mat_craft_sell", "材料可制作数量（出售量）", True),
    ("mat_craft_week_buy", "材料可制作数量（7 日收购）", True),
    ("mat_craft_week_sell", "材料可制作数量（7 日出售）", True),
]
COL_IDS = [item[0] for item in COL_META]
COL_NAMES = {item[0]: item[1] for item in COL_META}
COL_NUMERIC = {item[0]: item[2] for item in COL_META}
DISPLAY_NO_UNIT_CIDS = {"duration"}
DEFAULT_WIDTHS = {cid: (240 if cid == "name" else 300 if cid == "recipe" else 120) for cid in COL_IDS}

root = None
tree = None
view = None
status_var = None
header_menu = None
header_menu_cid = [None]
button_menu = None
button_menu_id = [None]
setting_win = None

api_key = ""
item_data_cache = []
forge_map = {}
auction_index = {}
col_order = list(COL_IDS)
col_widths = dict(DEFAULT_WIDTHS)
col_visible = {cid: True for cid in COL_IDS}
filter_min = {cid: "" for cid in COL_IDS}
filter_max = {cid: "" for cid in COL_IDS}
units = {cid: "默认" for cid in COL_IDS}
filter_sources = {"bazaar": True, "auction": True}
sort_key = "hour_sell_mat_sell"
sort_reverse = True
btn_order = []
is_topmost = False
search_query = ""
shortcut_map = {"search": "CTRL+F"}
shortcut_global = {"search": False}
shortcut_win_geometry = None
search_win_geometry = None
_prev_shortcut_map = {}
_global_hotkey_thread = None
_global_hotkey_stop = threading.Event()
_combo_bindings = {}
_combo_listeners_bound = False
_held_keys = set()
setting_win_geometry = None
panel_scroll = {"x": 0.0, "y": 0.0}
panel_col_widths = {"check": 78, "field": 292, "min": 130, "max": 130, "unit": 100}
panel_column_order = ["check", "field", "min", "max", "unit"]


def read_config():
    if not os.path.exists(CONFIG_FILE):
        return {}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as file:
            value = json.load(file)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def write_config(value):
    ensure_data_dir()
    with open(CONFIG_FILE, "w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)


def load_api_key():
    global api_key
    for path in (CONFIG_FILE, os.path.join(APP_DIR, "craft_config.json"), os.path.join(APP_DIR, "bazaar_config.json")):
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as file:
                value = json.load(file)
            if value.get("api_key"):
                api_key = value["api_key"]
                return
        except Exception:
            pass


def save_api_key(value):
    config = read_config()
    config["api_key"] = value
    write_config(config)



def open_api_dialog():
    def save(value):
        global api_key
        save_api_key(value)
        api_key = value
        status_var.set("本页 API Key 已保存" if value else "本页 API Key 已清除")

    api_dialog(root, api_key, save)


def parse_input(value):
    if not isinstance(value, str) or ":" not in value:
        return None
    item_id, amount = value.rsplit(":", 1)
    try:
        amount = float(amount)
    except ValueError:
        return None
    return item_id.strip(), amount


def load_forge_map():
    result = {}
    if not os.path.isdir(RECIPE_DIR):
        return result
    for filename in os.listdir(RECIPE_DIR):
        if not filename.lower().endswith(".json"):
            continue
        try:
            with open(os.path.join(RECIPE_DIR, filename), "r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, ValueError):
            continue
        output_id = data.get("internalname") or os.path.splitext(filename)[0]
        for recipe in data.get("recipes", []):
            if not isinstance(recipe, dict) or str(recipe.get("type", "")).lower() != "forge":
                continue
            materials = {}
            for raw in recipe.get("inputs", []):
                parsed = parse_input(raw)
                if parsed:
                    materials[parsed[0]] = materials.get(parsed[0], 0) + parsed[1]
            if materials:
                result[recipe.get("overrideOutputId") or output_id] = {
                    "materials": materials,
                    "duration": float(recipe.get("duration", 0) or 0),
                    "count": float(recipe.get("count", 1) or 1),
                }
    return result


def load_cached_data():
    if not os.path.exists(DATA_CACHE_FILE):
        return []
    try:
        with open(DATA_CACHE_FILE, "r", encoding="utf-8") as file:
            value = json.load(file)
        return value if isinstance(value, list) else []
    except Exception:
        return []


def format_duration(seconds):
    seconds = int(round(seconds or 0))
    if seconds < 60:
        return f"{seconds}秒"
    minutes, second = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}分{second}秒" if second else f"{minutes}分"
    hours, minute = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}小时{minute}分" if minute else f"{hours}小时"
    days, hour = divmod(hours, 24)
    return f"{days}天{hour}小时" if hour else f"{days}天"


def format_value(cid, value):
    if value is None:
        return "-"
    if cid == "duration":
        return format_duration(value)
    return format_number(value, units.get(cid, "默认"))


def build_rows(raw_data):
    if not raw_data and not auction_index:
        return []
    market = {
        row["name"]: {**row, "_source": "bazaar"}
        for row in raw_data
        if row.get("name")
    }
    market["SKYBLOCK_COIN"] = {
        "buy": 1,
        "sell": 1,
        "buyOrders": None,
        "sellOrders": None,
        "vol_buy": None,
        "vol_sell": None,
        "week_buy": None,
        "week_sell": None,
        "_source": "synthetic",
    }
    material_ids = {mid for recipe in forge_map.values() for mid in recipe["materials"]}
    for item_id in set(forge_map) | material_ids:
        if item_id in market:
            continue
        auction = lookup_bin(auction_index, item_id)
        if auction:
            price = auction["lowest_bin"]
            market[item_id] = {
                "buy": price,
                "sell": price,
                "buyOrders": None,
                "sellOrders": None,
                "vol_buy": None,
                "vol_sell": None,
                "week_buy": None,
                "week_sell": None,
                "_source": "auction",
            }
    rows = []
    for output_id, recipe in forge_map.items():
        item = market.get(output_id)
        if not item:
            continue
        materials = recipe["materials"]
        bazaar_materials = [
            (mid, amount, market[mid])
            for mid, amount in materials.items()
            if mid in market and market[mid].get("_source", "bazaar") == "bazaar"
        ]
        mat_buy = (
            sum(amount * source.get("buy", 0) for _mid, amount, source in bazaar_materials)
            if bazaar_materials else None
        )
        mat_sell = (
            sum(amount * source.get("sell", 0) for _mid, amount, source in bazaar_materials)
            if bazaar_materials else None
        )
        item_buy = item.get("buy")
        item_sell = item.get("sell")
        row = {
            "name": output_id,
            "item_buy": item_buy,
            "item_sell": item_sell,
            "item_ah": (lookup_bin(auction_index, output_id) or {}).get("lowest_bin"),
            "recipe": " + ".join(f"{mid} × {amount:g}" for mid, amount in materials.items()),
            "mat_buy": mat_buy,
            "mat_sell": mat_sell,
            "duration": recipe["duration"],
        }
        for key, base in (("buy_mat_buy", (item_buy, mat_buy)), ("buy_mat_sell", (item_buy, mat_sell)), ("sell_mat_buy", (item_sell, mat_buy)), ("sell_mat_sell", (item_sell, mat_sell))):
            row[key] = base[0] - base[1] if base[1] is not None else None
        for key, profit_key, cost in (("rate_buy_mat_buy", "buy_mat_buy", mat_buy), ("rate_buy_mat_sell", "buy_mat_sell", mat_sell), ("rate_sell_mat_buy", "sell_mat_buy", mat_buy), ("rate_sell_mat_sell", "sell_mat_sell", mat_sell)):
            row[key] = row[profit_key] / cost * 100 if cost else None
        hours = recipe["duration"] / 3600 if recipe["duration"] > 0 else 0
        for profit_key in ("buy_mat_buy", "buy_mat_sell", "sell_mat_buy", "sell_mat_sell"):
            row[f"hour_{profit_key}"] = row[profit_key] / hours if hours and row[profit_key] is not None else None
        for prefix, source in (("item", item),):
            for key in ("buyOrders", "sellOrders", "vol_buy", "vol_sell", "week_buy", "week_sell"):
                row[f"{prefix}_{key}"] = source.get(key) if source.get("_source", "bazaar") == "bazaar" else None
        metric_keys = ("buyOrders", "sellOrders", "vol_buy", "vol_sell", "week_buy", "week_sell")
        material_totals = {key: 0 for key in metric_keys} if bazaar_materials else None
        if material_totals is not None:
            for _mid, _amount, source in bazaar_materials:
                for key in metric_keys:
                    value = source.get(key)
                    if value is None:
                        material_totals = None
                        break
                    # 这里合计的仍是各 Bazaar 材料的市场原始指标。
                    material_totals[key] += value
                if material_totals is None:
                    break
        for key in metric_keys:
            row[f"mat_{key}"] = (
                material_totals[key]
                if material_totals is not None
                else None
            )
        for output_field, source_field in (
            ("mat_craft_buy", "vol_buy"),
            ("mat_craft_sell", "vol_sell"),
            ("mat_craft_week_buy", "week_buy"),
            ("mat_craft_week_sell", "week_sell"),
        ):
            capacities = []
            for _mid, amount, source in bazaar_materials:
                if amount <= 0:
                    capacities = []
                    break
                value = source.get(source_field)
                if value is None:
                    capacities = []
                    break
                capacities.append(value / amount)
            row[output_field] = math.floor(min(capacities)) if capacities else None
        rows.append(row)
    return rows


def get_visible_columns():
    return [cid for cid in col_order if col_visible.get(cid, True)]


def filter_rows(rows):
    bounds = ((cid, filter_min[cid], filter_max[cid], units[cid]) for cid in COL_IDS if COL_NUMERIC[cid])
    return filter_market(rows, filter_sources, bounds, has_auction=True)


def open_search_dialog():
    def closed(query, geometry):
        global search_query, search_win_geometry
        search_query, search_win_geometry = query, geometry
        _save_search_geometry(geometry)

    view.search(search_query, search_win_geometry, closed)


def _save_search_geometry(geometry):
    cfg = read_config()
    cfg["search_win_geometry"] = geometry
    try:
        write_config(cfg)
    except Exception:
        pass


def apply_filter_sort(save_current_widths=True):
    if save_current_widths and tree.get_children():
        for cid in col_widths:
            try:
                col_widths[cid] = tree.column(cid, "width")
            except tk.TclError:
                pass
    candidates = view.candidates(item_data_cache, build_rows, forge_map, auction_index)
    rows = filter_rows(candidates)
    sort_market(rows, sort_key, sort_reverse)
    def display(row):
        return [format_value(cid, row.get(cid)) if COL_NUMERIC[cid] else row.get(cid)
                for cid in COL_IDS]

    view.render(rows, len(candidates), bool(item_data_cache or auction_index), get_visible_columns(),
                COL_NAMES, col_widths, units, sort_key, sort_reverse, on_header_click, display)


def on_header_click(cid):
    global sort_key, sort_reverse
    if cid == sort_key:
        sort_reverse = not sort_reverse
    else:
        sort_key, sort_reverse = cid, True
    apply_filter_sort()


def move_column(delta):
    cid = header_menu_cid[0]
    if cid not in col_order:
        return
    index = col_order.index(cid)
    target = index + delta
    if 0 <= target < len(col_order):
        col_order[index], col_order[target] = col_order[target], col_order[index]
        apply_filter_sort()


def copy_item_id(event_y):
    row = tree.identify_row(event_y)
    if not row:
        return
    visible = get_visible_columns()
    if "name" not in visible:
        return
    item_id = str(tree.set(row, "name")).replace("_", " ")
    tree.selection_set(row)
    root.clipboard_clear()
    root.clipboard_append(item_id)
    status_var.set(f"已复制物品名称：{item_id}")


def show_header_menu(event):
    if tree.identify_region(event.x, event.y) == "heading":
        index = int(tree.identify_column(event.x)[1:]) - 1
        visible = get_visible_columns()
        if 0 <= index < len(visible):
            header_menu_cid[0] = visible[index]
            header_menu.tk_popup(event.x_root, event.y_root)
        return
    copy_item_id(event.y)


def save_config():
    global col_widths
    if tree.get_children():
        for cid in col_widths:
            try:
                col_widths[cid] = tree.column(cid, "width")
            except tk.TclError:
                pass
    config = read_config()
    config.update({
        "window": {"w": root.winfo_width(), "h": root.winfo_height(), "x": root.winfo_x(), "y": root.winfo_y()},
        "sort": {"key": sort_key, "reverse": sort_reverse},
        "col_order": list(col_order),
        "col_widths": dict(col_widths),
        "columns": dict(col_visible),
        "filter_min": dict(filter_min),
        "filter_max": dict(filter_max),
        "units": dict(units),
        "filter_sources": dict(filter_sources),
        "setting_win_geometry": setting_win_geometry,
        "panel_scroll": dict(panel_scroll),
        "panel_col_widths": dict(panel_col_widths),
        "panel_column_order": list(panel_column_order),
        "btn_order": list(btn_order),
        "is_topmost": is_topmost,
        "shortcut_map": dict(shortcut_map),
        "shortcut_global": dict(shortcut_global),
        "shortcut_win_geometry": shortcut_win_geometry,
        "search_win_geometry": search_win_geometry,
    })
    write_config(config)
    status_var.set("Forge 配置已保存")


def load_config():
    global sort_key, sort_reverse, filter_sources, setting_win_geometry, panel_scroll, panel_col_widths, panel_column_order
    global is_topmost, shortcut_win_geometry, search_win_geometry
    config = read_config()
    window = config.get("window", {})
    if window:
        try:
            root.geometry(f"{int(window['w'])}x{int(window['h'])}+{int(window['x'])}+{int(window['y'])}")
        except (KeyError, TypeError, ValueError):
            pass
    sorting = config.get("sort", {})
    if sorting.get("key") in COL_IDS:
        sort_key = sorting["key"]
    sort_reverse = bool(sorting.get("reverse", sort_reverse))
    stored_order = config.get("col_order", col_order)
    if isinstance(stored_order, list):
        col_order[:] = [cid for cid in stored_order if cid in COL_IDS]
        col_order.extend(cid for cid in COL_IDS if cid not in col_order)
    for cid, width in config.get("col_widths", {}).items():
        if cid in col_widths and isinstance(width, (int, float)):
            col_widths[cid] = width
    for cid in COL_IDS:
        if cid in config.get("columns", {}):
            col_visible[cid] = bool(config["columns"][cid])
        if cid in config.get("filter_min", {}):
            filter_min[cid] = str(config["filter_min"][cid])
        if cid in config.get("filter_max", {}):
            filter_max[cid] = str(config["filter_max"][cid])
        if config.get("units", {}).get(cid) in UNIT_SCALE:
            units[cid] = config["units"][cid]
    stored_sources = config.get("filter_sources", {})
    if isinstance(stored_sources, dict):
        for source in filter_sources:
            if source in stored_sources:
                filter_sources[source] = bool(stored_sources[source])
    setting_win_geometry = config.get("setting_win_geometry") or None
    if isinstance(config.get("panel_scroll"), dict):
        panel_scroll.update(config["panel_scroll"])
    if isinstance(config.get("panel_col_widths"), dict):
        for key, width in config["panel_col_widths"].items():
            if key in panel_col_widths and isinstance(width, (int, float)):
                panel_col_widths[key] = width
    if isinstance(config.get("panel_column_order"), list):
        panel_column_order[:] = [key for key in config["panel_column_order"] if key in panel_col_widths]
        panel_column_order.extend(key for key in panel_col_widths if key not in panel_column_order)
    btn_order[:] = normalize_button_order(config.get("btn_order", []))
    shortcut_map.clear()
    shortcut_map.update(config.get("shortcut_map", {}))
    shortcut_map.setdefault("search", "CTRL+F")
    shortcut_global.clear()
    shortcut_global.update(config.get("shortcut_global", {}))
    shortcut_global.setdefault("search", False)
    shortcut_win_geometry = config.get("shortcut_win_geometry") or None
    search_win_geometry = config.get("search_win_geometry") or None
    is_topmost = bool(config.get("is_topmost", False))
    root.attributes("-topmost", is_topmost)
    rebuild_button_bar()
    apply_shortcuts()
    apply_filter_sort(save_current_widths=False)


def reset_all_default():
    global setting_win_geometry
    global sort_key, sort_reverse, filter_sources, is_topmost, shortcut_win_geometry, search_win_geometry, search_query
    sort_key, sort_reverse = "hour_sell_mat_sell", True
    filter_sources = {"bazaar": True, "auction": True}
    is_topmost = False
    shortcut_map.clear()
    shortcut_map["search"] = "CTRL+F"
    shortcut_global.clear()
    shortcut_global["search"] = False
    search_query = ""
    btn_order[:] = normalize_button_order([])
    shortcut_win_geometry = None
    search_win_geometry = None
    root.attributes("-topmost", False)
    col_order[:] = list(COL_IDS)
    col_widths.update(DEFAULT_WIDTHS)
    panel_col_widths.update({"check": 78, "field": 292, "min": 130, "max": 130, "unit": 100})
    panel_column_order[:] = ["check", "field", "min", "max", "unit"]
    panel_scroll.clear()
    setting_win_geometry = None
    for cid in COL_IDS:
        col_visible[cid] = True
        filter_min[cid] = ""
        filter_max[cid] = ""
        units[cid] = "默认"
    rebuild_button_bar()
    apply_shortcuts()
    apply_filter_sort(save_current_widths=False)
    tree.xview_moveto(0)
    tree.yview_moveto(0)
    status_var.set("已恢复 Forge 默认设置")


def toggle_topmost():
    global is_topmost
    is_topmost = not is_topmost
    root.attributes("-topmost", is_topmost)
    view.toolbar.set_pinned(is_topmost)
    if is_topmost:
        root.lift()


# 顶部所有按钮都可以设置快捷键。
SHORTCUT_ELIGIBLE = [
    "refresh", "refresh_bazaar", "refresh_auction", "param", "save", "load",
    "reset", "search", "topmost", "shortcut", "bazaar", "craft", "enchant", "api",
]


MODIFIER_KEYSYMS = {"SHIFT_L", "SHIFT_R", "CONTROL_L", "CONTROL_R", "ALT_L", "ALT_R"}
VK_MAP = {
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75,
    "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
    "SPACE": 0x20, "ESCAPE": 0x1B, "RETURN": 0x0D, "TAB": 0x09, "BACKSPACE": 0x08,
    "DELETE": 0x2E, "INSERT": 0x2D, "HOME": 0x24, "END": 0x23, "PAGE_UP": 0x21,
    "PAGE_DOWN": 0x22, "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
}


def shortcut_to_win32(value):
    if not value:
        return None
    parts = [part.strip().upper() for part in value.split("+")]
    key = parts[-1]
    mod = 0x4000
    for modifier in parts[:-1]:
        if modifier == "CTRL":
            mod |= 0x0002
        elif modifier == "ALT":
            mod |= 0x0001
        elif modifier == "SHIFT":
            mod |= 0x0004
        else:
            return None
    if key in VK_MAP:
        vk = VK_MAP[key]
    elif len(key) == 1 and (key.isalpha() or key.isdigit()):
        vk = ord(key)
    else:
        return None
    return mod, vk


def shortcut_commands():
    return {
        "refresh": refresh_table,
        "refresh_bazaar": refresh_bazaar_data,
        "refresh_auction": refresh_auction_data,
        "param": open_param_panel,
        "save": save_config,
        "load": load_config,
        "reset": reset_all_default,
        "search": open_search_dialog,
        "topmost": toggle_topmost,
        "shortcut": open_shortcut_dialog,
        "bazaar": open_bazaar,
        "craft": open_craft,
        "enchant": open_enchant,
        "api": open_api_dialog,
    }


def stop_global_hotkeys():
    global _global_hotkey_thread
    _global_hotkey_stop.set()
    if _global_hotkey_thread and _global_hotkey_thread.is_alive():
        _global_hotkey_thread.join(timeout=1)
    _global_hotkey_thread = None


def global_hotkey_worker(hotkeys):
    registered = {}
    for bid, (mod, vk) in hotkeys.items():
        hotkey_id = hash(bid) & 0x7FFFFFFF
        if ctypes.windll.user32.RegisterHotKey(None, hotkey_id, mod, vk):
            registered[bid] = hotkey_id
    if not registered:
        return
    message = ctypes.wintypes.MSG()
    while not _global_hotkey_stop.is_set():
        if ctypes.windll.user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            if message.message == 0x0312:
                for bid, hotkey_id in registered.items():
                    if message.wParam == hotkey_id:
                        root.after(0, shortcut_commands()[bid])
                        break
        else:
            _global_hotkey_stop.wait(0.05)
    for hotkey_id in registered.values():
        try:
            ctypes.windll.user32.UnregisterHotKey(None, hotkey_id)
        except Exception:
            pass


def register_global_hotkeys():
    global _global_hotkey_thread
    stop_global_hotkeys()
    _global_hotkey_stop.clear()
    hotkeys = {}
    for bid in SHORTCUT_ELIGIBLE:
        if shortcut_global.get(bid) and shortcut_map.get(bid):
            converted = shortcut_to_win32(shortcut_map[bid])
            if converted:
                hotkeys[bid] = converted
    if hotkeys:
        _global_hotkey_thread = threading.Thread(target=global_hotkey_worker, args=(hotkeys,), daemon=True)
        _global_hotkey_thread.start()


def on_combo_press(event):
    if root.grab_current() or not _combo_bindings:
        return
    key = event.keysym.upper()
    if key in MODIFIER_KEYSYMS or isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)):
        return
    _held_keys.add(key)
    for prefix, final, command in _combo_bindings.values():
        if key == final and prefix.issubset(_held_keys):
            command()
            break


def on_combo_release(event):
    _held_keys.discard(event.keysym.upper())


def apply_shortcuts():
    global _prev_shortcut_map, _combo_listeners_bound
    commands = shortcut_commands()
    for old_value in _prev_shortcut_map.values():
        sequence = shortcut_to_tk(old_value)
        if sequence:
            try:
                root.unbind_all(sequence)
            except tk.TclError:
                pass
    _combo_bindings.clear()
    input_widgets = (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)
    for bid in SHORTCUT_ELIGIBLE:
        value = shortcut_map.get(bid, "")
        if not value or shortcut_global.get(bid):
            continue
        command = commands[bid]
        sequence = shortcut_to_tk(value)
        if sequence:
            def handler(event, cmd=command):
                if not root.grab_current() and not isinstance(event.widget, input_widgets):
                    cmd()
            root.bind_all(sequence, handler)
        else:
            parts = [part.strip().upper() for part in value.split("+")]
            if len(parts) > 1:
                _combo_bindings[bid] = (set(parts[:-1]), parts[-1], command)
    if _combo_bindings and not _combo_listeners_bound:
        root.bind_all("<KeyPress>", on_combo_press, add="+")
        root.bind_all("<KeyRelease>", on_combo_release, add="+")
        _combo_listeners_bound = True
    _prev_shortcut_map = dict(shortcut_map)
    register_global_hotkeys()


def open_shortcut_dialog():
    def applied(geometry):
        global shortcut_win_geometry
        shortcut_win_geometry = geometry
        apply_shortcuts()
        status_var.set("快捷键已生效。点击「保存设置」可在下次启动时继续使用。")

    shortcut_dialog(root, view.toolbar.items, shortcut_map, shortcut_global, shortcut_win_geometry,
                    shortcut_to_win32, shortcut_to_tk, applied)


def normalize_button_order(value):
    order = [bid for bid in (list(value) if isinstance(value, list) else []) if bid != "filter"]
    defaults = ["refresh", "refresh_bazaar", "refresh_auction", "param", "save", "load", "reset", "search", "topmost", "shortcut", "bazaar", "craft", "enchant", "api"]
    for bid in defaults:
        if bid not in order:
            if bid == "bazaar":
                order.append(bid)
            elif bid == "refresh_bazaar":
                order.insert(order.index("refresh") + 1 if "refresh" in order else len(order), bid)
            elif bid == "refresh_auction":
                order.insert(order.index("refresh_bazaar") + 1 if "refresh_bazaar" in order else len(order), bid)
            elif bid == "param":
                order.insert(order.index("refresh_auction") + 1 if "refresh_auction" in order else len(order), bid)
            elif bid == "search":
                order.insert(order.index("reset") + 1 if "reset" in order else len(order), bid)
            elif bid == "craft":
                order.insert(order.index("bazaar") + 1 if "bazaar" in order else len(order), bid)
            elif bid == "enchant":
                order.insert(order.index("craft") + 1 if "craft" in order else len(order), bid)
            else:
                order.append(bid)
    # 导航按钮固定放在操作按钮之后，顺序与 Bazaar/Craft 的末尾导航一致。
    for bid in ("bazaar", "craft", "enchant", "api"):
        if bid in order:
            order.remove(bid)
    order.extend(("bazaar", "craft", "enchant", "api"))
    return order


def rebuild_button_bar():
    view.toolbar.rebuild(btn_order, button_defs, show_button_menu, is_topmost)


def show_button_menu(event, bid):
    button_menu_id[0] = bid
    button_menu.tk_popup(event.x_root, event.y_root)


def move_button(delta):
    bid = button_menu_id[0]
    if bid not in btn_order:
        return
    index = btn_order.index(bid)
    target = index + delta
    if 0 <= target < len(btn_order):
        btn_order[index], btn_order[target] = btn_order[target], btn_order[index]
        rebuild_button_bar()


def open_bazaar():
    command = [sys.executable, "--page", "bazaar"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "bazaar.py")]
    subprocess.Popen(command, cwd=APP_DIR)
    root.destroy()


def open_craft():
    command = [sys.executable, "--page", "craft"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "craft.py")]
    subprocess.Popen(command, cwd=APP_DIR)
    root.destroy()


def open_enchant():
    command = [sys.executable, "--page", "enchant"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "enchant.py")]
    subprocess.Popen(command, cwd=APP_DIR)
    root.destroy()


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
        root, view.page, names=COL_NAMES, numeric=COL_NUMERIC,
        order=col_order, columns=panel_column_order, widths=panel_col_widths,
        fields={"check": col_visible, "min": filter_min, "max": filter_max, "unit": units},
        sources=filter_sources, scales=UNIT_SCALE, geometry=setting_win_geometry,
        scroll=panel_scroll, refresh=apply_filter_sort,
        on_close=closed,
    )


def close_app():
    stop_global_hotkeys()
    root.destroy()


# 使用独立市场进程，切换界面时 BZ/AH 请求不会被原窗口中断。
def _load_cached_auction_index():
    path = os.path.join(APP_DIR, "auction_data.json")
    try:
        with open(path, "r", encoding="utf-8") as file:
            value = json.load(file)
        auctions = value.get("auctions", []) if isinstance(value, dict) else value
        return build_bin_index(auctions if isinstance(auctions, list) else [])
    except Exception:
        return {}


def load_market_result(source):
    global item_data_cache, auction_index
    if source in {"bazaar", "all"}:
        item_data_cache = load_cached_data()
    if source in {"auction", "all"}:
        auction_index = _load_cached_auction_index()
    apply_filter_sort()


def refresh_bazaar_data():
    view.refresh_market("bazaar")


def refresh_auction_data():
    view.refresh_market("auction")


def refresh_table():
    view.refresh_market("all")


def init_ui():
    global root, tree, view, status_var, header_menu, button_menu, setting_win
    root = tk.Tk()
    root.title("SkyBlock Forge 主界面")
    default_geometry(root, 1700, 800)
    status_var = tk.StringVar(value="正在加载 Forge 配方")
    button_defs.update({
        "refresh": ("刷新全部数据", refresh_table),
        "refresh_bazaar": ("刷新BZ数据", refresh_bazaar_data),
        "refresh_auction": ("刷新AH数据", refresh_auction_data),
        "param": ("参数设置面板", open_param_panel),
        "save": ("保存当前设置", save_config),
        "load": ("加载保存设置", load_config),
        "reset": ("重置全部默认", reset_all_default),
        "search": ("搜索", open_search_dialog),
        "topmost": ("窗口置顶", toggle_topmost),
        "shortcut": ("快捷键设置", open_shortcut_dialog),
        "bazaar": ("Bazaar", open_bazaar),
        "craft": ("Craft", open_craft),
        "enchant": ("Enchant", open_enchant),
        "api": ("输入api（可选）", open_api_dialog),
    })
    button_menu = tk.Menu(root, tearoff=0)
    button_menu.add_command(label="← 左移此按钮", command=lambda: move_button(-1))
    button_menu.add_command(label="→ 右移此按钮", command=lambda: move_button(1))
    btn_order[:] = normalize_button_order([])
    view = MarketView(root, "Forge", COL_IDS, status_var, refresh_table, open_param_panel)
    tree = view.tree
    view.fit_defaults(DEFAULT_WIDTHS, COL_NAMES)
    col_widths.update(DEFAULT_WIDTHS)
    rebuild_button_bar()
    header_menu = tk.Menu(root, tearoff=0)
    header_menu.add_command(label="← 左移此列", command=lambda: move_column(-1))
    header_menu.add_command(label="→ 右移此列", command=lambda: move_column(1))
    tree.bind("<Button-3>", show_header_menu)


def run_self_test():
    global forge_map
    forge_map = load_forge_map()
    print(f"forge_recipes={len(forge_map)}")
    for key in list(forge_map)[:3]:
        print(key, format_duration(forge_map[key]["duration"]), forge_map[key]["materials"])


def main():
    global auction_index, forge_map, item_data_cache
    ensure_data_dir()
    forge_map = load_forge_map()
    item_data_cache = load_cached_data()
    auction_index = _load_cached_auction_index()
    init_ui()
    load_api_key()
    load_config()
    view.show_loaded(item_data_cache, len(forge_map), auction_index)
    view.watch_market(load_market_result)
    root.protocol("WM_DELETE_WINDOW", close_app)
    root.mainloop()


button_defs = {}


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        run_self_test()
    else:
        main()
