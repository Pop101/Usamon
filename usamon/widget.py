import os
import subprocess
import sys
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from time import monotonic
from tkinter import font as tkfont
from tkinter import ttk

from .config import DEFAULT_REFRESH_SECONDS, PROVIDERS, WIDGET_OPACITY, load_settings
from .demo import demo_settings
from .model import UTC, UsageError, meter_reset, meter_value, refreshed_age, wall_clock
from .providers import GOOGLE_QUOTAS_URL, MAX_PARALLEL_ACCOUNTS, read_account
from .themes import DEFAULT_THEME, THEMES
from .transport import PROCESS_FLAGS, external_environment
from .windowing import WindowChrome

POLL_INTERVAL_MS = 120
CLOCK_INTERVAL_MS = 1_000
WARNING_PERCENT = 75
CRITICAL_PERCENT = 95
SCROLLBAR_STYLE = "Usamon.Vertical.TScrollbar"


class Widget:
    def __init__(self, root, path, demo):
        self.root, self.path, self.demo = root, path, demo
        self.chrome = WindowChrome(root)
        self.scale = root.winfo_fpixels("1i") / 96
        self.settings = None
        self.results = {}
        self.pending = {}
        self.pool = ThreadPoolExecutor(max_workers=MAX_PARALLEL_ACCOUNTS)
        self.error = ""
        self.last_refresh = None
        self.next_reset_at = None
        self.refresh_timer = None
        self.poll_timer = None
        self.clock_timer = None
        self.pin_override = None
        self.title_override = None
        self.transparency_override = None
        self.theme_override = None
        self.applied_theme = None
        self.palette = THEMES[DEFAULT_THEME]
        self.refresh_started = monotonic()
        self.fitted = False
        self.closed = False
        self.shape_timer = None
        self.wrap_labels = []

        root.title("Usamon")
        root.configure(bg=self.palette.backdrop)
        root.geometry(f"{self.px(420)}x{self.px(330)}")
        root.minsize(self.px(350), self.px(210))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-r>", lambda _: self.refresh())
        root.bind("<Control-e>", lambda _: self.edit_config())
        root.bind("<Control-t>", lambda _: self.toggle_title())
        root.bind("<Control-w>", lambda _: self.close())

        self._build_fonts(root)
        self._build_header(root)
        self._build_resize_grip(root)
        self._build_viewport(root)
        self._bind_viewport_events(root)
        self.apply_theme(DEFAULT_THEME)

    def _build_fonts(self, root: tk.Tk) -> None:
        available = set(tkfont.families(root))
        family = next(
            (name for name in ("Segoe UI", "Inter", "DejaVu Sans") if name in available),
            tkfont.nametofont("TkDefaultFont").actual("family"),
        )
        self.fonts = {
            "title": (family, 14, "bold"),
            "heading": (family, 11, "bold"),
            "body": (family, 10),
            "value": (family, 10, "bold"),
            "small": (family, 9),
        }

    def _build_header(self, root: tk.Tk) -> None:
        header = tk.Frame(root, bg=self.palette.panel)
        self.header = header
        header.pack(fill="x", padx=self.px(14), pady=self.px(8, 6))
        title = "Usamon · Demo" if self.demo else "Usamon"
        self.title = self.label(header, title, "title", fg=self.palette.text)
        self.title.pack(side="left", padx=self.px(10), pady=self.px(3))
        self.bind_drag(header)
        self.bind_drag(self.title)

        self.window_menu = tk.Menu(root, tearoff=False)
        self.theme_menu = tk.Menu(self.window_menu, tearoff=False)
        self.theme_state = tk.StringVar(root, value=DEFAULT_THEME)
        self.theme_swatches = []
        for key, palette in THEMES.items():
            if key in ("paper", "high-contrast"):
                self.theme_menu.add_separator()
            swatch = self.theme_swatch(palette)
            self.theme_swatches.append(swatch)
            self.theme_menu.add_radiobutton(
                label=palette.name,
                variable=self.theme_state,
                value=key,
                command=self.select_theme,
                image=swatch,
                compound="left",
            )
        self.window_menu.add_cascade(label="Palette", menu=self.theme_menu)
        self.pin_state = tk.BooleanVar(root)
        self.title_state = tk.BooleanVar(root)
        self.transparency_state = tk.BooleanVar(root)
        self.window_menu.add_checkbutton(label="Always on top", variable=self.pin_state, command=self.toggle_pin)
        self.window_menu.add_checkbutton(
            label="Transparency", variable=self.transparency_state, command=self.toggle_transparency
        )
        self.window_menu.add_checkbutton(
            label="Show title bar", variable=self.title_state, command=self.toggle_title, accelerator="Ctrl+T"
        )
        if not self.demo:
            self.window_menu.add_command(label="Open YAML config", command=self.edit_config, accelerator="Ctrl+E")
        self.close_button = self.button(header, "×", self.close)
        self.close_button.pack(side="right", padx=self.px(2, 4))
        self.menu_button = self.button(header, "⋯", self.open_menu)
        self.menu_button.pack(side="right", padx=self.px(2, 2))
        self.refresh_button = self.button(header, "Refresh", self.refresh)
        self.refresh_button.pack(side="right")

    def _build_resize_grip(self, root: tk.Tk) -> None:
        self.grip_row = tk.Frame(root, bg=self.palette.backdrop)
        size = self.px(20)
        step = self.px(2)
        edge = size - step - self.px(2)
        self.grip_marks = [
            (edge - (length - index - 1) * step, edge - index * step, step + 1, step + 1)
            for length in (6, 3)
            for index in range(length)
        ]
        self.resize_grip = tk.Canvas(
            self.grip_row,
            width=size,
            height=size,
            bg=self.palette.backdrop,
            highlightthickness=0,
            cursor="bottom_right_corner",
        )
        self.resize_grip.pack(side="right")
        for x, y, width, height in self.grip_marks:
            self.resize_grip.create_rectangle(x, y, x + width, y + height, outline="", tags="grip")
        self.resize_grip.bind("<ButtonPress-1>", self.chrome.start_resize)
        self.resize_grip.bind("<B1-Motion>", self.chrome.resize)
        self.resize_grip.bind("<ButtonRelease-1>", lambda _: setattr(self.chrome, "resize_start", None))

    def _build_viewport(self, root: tk.Tk) -> None:
        viewport = tk.Frame(root, bg=self.palette.backdrop)
        self.viewport = viewport
        viewport.pack(fill="both", expand=True, padx=self.px(14))
        viewport.grid_columnconfigure(0, weight=1)
        viewport.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(viewport, bg=self.palette.backdrop, highlightthickness=0, borderwidth=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self.style.layout(
            SCROLLBAR_STYLE,
            [
                (
                    "Vertical.Scrollbar.trough",
                    {
                        "sticky": "ns",
                        "children": [
                            ("Vertical.Scrollbar.thumb", {"expand": True, "sticky": "nswe"}),
                        ],
                    },
                ),
            ],
        )
        self.scrollbar = ttk.Scrollbar(
            viewport,
            orient="vertical",
            command=self.canvas.yview,
            style=SCROLLBAR_STYLE,
        )
        self.scrollbar.grid(row=0, column=1, sticky="ns", padx=self.px(4, 0))
        self.canvas.configure(yscrollcommand=self.update_scrollbar, yscrollincrement=self.px(20))
        self.content = tk.Frame(self.canvas, bg=self.palette.backdrop)
        self.content_window = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.canvas.bind("<Configure>", self.resize_canvas)
        self.content.bind("<Configure>", self.update_scroll_region)

    def _bind_viewport_events(self, root: tk.Tk) -> None:
        root.bind_all("<MouseWheel>", self.scroll)
        root.bind_all("<Button-4>", self.scroll)
        root.bind_all("<Button-5>", self.scroll)
        root.bind("<Prior>", lambda _: self.canvas.yview_scroll(-1, "pages"))
        root.bind("<Next>", lambda _: self.canvas.yview_scroll(1, "pages"))
        root.bind("<Configure>", lambda event: self.schedule_shape() if event.widget is root else None)
        root.bind(
            "<Map>", lambda event: self.root.after_idle(self.update_window) if event.widget is self.root else None
        )

    def theme_swatch(self, palette):
        width, height = self.px(24), self.px(12)
        image = tk.PhotoImage(master=self.root, width=width, height=height)
        image.put(palette.panel, to=(0, 0, width, height))
        image.put(palette.accent, to=(width // 2, 0, width, height))
        return image

    def select_theme(self):
        self.theme_override = self.theme_state.get()
        self.apply_theme(self.theme_override)
        self.render()

    def apply_theme(self, key):
        if key == self.applied_theme:
            return
        self.applied_theme = key
        self.palette = palette = THEMES[key]
        self.theme_state.set(key)
        self.header.configure(bg=palette.panel)
        self.title.configure(bg=palette.panel, fg=palette.text)
        self.resize_grip.itemconfigure("grip", fill=palette.muted)
        for button in (self.refresh_button, self.menu_button, self.close_button):
            button.configure(**self.button_colors())
        for menu in (self.window_menu, self.theme_menu):
            menu.configure(
                bg=palette.panel,
                fg=palette.text,
                activebackground=palette.hover,
                activeforeground=palette.text,
                selectcolor=palette.accent,
            )
        self.style.configure(
            SCROLLBAR_STYLE,
            width=self.px(7),
            troughcolor=palette.panel,
            background=palette.track,
            bordercolor=palette.panel,
            lightcolor=palette.track,
            darkcolor=palette.track,
            borderwidth=0,
            gripcount=0,
        )
        self.style.map(SCROLLBAR_STYLE, background=[("active", palette.muted)])
        self.update_backdrop()

    def bind_drag(self, handle):
        handle.configure(cursor="fleur")
        handle.bind("<ButtonPress-1>", self.chrome.start_drag)
        handle.bind("<B1-Motion>", self.chrome.move)
        handle.bind("<ButtonRelease-1>", lambda _: setattr(self.chrome, "drag", None))
        handle.bind("<Button-3>", lambda event: self.popup_menu(event.x_root, event.y_root))

    def px(self, value, second=None):
        first = round(value * self.scale)
        return first if second is None else (first, round(second * self.scale))

    def label(self, parent, text, font="body", fg=None, bg=None, **kwargs):
        return tk.Label(
            parent,
            text=text,
            font=self.fonts[font],
            bg=bg or self.palette.panel,
            fg=fg or self.palette.muted,
            anchor="w",
            justify="left",
            padx=0,
            pady=0,
            **kwargs,
        )

    def button_colors(self):
        palette = self.palette
        return {
            "bg": palette.panel,
            "fg": palette.text,
            "activebackground": palette.hover,
            "activeforeground": palette.text,
            "disabledforeground": palette.muted,
            "highlightbackground": palette.panel,
            "highlightcolor": palette.accent,
        }

    def button(self, parent, text, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=self.fonts["small"],
            padx=self.px(8),
            pady=self.px(4),
            relief="flat",
            bd=0,
            highlightthickness=1,
            cursor="hand2",
            **self.button_colors(),
        )

    def run(self):
        self.refresh()
        self.update_clock()
        self.root.mainloop()

    def close(self):
        if self.closed:
            return
        self.closed = True
        for timer in (self.refresh_timer, self.poll_timer, self.clock_timer, self.shape_timer):
            if timer is not None:
                self.root.after_cancel(timer)
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.chrome.close()
        self.root.destroy()

    def resize_canvas(self, event):
        self.canvas.itemconfigure(self.content_window, width=event.width)
        for label in self.wrap_labels:
            label.configure(wraplength=max(self.px(100), event.width - self.px(32)))

    def update_scroll_region(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox(self.content_window))
        self.schedule_shape()

    def update_scrollbar(self, first, last):
        self.scrollbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.scrollbar.grid_remove()
        else:
            self.scrollbar.grid()
        self.schedule_shape()

    def schedule_shape(self):
        if self.chrome.uses_shape and self.shape_timer is None and not self.closed:
            self.shape_timer = self.root.after_idle(self.update_shape)

    def update_shape(self):
        self.shape_timer = None
        if not self.chrome.uses_shape or not self.root.winfo_ismapped():
            return
        root_x, root_y = self.root.winfo_rootx(), self.root.winfo_rooty()

        def rect(widget):
            x, y = widget.winfo_rootx() - root_x, widget.winfo_rooty() - root_y
            return x, y, x + widget.winfo_width(), y + widget.winfo_height()

        viewport = rect(self.canvas)
        panels = [rect(widget) for widget in (self.header, self.scrollbar) if widget.winfo_manager()]
        for child in self.content.winfo_children():
            x0, y0, x1, y1 = rect(child)
            panels.append((max(x0, viewport[0]), max(y0, viewport[1]), min(x1, viewport[2]), min(y1, viewport[3])))
        rectangles = [
            (left, top, right - left, bottom - top)
            for left, top, right, bottom in panels
            if right > left and bottom > top
        ]
        if self.grip_row.winfo_manager():
            grip_x, grip_y, _, _ = rect(self.resize_grip)
            rectangles.extend((grip_x + x, grip_y + y, width, height) for x, y, width, height in self.grip_marks)
        self.chrome.shape_panels(tuple(rectangles))

    def scroll(self, event):
        if event.num in (4, 5):
            distance = -3 if event.num == 4 else 3
        elif event.delta:
            distance = -int(event.delta / 120) * 3
            if not distance:
                distance = -1 if event.delta > 0 else 1
        else:
            return
        self.canvas.yview_scroll(distance, "units")

    def toggle_pin(self):
        self.pin_override = not self.pinned()
        self.update_pin()

    def pinned(self):
        if self.pin_override is not None:
            return self.pin_override
        return self.settings.always_on_top if self.settings else False

    def update_pin(self):
        pin = self.pinned()
        try:
            self.root.attributes("-topmost", pin)
        except tk.TclError:
            pass  # Some Linux window managers do not expose this window hint.
        self.pin_state.set(pin)

    def update_window(self):
        self.update_pin()
        visible = self.title_override
        if visible is None:
            visible = self.settings.title_bar if self.settings else False
        self.chrome.apply(visible)
        self.title_state.set(visible)
        if visible:
            self.close_button.pack_forget()
            self.grip_row.pack_forget()
        elif not self.grip_row.winfo_manager():
            self.close_button.pack(side="right", before=self.menu_button, padx=self.px(2, 4))
            self.grip_row.pack(side="bottom", fill="x", padx=self.px(14), before=self.viewport)
        self.update_transparency()

    def transparency_enabled(self):
        if self.transparency_override is not None:
            return self.transparency_override
        return self.settings.transparent if self.settings else True

    def toggle_transparency(self):
        self.transparency_override = not self.transparency_enabled()
        self.update_transparency()

    def update_transparency(self):
        enabled = self.transparency_enabled()
        opacity = self.settings.opacity if self.settings else WIDGET_OPACITY
        self.chrome.apply_transparency(enabled, opacity)
        self.transparency_state.set(enabled)
        self.update_backdrop()
        self.schedule_shape()

    def update_backdrop(self):
        backdrop = self.chrome.background_key or self.palette.backdrop
        for surface in (self.root, self.viewport, self.canvas, self.content, self.grip_row, self.resize_grip):
            surface.configure(bg=backdrop)

    def toggle_title(self):
        self.title_override = not self.chrome.visible
        self.update_window()

    def open_menu(self):
        button = self.menu_button
        self.popup_menu(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def popup_menu(self, x, y):
        try:
            self.window_menu.tk_popup(x, y)
        except tk.TclError:
            if not self.closed:
                raise

    def edit_config(self):
        try:
            if sys.platform == "win32":
                os.startfile(str(self.path), "edit")
            else:
                subprocess.Popen(
                    ["xdg-open", str(self.path)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=external_environment(),
                )
        except OSError:
            try:
                if sys.platform != "win32":
                    raise
                subprocess.Popen(["notepad.exe", str(self.path)], creationflags=PROCESS_FLAGS)
            except OSError:
                self.error = f"Open this configuration file in a text editor: {self.path}"
                self.render()

    def refresh(self):
        if self.closed or self.pending:
            return
        if self.refresh_timer is not None:
            self.root.after_cancel(self.refresh_timer)
            self.refresh_timer = None
        self.error = ""
        self.refresh_started = monotonic()
        try:
            settings = demo_settings(self.path.parent) if self.demo else load_settings(self.path)
        except UsageError as error:
            self.error = str(error)
            self.render()
            self.schedule_refresh()
            return

        old = {account.id: account for account in self.settings.accounts} if self.settings else {}
        self.results = {
            account.id: self.results[account.id]
            for account in settings.accounts
            if old.get(account.id) == account and account.id in self.results
        }
        self.settings = settings
        self.apply_theme(self.theme_override or settings.theme)
        self.update_window()
        self.pending = {
            account.id: self.pool.submit(read_account, account, settings.base, self.demo)
            for account in settings.accounts
        }
        self.render()
        if self.pending:
            self.poll_timer = self.root.after(POLL_INTERVAL_MS, self.poll_results)
        else:
            self.schedule_refresh()

    def poll_results(self):
        self.poll_timer = None
        changed = False
        for account_id, future in tuple(self.pending.items()):
            if not future.done():
                continue
            try:
                result, error = future.result()
            except Exception:  # noqa: BLE001 - Keep other account readers running.
                result, error = None, "The usage reader stopped unexpectedly."
            if error and account_id in self.results:
                result = self.results[account_id][0]
            self.results[account_id] = result, error
            del self.pending[account_id]
            changed = True
        if self.pending:
            self.poll_timer = self.root.after(POLL_INTERVAL_MS, self.poll_results)
        else:
            if any(reading is not None and not error for reading, error in self.results.values()):
                self.last_refresh = monotonic()
            self.schedule_refresh()
        if changed:
            self.render()
        if not self.pending and not self.fitted:
            self.fitted = True
            self.root.update_idletasks()
            chrome = self.root.winfo_height() - self.canvas.winfo_height()
            height = min(
                self.content.winfo_reqheight() + chrome + 2, int(self.root.winfo_screenheight() * 0.76), self.px(660)
            )
            self.root.geometry(f"{self.root.winfo_width()}x{max(self.px(240), height)}")

    def schedule_refresh(self):
        interval = self.settings.refresh_seconds if self.settings else DEFAULT_REFRESH_SECONDS
        remaining = interval - (monotonic() - self.refresh_started)
        self.refresh_timer = self.root.after(max(1000, round(remaining * 1000)), self.refresh)

    def update_clock(self):
        if self.next_reset_at and datetime.now(UTC) >= self.next_reset_at:
            self.render()
        else:
            self.update_refresh_button()
        self.clock_timer = self.root.after(CLOCK_INTERVAL_MS, self.update_clock)

    def update_refresh_button(self):
        if self.pending:
            self.refresh_button.configure(text="Refreshing…", state="disabled")
            return
        age = refreshed_age(monotonic() - self.last_refresh) if self.last_refresh is not None else ""
        text = f"Refresh · {age}" if age else "Refresh"
        self.refresh_button.configure(text=text, state="normal")

    def render(self):
        first, _ = self.canvas.yview()
        for child in self.content.winfo_children():
            child.destroy()
        self.wrap_labels = []
        if self.error:
            self.message(self.error, self.palette.critical)
        if self.settings:
            for account in self.settings.accounts:
                self.card(account)
        if self.settings and not self.settings.accounts:
            self.message("Add an account to your YAML configuration.", self.palette.muted)
        self.root.update_idletasks()
        self.update_scroll_region()
        self.canvas.yview_moveto(first)
        now = datetime.now(UTC)
        self.next_reset_at = min(
            (
                meter.reset_at
                for reading, _ in self.results.values()
                if reading
                for meter in reading.meters
                if meter.reset_at and meter.reset_at > now
            ),
            default=None,
        )
        self.update_refresh_button()

    def message(self, text, color):
        panel = tk.Frame(self.content, bg=self.palette.panel)
        panel.pack(fill="x", pady=self.px(0, 8))
        self.paragraph(panel, text, fg=color).pack(fill="x", padx=self.px(12), pady=self.px(8))

    def paragraph(self, parent, text, font="small", fg=None, bg=None):
        label = self.label(
            parent, text, font, fg, bg, wraplength=max(self.px(100), self.canvas.winfo_width() - self.px(32))
        )
        self.wrap_labels.append(label)
        return label

    def card(self, account):
        frame = tk.Frame(self.content, bg=self.palette.panel, highlightthickness=0)
        frame.pack(fill="x", pady=self.px(0, 8))
        provider = PROVIDERS[account.provider]
        heading = tk.Frame(frame, bg=self.palette.panel)
        heading.pack(fill="x", padx=self.px(12), pady=self.px(9, 5))
        if provider.casefold() != account.name.casefold():
            self.label(heading, provider, "small").pack(side="right", padx=(6, 0))
        name = self.paragraph(heading, account.name, "heading", self.palette.text)
        name.pack(side="left", fill="x", expand=True)
        self.bind_drag(heading)
        self.bind_drag(name)

        reading, error = self.results.get(account.id, (None, ""))
        if not reading and not error:
            self.label(frame, "Checking usage…", "small").pack(anchor="w", padx=12, pady=(0, 10))
        if reading:
            windows = tk.Frame(frame, bg=self.palette.panel)
            windows.pack(fill="x", padx=self.px(12), pady=self.px(0, 7))
            for meter in reading.meters:
                self.meter(windows, meter)
            if reading.note and not self.demo:
                note = reading.note
                if reading.note.endswith(" snapshot") and reading.checked_at:
                    sampled = wall_clock(reading.checked_at, self.settings.zone, self.settings.clock)
                    note = f"{reading.note} · {sampled}"
                self.paragraph(frame, note).pack(fill="x", padx=12, pady=(0, 9))
        if error:
            prefix = "Previous reading · " if reading else ""
            self.paragraph(frame, prefix + error, fg=self.palette.warning).pack(fill="x", padx=12, pady=(0, 10))
        if account.provider == "google" and account.options.get("source") == "gemini_api":
            self.button(frame, "Open AI Studio", lambda: webbrowser.open(GOOGLE_QUOTAS_URL)).pack(
                anchor="w", padx=self.px(12), pady=self.px(0, 9)
            )

    def meter(self, parent, meter):
        block = tk.Frame(parent, bg=self.palette.panel)
        block.pack(fill="x", pady=(2, 5))
        title = tk.Frame(block, bg=self.palette.panel)
        title.pack(fill="x")
        usage = meter.used_percent
        color = self.meter_color(meter)
        self.label(title, meter_value(meter), "value", fg=color).pack(side="right", padx=(7, 0))
        self.paragraph(title, meter.name, "body", self.palette.text).pack(side="left", expand=True, fill="x")
        if usage is not None:
            bar = tk.Canvas(block, height=self.px(4), background=self.palette.track, highlightthickness=0)
            bar.pack(fill="x", pady=self.px(4, 3))
            bar.bind("<Configure>", lambda event: self.draw_bar(event, usage, color))
        reset = meter_reset(meter, self.settings.zone, self.settings.clock)
        if reset:
            self.paragraph(block, reset).pack(fill="x", pady=(1, 0))

    def meter_color(self, meter):
        if meter.reset_at and meter.reset_at <= datetime.now(UTC):
            return self.palette.muted
        if meter.used_percent is not None:
            if meter.used_percent >= CRITICAL_PERCENT:
                return self.palette.critical
            if meter.used_percent >= WARNING_PERCENT:
                return self.palette.warning
        return self.palette.accent

    @staticmethod
    def draw_bar(event, usage, color):
        canvas = event.widget
        canvas.delete("all")
        if usage > 0:
            canvas.create_rectangle(0, 0, max(1, event.width * usage / 100), event.height, fill=color, outline="")
