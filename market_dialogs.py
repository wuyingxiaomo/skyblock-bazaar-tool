"""Small shared market dialogs. Keep editing state local until confirmation."""

import tkinter as tk
from tkinter import ttk

from market_ui import BLUE, CANVAS, INK, MUTED


def position(dialog, parent, geometry=None):
    dialog.update_idletasks()
    width, height = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
    x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
    if geometry:
        try:
            dialog.geometry(geometry)
            dialog.update_idletasks()
            x, y = dialog.winfo_x(), dialog.winfo_y()
        except tk.TclError:
            pass
    x = max(0, min(x, dialog.winfo_screenwidth() - width - 16))
    y = max(0, min(y, dialog.winfo_screenheight() - height - 90))
    dialog.geometry(f"{width}x{height}+{x}+{y}")
    dialog.grab_set()


def api_dialog(root, current, on_save):
    dialog = tk.Toplevel(root)
    dialog.title("Hypixel API Key（可选）")
    dialog.transient(root)
    dialog.resizable(False, False)
    box = ttk.Frame(dialog, padding=18)
    box.pack(fill="both", expand=True)
    ttk.Label(box, text="Hypixel API Key", foreground=INK).pack(anchor="w")
    entry = ttk.Entry(box, width=46, show="•")
    entry.insert(0, current)
    entry.pack(fill="x", pady=(6, 8))
    reveal = tk.BooleanVar(dialog)
    ttk.Checkbutton(box, text="显示密钥", variable=reveal,
                    command=lambda: entry.configure(show="" if reveal.get() else "•")).pack(anchor="w")
    hint = ttk.Label(box, text="留空并保存可清除本页密钥。请勿分享本地配置文件。", foreground=MUTED)
    hint.pack(anchor="w", pady=(6, 16))

    def confirm(event=None):
        try:
            on_save(entry.get().strip())
        except (OSError, ValueError):
            hint.configure(text="保存失败，请检查配置文件及写入权限。", foreground="#b42318")
            return
        dialog.destroy()

    ttk.Button(box, text="保存", style="Primary.TButton", command=confirm).pack(side="right")
    ttk.Button(box, text="取消", command=dialog.destroy).pack(side="right", padx=8)
    dialog.bind("<Escape>", lambda e: dialog.destroy())
    dialog.bind("<Return>", confirm)
    position(dialog, root)
    entry.focus_set()
    entry.select_range(0, "end")


_MODIFIERS = {"SHIFT_L": "SHIFT", "SHIFT_R": "SHIFT", "CONTROL_L": "CTRL", "CONTROL_R": "CTRL",
              "ALT_L": "ALT", "ALT_R": "ALT"}


def shortcut_to_tk(value):
    if not value:
        return None
    parts = [part.strip().upper() for part in value.split("+")]
    modifiers = {"CTRL": "Control-", "ALT": "Alt-", "SHIFT": "Shift-"}
    if any(part not in modifiers for part in parts[:-1]):
        return None
    prefix = "".join(modifiers[part] for part in parts[:-1])
    key = parts[-1]
    aliases = {"SPACE": "space", "BACKSPACE": "BackSpace", "PAGE_UP": "Prior", "PAGE_DOWN": "Next"}
    if len(key) == 1:
        key = key if "SHIFT" in parts else key.lower()
    else:
        key = aliases.get(key, key.title())
    return f"<{prefix}{key}>"


def capture_key(parent, title, current, on_confirm):
    dialog = tk.Toplevel(parent)
    dialog.title(f"设置快捷键 · {title}")
    dialog.resizable(False, False)
    dialog.transient(parent)
    frame = ttk.Frame(dialog, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=f"为「{title}」按下单键或组合键", foreground=INK).pack(anchor="w")
    display = tk.Label(frame, text=current or "等待按键", bg=CANVAS, fg=BLUE, width=28, pady=12,
                       font=("Segoe UI", 15, "bold"))
    display.pack(fill="x", pady=12)
    info = ttk.Label(frame, foreground=MUTED, text="例如 F5、Ctrl + F 或 V + B。按 Esc 清空。")
    info.pack(anchor="w", pady=(0, 14))
    modifiers, held = set(), []
    captured = current

    def press(event):
        nonlocal captured
        key = event.keysym.upper()
        key = {"PRIOR": "PAGE_UP", "NEXT": "PAGE_DOWN"}.get(key, key)
        if key in _MODIFIERS:
            modifiers.add(_MODIFIERS[key])
            return "break"
        if key == "ESCAPE":
            held.clear()
            captured = ""
        elif key not in held:
            if len(held) >= 2 or (held and modifiers):
                info.configure(text="请使用修饰键加一个按键，或两个普通按键。")
                return "break"
            held.append(key)
            prefix = [k for k in ("SHIFT", "CTRL", "ALT") if k in modifiers]
            captured = "+".join(prefix + held)
        display.configure(text=captured or "未设置")
        info.configure(text="两个普通按键的组合仅在本窗口内生效。" if len(held) > 1 else "按 Esc 清空，点击「确定」保留修改。")
        return "break"

    def release(event):
        key = event.keysym.upper()
        if key in _MODIFIERS:
            modifiers.discard(_MODIFIERS[key])
        else:
            held.clear()
        return "break"

    def close():
        dialog.destroy()
        parent.grab_set()
        parent.focus_set()

    def confirm():
        if on_confirm(captured):
            close()
        else:
            info.configure(text="该按键不受支持，请换一个。", foreground="#b42318")

    dialog.bind("<KeyPress>", press)
    dialog.bind("<KeyRelease>", release)
    dialog.protocol("WM_DELETE_WINDOW", close)
    ttk.Button(frame, text="确定", style="Primary.TButton", command=confirm).pack(side="right")
    ttk.Button(frame, text="取消", command=close).pack(side="right", padx=8)
    position(dialog, parent)
    dialog.focus_set()


def shortcut_dialog(root, items, shortcuts, global_flags, geometry, to_win32, to_tk, on_apply):
    dialog = tk.Toplevel(root)
    dialog.title("快捷键设置")
    dialog.resizable(False, False)
    dialog.transient(root)
    editing = {key: shortcuts.get(key, "") for key in items}
    labels = {key: btn.cget("text") for key, btn in items.items()}
    flags = {key: tk.BooleanVar(dialog, value=global_flags.get(key, False)) for key in items}
    buttons, checks = {}, {}
    frame = ttk.Frame(dialog, padding=16)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="点击按键进行设置。勾选「全局」后，切换到其他窗口也能使用。",
              foreground=MUTED).pack(anchor="w", pady=(0, 10))
    canvas = tk.Canvas(frame, bg="white", highlightthickness=0)
    scroll = ttk.Scrollbar(frame, command=canvas.yview)
    canvas.configure(yscrollcommand=scroll.set)
    rows = ttk.Frame(canvas)
    canvas.create_window(0, 0, window=rows, anchor="nw")
    for i, (text, width) in enumerate((("功能", 18), ("快捷键", 22), ("全局", 6))):
        tk.Label(rows, text=text, bg=CANVAS, fg=INK, width=width, pady=6).grid(row=0, column=i, sticky="ew")

    def set_key(key, value):
        sequence = to_tk(value)
        if sequence:
            try:
                dialog.bind(sequence)
            except tk.TclError:
                return False
        editing[key] = value
        buttons[key].configure(text=value or "未设置", style="Page.TButton" if value else "Tool.TButton")
        enabled = bool(value and to_win32(value))
        if not enabled:
            flags[key].set(False)
        checks[key].state(["!disabled" if enabled else "disabled"])
        return True

    def edit(key):
        capture_key(dialog, labels[key], editing[key], lambda value: set_key(key, value))

    for i, key in enumerate(items, 1):
        ttk.Label(rows, text=labels[key]).grid(row=i, column=0, sticky="w", padx=10)
        buttons[key] = ttk.Button(rows, cursor="hand2", padding=(8, 3), command=lambda k=key: edit(k))
        buttons[key].grid(row=i, column=1, sticky="ew", pady=2, padx=6)
        checks[key] = ttk.Checkbutton(rows, variable=flags[key])
        checks[key].grid(row=i, column=2)
        set_key(key, editing[key])

    rows.update_idletasks()
    height = min(rows.winfo_reqheight(), max(220, root.winfo_screenheight() - 280))
    canvas.configure(width=rows.winfo_reqwidth(), height=height, scrollregion=canvas.bbox("all"))
    actions = ttk.Frame(frame)
    actions.pack(side="bottom", fill="x", pady=(12, 0))
    if height < rows.winfo_reqheight():
        scroll.pack(side="right", fill="y")
        dialog.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
    canvas.pack(fill="both", expand=True)

    def confirm():
        used = {}
        for key, value in editing.items():
            if value and value in used:
                warning.configure(text=f"「{labels[used[value]]}」和「{labels[key]}」快捷键重复。")
                return
            used[value] = key
        shortcuts.clear()
        shortcuts.update(editing)
        global_flags.clear()
        global_flags.update({key: var.get() for key, var in flags.items()})
        position_saved = dialog.geometry()
        dialog.destroy()
        on_apply(position_saved)

    def reset():
        for key in items:
            flags[key].set(False)
            set_key(key, "")
        warning.configure(text="")

    warning = ttk.Label(actions, foreground="#b42318", text="")
    warning.pack(anchor="w")
    ttk.Button(actions, text="重置全部", command=reset).pack(side="left")
    ttk.Button(actions, text="确定", style="Primary.TButton", command=confirm).pack(side="right")
    ttk.Button(actions, text="取消", command=dialog.destroy).pack(side="right", padx=8)
    dialog.bind("<Escape>", lambda e: dialog.destroy())
    position(dialog, root, geometry)
