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
CONFIG_FILE = os.path.join(APP_DIR, "craft_config.json")
LEGACY_CONFIG_FILE = os.path.join(APP_DIR, "config.json")
DATA_CACHE_FILE = os.path.join(APP_DIR, "bazaar_data.json")
RECIPE_DIR = os.path.join(RESOURCE_DIR, "craft_recipe", "items")
RECIPE_DIRS = [RECIPE_DIR]
PAGE_NAME = "Craft"
REQUIRE_AH_PRICE = False
USE_AH_FALLBACK = True
HYPIXEL_API_KEY = ""


COL_META = [
    {"cid": "name", "name": "物品 ID", "is_num": False},
    {"cid": "item_buy", "name": "物品收购价", "is_num": True},
    {"cid": "item_sell", "name": "物品出售价", "is_num": True},
    {"cid": "item_ah", "name": "AH 最低一口价", "is_num": True},
    {"cid": "recipe", "name": "合成材料", "is_num": False},
    {"cid": "mat_buy", "name": "材料收购价", "is_num": True},
    {"cid": "mat_sell", "name": "材料出售价", "is_num": True},
    {"cid": "buy_mat_buy", "name": "收购价 − 材料收购价", "is_num": True},
    {"cid": "buy_mat_sell", "name": "收购价 − 材料出售价", "is_num": True},
    {"cid": "sell_mat_buy", "name": "出售价 − 材料收购价", "is_num": True},
    {"cid": "sell_mat_sell", "name": "出售价 − 材料出售价", "is_num": True},
    {"cid": "rate_buy_mat_buy", "name": "利润率 · 收购−材料收购 (%)", "is_num": True},
    {"cid": "rate_buy_mat_sell", "name": "利润率 · 收购−材料出售 (%)", "is_num": True},
    {"cid": "rate_sell_mat_buy", "name": "利润率 · 出售−材料收购 (%)", "is_num": True},
    {"cid": "rate_sell_mat_sell", "name": "利润率 · 出售−材料出售 (%)", "is_num": True},
    {"cid": "item_buyOrders", "name": "物品收购挂单量", "is_num": True},
    {"cid": "item_sellOrders", "name": "物品出售挂单量", "is_num": True},
    {"cid": "item_vol_buy", "name": "物品总收购成交量", "is_num": True},
    {"cid": "item_vol_sell", "name": "物品总出售成交量", "is_num": True},
    {"cid": "item_week_buy", "name": "物品 7 日收购成交量", "is_num": True},
    {"cid": "item_week_sell", "name": "物品 7 日出售成交量", "is_num": True},
    {"cid": "mat_buyOrders", "name": "材料收购订单数（合计）", "is_num": True},
    {"cid": "mat_sellOrders", "name": "材料出售订单数（合计）", "is_num": True},
    {"cid": "mat_vol_buy", "name": "材料总收购量（各材料合计）", "is_num": True},
    {"cid": "mat_vol_sell", "name": "材料总出售量（各材料合计）", "is_num": True},
    {"cid": "mat_week_buy", "name": "材料 7 日收购量（各材料合计）", "is_num": True},
    {"cid": "mat_week_sell", "name": "材料 7 日出售量（各材料合计）", "is_num": True},
    {"cid": "mat_craft_buy", "name": "材料可制作数量（收购量）", "is_num": True},
    {"cid": "mat_craft_sell", "name": "材料可制作数量（出售量）", "is_num": True},
    {"cid": "mat_craft_week_buy", "name": "材料可制作数量（7 日收购）", "is_num": True},
    {"cid": "mat_craft_week_sell", "name": "材料可制作数量（7 日出售）", "is_num": True},
]
COL_CID_LIST = [x["cid"] for x in COL_META]
COL_NAME_MAP = {x["cid"]: x["name"] for x in COL_META}
COL_ISNUM_MAP = {x["cid"]: x["is_num"] for x in COL_META}
DISPLAY_NO_UNIT_CIDS = set()
DEFAULT_WIDTHS = {"name": 230, "recipe": 300}
for _meta in COL_META:
    DEFAULT_WIDTHS.setdefault(_meta["cid"], 115)

sort_key = "sell_mat_sell"
sort_reverse = True
item_data_cache = []
recipe_map = {}
auction_index = {}
is_topmost = False
search_query = ""
btn_order = []
shortcut_map = {"search": "CTRL+F"}
shortcut_global = {"search": False}
shortcut_win_geometry = None
search_win_geometry = None
col_order = list(COL_CID_LIST)
col_width_map = dict(DEFAULT_WIDTHS)
col_var_map = {}
filter_min_var_map = {}
filter_max_var_map = {}
unit_var_map = {}
filter_sources = {"bazaar": True, "auction": True}
setting_win = None
setting_win_geometry = None
pw_sash_positions = None
panel_scroll = {}
panel_col_widths = {"check": 78, "field": 292, "min": 130, "max": 130, "unit": 100}
panel_column_order = ["check", "field", "min", "max", "unit"]
tree_scroll_x = 0
tree_scroll_y = 0
_prev_shortcut_map = {}
_global_hotkey_thread = None
_global_hotkey_stop = threading.Event()
_held_keys = set()
_combo_bindings = {}
_combo_listeners_bound = False
root = None
tree = None
view = None
status_var = None


def read_config():
    config_path = CONFIG_FILE if os.path.exists(CONFIG_FILE) else LEGACY_CONFIG_FILE
    if not os.path.exists(config_path):
        return {}
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def write_config(cfg):
    ensure_data_dir()
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def save_api_key(key):
    cfg = read_config()
    cfg["api_key"] = key
    write_config(cfg)


def load_api_key():
    global HYPIXEL_API_KEY
    key = read_config().get("api_key", "")
    HYPIXEL_API_KEY = key if isinstance(key, str) else ""



def open_api_dialog():
    def save(value):
        global HYPIXEL_API_KEY
        save_api_key(value)
        HYPIXEL_API_KEY = value
        status_var.set("本页 API Key 已保存" if value else "本页 API Key 已清除")

    api_dialog(root, HYPIXEL_API_KEY, save)


def load_cached_data():
    if not os.path.exists(DATA_CACHE_FILE):
        return []
    try:
        with open(DATA_CACHE_FILE, "r", encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, list) else []
    except Exception:
        return []


def parse_recipe_entry(value):
    if not isinstance(value, str) or ":" not in value:
        return None
    item_id, amount_text = value.rsplit(":", 1)
    item_id = item_id.strip()
    try:
        amount = float(amount_text)
    except (TypeError, ValueError):
        return None
    if not item_id or amount <= 0:
        return None
    return item_id, amount


def parse_recipe_object(recipe):
    if not isinstance(recipe, dict):
        return None
    materials = {}
    for key, value in recipe.items():
        if str(key).lower() in {"type", "count", "output", "output_count"}:
            continue
        parsed = parse_recipe_entry(value)
        if parsed:
            item_id, amount = parsed
            materials[item_id] = materials.get(item_id, 0) + amount
    if not materials:
        return None
    try:
        output_count = float(recipe.get("count", 1) or 1)
    except (TypeError, ValueError):
        output_count = 1
    if output_count <= 0:
        output_count = 1
    return {"materials": {k: v / output_count for k, v in materials.items()}, "output_count": output_count}


def get_item_recipe(item_data):
    single = parse_recipe_object(item_data.get("recipe"))
    if single:
        return single
    recipes = item_data.get("recipes", [])
    if isinstance(recipes, list):
        for recipe in recipes:
            if not isinstance(recipe, dict):
                continue
            recipe_type = str(recipe.get("type", "crafting")).lower()
            if recipe_type not in {"crafting", "craft"}:
                continue
            parsed = parse_recipe_object(recipe)
            if parsed:
                return parsed
    return None


def load_recipe_map():
    result = {}
    book_ids = {}
    for recipe_dir in RECIPE_DIRS:
        if not os.path.isdir(recipe_dir):
            continue
        for filename in os.listdir(recipe_dir):
            if not filename.lower().endswith(".json"):
                continue
            path = os.path.join(recipe_dir, filename)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    item_data = json.load(f)
                recipe = get_item_recipe(item_data)
                item_id = item_data.get("internalname") or os.path.splitext(filename)[0]
                if item_data.get("itemid") == "minecraft:enchanted_book":
                    enchantment, separator, level = str(item_id).rpartition(";")
                    if separator and enchantment and level.isdecimal():
                        book_ids[item_id] = f"ENCHANTMENT_{enchantment}_{level}"
                if recipe and item_id:
                    result[item_id] = recipe
            except (OSError, ValueError, TypeError):
                continue
    # NEU names books as CORRUPTION;1, while Bazaar uses ENCHANTMENT_CORRUPTION_1.
    normalized = {}
    for item_id, recipe in result.items():
        materials = {}
        for material_id, amount in recipe["materials"].items():
            market_id = book_ids.get(material_id, material_id)
            materials[market_id] = materials.get(market_id, 0) + amount
        normalized[book_ids.get(item_id, item_id)] = {**recipe, "materials": materials}
    return normalized


def format_quantity(value):
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def format_recipe(materials):
    return " + ".join(f"{item_id} × {format_quantity(amount)}" for item_id, amount in sorted(materials.items()))


def bazaar_material_entries(materials, market_by_id):
    """Return only materials backed by Bazaar data.

    AH fallback rows are useful for displaying an item's AH price, but they
    must not make the Bazaar material calculations unavailable.
    """
    return [
        (item_id, amount, market_by_id[item_id])
        for item_id, amount in materials.items()
        if item_id in market_by_id
        and market_by_id[item_id].get("_source", "bazaar") == "bazaar"
    ]


def aggregate_material_cost(materials, market_by_id, field):
    entries = bazaar_material_entries(materials, market_by_id)
    if not entries:
        return None
    total = 0
    for _item_id, amount, market_row in entries:
        value = market_row.get(field)
        if value is None:
            return None
        total += amount * value
    return total


def aggregate_material_metric(materials, market_by_id, field):
    total = 0
    found = False
    for _item_id, _amount, market_row in bazaar_material_entries(materials, market_by_id):
        value = market_row.get(field)
        if value is None:
            return None
        total += value
        found = True
    # AH-only and completely unavailable recipes have no Bazaar metric.
    return total if found else None


def material_craft_capacity(materials, market_by_id, field):
    """按 Bazaar 材料的最小供应比例计算完整成品数量。"""
    capacities = []
    for _item_id, amount, market_row in bazaar_material_entries(materials, market_by_id):
        if amount <= 0:
            return None
        value = market_row.get(field)
        if value is None:
            return None
        capacities.append(value / amount)
    return math.floor(min(capacities)) if capacities else None


def build_craft_rows(raw_data):
    market_by_id = {
        row.get("name"): {**row, "_source": "bazaar"}
        for row in raw_data
        if row.get("name")
    }
    recipe_ids = set(recipe_map)
    recipe_materials = {mid for recipe in recipe_map.values() for mid in recipe.get("materials", {})}
    for item_id in recipe_ids | recipe_materials:
        if item_id in market_by_id:
            continue
        auction = lookup_bin(auction_index, item_id) if USE_AH_FALLBACK else None
        if auction:
            price = auction["lowest_bin"]
            market_by_id[item_id] = {
                "name": item_id,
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
    for item_id, recipe in recipe_map.items():
        item_ah = lookup_bin(auction_index, item_id) or {}
        if REQUIRE_AH_PRICE and not item_ah.get("lowest_bin"):
            continue
        item = market_by_id.get(item_id)
        if not item:
            continue
        materials = recipe["materials"]
        mat_buy = aggregate_material_cost(materials, market_by_id, "buy")
        mat_sell = aggregate_material_cost(materials, market_by_id, "sell")

        item_buy = item.get("buy", 0) or 0
        item_sell = item.get("sell", 0) or 0
        values = {
            "name": item_id,
            "item_buy": item_buy,
            "item_sell": item_sell,
            "item_ah": item_ah.get("lowest_bin"),
            "recipe": format_recipe(materials),
            "mat_buy": mat_buy,
            "mat_sell": mat_sell,
        }
        for field in ("buyOrders", "sellOrders", "vol_buy", "vol_sell", "week_buy", "week_sell"):
            values[f"item_{field}"] = (
                item.get(field)
                if item.get("_source", "bazaar") == "bazaar"
                else None
            )
        for field in ("buyOrders", "sellOrders", "vol_buy", "vol_sell", "week_buy", "week_sell"):
            values[f"mat_{field}"] = aggregate_material_metric(materials, market_by_id, field)
        for output_field, source_field in (
            ("mat_craft_buy", "vol_buy"),
            ("mat_craft_sell", "vol_sell"),
            ("mat_craft_week_buy", "week_buy"),
            ("mat_craft_week_sell", "week_sell"),
        ):
            values[output_field] = material_craft_capacity(materials, market_by_id, source_field)

        pairs = {
            "buy_mat_buy": (item_buy, mat_buy),
            "buy_mat_sell": (item_buy, mat_sell),
            "sell_mat_buy": (item_sell, mat_buy),
            "sell_mat_sell": (item_sell, mat_sell),
        }
        for profit_field, (output_price, material_cost) in pairs.items():
            values[profit_field] = output_price - material_cost if material_cost is not None else None
            rate_field = "rate_" + profit_field
            values[rate_field] = (
                values[profit_field] / material_cost * 100
                if material_cost is not None and material_cost > 0
                else None
            )
        rows.append(values)
    return rows


def format_value(value, unit, _cid=None):
    return format_number(value, unit)


def get_visible_cols():
    return [cid for cid in col_order if col_var_map[cid].get()]


def filter_rows(rows):
    bounds = ((cid, filter_min_var_map[cid].get(), filter_max_var_map[cid].get(), unit_var_map[cid].get())
              for cid in COL_CID_LIST if COL_ISNUM_MAP[cid])
    return filter_market(rows, filter_sources, bounds, has_auction="item_ah" in COL_CID_LIST)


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
            with open(CONFIG_FILE, "r", encoding="utf-8") as file:
                value = json.load(file)
                if isinstance(value, dict):
                    cfg = value
        except Exception:
            pass
    cfg["search_win_geometry"] = geometry
    try:
        write_config(cfg)
    except Exception:
        pass


def apply_filter_sort(save_current_widths=True):
    if save_current_widths and tree.get_children():
        for cid in col_width_map:
            try:
                col_width_map[cid] = tree.column(cid, "width")
            except tk.TclError:
                pass
    candidates = view.candidates(item_data_cache, build_craft_rows, recipe_map, auction_index)
    rows = filter_rows(candidates)
    key = sort_key if sort_key in COL_CID_LIST else "sell_mat_sell"
    sort_market(rows, key, sort_reverse)
    units = {cid: var.get() or "默认" for cid, var in unit_var_map.items()}

    def display(row):
        return [format_value(row.get(cid), units[cid], cid) if COL_ISNUM_MAP[cid] else row.get(cid)
                for cid in COL_CID_LIST]

    has_market = bool(item_data_cache or (USE_AH_FALLBACK and auction_index))
    view.render(rows, len(candidates), has_market, get_visible_cols(), COL_NAME_MAP, col_width_map,
                units, key, sort_reverse, on_header_click, display)


def on_header_click(cid):
    global sort_key, sort_reverse
    if cid == sort_key:
        sort_reverse = not sort_reverse
    else:
        sort_key, sort_reverse = cid, True
    apply_filter_sort()


def normalize_button_order(value):
    order = list(value) if isinstance(value, list) else []
    order = ["bazaar" if bid == "craft" else bid for bid in order]
    order = [bid for bid in order if bid != "filter"]
    defaults = ["refresh", "refresh_bazaar", "refresh_auction", "param", "save", "load", "reset", "search", "topmost", "shortcut", "bazaar", "forge", "enchant", "api"]
    for bid in defaults:
        if bid not in order:
            if bid == "bazaar":
                shortcut_index = order.index("shortcut") + 1 if "shortcut" in order else len(order)
                order.insert(shortcut_index, bid)
            elif bid == "refresh_bazaar":
                order.insert(order.index("refresh") + 1 if "refresh" in order else len(order), bid)
            elif bid == "refresh_auction":
                order.insert(order.index("refresh_bazaar") + 1 if "refresh_bazaar" in order else len(order), bid)
            elif bid == "param":
                order.insert(order.index("refresh_auction") + 1 if "refresh_auction" in order else len(order), bid)
            elif bid == "search":
                order.insert(order.index("reset") + 1 if "reset" in order else len(order), bid)
            elif bid == "forge":
                forge_index = order.index("bazaar") + 1 if "bazaar" in order else len(order)
                order.insert(forge_index, bid)
            elif bid == "enchant":
                enchant_index = order.index("forge") + 1 if "forge" in order else len(order)
                order.insert(enchant_index, bid)
            else:
                order.append(bid)
    return order


def save_config():
    global tree_scroll_x, tree_scroll_y
    if tree.get_children():
        for cid in col_width_map:
            try:
                col_width_map[cid] = tree.column(cid, "width")
            except tk.TclError:
                pass
    tree_scroll_x, tree_scroll_y = tree.xview()[0], tree.yview()[0]
    cfg = read_config()
    cfg.update({
        "craft_window": {"w": root.winfo_width(), "h": root.winfo_height(), "x": root.winfo_x(), "y": root.winfo_y()},
        "craft_sort": {"key": sort_key, "reverse": sort_reverse},
        "craft_col_order": col_order,
        "craft_btn_order": btn_order,
        "craft_is_topmost": is_topmost,
        "craft_pw_sash_positions": pw_sash_positions,
        "craft_panel_col_widths": dict(panel_col_widths),
        "craft_panel_column_order": list(panel_column_order),
        "craft_setting_win_geometry": setting_win_geometry,
        "craft_panel_scroll": dict(panel_scroll),
        "craft_filter_sources": dict(filter_sources),
        "craft_tree_scroll_x": tree_scroll_x,
        "craft_tree_scroll_y": tree_scroll_y,
        "craft_col_widths": dict(col_width_map),
    })
    cfg["btn_order"] = btn_order
    cfg["shortcut_map"] = dict(shortcut_map)
    cfg["shortcut_global"] = dict(shortcut_global)
    cfg["shortcut_win_geometry"] = shortcut_win_geometry
    cfg["craft_columns"] = {cid: col_var_map[cid].get() for cid in COL_CID_LIST}
    cfg["craft_filter_min"] = {cid: filter_min_var_map[cid].get() for cid in COL_CID_LIST}
    cfg["craft_filter_max"] = {cid: filter_max_var_map[cid].get() for cid in COL_CID_LIST}
    cfg["craft_units"] = {cid: unit_var_map[cid].get() for cid in COL_CID_LIST}
    try:
        write_config(cfg)
        status_var.set(f"配置已保存到 {os.path.basename(CONFIG_FILE)}")
    except Exception as exc:
        status_var.set(f"配置保存失败：{exc}")


def load_config():
    global sort_key, sort_reverse, col_order, is_topmost, setting_win_geometry, pw_sash_positions, panel_col_widths, panel_column_order, filter_sources
    global panel_scroll, tree_scroll_x, tree_scroll_y, shortcut_win_geometry, search_win_geometry, btn_order
    cfg = read_config()
    window = cfg.get("craft_window")
    if isinstance(window, dict):
        try:
            root.geometry(f"{int(window['w'])}x{int(window['h'])}+{int(window['x'])}+{int(window['y'])}")
        except (KeyError, TypeError, ValueError):
            pass
    sorting = cfg.get("craft_sort", {})
    if sorting.get("key") in COL_CID_LIST:
        sort_key = sorting["key"]
    sort_reverse = bool(sorting.get("reverse", sort_reverse))
    stored_order = cfg.get("craft_col_order", col_order)
    if isinstance(stored_order, list):
        col_order[:] = [cid for cid in stored_order if cid in COL_CID_LIST]
        col_order.extend(cid for cid in COL_CID_LIST if cid not in col_order)
    btn_order[:] = normalize_button_order(cfg.get("btn_order", cfg.get("craft_btn_order", [])))
    shortcut_map.clear()
    shortcut_map.update(cfg.get("shortcut_map", {}))
    shortcut_map.setdefault("search", "CTRL+F")
    shortcut_global.clear()
    shortcut_global.update(cfg.get("shortcut_global", {}))
    shortcut_global.setdefault("search", False)
    shortcut_win_geometry = cfg.get("shortcut_win_geometry") or None
    search_win_geometry = cfg.get("search_win_geometry") or None
    for cid, width in cfg.get("craft_col_widths", {}).items():
        if cid in col_width_map and isinstance(width, (int, float)):
            col_width_map[cid] = width
    setting_win_geometry = cfg.get("craft_setting_win_geometry") or None
    pw_sash_positions = cfg.get("craft_pw_sash_positions") or None
    if isinstance(cfg.get("craft_panel_col_widths"), dict):
        for key, width in cfg["craft_panel_col_widths"].items():
            if key in panel_col_widths and isinstance(width, (int, float)):
                panel_col_widths[key] = width
    if isinstance(cfg.get("craft_panel_column_order"), list):
        panel_column_order[:] = [key for key in cfg["craft_panel_column_order"] if key in panel_col_widths]
        panel_column_order.extend(key for key in panel_col_widths if key not in panel_column_order)
    panel_scroll = cfg.get("craft_panel_scroll") or {"x": 0, "y": 0}
    tree_scroll_x = cfg.get("craft_tree_scroll_x", 0)
    tree_scroll_y = cfg.get("craft_tree_scroll_y", 0)
    columns = cfg.get("craft_columns", {})
    minimums = cfg.get("craft_filter_min", {})
    maximums = cfg.get("craft_filter_max", {})
    units = cfg.get("craft_units", {})
    stored_sources = cfg.get("craft_filter_sources", cfg.get("filter_sources", {}))
    if isinstance(stored_sources, dict):
        for source in filter_sources:
            if source in stored_sources:
                filter_sources[source] = bool(stored_sources[source])
    for cid in COL_CID_LIST:
        if cid in columns:
            col_var_map[cid].set(bool(columns[cid]))
        if cid in minimums:
            filter_min_var_map[cid].set(str(minimums[cid]))
        if cid in maximums:
            filter_max_var_map[cid].set(str(maximums[cid]))
        if units.get(cid) in UNIT_SCALE:
            unit_var_map[cid].set(units[cid])
    is_topmost = bool(cfg.get("craft_is_topmost", False))
    root.attributes("-topmost", is_topmost)
    apply_shortcuts()
    rebuild_button_bar()
    saved_x, saved_y = tree_scroll_x, tree_scroll_y

    def restore_scroll_positions():
        try:
            tree.xview_moveto(saved_x)
            tree.yview_moveto(saved_y)
        except tk.TclError:
            pass

    root.after(200, restore_scroll_positions)
    apply_filter_sort(save_current_widths=False)


def reset_all_default():
    global sort_key, sort_reverse, is_topmost, col_order, setting_win_geometry, pw_sash_positions, panel_scroll, panel_col_widths, panel_column_order, filter_sources, shortcut_win_geometry, search_win_geometry, search_query
    sort_key, sort_reverse = "sell_mat_sell", True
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
    col_order[:] = list(COL_CID_LIST)
    setting_win_geometry = None
    pw_sash_positions = None
    panel_scroll = {}
    panel_col_widths = {"check": 78, "field": 292, "min": 130, "max": 130, "unit": 100}
    panel_column_order[:] = ["check", "field", "min", "max", "unit"]
    for meta in COL_META:
        cid = meta["cid"]
        col_var_map[cid].set(True)
        filter_min_var_map[cid].set("")
        filter_max_var_map[cid].set("")
        unit_var_map[cid].set("默认")
        col_width_map[cid] = DEFAULT_WIDTHS[cid]
    root.attributes("-topmost", False)
    apply_shortcuts()
    apply_filter_sort(save_current_widths=False)
    rebuild_button_bar()
    tree.xview_moveto(0)
    tree.yview_moveto(0)
    status_var.set(f"已恢复 {PAGE_NAME} 默认设置")


def toggle_topmost():
    global is_topmost
    is_topmost = not is_topmost
    root.attributes("-topmost", is_topmost)
    view.toolbar.set_pinned(is_topmost)
    if is_topmost:
        root.lift()


def open_bazaar():
    try:
        command = [sys.executable, "--page", "bazaar"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "bazaar.py")]
        subprocess.Popen(command, cwd=APP_DIR)
        root.destroy()
    except Exception as exc:
        status_var.set(f"打开 Bazaar 失败：{exc}")


def open_forge():
    try:
        command = [sys.executable, "--page", "forge"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "forge.py")]
        subprocess.Popen(command, cwd=APP_DIR)
        root.destroy()
    except Exception as exc:
        status_var.set(f"打开 Forge 失败：{exc}")


def open_enchant():
    try:
        command = [sys.executable, "--page", "enchant"] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(SOURCE_APP_DIR, "enchant.py")]
        subprocess.Popen(command, cwd=APP_DIR)
        root.destroy()
    except Exception as exc:
        status_var.set(f"打开 Enchant 失败：{exc}")


# 顶部所有按钮都可以设置快捷键。
SHORTCUT_ELIGIBLE = [
    "refresh", "refresh_bazaar", "refresh_auction", "param", "save", "load",
    "reset", "search", "topmost", "shortcut", "bazaar", "forge", "enchant", "api",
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
    modifiers = parts[:-1]
    mod = 0x4000
    for modifier in modifiers:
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
    return {bid: _btn_defs[bid][1] for bid in SHORTCUT_ELIGIBLE}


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
    if key in MODIFIER_KEYSYMS:
        return
    if isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text)):
        return
    _held_keys.add(key)
    for _bid, (prefix, final, command) in _combo_bindings.items():
        if key == final and prefix.issubset(_held_keys):
            command()
            break


def on_combo_release(event):
    _held_keys.discard(event.keysym.upper())


def apply_shortcuts():
    global _prev_shortcut_map, _combo_listeners_bound
    commands = shortcut_commands()
    for _bid, old_value in _prev_shortcut_map.items():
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
        sequence = shortcut_to_tk(value)
        command = commands[bid]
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


def move_button(delta):
    bid = button_menu_bid[0]
    if bid not in btn_order:
        return
    index = btn_order.index(bid)
    target = index + delta
    if 0 <= target < len(btn_order):
        btn_order[index], btn_order[target] = btn_order[target], btn_order[index]
        rebuild_button_bar()


button_menu_bid = [None]


def on_button_right_click(event, bid):
    button_menu_bid[0] = bid
    button_right_menu.tk_popup(event.x_root, event.y_root)


def rebuild_button_bar():
    view.toolbar.rebuild(btn_order, _btn_defs, on_button_right_click, is_topmost)


# 主表格表头右键列重排，与参数面板共用 col_order。
craft_header_menu_cid = [None]


def craft_move_col(delta):
    cid = craft_header_menu_cid[0]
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
    visible = get_visible_cols()
    if "name" not in visible:
        return
    item_id = str(tree.set(row, "name")).replace("_", " ")
    tree.selection_set(row)
    root.clipboard_clear()
    root.clipboard_append(item_id)
    status_var.set(f"已复制物品名称：{item_id}")


def craft_show_right_menu(event):
    if tree.identify_region(event.x, event.y) == "heading":
        column = tree.identify_column(event.x)
        index = int(column[1:]) - 1
        visible = get_visible_cols()
        if 0 <= index < len(visible):
            craft_header_menu_cid[0] = visible[index]
            header_right_menu.tk_popup(event.x_root, event.y_root)
        return
    copy_item_id(event.y)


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
        root, view.page, names=COL_NAME_MAP, numeric=COL_ISNUM_MAP,
        order=col_order, columns=panel_column_order, widths=panel_col_widths,
        fields={"check": col_var_map, "min": filter_min_var_map, "max": filter_max_var_map,
                "unit": unit_var_map},
        sources=filter_sources, scales=UNIT_SCALE, geometry=setting_win_geometry,
        scroll=panel_scroll, refresh=apply_filter_sort,
        on_close=closed,
    )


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
    if source in {"auction", "all"} and USE_AH_FALLBACK:
        auction_index = _load_cached_auction_index()
    apply_filter_sort()


def refresh_bazaar_data():
    view.refresh_market("bazaar")


def refresh_auction_data():
    view.refresh_market("auction")


def refresh_table():
    view.refresh_market("all")


def init_ui():
    global root, tree, view, status_var, button_right_menu, header_right_menu
    root = tk.Tk()
    root.title(f"SkyBlock {PAGE_NAME} 主界面")
    default_geometry(root, 1600, 800)
    for meta in COL_META:
        cid = meta["cid"]
        col_var_map[cid] = tk.BooleanVar(value=True)
        filter_min_var_map[cid] = tk.StringVar(value="")
        filter_max_var_map[cid] = tk.StringVar(value="")
        unit_var_map[cid] = tk.StringVar(value="默认")

    _btn_defs.update({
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
        "forge": ("Forge", open_forge),
        "enchant": ("Enchant", open_enchant),
        "api": ("输入api（可选）", open_api_dialog),
    })
    button_right_menu = tk.Menu(root, tearoff=0)
    button_right_menu.add_command(label="← 左移此按钮", command=lambda: move_button(-1))
    button_right_menu.add_command(label="→ 右移此按钮", command=lambda: move_button(1))
    status_var = tk.StringVar(value="正在加载配方和缓存")
    view = MarketView(root, PAGE_NAME, COL_CID_LIST, status_var, refresh_table, open_param_panel)
    tree = view.tree
    view.fit_defaults(DEFAULT_WIDTHS, COL_NAME_MAP)
    col_width_map.update(DEFAULT_WIDTHS)
    rebuild_button_bar()
    header_right_menu = tk.Menu(root, tearoff=0)
    header_right_menu.add_command(label="← 左移此列", command=lambda: craft_move_col(-1))
    header_right_menu.add_command(label="→ 右移此列", command=lambda: craft_move_col(1))
    tree.bind("<Button-3>", craft_show_right_menu)


def run_self_test():
    global recipe_map
    recipe_map = load_recipe_map()
    data = load_cached_data()
    rows = build_craft_rows(data)
    sample = next((row for row in rows if row["name"] == "ENCHANTED_SEEDS"), None)
    print(f"recipes={len(recipe_map)} craft_rows={len(rows)}")
    print(json.dumps(sample, ensure_ascii=False, indent=2) if sample else "ENCHANTED_SEEDS not found")


def main():
    global auction_index, recipe_map, item_data_cache, btn_order
    ensure_data_dir()
    recipe_map = load_recipe_map()
    item_data_cache = load_cached_data()
    auction_index = _load_cached_auction_index() if USE_AH_FALLBACK else {}
    btn_order[:] = normalize_button_order([])
    init_ui()
    load_api_key()
    load_config()
    view.show_loaded(item_data_cache, len(recipe_map), auction_index)
    view.watch_market(load_market_result)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()


_btn_defs = {}

if __name__ == "__main__":
    if "--self-test" in sys.argv:
        run_self_test()
    else:
        main()
