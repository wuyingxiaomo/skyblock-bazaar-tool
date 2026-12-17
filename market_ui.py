"""Shared Tk presentation for the four market views. No market or config writes."""

import os
import time
import tkinter as tk
from tkinter import font, ttk

from market_service import is_refreshing, read_status, request_refresh
from runtime_paths import DATA_DIR, resource_path

NAVY = "#14263f"
INK = "#1b314d"
MUTED = "#536b84"
LINE = "#dce5ef"
CANVAS = "#f2f6fb"
BLUE = "#205ecb"
WHITE = "#ffffff"
PAGE_NAMES = {"Bazaar": "市场行情", "Craft": "合成收益", "Forge": "锻造收益", "Enchant": "附魔升级"}


def style_app(root):
    if root.tk.call("tk", "windowingsystem") == "win32":
        try:
            root.iconbitmap(default=resource_path("bazaar.ico"))
        except tk.TclError:
            pass  # A missing optional icon should not prevent the UI from opening.
    style = ttk.Style(root)
    style.theme_use("clam")
    family = font.nametofont("TkDefaultFont").actual("family")
    normal = (family, 10)
    bold = (family, 10, "bold")
    root.configure(bg=CANVAS)
    root.option_add("*Toplevel.background", WHITE)
    for kind in ("Frame", "Label", "Checkbutton", "Radiobutton"):
        root.option_add(f"*{kind}.background", WHITE)
    style.configure(".", background=WHITE, foreground=INK, font=normal)
    style.configure("TEntry", padding=4, bordercolor=LINE, lightcolor=WHITE, darkcolor=WHITE)
    style.configure("Invalid.TEntry", fieldbackground="#fff0ed", foreground="#9e281b")
    style.map("Invalid.TEntry", bordercolor=[("!disabled", "#df6456")])
    style.configure("TCombobox", padding=3, bordercolor=LINE, arrowsize=13)
    style.map("TCombobox", fieldbackground=[("readonly", WHITE)], foreground=[("readonly", INK)])
    for key in ("TCombobox", "TEntry"):
        style.map(key, bordercolor=[("focus", BLUE)])
    for key in ("TCheckbutton", "TRadiobutton"):
        style.map(key, background=[("active", CANVAS)])
    style.configure("TScrollbar", gripcount=0, arrowsize=13, background="#c4d2e2",
                    troughcolor=CANVAS, borderwidth=0, arrowcolor=MUTED,
                    bordercolor=CANVAS, darkcolor=CANVAS, lightcolor=CANVAS)
    style.map("TScrollbar", background=[("pressed", MUTED), ("active", "#9baec6")])
    style.configure("TButton", padding=(10, 6), anchor="center", relief="flat", borderwidth=0)
    for name, bg, fg, hover, pressed in (
        ("TButton", "#edf2f8", INK, "#dce6f3", "#cbd9eb"),
        ("Primary.TButton", BLUE, WHITE, "#194fae", "#143e8a"),
        ("Tool.TButton", WHITE, INK, "#e9eff9", "#d9e5f8"),
        ("Page.TButton", "#e6efff", "#184d9b", "#d2e4ff", "#c1d8ff"),
        ("Pinned.TButton", "#d8f5ee", "#096755", "#c5efe6", "#abe9da"),
    ):
        style.configure(name, foreground=fg, background=bg, focusthickness=1, focuscolor=fg)
        style.map(name, background=[("disabled", "#e8eef5"), ("pressed", pressed), ("active", hover)],
                  foreground=[("disabled", MUTED)])
    style.configure("Market.Treeview", background=WHITE, fieldbackground=WHITE, borderwidth=0,
                    font=normal, rowheight=font.Font(root, font=normal).metrics("linespace") + 11)
    style.map("Market.Treeview", background=[("selected", "#d0e4ff")],
              foreground=[("selected", "#0b3f84")])
    style.configure("Market.Treeview.Heading", font=bold, foreground="#354e6a",
                    padding=(5, 8), relief="flat", background="#eaf0f8",
                    bordercolor=LINE, lightcolor="#eaf0f8", darkcolor=LINE)
    style.map("Market.Treeview.Heading", background=[("active", "#d8e6fc"), ("pressed", "#c4daf7")])
    return family


def default_geometry(root, width, height):
    if root.state() == "zoomed":
        root.state("normal")
    width = min(width, root.winfo_screenwidth() - 48)
    height = min(height, root.winfo_screenheight() - 100)
    root.geometry(f"{width}x{height}")


class WindowPlacement:
    """Keep the restore rectangle separate from Windows' maximized frame."""

    def __init__(self, window):
        self.window = window
        self.normal = None
        window.bind("<Configure>", self._remember, add="+")

    def _remember(self, event=None):
        win = self.window
        if event is not None and event.widget is not win:
            return
        if win.state() == "normal" and win.winfo_width() > 1:
            self.normal = {"w": win.winfo_width(), "h": win.winfo_height(),
                           "x": win.winfo_x(), "y": win.winfo_y()}

    def snapshot(self):
        self.window.update_idletasks()
        self._remember()
        return dict(self.normal or {}, zoomed=self.window.state() == "zoomed")

    def restore(self, saved):
        if not saved:
            return
        win = self.window
        try:
            if isinstance(saved, str):  # Older parameter panels stored Tk geometry strings.
                win.geometry(saved)
                return
            rect = {key: int(saved[key]) for key in ("w", "h", "x", "y")}
            if rect["w"] < 1 or rect["h"] < 1:
                return
            if win.state() == "zoomed":
                win.state("normal")
            win.geometry("{w}x{h}+{x}+{y}".format(**rect))
            self.normal = rect
            if saved.get("zoomed"):
                # Apply the normal size first so Windows' Restore button still works.
                win.update_idletasks()
                win.state("zoomed")
        except (KeyError, ValueError, TypeError, OverflowError, tk.TclError):
            return  # Invalid placement must not prevent loading filters and columns.


def brand_mark(parent):
    try:
        logo = tk.PhotoImage(master=parent, file=resource_path("bazaar.png"))
    except tk.TclError:
        return cube(parent)
    mark = tk.Label(parent, image=logo, bg=NAVY, bd=0, padx=0, pady=0)
    mark.image = logo
    return mark


def cube(parent):
    mark = tk.Canvas(parent, width=32, height=32, bg=NAVY, highlightthickness=0)
    mark.create_polygon(2, 8, 16, 1, 30, 8, 16, 15, fill="#84e6da")
    mark.create_polygon(2, 10, 15, 17, 15, 31, 2, 24, fill="#54baff")
    mark.create_polygon(17, 17, 30, 10, 30, 24, 17, 31, fill="#497bea")
    return mark


class Toolbar(tk.Frame):
    """Flow buttons in saved order. Break between related groups when possible."""

    GROUPS = ({"refresh", "refresh_bazaar", "refresh_auction"}, {"param", "save", "load", "reset"},
              {"search", "update_recipes"}, {"topmost", "shortcut"}, {"bazaar", "craft", "forge", "enchant"})
    SHORT = {"refresh_bazaar": "刷新 BZ", "refresh_auction": "刷新 AH", "save": "保存设置",
             "load": "加载设置", "reset": "重置默认", "api": "API（可选）"}

    def __init__(self, root):
        super().__init__(root, bg=WHITE, height=48)
        self.pack(fill="x")
        self.items = {}
        self.busy = False
        self.bind("<Configure>", self.layout)

    def rebuild(self, order, definitions, right_click, pinned):
        for widget in self.winfo_children():
            widget.destroy()
        self.items.clear()
        for key in order:
            if key not in definitions or key in self.items:
                continue
            title, command = definitions[key]
            style = "Tool.TButton"
            if key == "refresh":
                style = "Primary.TButton"
            elif key in self.GROUPS[-1]:
                style = "Page.TButton"
            btn = ttk.Button(self, text=self.SHORT.get(key, title), command=command, width=0,
                             style=style, cursor="hand2", padding=(9, 6))
            btn.bind("<Button-3>", lambda e, k=key: right_click(e, k))
            self.items[key] = btn
        self.set_pinned(pinned)
        self.set_busy(self.busy)
        self.layout()

    def set_busy(self, busy):
        self.busy = busy
        for key in self.GROUPS[0]:
            if key in self.items:
                self.items[key].state(["disabled" if busy else "!disabled"])

    def set_pinned(self, pinned):
        self.items["topmost"].configure(text="取消置顶" if pinned else "窗口置顶",
                                        style="Pinned.TButton" if pinned else "Tool.TButton")

    def layout(self, event=None):
        if not self.items:
            return
        limit = max(300, self.winfo_width() - 12)
        x, y = 12, 8
        height = max(b.winfo_reqheight() for b in self.items.values())
        groups = []
        for key, btn in self.items.items():
            group = next((g for g in self.GROUPS if key in g), None)
            if not groups or group != groups[-1][0]:
                groups.append((group, []))
            groups[-1][1].append(btn)
        for _, buttons in groups:
            width = sum(b.winfo_reqwidth() + 3 for b in buttons) - 3
            if x > 12 and x + 7 + width > limit and width <= limit - 12:
                x, y = 12, y + height + 4
            elif x > 12:
                x += 7
            for btn in buttons:
                w = btn.winfo_reqwidth()
                if x > 12 and x + w > limit:
                    x, y = 12, y + height + 4
                btn.place(x=x, y=y, width=w, height=height)
                x += w + 3
        if self.winfo_reqheight() != y + height + 8:
            self.configure(height=y + height + 8)



class MarketView:
    def __init__(self, root, page, columns, status, refresh, settings):
        family = style_app(root)
        self.placement = WindowPlacement(root)
        root.minsize(540, 430)
        self.page = page
        self.status = status
        self.refresh_job = None
        self.refresh = refresh
        self.settings = settings
        head = tk.Frame(root, bg=NAVY, padx=16, pady=10)
        head.pack(fill="x")
        brand_mark(head).pack(side="left", padx=(0, 10))
        tk.Label(head, text="SkyBlock", font=("Segoe UI", 15, "bold"),
                 fg=WHITE, bg=NAVY).pack(side="left")
        tk.Frame(head, width=1, bg="#456080").pack(side="left", fill="y", padx=14, pady=5)
        tk.Label(head, text=page, font=("Segoe UI", 14, "bold"),
                 fg="#9ed6ff", bg=NAVY).pack(side="left")
        tk.Label(head, text=PAGE_NAMES[page], font=(family, 10),
                 fg="#c7d5e8", bg=NAVY).pack(side="left", padx=(7, 0))
        self.stamp = tk.Label(head, bg=NAVY, fg="#c7d5e8", anchor="e", font=(family, 9))
        self.stamp.pack(side="right", fill="x", expand=True)
        head.bind("<Configure>", lambda e: self.stamp.configure(
            text=self.compact_stamp if e.width < 700 else self.full_stamp))
        self.cache_times()
        self.toolbar = Toolbar(root)
        tk.Frame(root, height=1, bg=LINE).pack(fill="x")
        footer = tk.Frame(root, bg=CANVAS, padx=15, pady=7)
        footer.pack(side="bottom", fill="x")
        self.count = tk.Label(footer, bg=CANVAS, fg=INK, font=(family, 9, "bold"))
        self.count.pack(side="right", padx=(10, 0))
        self.message = tk.Label(footer, textvariable=status, anchor="w", bg=CANVAS,
                                fg=MUTED, font=(family, 9), width=1)
        self.message.pack(side="left", fill="x", expand=True)
        self.message.bind("<Configure>", lambda e: self.message.configure(wraplength=max(100, e.width - 6)))
        box = tk.Frame(root, bg=LINE, padx=1, pady=1)
        box.pack(fill="both", expand=True, padx=12, pady=(10, 0))
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        tree = self.tree = ttk.Treeview(box, columns=columns, show="headings",
                                        style="Market.Treeview")
        tree.grid(row=0, column=0, sticky="nsew")
        self.columns = columns
        self._inputs = ()
        self._records = []
        self._row_items = {}
        self._displayed = []
        self._units = {}
        self._restore_key = None
        for orient, row, col, view in (("vertical", 0, 1, tree.yview), ("horizontal", 1, 0, tree.xview)):
            bar = ttk.Scrollbar(box, orient=orient, command=view)
            bar.grid(row=row, column=col, sticky="nsew")
            tree.configure(**{("x" if row else "y") + "scrollcommand": bar.set})
        tree.tag_configure("stripe", background="#f5f8fc")
        tree.bind("<Shift-MouseWheel>", self.scroll_across)
        self.cell_font = font.Font(root, font=(family, 10))
        self.title_font = font.Font(root, font=(family, 10, "bold"))
        self.tip = None
        self.pending_tip = None
        tree.bind("<Motion>", self.hover)
        for event in ("<Leave>", "<ButtonPress>", "<MouseWheel>", "<Configure>", "<KeyPress>"):
            tree.bind(event, self.hide_tip, add="+")

        self.empty = tk.Frame(tree, bg=WHITE)
        artwork = tk.Canvas(self.empty, width=94, height=56, bg=WHITE, highlightthickness=0)
        artwork.pack()
        for x, h in ((8, 13), (27, 25), (46, 19), (65, 36)):
            artwork.create_rectangle(x, 47-h, x+13, 47, fill="#dceaff", outline="")
        artwork.create_line(8, 27, 33, 11, 51, 19, 80, 2, fill=BLUE, width=3, arrow="last")
        tree.bind("<Configure>", lambda e: artwork.pack_forget() if e.height < 220
                  else artwork.pack(before=self.empty_title), add="+")
        self.empty_title = tk.Label(self.empty, fg=INK, font=(family, 13, "bold"))
        self.empty_title.pack(pady=(6, 2))
        self.empty_hint = tk.Label(self.empty, fg=MUTED, font=(family, 10))
        self.empty_hint.pack()
        self.empty_button = ttk.Button(self.empty, style="Primary.TButton", cursor="hand2")
        self.empty_button.pack(pady=(14, 0))

    def candidates(self, market, builder=None, *dependencies):
        """Rebuild only when a page replaces a market snapshot or recipe map."""
        inputs = (market, *dependencies)
        if len(inputs) != len(self._inputs) or any(a is not b for a, b in zip(inputs, self._inputs)):
            self._records = builder(market) if builder else market
            self._inputs = inputs
            self._clear_rows()
        return self._records

    def _clear_rows(self):
        if self._row_items:
            selected = self.tree.selection()
            if selected:
                self._restore_key = self._item_key(selected[0])
            self.tree.delete(*self._row_items.values())
        self._row_items.clear()
        self._displayed = []

    def _item_key(self, item):
        return tuple(self.tree.set(item, key) for key in ("name", "level", "recipe") if key in self.columns)

    def _show_rows(self, rows, units, format_row):
        tree = self.tree
        if self._units != units:
            self._units = dict(units)
            self._clear_rows()
        if rows == self._displayed:
            return
        items = []
        old_stripes = {id(row): i % 2 for i, row in enumerate(self._displayed)}
        for i, row in enumerate(rows):
            key = id(row)
            tags = ("stripe",) if i % 2 else ()
            if key not in self._row_items:
                self._row_items[key] = tree.insert("", "end", values=format_row(row), tags=tags)
            elif old_stripes.get(key) != i % 2:
                tree.item(self._row_items[key], tags=tags)
            items.append(self._row_items[key])
        # Detach filtered items. Reuse them when filters are relaxed or cancelled.
        tree.set_children("", *items)
        if self._restore_key:
            for i, row in enumerate(rows):
                if row["name"] == self._restore_key[0] and self._item_key(items[i]) == self._restore_key:
                    tree.selection_set(items[i])
                    tree.focus(items[i])
                    break
            self._restore_key = None
        self._displayed = rows

    def fit_defaults(self, widths, names):
        for cid in self.columns:
            label_width = self.title_font.measure(names[cid] + " ↓") + 18
            widths[cid] = max(widths[cid], label_width)

    def capture_widths(self, widths):
        # Columns remain adjustable when filtering hides all rows.
        for cid in self.columns:
            widths[cid] = self.tree.column(cid, "width")

    def restore_scroll(self, config, prefix=""):
        try:
            x = float(config.get(prefix + "tree_scroll_x", 0))
            y = float(config.get(prefix + "tree_scroll_y", 0))
        except (TypeError, ValueError):
            return
        # Wait for the actual rows and the resized viewport, not a fixed timer.
        def apply():
            self.tree.update_idletasks()
            self.tree.xview_moveto(x)
            self.tree.yview_moveto(y)

        if self.tree.winfo_ismapped():
            self.tree.after_idle(apply)
        else:
            # At startup the first idle callback can still see a 1x1 tree.
            def on_map(event):
                self.tree.unbind("<Map>", binding)
                self.tree.after_idle(apply)

            binding = self.tree.bind("<Map>", on_map, add="+")

    def search(self, initial, geometry, closed):
        tree = self.tree
        root = tree.winfo_toplevel()
        dialog = tk.Toplevel(root)
        dialog.title("查找物品 ID")
        dialog.resizable(False, False)
        dialog.transient(root)
        box = ttk.Frame(dialog, padding=(18, 15))
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="查找物品 ID", foreground=INK).pack(anchor="w")
        entry = ttk.Entry(box, width=42)
        entry.pack(fill="x", pady=(6, 12))
        entry.insert(0, initial)
        direction = tk.IntVar(dialog, value=1)
        cycle = tk.BooleanVar(dialog, value=True)
        options = ttk.Frame(box)
        options.pack(fill="x")
        for label, step in (("向上", -1), ("向下", 1)):
            ttk.Radiobutton(options, text=label, value=step, variable=direction).pack(side="left", padx=(0, 14))
        ttk.Checkbutton(options, text="循环查找", variable=cycle).pack(side="right")
        message = ttk.Label(box, text="可输入部分名称，空格和下划线均可。", foreground=MUTED, width=1)
        message.pack(fill="x", pady=(12, 10))

        def find_next(event=None):
            term = "_".join(entry.get().upper().split())
            if not term or not self._displayed:
                message.configure(text="请输入物品 ID" if not term else "当前没有可查找的数据", foreground=MUTED)
                return "break"
            matches = [i for i, row in enumerate(self._displayed)
                       if term in row["name"].upper().replace(" ", "_")]
            if not matches:
                message.configure(text="当前列表中没有匹配的物品", foreground=MUTED)
                return "break"
            step = direction.get()
            selected = tree.selection()
            index = tree.index(selected[0]) if selected else (-1 if step == 1 else len(self._displayed))
            positions = range(len(matches)) if step == 1 else reversed(range(len(matches)))
            found = next((i for i in positions if (matches[i] - index) * step > 0), None)
            if found is None:
                if not cycle.get():
                    end = "末尾" if step == 1 else "开头"
                    message.configure(text=f"已到列表{end}，共 {len(matches)} 条匹配结果", foreground=MUTED)
                    return "break"
                found = 0 if step == 1 else len(matches) - 1
            row = self._displayed[matches[found]]
            item = self._row_items[id(row)]
            tree.selection_set(item)
            tree.focus(item)
            tree.see(item)
            detail = row["name"]
            if "level" in row:
                detail = f"等级 {tree.set(item, 'level')}    材料 {row['recipe']}"
            message.configure(text=f"{found + 1} / {len(matches)}   ·   {detail}", foreground=BLUE)
            return "break"

        def close(event=None):
            closed(entry.get(), dialog.geometry())
            dialog.destroy()

        actions = ttk.Frame(box)
        actions.pack(fill="x")
        ttk.Button(actions, text="查找下一个", command=find_next, style="Primary.TButton").pack(side="right")
        ttk.Button(actions, text="关闭", command=close).pack(side="right", padx=8)
        dialog.bind("<Escape>", close)
        dialog.bind("<Return>", find_next)
        dialog.bind("<F3>", find_next)
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.update_idletasks()
        dialog.minsize(max(420, dialog.winfo_reqwidth()), dialog.winfo_reqheight())
        if geometry:
            try:
                dialog.geometry(geometry)
            except tk.TclError:
                geometry = None
        if not geometry:
            x = root.winfo_rootx() + (root.winfo_width() - dialog.winfo_reqwidth()) // 2
            y = root.winfo_rooty() + min(130, root.winfo_height() // 4)
            dialog.geometry(f"+{max(0, x)}+{max(0, y)}")
        dialog.update_idletasks()
        dialog.grab_set()
        entry.focus_set()
        entry.select_range(0, "end")

    def show_loaded(self, market, recipes=None, auction=None):
        if not market and not auction:
            self.status.set("尚无本地行情，请先刷新数据。")
            return
        parts = []
        if market:
            parts.append(f"BZ {len(market):,} 个物品")
        if auction:
            parts.append("AH 一口价")
        if recipes is not None:
            parts.append(f"{self.page} {recipes:,} 个配方物品")
        self.status.set("已加载 " + "  ·  ".join(parts))

    def watch_market(self, reload_data):
        self.reload_data = reload_data
        status = read_status()
        if is_refreshing(status):
            self._poll_market(status)

    def refresh_market(self, source):
        if self.refresh_job is not None:
            return
        try:
            status = request_refresh(source)
        except OSError as exc:
            self.status.set(f"无法启动刷新：{exc}")
            return
        if not status:
            self.status.set("无法启动刷新，请检查配置目录的写入权限。")
            return
        self._poll_market(status)

    def _poll_market(self, status=None):
        self.refresh_job = None
        if status is None:
            status = read_status()
        busy = is_refreshing(status)
        self.toolbar.set_busy(busy)
        self.empty_button.state(["disabled" if busy and self.empty_button.cget("text") == "刷新全部数据"
                                 else "!disabled"])
        if busy:
            self.status.set(status.get("message") or "正在启动后台刷新…")
            self.refresh_job = self.tree.after(500, self._poll_market)
            return
        self.reload_data(status.get("source", "all"))
        self.cache_times()
        if status.get("state") in {"done", "error"}:
            self.status.set(status.get("message") or "刷新完成")
        else:
            self.status.set("后台刷新已中断，请重新刷新。")

    def cache_times(self):
        stamps = []
        for label, filename in (("BZ", "bazaar_data.json"), ("AH", "auction_data.json")):
            try:
                modified = os.path.getmtime(os.path.join(DATA_DIR, filename))
                stamp = time.strftime("%m/%d %H:%M", time.localtime(modified))
            except OSError:
                stamp = "暂无缓存"
            stamps.append(f"{label}  {stamp}")
        self.full_stamp = "本地缓存    " + "     |     ".join(stamps)
        self.compact_stamp = "   ".join(s.split("  ")[0] + " " + s.split()[-1] for s in stamps)
        self.stamp.configure(text=self.compact_stamp if self.stamp.master.winfo_width() < 700 else self.full_stamp)

    def scroll_across(self, event):
        self.hide_tip()
        self.tree.xview_scroll(-6 if event.delta > 0 else 6, "units")
        return "break"

    def hide_tip(self, event=None):
        if self.pending_tip:
            self.tree.after_cancel(self.pending_tip)
            self.pending_tip = None
        if self.tip:
            self.tip.destroy()
            self.tip = None

    def hover(self, event):
        self.hide_tip()
        if not event.state & 0x100:
            self.pending_tip = self.tree.after(420, self.show_tip, event)

    def heading_help(self, cid):
        if cid == "pct":
            return "单件差价 ÷ 收购价 × 100%，未扣税费。"
        if cid == "margin":
            return "出售价 − 收购价，未扣税费。"
        if cid == "duration":
            return "配方的锻造时长。参数面板中按秒筛选。"
        if cid == "item_ah":
            return "当前拍卖中最低的一口价，不是历史成交价。"
        if cid in ("mat_buy", "mat_sell"):
            if self.page == "Enchant":
                return "该行的材料等级对应的单价 × 所需附魔书数量。"
            return "按配方用量合计，仅计入 Bazaar 材料；不含 AH 材料及金币费用。"
        if cid.startswith("mat_craft_"):
            return "逐项用材料数量除以配方用量，取最小值并向下取整。"
        if "_mat_" in cid:
            item = "收购价" if "buy_mat_" in cid else "出售价"
            cost = "材料收购价" if cid.endswith("_buy") else "材料出售价"
            formula = f"成品{item} − {cost}"
            if cid.startswith("rate_"):
                formula = f"（{formula}）÷ {cost} × 100%"
            if cid.startswith("hour_"):
                formula = f"（{formula}）÷ 锻造时长（小时）"
            note = "未扣税费。" if self.page == "Enchant" else "仅计入 Bazaar 材料成本，未扣税费。"
            return f"{formula}\n{note}"
        return ""

    def show_tip(self, event):
        self.pending_tip = None
        tree = self.tree
        col = tree.identify_column(event.x)
        region = tree.identify_region(event.x, event.y)
        if not col or region not in ("heading", "cell"):
            return
        if region == "heading":
            text = tree.heading(col, "text")
            face = self.title_font
        else:
            item = tree.identify_row(event.y)
            if not item:
                return
            text = tree.set(item, col)
            face = self.cell_font
        help_text = self.heading_help(tree.column(col, "id")) if region == "heading" else ""
        if help_text:
            text = f"{text}\n{help_text}"
        elif face.measure(text) + 16 <= tree.column(col, "width"):
            return
        self.tip = tip = tk.Toplevel(tree)
        tip.wm_overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(tip, text=text, bg=NAVY, fg=WHITE, padx=9, pady=6,
                 wraplength=540, justify="left").pack()
        tip.update_idletasks()
        x = min(event.x_root + 10, tree.winfo_screenwidth() - tip.winfo_reqwidth() - 8)
        y = event.y_root + 20
        if y + tip.winfo_reqheight() > tree.winfo_screenheight() - 40:
            y = event.y_root - tip.winfo_reqheight() - 8
        tip.geometry(f"+{max(0, x)}+{max(0, y)}")

    def render(self, rows, total, has_market, visible, names, widths, units, sort_key,
               reverse, on_sort, format_row):
        """Keep the logical column order stable even when columns are hidden or moved."""
        self.hide_tip()
        tree = self.tree
        tree["displaycolumns"] = visible
        for cid in self.columns:
            anchor = "w" if cid in ("name", "recipe") else "center" if cid == "level" else "e"
            heading = names[cid]
            unit = units.get(cid)
            if unit and unit != "默认" and cid not in ("level", "duration"):
                heading += f" ({unit})"
            if cid == sort_key:
                heading += " ↓" if reverse else " ↑"
            tree.heading(cid, text=heading, anchor=anchor, command=lambda c=cid: on_sort(c))
            tree.column(cid, width=widths[cid], anchor=anchor, stretch=False, minwidth=50)
        self._show_rows(rows, units, format_row)
        self.count.configure(text=f"显示 {len(rows):,} / {total:,} 条    ·    {len(visible)} 列")
        if rows and visible:
            self.empty.place_forget()
            return
        if not visible:
            title, hint = "所有列已隐藏", "请在参数设置面板中勾选要显示的字段。"
        elif not has_market:
            title = "暂无市场数据"
            hint = ("点击「刷新 BZ」即可加载本页数据。" if self.page in ("Bazaar", "Enchant")
                    else "刷新 Bazaar 和 Auction House，查看配方收益。")
        elif not total:
            title, hint = "暂无匹配的配方", "请检查配方文件，或刷新市场数据后重试。"
        else:
            title, hint = "没有符合条件的结果", "请检查筛选范围和数据源。"
        configure = not visible or total > 0
        self.empty_title.config(text=title)
        self.empty_hint.config(text=hint)
        self.empty_button.config(text="参数设置面板" if configure else "刷新全部数据",
                                 command=self.settings if configure else self.refresh)
        self.empty.place(relx=.5, rely=.5, y=12, anchor="center")
