"""One filter editor for Bazaar, Craft, Forge and Enchant."""

import tkinter as tk
from tkinter import ttk

from market_fields import parse_limit
from market_ui import BLUE, CANVAS, INK, LINE, MUTED, WHITE, WindowPlacement, default_geometry


HEADINGS = {"check": "显示", "field": "字段", "min": "最低值", "max": "最高值", "unit": "单位"}


class FilterPanel(tk.Toplevel):
    def __init__(self, root, page, *, names, numeric, order, columns, widths, fields,
                 sources, scales, geometry, scroll, refresh, on_close):
        super().__init__(root)
        self.title(f"{page} 参数设置面板")
        self.transient(root)
        self.minsize(490, 340)
        self.order, self.columns, self.widths = order, columns, widths
        self.refresh, self.on_close = refresh, on_close
        self.original = list(order), list(columns), dict(widths)
        self.pending = None
        self.bounds = {}
        self.names = names
        self.clearing = False
        self.traces = []
        self.menu = tk.Menu(self, tearoff=False)
        self.changed = False
        self.headers = {}
        self.cells = {}
        self.drag = None
        self.scroll = scroll
        self.resizable(True, True)
        self.placement = WindowPlacement(self)
        default_geometry(self, sum(widths.values()) + 50, min(730, 175 + 38 * len(order)))
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", self.cancel)

        notice = tk.Frame(self, bg=CANVAS, padx=14, pady=10)
        notice.pack(fill="x")
        tk.Label(notice, text="实时预览", foreground=BLUE, bg=CANVAS).pack(side="left")
        self.hint = tk.Label(notice, fg=MUTED, bg=CANVAS, anchor="w", justify="left", width=1)
        self.hint.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self.hint.bind("<Configure>", lambda e: self.hint.config(wraplength=max(180, e.width - 4)))
        footer = tk.Frame(self, padx=12, pady=10)
        footer.pack(side="bottom", fill="x")
        self.apply_button = ttk.Button(footer, text="应用筛选并关闭", style="Primary.TButton",
                                       command=self.accept)
        self.apply_button.pack(side="right")
        self.clear_button = ttk.Button(footer, text="清空范围", command=self.clear_bounds, width=0)
        self.clear_button.pack(side="left")
        ttk.Button(footer, text="仅关闭", command=self.cancel).pack(side="right", padx=8)
        tk.Frame(self, height=1, bg=LINE).pack(side="bottom", fill="x")
        tk.Label(self, text="数值可带 k、m、b 后缀；不带后缀时按所选单位计算。", fg=MUTED,
                 anchor="w").pack(side="bottom", fill="x", padx=14, pady=(0, 6))
        source_bar = tk.Frame(self, padx=14, pady=8)
        source_bar.pack(side="bottom", fill="x")
        tk.Label(source_bar, text="筛选数据源", fg=MUTED).pack(side="left", padx=(0, 10))
        self.sources = {}
        for key, label in (("bazaar", "Bazaar"), ("auction", "Auction House")):
            var = self.variable(sources, key, boolean=True)
            self.sources[key] = var
            ttk.Checkbutton(source_bar, text=label, variable=var).pack(side="left", padx=(0, 16))
        if "item_ah" not in names:
            tk.Label(source_bar, text="本页仅支持 Bazaar", fg=MUTED).pack(side="left")

        body = tk.Frame(self)
        body.pack(fill="both", expand=True, padx=14, pady=(10, 0))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(1, weight=1)
        self.head = tk.Canvas(body, height=34, highlightthickness=0, bg="#c5d4e6")
        self.body = tk.Canvas(body, highlightthickness=0, bg=WHITE, yscrollincrement=18)
        self.head.grid(row=0, column=0, sticky="ew")
        self.body.grid(row=1, column=0, sticky="nsew")
        self.scroll_x = ttk.Scrollbar(body, orient="horizontal", command=self.body.xview)
        self.scroll_x.grid(row=2, column=0, sticky="ew")
        scroll_y = ttk.Scrollbar(body, orient="vertical", command=self.body.yview)
        scroll_y.grid(row=1, column=1, sticky="ns")
        self.body.configure(xscrollcommand=self.sync_header, yscrollcommand=scroll_y.set)
        self.bind("<MouseWheel>", self.wheel)
        self.bind("<Shift-MouseWheel>", self.wheel)
        self.inner = tk.Frame(self.body)
        self.body.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self.track_size)

        for key in columns:
            label = tk.Label(self.head, text=HEADINGS[key], cursor="sb_h_double_arrow",
                             bg="#eaf0f8", fg=INK, padx=8, anchor="w")
            self.headers[key] = self.head.create_window(0, 0, anchor="nw", height=34, window=label)
            label.bind("<ButtonPress-1>", lambda e, k=key: self.start_drag(e, k))
            label.bind("<B1-Motion>", self.drag_column)
            label.bind("<Button-3>", lambda e, k=key: self.move_menu(e, k, self.columns))
        for cid in order:
            self.cells[cid] = {}
            visible = self.variable(fields["check"], cid, boolean=True)
            self.cell(cid, "check", ttk.Checkbutton(self.inner, variable=visible))
            title = {"duration": "锻造时间（秒）", "level": "等级（输入数字）"}.get(cid, names[cid])
            self.cell(cid, "field", tk.Label(self.inner, text=title, fg=INK, width=1, anchor="w"))
            if numeric[cid]:
                self.bounds[cid] = {}
                for k in ("min", "max"):
                    var = self.variable(fields[k], cid, defer=True)
                    self.bounds[cid][k] = var
                    self.cell(cid, k, ttk.Entry(self.inner, textvariable=var, width=1, justify="right"))
                var = self.variable(fields["unit"], cid)
                self.bounds[cid]["unit"] = var
                unit = ttk.Combobox(self.inner, values=list(scales), textvariable=var, state="readonly", width=1)
                unit.bind("<MouseWheel>", self.wheel)
                unit.bind("<Shift-MouseWheel>", self.wheel)
                self.cell(cid, "unit", unit)
            else:
                for k in ("min", "max", "unit"):
                    text = "不支持筛选" if k == "min" else "—"
                    self.cell(cid, k, tk.Label(self.inner, text=text, fg=MUTED, width=1))
        self.regrid()
        self.validate_ranges()
        self.placement.restore(geometry)
        self.grab_set()
        self.after_idle(self.restore_scroll)

    def variable(self, mapping, key, boolean=False, defer=False):
        # Forge stores plain values; the other views use Tk variables.
        original = mapping[key]
        local = not isinstance(original, tk.Variable)
        if local:
            cls = tk.BooleanVar if boolean else tk.StringVar
            var = cls(self, value=original)
        else:
            var = original
        saved = var.get()

        def changed(*_):
            if local:
                mapping[key] = var.get()
            self.preview(defer)

        self.traces.append((var, var.trace_add("write", changed), mapping, key, saved, local))
        return var

    def clear_bounds(self):
        self.clearing = True
        try:
            for bound in self.bounds.values():
                for key in ("min", "max"):
                    if bound[key].get():
                        bound[key].set("")
        finally:
            self.clearing = False
        self.preview()

    def validate_ranges(self):
        errors, count = [], 0
        for cid, bound in self.bounds.items():
            values = []
            invalid = set()
            for key in ("min", "max"):
                text = bound[key].get().strip()
                count += bool(text)
                try:
                    values.append(parse_limit(text, bound["unit"].get()))
                except ValueError:
                    invalid.add(key)
            if invalid:
                errors.append(f"{self.names[cid]}：请输入有效数字，例如 1500 或 1.5k。")
            elif None not in values and values[0] > values[1]:
                invalid.update(("min", "max"))
                errors.append(f"{self.names[cid]}：最低值不能高于最高值。")
            for key in ("min", "max"):
                entry = self.cells[cid][key]
                style = "Invalid.TEntry" if key in invalid else "TEntry"
                if str(entry.cget("style")) != style:
                    entry.configure(style=style)
        hint = "拖动表头调宽，右键移动行或列。「仅关闭」撤销本次修改。"
        if not self.sources["bazaar"].get():
            if "item_ah" not in self.names:
                hint = "本页只显示 Bazaar 物品，取消勾选后列表将为空。"
            elif not self.sources["auction"].get():
                hint = "未选择数据源，列表将为空。"
        self.hint.configure(text=errors[0] if errors else hint, fg="#b42318" if errors else MUTED)
        self.apply_button.state(["disabled" if errors else "!disabled"])
        self.clear_button.state(["!disabled" if count else "disabled"])
        return not errors

    def preview(self, defer=False):
        if self.clearing:
            return
        self.changed = True
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        if not self.validate_ranges():
            return
        if defer:
            self.pending = self.after(120, self.flush)
        else:
            self.flush()

    def flush(self):
        self.pending = None
        self.refresh()

    def cell(self, cid, key, widget):
        self.cells[cid][key] = widget
        widget.bind("<Button-3>", lambda e: self.move_menu(e, cid, self.order))

    def regrid(self):
        for row, cid in enumerate(self.order):
            for key, widget in self.cells[cid].items():
                widget.grid(row=row, column=self.columns.index(key), sticky="ew", padx=6, pady=5)
        self.layout_columns()

    def layout_columns(self):
        x = 0
        for index, key in enumerate(self.columns):
            width = max(70, int(self.widths[key]))
            self.inner.columnconfigure(index, minsize=width)
            self.head.coords(self.headers[key], x, 0)
            self.head.itemconfigure(self.headers[key], width=width - 1)
            x += width
        self.head.configure(scrollregion=(0, 0, x, 34))

    def track_size(self, event):
        self.body.configure(scrollregion=(0, 0, event.width, event.height))

    def sync_header(self, left, right):
        self.scroll_x.set(left, right)
        self.head.xview_moveto(left)

    def restore_scroll(self):
        self.body.xview_moveto(self.scroll.get("x", 0))
        self.body.yview_moveto(self.scroll.get("y", 0))

    def wheel(self, event):
        direction = -1 if event.delta > 0 else 1
        if event.state & 1:
            self.body.xview_scroll(direction, "units")
        else:
            self.body.yview_scroll(3 * direction, "units")
        return "break"

    def start_drag(self, event, key):
        self.drag = key, event.x_root, self.widths[key]

    def drag_column(self, event):
        if self.drag:
            key, x, width = self.drag
            self.widths[key] = max(70, width + event.x_root - x)
            self.layout_columns()

    def move_menu(self, event, key, order):
        index = order.index(key)
        rows = order is self.order

        def move(delta):
            other = index + delta
            order[index], order[other] = order[other], order[index]
            self.regrid()
            if rows:
                self.preview()

        menu = self.menu
        menu.delete(0, 'end')
        labels = ("↑ 上移", "↓ 下移") if rows else ("← 左移此列", "→ 右移此列")
        for delta, text in zip((-1, 1), labels):
            menu.add_command(label=text, command=lambda d=delta: move(d),
                             state="normal" if 0 <= index + delta < len(order) else "disabled")
        menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def cancel(self, event=None):
        self.finish(discard=True)

    def accept(self):
        if self.validate_ranges():
            self.finish(discard=False)

    def finish(self, discard):
        if self.pending:
            self.after_cancel(self.pending)
        for var, trace, mapping, key, saved, local in self.traces:
            var.trace_remove("write", trace)
            if discard:
                if local:
                    mapping[key] = saved
                else:
                    var.set(saved)
        if discard:
            order, columns, widths = self.original
            self.order[:] = order
            self.columns[:] = columns
            self.widths.update(widths)
        self.on_close(self.placement.snapshot(), {"x": self.body.xview()[0], "y": self.body.yview()[0]})
        self.destroy()
        if (discard and self.changed) or (not discard and self.pending):
            self.refresh()
