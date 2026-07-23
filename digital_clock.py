"""Minimal always-on-top clock + stopwatch + timer widget built with CustomTkinter."""

from __future__ import annotations

from datetime import datetime
import math
import platform
import time
import tkinter as tk
from tkinter import messagebox
import winsound  # Windows only

import customtkinter as ctk


WINDOW_WIDTH = 640
WINDOW_HEIGHT = 320
CARD_WIDTH = 620
CARD_HEIGHT = 300

BACKGROUND = "#0a0a10"
CARD = BACKGROUND
CYAN = "#00e5ff"
CYAN_MUTED = "#00bfd5"
CYAN_DIM = "#59e8f7"
GLOW = "#004d59"
TEXT_MUTED = "#7c8490"
TEXT_DIM = "#4f5863"
BORDER = "#26343c"
BORDER_ACTIVE = "#1c5c66"
BTN_HOVER = "#0d2b31"
TAB_ACTIVE_BG = "#0e2b31"
EQ_IDLE = "#2b3a40"
ALARM_FLASH = "#ff5555"
TRANSPARENT_KEY = "#010103"

FONT_FAMILY = "Consolas"


def rgba(color: str, alpha: float) -> str:
    """Convert hex color to a blended hex color (assuming CARD background)."""
    r = int(color[1:3], 16)
    g = int(color[3:5], 16)
    b = int(color[5:7], 16)
    
    # CARD background is #0a0a10
    r_bg, g_bg, b_bg = 10, 10, 16
    
    r_out = int(r * alpha + r_bg * (1 - alpha))
    g_out = int(g * alpha + g_bg * (1 - alpha))
    b_out = int(b * alpha + b_bg * (1 - alpha))
    
    return f"#{r_out:02x}{g_out:02x}{b_out:02x}"


class DigitalClock(ctk.CTk):
    def __init__(self) -> None:
        super().__init__(fg_color=TRANSPARENT_KEY)

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self._apply_window_transparency()
        self._center_window()

        self.mode = "clock"
        self.sw_running = False
        self.sw_accumulated = 0.0
        self.sw_started_at: float | None = None
        self.laps: list[float] = []

        self._drag_origin_x = 0
        self._drag_origin_y = 0
        self._window_origin_x = 0
        self._window_origin_y = 0
        
        self._resize_start_w = WINDOW_WIDTH
        self._resize_start_x = 0
        self._resize_after_id: str | None = None
        self._current_scale = 1.0

        self.mono_clock = ctk.CTkFont(family=FONT_FAMILY, size=67, weight="bold")
        self.mono_sw = ctk.CTkFont(family=FONT_FAMILY, size=60, weight="bold")

        self._build_widget()
        self._bind_controls(self)
        self._bind_keys()

        self.after(50, self._tick)
        self.after(100, self.focus_force)

    # ------------------------------------------------------------------ window
    def _apply_window_transparency(self) -> None:
        """Use a chroma-key background where the window manager supports it."""
        if platform.system() == "Windows":
            self.wm_attributes("-transparentcolor", TRANSPARENT_KEY)
        elif platform.system() == "Darwin":
            self.wm_attributes("-transparent", True)
            self.attributes("-alpha", 0.99)

    def _center_window(self) -> None:
        screen_x = (self.winfo_screenwidth() - WINDOW_WIDTH) // 2
        screen_y = (self.winfo_screenheight() - WINDOW_HEIGHT) // 2
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+{screen_x}+{screen_y}")

    # ------------------------------------------------------------------ layout
    def _build_widget(self) -> None:
        self.card = ctk.CTkFrame(
            self,
            width=CARD_WIDTH,
            height=CARD_HEIGHT,
            corner_radius=26,
            fg_color=CARD,
            border_width=1,
            border_color=BORDER,
        )
        self.card.place(relx=0.5, rely=0.5, anchor="center")
        self.card.pack_propagate(False)

        accent = ctk.CTkFrame(
            self.card, width=112, height=3, corner_radius=2, fg_color=CYAN
        )
        accent.place(relx=0.5, rely=0, anchor="n")

        mono_small = ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold")
        mono_period = ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold")
        mono_date = ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold")
        mono_footer = ctk.CTkFont(family=FONT_FAMILY, size=9, weight="bold")
        mono_arrow = ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold")

        tab_options = dict(
            height=24,
            corner_radius=7,
            font=mono_small,
            border_width=1,
            hover_color=BTN_HOVER,
        )
        self.tab_clock = ctk.CTkButton(
            self.card,
            text="CLOCK",
            width=74,
            command=lambda: self._set_mode("clock"),
            **tab_options,
        )
        self.tab_clock.place(relx=40/620, rely=22/300)
        self.tab_sw = ctk.CTkButton(
            self.card,
            text="STOPWATCH",
            width=106,
            command=lambda: self._set_mode("stopwatch"),
            **tab_options,
        )
        self.tab_sw.place(relx=120/620, rely=22/300)

        self.live_dot = ctk.CTkFrame(
            self.card, width=5, height=5, corner_radius=3, fg_color=CYAN
        )
        self.live_dot.place(relx=524/620, rely=36/300)
        self.header_right = ctk.CTkLabel(
            self.card, text="LIVE", font=mono_small, text_color="#71808a"
        )
        self.header_right.place(relx=538/620, rely=27/300)

        # Offset copies create a restrained edge glow without a heavyweight canvas.
        self.glow_labels: list[ctk.CTkLabel] = []
        for offset_x, offset_y in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            glow_label = ctk.CTkLabel(
                self.card, text="00:00:00", font=self.mono_clock, text_color=GLOW
            )
            glow_label.place(relx=(287 + offset_x)/620, rely=(107 + offset_y)/300, anchor="center")
            self.glow_labels.append(glow_label)

        self.time_label = ctk.CTkLabel(
            self.card, text="00:00:00", font=self.mono_clock, text_color=CYAN
        )
        self.time_label.place(relx=287/620, rely=107/300, anchor="center")

        self.period_label = ctk.CTkLabel(
            self.card, text="AM", font=mono_period, text_color=CYAN_MUTED
        )
        self.period_label.place(relx=505/620, rely=125/300, anchor="w")

        self.date_label = ctk.CTkLabel(
            self.card, text="", font=mono_date, text_color=TEXT_MUTED
        )
        self.date_label.place(relx=0.5, rely=188/300, anchor="center")

        divider = ctk.CTkFrame(self.card, width=540, height=1, fg_color="#21232c")
        divider.place(relx=0.5, rely=220/300, anchor="center")

        # Clock-mode hints.
        self.hint_left = ctk.CTkLabel(
            self.card,
            text="DRAG TO MOVE · M TO CYCLE MODES",
            font=mono_footer,
            text_color=TEXT_DIM,
        )
        self.hint_left.place(relx=40/620, rely=247/300)
        self.hint_right = ctk.CTkLabel(
            self.card,
            text="ESC OR Q TO QUIT",
            font=mono_footer,
            text_color=TEXT_DIM,
        )
        self.hint_right.place(relx=451/620, rely=247/300)

        # Stopwatch-mode controls.
        self.controls_sw = ctk.CTkFrame(self.card, fg_color="transparent")
        self.btn_start_sw = ctk.CTkButton(
            self.controls_sw,
            text="START",
            width=96,
            height=30,
            corner_radius=8,
            font=mono_small,
            fg_color=TAB_ACTIVE_BG,
            border_width=1,
            border_color=BORDER_ACTIVE,
            text_color=CYAN,
            hover_color=BTN_HOVER,
            command=self._toggle_stopwatch,
        )
        self.btn_start_sw.pack(side="left", padx=(0, 8))
        self.btn_lap = ctk.CTkButton(
            self.controls_sw,
            text="LAP",
            width=72,
            height=30,
            corner_radius=8,
            font=mono_small,
            fg_color="transparent",
            border_width=1,
            border_color=BORDER,
            text_color=CYAN_MUTED,
            hover_color=BTN_HOVER,
            command=self._add_lap,
        )
        self.btn_lap.pack(side="left", padx=(0, 8))
        self.btn_reset_sw = ctk.CTkButton(
            self.controls_sw,
            text="RESET",
            width=80,
            height=30,
            corner_radius=8,
            font=mono_small,
            fg_color="transparent",
            border_width=1,
            border_color=BORDER,
            text_color=CYAN_MUTED,
            hover_color=BTN_HOVER,
            command=self._reset_stopwatch,
        )
        self.btn_reset_sw.pack(side="left")

        # Activity equalizer.
        self.eq_holder = ctk.CTkFrame(
            self.card, width=18, height=14, fg_color="transparent"
        )
        self.eq_bars: list[ctk.CTkFrame] = []
        for _ in range(3):
            bar = ctk.CTkFrame(
                self.eq_holder,
                width=3,
                height=4,
                corner_radius=1,
                fg_color=EQ_IDLE,
            )
            bar.pack(side="left", padx=1, anchor="s")
            self.eq_bars.append(bar)

        self.grip = ctk.CTkLabel(self.card, text="◢", text_color=TEXT_DIM, font=("Consolas", 14))
        self.grip.place(relx=1.0, rely=1.0, anchor="se", x=-10, y=-10)
        self.grip.bind("<ButtonPress-1>", self._start_resize)
        self.grip.bind("<B1-Motion>", self._do_resize)
        self.grip.bind("<ButtonRelease-1>", self._end_resize)

        self._apply_tab_styles()

    # ------------------------------------------------------------------- modes
    def _apply_tab_styles(self) -> None:
        active = dict(
            fg_color=TAB_ACTIVE_BG, text_color=CYAN, border_color=BORDER_ACTIVE
        )
        inactive = dict(fg_color="transparent", text_color="#5c6570", border_color=BORDER)
        self.tab_clock.configure(**(active if self.mode == "clock" else inactive))
        self.tab_sw.configure(**(active if self.mode == "stopwatch" else inactive))

    def _set_mode(self, mode: str) -> None:
        if mode == self.mode:
            return
        self.mode = mode
        self._apply_tab_styles()
        self.header_right.configure(text="LIVE" if mode == "clock" else "TIMER")

        if mode == "clock":
            self.controls_sw.place_forget()
            self.eq_holder.place_forget()
            self.hint_left.place(relx=40/620, rely=247/300)
            self.hint_right.place(relx=451/620, rely=247/300)
            self.period_label.configure(text_color=CYAN_MUTED)
            center_x, font = 287, self.mono_clock
        elif mode == "stopwatch":
            self.hint_left.place_forget()
            self.hint_right.place_forget()
            self.controls_sw.place(relx=40/620, rely=226/300)
            self.eq_holder.place(relx=580/620, rely=241/300, anchor="e")
            self.period_label.configure(text="SW", text_color=CYAN_MUTED)
            center_x, font = 310, self.mono_sw

        self.time_label.configure(font=font)
        self.time_label.place_configure(relx=center_x/620)
        for index, label in enumerate(self.glow_labels):
            offset = (-2, 2, 0, 0)[index]
            label.configure(font=font)
            label.place_configure(relx=(center_x + offset)/620)

        self._refresh_display()

    # --------------------------------------------------------------- stopwatch
    def _sw_elapsed(self) -> float:
        total = self.sw_accumulated
        if self.sw_running and self.sw_started_at is not None:
            total += time.perf_counter() - self.sw_started_at
        return total

    def _toggle_stopwatch(self) -> None:
        if self.mode != "stopwatch":
            return
        if self.sw_running:
            self.sw_accumulated = self._sw_elapsed()
            self.sw_running = False
            self.sw_started_at = None
            self.btn_start_sw.configure(text="START", fg_color="transparent")
        else:
            self.sw_started_at = time.perf_counter()
            self.sw_running = True
            self.btn_start_sw.configure(text="PAUSE", fg_color=TAB_ACTIVE_BG)
        self._refresh_display()

    def _add_lap(self) -> None:
        if self.mode != "stopwatch":
            return
        current = self._sw_elapsed()
        if current > 0:
            self.laps.append(current)
            self._refresh_display()

    def _reset_stopwatch(self) -> None:
        if self.mode != "stopwatch":
            return
        self.sw_running = False
        self.sw_accumulated = 0.0
        self.sw_started_at = None
        self.laps.clear()
        self.btn_start_sw.configure(text="START", fg_color="transparent")
        self._refresh_display()

    @staticmethod
    def _fmt_sw(seconds: float) -> str:
        total_cs = max(0, int(round(seconds * 100)))
        hours = total_cs // 360000
        minutes = (total_cs // 6000) % 60
        secs = (total_cs // 100) % 60
        cs = total_cs % 100
        if hours:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}.{cs:02d}"

    def _sw_status(self) -> str:
        if self.laps:
            last = self.laps[-1] - (self.laps[-2] if len(self.laps) > 1 else 0.0)
            return f"LAP {len(self.laps):02d} · LAST {self._fmt_sw(last)}"
        if self.sw_running:
            return "RUNNING"
        if self._sw_elapsed() > 0:
            return "PAUSED"
        return "READY"

    # ------------------------------------------------------------------ update
    def _update_eq(self) -> None:
        if self.mode == "stopwatch":
            if self.sw_running:
                t = time.perf_counter()
                for i, bar in enumerate(self.eq_bars):
                    h = int(5 + 9 * abs(math.sin(t * 7 + i * 1.7)))
                    bar.configure(height=h, fg_color=CYAN)
            else:
                for bar in self.eq_bars:
                    bar.configure(height=4, fg_color=EQ_IDLE)

    def _refresh_display(self) -> None:
        if self.mode == "clock":
            now = datetime.now()
            text = now.strftime("%I:%M:%S")
            self.time_label.configure(text=text)
            for label in self.glow_labels:
                label.configure(text=text)
            self.period_label.configure(text=now.strftime("%p"))
            self.date_label.configure(
                text=now.strftime("%A, %B %d, %Y").upper(),
                text_color=TEXT_MUTED,
            )
        elif self.mode == "stopwatch":
            text = self._fmt_sw(self._sw_elapsed())
            self.time_label.configure(text=text)
            for label in self.glow_labels:
                label.configure(text=text)
            self.date_label.configure(
                text=self._sw_status(),
                text_color=CYAN_DIM if self.sw_running else TEXT_MUTED,
            )
        self._update_eq()

    _scheduled = False

    def _tick(self) -> None:
        if not self._scheduled:
            self._scheduled = True
            self._tick_loop()

    def _tick_loop(self) -> None:
        self._refresh_display()
        delay = 30 if (self.mode == "stopwatch" and self.sw_running) else 250
        self.after(delay, self._tick_loop)

    # ------------------------------------------------------------------ inputs
    def _bind_keys(self) -> None:
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<KeyPress-q>", lambda _event: self.destroy())
        self.bind("<KeyPress-Q>", lambda _event: self.destroy())
        self.bind("<KeyPress-m>", lambda _event: self._cycle_mode())
        self.bind("<KeyPress-M>", lambda _event: self._cycle_mode())
        self.bind("<space>", lambda _event: self._toggle_stopwatch())
        self.bind("<KeyPress-l>", lambda _event: self._add_lap())
        self.bind("<KeyPress-L>", lambda _event: self._add_lap())
        self.bind("<KeyPress-r>", lambda _event: self._reset_stopwatch())
        self.bind("<KeyPress-R>", lambda _event: self._reset_stopwatch())
        self.bind("<ButtonPress-1>", lambda _event: self.focus_force(), add="+")
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _cycle_mode(self) -> None:
        modes = ["clock", "stopwatch"]
        self._set_mode(modes[(modes.index(self.mode) + 1) % len(modes)])

    def _bind_controls(self, widget: tk.Misc) -> None:
        widget.bind("<ButtonPress-1>", self._start_drag, add="+")
        widget.bind("<B1-Motion>", self._drag_window, add="+")
        for child in widget.winfo_children():
            self._bind_controls(child)

    def _start_drag(self, event: tk.Event) -> None:
        self._drag_origin_x = event.x_root
        self._drag_origin_y = event.y_root
        self._window_origin_x = self.winfo_x()
        self._window_origin_y = self.winfo_y()

    def _drag_window(self, event: tk.Event) -> None:
        x = self._window_origin_x + event.x_root - self._drag_origin_x
        y = self._window_origin_y + event.y_root - self._drag_origin_y
        self.geometry(f"+{x}+{y}")

    def _start_resize(self, event: tk.Event) -> str:
        self._resize_start_w = self.winfo_width()
        self._resize_start_x = event.x_root
        return "break"

    def _do_resize(self, event: tk.Event) -> str:
        dx = event.x_root - self._resize_start_x
        new_width = max(320, self._resize_start_w + dx)
        self._current_scale = new_width / 640.0
        
        # Debounce the scaling to avoid lag
        if self._resize_after_id:
            self.after_cancel(self._resize_after_id)
        self._resize_after_id = self.after(15, self._apply_scale)
        return "break"

    def _end_resize(self, event: tk.Event) -> str:
        self._apply_scale()
        return "break"

    def _apply_scale(self) -> None:
        ctk.set_widget_scaling(self._current_scale)
        ctk.set_window_scaling(self._current_scale)


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    app = DigitalClock()
    app.mainloop()
