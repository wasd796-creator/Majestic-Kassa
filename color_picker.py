# Виджет выбора цвета для вкладки «Оформление»: круг Hue+Sat, шкала Value,
# режимы RGB / HSV / Hex и пипетка по экрану (mss). Без импорта majestic_kassa.
import colorsys
import ctypes
import math
import time
import tkinter as tk

try:
    from PIL import Image, ImageDraw, ImageTk, ImageGrab
except Exception:
    Image = ImageDraw = ImageTk = ImageGrab = None

try:
    import mss
except Exception:
    mss = None


def parse_hex_color(value):
    """'#E11D48', 'e11d48' или '#abc' -> '#RRGGBB' либо None."""
    text = str(value or "").strip()
    if text.startswith("#"):
        text = text[1:]
    if len(text) == 3 and all(c in "0123456789abcdefABCDEF" for c in text):
        text = "".join(c * 2 for c in text)
    if len(text) == 6 and all(c in "0123456789abcdefABCDEF" for c in text):
        return "#" + text.upper()
    return None


def hex_to_rgb(color):
    full = parse_hex_color(color)
    if not full:
        return None
    return tuple(int(full[i:i + 2], 16) for i in (1, 3, 5))


def rgb_to_hex(r, g, b):
    r, g, b = (max(0, min(255, int(round(v)))) for v in (r, g, b))
    return "#%02X%02X%02X" % (r, g, b)


def rgb_to_hsv(r, g, b):
    return colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)


def hsv_to_rgb(h, s, v):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)),
                                  max(0.0, min(1.0, v)))
    return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))


def _contrast_fg(color):
    rgb = hex_to_rgb(color) or (0, 0, 0)
    lum = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255.0
    return "#09090B" if lum > 0.55 else "#FFFFFF"


# Круг при V=1 рисуется один раз на диаметр; яркость применяется умножением.
_WHEEL_CACHE = {}


def _wheel_base_rgba(diameter):
    cached = _WHEEL_CACHE.get(diameter)
    if cached is not None:
        return cached
    if Image is None:
        return None
    scale = 2
    big = diameter * scale
    img = Image.new("RGB", (big, big), (0, 0, 0))
    px = img.load()
    radius = big / 2.0
    two_pi = 2.0 * math.pi
    for y in range(big):
        dy = y + 0.5 - radius
        for x in range(big):
            dx = x + 0.5 - radius
            dist = math.hypot(dx, dy)
            if dist > radius:
                continue
            hue = (math.atan2(dy, dx) / two_pi) % 1.0
            sat = min(1.0, dist / radius)
            r, g, b = colorsys.hsv_to_rgb(hue, sat, 1.0)
            px[x, y] = (int(r * 255), int(g * 255), int(b * 255))
    mask_big = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask_big).ellipse((0, 0, big - 1, big - 1), fill=255)
    # Сглаживаем край круга уменьшением в 2 раза.
    big_rgba = img.convert("RGBA")
    big_rgba.putalpha(mask_big)
    small = big_rgba.resize((diameter, diameter), Image.LANCZOS)
    _WHEEL_CACHE[diameter] = small
    return small


class ColorPicker(tk.Frame):
    """Квадратный HSV-круг + вертикальная яркость + RGB/HSV/Hex + пипетка."""

    def __init__(self, parent, color="#E11D48", on_change=None, size=220,
                 bg=None, card=None, fg=None, muted=None, line=None,
                 accent=None):
        bg = bg or self._cget(parent, "bg", "#121218")
        card = card or bg
        fg = fg or "#F4F4F5"
        muted = muted or "#9CA3AF"
        line = line or "#261B24"
        accent = accent or "#E11D48"
        super().__init__(parent, bg=bg, highlightthickness=1,
                         highlightbackground=line, bd=0)
        self._bg, self._card, self._fg = bg, card, fg
        self._muted, self._line, self._accent = muted, line, accent
        self._on_change = on_change
        self._size = int(size)
        self._sync = False
        self._picking = False
        self._pick_job = None
        self._pick_armed = False
        self._mode = "RGB"
        self._h, self._s, self._v = rgb_to_hsv(*(
            hex_to_rgb(color) or (225, 29, 72)))
        self._wheel_photo = None
        self._value_photo = None
        self._wheel_img_id = None
        self._value_img_id = None
        self._cursor_id = None
        self._thumb_id = None
        self._last_color = None
        self._build()
        self._refresh_all(sync_fields=True)
        self._last_color = self.get_color()
        self.status.configure(text=f"Текущий цвет: {self._last_color}")

    @staticmethod
    def _cget(widget, option, fallback):
        try:
            return widget.cget(option) or fallback
        except Exception:
            return fallback

    # --- внешний API ---
    def get_color(self):
        return rgb_to_hex(*hsv_to_rgb(self._h, self._s, self._v))

    def get_rgb(self):
        return hsv_to_rgb(self._h, self._s, self._v)

    def set_color(self, color, notify=False):
        rgb = hex_to_rgb(color)
        if rgb is None:
            return False
        self._set_rgb(rgb, notify=notify)
        if not notify:
            self._last_color = self.get_color()
            self.status.configure(text=f"Текущий цвет: {self._last_color}")
        return True

    def set_palette(self, bg=None, fg=None, muted=None, line=None, accent=None):
        """Перекрасить сам виджет при смене темы без пересоздания."""
        if bg:
            self._bg = self._card = bg
            self.configure(bg=bg)
        if fg:
            self._fg = fg
        if muted:
            self._muted = muted
        if line:
            self._line = line
            self.configure(highlightbackground=line)
        if accent:
            self._accent = accent
        self._restyle()

    def _cget_bg(self, widget, option="bg"):
        return self._cget(widget, option, self._bg)

    # --- сборка ---
    def _build(self):
        bg, fg, muted, line = self._bg, self._fg, self._muted, self._line
        size = self._size
        wh = size + 8
        wheel_w = size + 46

        top = tk.Frame(self, bg=bg)
        top.pack(fill="x", padx=12, pady=(12, 6))
        self.canvas = tk.Canvas(top, width=wheel_w, height=wh, bg=bg,
                                highlightthickness=0, bd=0, cursor="crosshair")
        self.canvas.pack(side="left", anchor="n")
        self.canvas.bind("<Button-1>", self._canvas_press)
        self.canvas.bind("<B1-Motion>", self._canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._canvas_release)
        self.canvas.bind("<MouseWheel>",
                         lambda e: self._nudge_value(0.04 if e.delta > 0 else -0.04))

        side = tk.Frame(top, bg=bg)
        side.pack(side="left", fill="y", padx=(8, 0))
        self.dropper_btn = tk.Button(
            side, text="⌖\nПипетка", command=self.start_eyedropper,
            bg=line, fg=fg, activebackground=self._accent,
            activeforeground=_contrast_fg(self._accent), relief="flat",
            bd=0, highlightthickness=0, font=("Segoe UI", 9, "bold"),
            cursor="hand2", width=8, height=4)
        self.dropper_btn.pack(anchor="n")
        self.pick_hint = tk.Label(side, text="", bg=bg, fg=muted,
                                  font=("Segoe UI", 8), wraplength=84,
                                  justify="left")
        self.pick_hint.pack(anchor="n", pady=(6, 0))

        # вкладки режимов под кругом
        tabs = tk.Frame(self, bg=bg)
        tabs.pack(fill="x", padx=12, pady=(4, 0))
        self._tab_labels = {}
        for name in ("RGB", "HSV", "Hex"):
            lbl = tk.Label(tabs, text=name, bg=line, fg=fg,
                           font=("Segoe UI", 10, "bold"), padx=18, pady=5,
                           cursor="hand2")
            lbl.pack(side="left", padx=(0, 6))
            lbl.bind("<Button-1>", lambda _e, m=name: self.set_mode(m))
            self._tab_labels[name] = lbl

        self.fields_host = tk.Frame(self, bg=bg)
        self.fields_host.pack(fill="x", padx=12, pady=(8, 4))
        self.fields_host.grid_columnconfigure(0, weight=1)
        self._rgb_vars = []
        self._hsv_vars = []
        self._rgb_entries = []
        self._hsv_entries = []
        self._frames = {}
        self._build_rgb_frame()
        self._build_hsv_frame()
        self._build_hex_frame()
        self._frames["RGB"].grid(row=0, column=0, sticky="nsew")
        self._frames["HSV"].grid(row=0, column=0, sticky="nsew")
        self._frames["Hex"].grid(row=0, column=0, sticky="nsew")
        self._frames["RGB"].tkraise()
        self._style_tabs()

        self.status = tk.Label(self, text="", bg=bg, fg=muted,
                               font=("Segoe UI", 9), anchor="w")
        self.status.pack(fill="x", padx=12, pady=(2, 10))

    def _make_row(self, parent, label):
        bg, fg, muted, line = self._bg, self._fg, self._muted, self._line
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, bg=bg, fg=muted, width=2, anchor="w",
                 font=("Segoe UI", 10, "bold")).pack(side="left")
        var = tk.DoubleVar(value=0.0)
        entry_var = tk.StringVar(value="0")
        scale = tk.Scale(row, variable=var, from_=0.0, to=255.0,
                         resolution=1.0, orient="horizontal", showvalue=False,
                         length=200, bg=bg, fg=fg, troughcolor=line,
                         activebackground=self._accent, highlightthickness=0,
                         bd=0, sliderrelief="flat", sliderlength=14)
        scale.pack(side="left", padx=(6, 8), fill="x", expand=True)
        entry = tk.Entry(row, textvariable=entry_var, width=7, bg=line,
                         fg=fg, insertbackground=fg, relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=line,
                         highlightcolor=self._accent,
                         font=("Segoe UI", 10), justify="center")
        entry.pack(side="left")
        return var, entry_var, scale, entry

    def _build_rgb_frame(self):
        frame = tk.Frame(self.fields_host, bg=self._bg)
        self._frames["RGB"] = frame
        for idx, name in enumerate(("R", "G", "B")):
            var, evar, scale, entry = self._make_row(frame, name)
            scale.configure(command=lambda _v, i=idx: self._on_scale_rgb(i))
            entry.bind("<Return>",
                       lambda _e, i=idx: self._commit_entry_rgb(i))
            entry.bind("<FocusOut>",
                       lambda _e, i=idx: self._commit_entry_rgb(i))
            self._rgb_vars.append(var)
            self._rgb_entries.append((evar, entry, scale))

    def _build_hsv_frame(self):
        frame = tk.Frame(self.fields_host, bg=self._bg)
        self._frames["HSV"] = frame
        for idx, name in enumerate(("H", "S", "V")):
            var, evar, scale, entry = self._make_row(frame, name)
            scale.configure(from_=0.0, to=1.0, resolution=0.001,
                            command=lambda _v, i=idx: self._on_scale_hsv(i))
            entry.bind("<Return>",
                       lambda _e, i=idx: self._commit_entry_hsv(i))
            entry.bind("<FocusOut>",
                       lambda _e, i=idx: self._commit_entry_hsv(i))
            self._hsv_vars.append(var)
            self._hsv_entries.append((evar, entry, scale))

    def _build_hex_frame(self):
        bg, fg, line = self._bg, self._fg, self._line
        frame = tk.Frame(self.fields_host, bg=bg)
        self._frames["Hex"] = frame
        row = tk.Frame(frame, bg=bg)
        row.pack(fill="x", pady=8)
        tk.Label(row, text="HEX", bg=bg, fg=self._muted,
                 font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 8))
        self._hex_var = tk.StringVar(value="#000000")
        entry = tk.Entry(row, textvariable=self._hex_var, width=12, bg=line,
                         fg=fg, insertbackground=fg, relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=line,
                         highlightcolor=self._accent,
                         font=("Segoe UI", 13, "bold"), justify="center")
        entry.pack(side="left")
        entry.bind("<Return>", lambda _e: self._commit_hex())
        entry.bind("<FocusOut>", lambda _e: self._commit_hex())
        tk.Label(row, text="например #E11D48", bg=bg, fg=self._muted,
                 font=("Segoe UI", 9)).pack(side="left", padx=(10, 0))
        self._hex_entry = entry
        # пример-плашка цвета
        self._hex_swatch = tk.Label(row, text="", bg="#000000", width=5,
                                    height=1, bd=0, highlightthickness=1,
                                    highlightbackground=line)
        self._hex_swatch.pack(side="left", padx=(10, 0))

    def _restyle(self):
        bg, fg, muted, line, accent = (
            self._bg, self._fg, self._muted, self._line, self._accent)
        widgets = [self, self.canvas, self.dropper_btn.master, self.pick_hint,
                   self.fields_host, self.status, self.dropper_btn.master.master]
        for frame in self._frames.values():
            widgets.append(frame)
        try:
            self.configure(bg=bg, highlightbackground=line)
            self.canvas.configure(bg=bg)
            self.status.configure(bg=bg, fg=muted)
            self.pick_hint.configure(bg=bg, fg=muted)
            self.dropper_btn.configure(bg=line, fg=fg, activebackground=accent,
                                       activeforeground=_contrast_fg(accent))
            for lbl in self._tab_labels.values():
                lbl.configure(fg=fg)
        except tk.TclError:
            pass
        self._style_tabs()

    def _style_tabs(self):
        for name, lbl in self._tab_labels.items():
            if name == self._mode:
                lbl.configure(bg=self._accent,
                              fg=_contrast_fg(self._accent))
            else:
                lbl.configure(bg=self._line, fg=self._fg)
        self._frames[self._mode].tkraise()

    def set_mode(self, mode):
        if mode not in self._frames:
            return
        self._mode = mode
        self._style_tabs()
        self._refresh_fields()

    # --- отрисовка круга и шкалы ---
    def _wheel_geometry(self):
        size = self._size
        wh = size + 8
        cx = cy = 4 + size / 2.0
        radius = size / 2.0 - 3.0
        bar_left = size + 18
        bar_w = 18
        bar_top, bar_h = 4, wh - 8
        return size, wh, cx, cy, radius, bar_left, bar_w, bar_top, bar_h

    def _redraw_wheel(self):
        if Image is None or ImageTk is None:
            return
        # Круг зависит только от яркости V: при движении по кругу не пересобираем.
        if self._wheel_photo is not None and getattr(self, "_wheel_v", None) == self._v:
            return
        size, wh, cx, cy, radius, _bl, _bw, _bt, _bh = self._wheel_geometry()
        base = _wheel_base_rgba(size)
        if base is None:
            return
        rgb = base.convert("RGB")
        if self._v < 0.999:
            rgb = Image.blend(Image.new("RGB", rgb.size, (0, 0, 0)), rgb,
                              max(0.0, self._v))
        rgba = rgb.convert("RGBA")
        rgba.putalpha(base.getchannel("A"))
        self._wheel_photo = ImageTk.PhotoImage(rgba)
        self._wheel_v = self._v
        if self._wheel_img_id is None:
            self._wheel_img_id = self.canvas.create_image(
                4, 4, anchor="nw", image=self._wheel_photo)
        else:
            self.canvas.itemconfigure(self._wheel_img_id,
                                      image=self._wheel_photo)

    def _redraw_value_bar(self):
        if Image is None or ImageTk is None:
            return
        # Шкала зависит от тона и насыщенности: при движении по ней не пересобираем.
        key = (self._h, self._s, self._line)
        if self._value_photo is not None and getattr(self, "_bar_key", None) == key:
            return
        _size, _wh, _cx, _cy, _r, bar_left, bar_w, bar_top, bar_h = (
            self._wheel_geometry())
        bar = Image.new("RGB", (bar_w, bar_h))
        draw = ImageDraw.Draw(bar)
        for row in range(bar_h):
            vv = 1.0 - row / max(1, bar_h - 1)
            r, g, b = colorsys.hsv_to_rgb(self._h, self._s, vv)
            draw.line((0, row, bar_w - 1, row),
                      fill=(int(r * 255), int(g * 255), int(b * 255)))
        self._value_photo = ImageTk.PhotoImage(bar)
        self._bar_key = key
        if self._value_img_id is None:
            self._value_img_id = self.canvas.create_image(
                bar_left, bar_top, anchor="nw", image=self._value_photo)
            self._bar_border = self.canvas.create_rectangle(
                bar_left, bar_top, bar_left + bar_w, bar_top + bar_h,
                outline=self._line)
        else:
            self.canvas.itemconfigure(self._value_img_id,
                                      image=self._value_photo)
            self.canvas.itemconfigure(self._bar_border, outline=self._line)

    def _redraw_markers(self):
        _size, wh, cx, cy, radius, bar_left, bar_w, bar_top, bar_h = (
            self._wheel_geometry())
        theta = self._h * 2.0 * math.pi
        dist = self._s * radius
        x = cx + math.cos(theta) * dist
        y = cy + math.sin(theta) * dist
        if self._cursor_id is None:
            self._cursor_id = self.canvas.create_oval(
                x - 7, y - 7, x + 7, y + 7, outline="#000000", width=2.5)
            self._cursor_inner = self.canvas.create_oval(
                x - 6, y - 6, x + 6, y + 6, outline="#FFFFFF", width=2)
        else:
            self.canvas.coords(self._cursor_id, x - 8, y - 8, x + 8, y + 8)
            self.canvas.coords(self._cursor_inner, x - 6, y - 6, x + 6, y + 6)
        self.canvas.tag_raise(self._cursor_id)
        self.canvas.tag_raise(self._cursor_inner)
        ty = bar_top + (1.0 - self._v) * (bar_h - 2)
        color = rgb_to_hex(*hsv_to_rgb(self._h, self._s, self._v))
        if self._thumb_id is None:
            self._thumb_id = self.canvas.create_polygon(
                bar_left - 5, ty - 5, bar_left + bar_w + 5, ty - 5,
                bar_left + bar_w + 5, ty + 5, bar_left - 5, ty + 5,
                outline="#FFFFFF", width=2, fill=color)
        else:
            self.canvas.coords(
                self._thumb_id,
                bar_left - 5, ty - 5, bar_left + bar_w + 5, ty - 5,
                bar_left + bar_w + 5, ty + 5, bar_left - 5, ty + 5)
            self.canvas.itemconfigure(self._thumb_id, fill=color)
        self.canvas.tag_raise(self._thumb_id)

    def _refresh_canvas(self):
        if Image is None or ImageTk is None:
            # без Pillow: рисуем рамку, чтобы виджет не был пустым
            if self._wheel_img_id is None:
                size, wh, cx, cy, radius, *_rest = self._wheel_geometry()
                self._wheel_img_id = self.canvas.create_oval(
                    cx - radius, cy - radius, cx + radius, cy + radius,
                    outline=self._line)
                self._value_img_id = self.canvas.create_rectangle(
                    size + 18, 4, size + 36, wh - 4, outline=self._line)
            return
        self._redraw_wheel()
        self._redraw_value_bar()
        self._redraw_markers()

    # --- взаимодействие с кругом/шкалой ---
    def _in_bar(self, event):
        _size, _wh, _cx, _cy, _r, bar_left, bar_w, bar_top, bar_h = (
            self._wheel_geometry())
        return (bar_left - 5 <= event.x <= bar_left + bar_w + 5
                and bar_top - 5 <= event.y <= bar_top + bar_h + 5)

    def _canvas_press(self, event):
        self._drag_mode = "value" if self._in_bar(event) else "wheel"
        if self._drag_mode == "value":
            self._on_value(event)
        else:
            self._on_wheel(event)

    def _canvas_drag(self, event):
        if getattr(self, "_drag_mode", "") == "value":
            self._on_value(event)
        else:
            self._on_wheel(event)

    def _canvas_release(self, _event):
        self._drag_mode = None

    def _on_wheel(self, event):
        _size, _wh, cx, cy, radius, *_rest = self._wheel_geometry()
        dx, dy = event.x - cx, event.y - cy
        dist = math.hypot(dx, dy)
        if dist > 0.5:
            self._h = (math.atan2(dy, dx) / (2.0 * math.pi)) % 1.0
        self._s = min(1.0, dist / max(1.0, radius))
        self._changed()

    def _on_value(self, event):
        _size, _wh, _cx, _cy, _r, _bl, _bw, bar_top, bar_h = (
            self._wheel_geometry())
        frac = (event.y - bar_top) / max(1.0, bar_h - 1)
        self._v = max(0.0, min(1.0, 1.0 - frac))
        self._changed()

    def _nudge_value(self, delta):
        self._v = max(0.0, min(1.0, self._v + delta))
        self._changed()

    def _set_rgb(self, rgb, notify=True):
        r, g, b = (max(0, min(255, int(round(v)))) for v in rgb)
        self._h, self._s, self._v = rgb_to_hsv(r, g, b)
        self._changed(notify=notify)

    def _set_hsv(self, h, s, v, notify=True):
        self._h = max(0.0, min(1.0, h)) % 1.0
        self._s = max(0.0, min(1.0, s))
        self._v = max(0.0, min(1.0, v))
        self._changed(notify=notify)

    def _changed(self, notify=True):
        self._refresh_all(sync_fields=True)
        if notify:
            self._emit()

    def _emit(self):
        color = self.get_color()
        if color == self._last_color:
            return
        self._last_color = color
        self.status.configure(text=f"Текущий цвет: {color}")
        if self._on_change is not None:
            try:
                self._on_change(color)
            except Exception:
                pass

    # --- поля ---
    def _refresh_all(self, sync_fields=True):
        if not hasattr(self, "_hsv_vars"):
            return
        self._refresh_canvas()
        if sync_fields:
            self._refresh_fields()

    def _refresh_fields(self):
        if not hasattr(self, "_hsv_vars"):
            return
        self._sync = True
        try:
            r, g, b = hsv_to_rgb(self._h, self._s, self._v)
            for var, value in zip(self._rgb_vars, (r, g, b)):
                if int(round(var.get())) != value:
                    var.set(float(value))
            for (evar, _entry, scale), value in zip(self._rgb_entries,
                                                     (r, g, b)):
                evar.set(str(value))
                scale.configure(from_=0.0, to=255.0, resolution=1.0)
            for var, value in zip(self._hsv_vars,
                                  (self._h, self._s, self._v)):
                if abs(float(var.get()) - value) > 0.0005:
                    var.set(round(value, 3))
            for (evar, _entry, scale), value in zip(
                    self._hsv_entries, (self._h, self._s, self._v)):
                evar.set(f"{value:.3f}")
                scale.configure(from_=0.0, to=1.0, resolution=0.001)
            color = rgb_to_hex(r, g, b)
            if self._hex_var.get().upper() != color:
                self._hex_var.set(color)
            if hasattr(self, "_hex_swatch"):
                self._hex_swatch.configure(bg=color)
        finally:
            self._sync = False

    def _on_scale_rgb(self, idx):
        if self._sync:
            return
        try:
            values = [int(round(float(v.get()))) for v in self._rgb_vars]
        except (tk.TclError, ValueError):
            return
        self._set_rgb(values)

    def _on_scale_hsv(self, idx):
        if self._sync:
            return
        try:
            h, s, v = (float(x.get()) for x in self._hsv_vars)
        except (tk.TclError, ValueError):
            return
        self._set_hsv(h, s, v)

    def _commit_entry_rgb(self, idx):
        if self._sync:
            return
        try:
            evar = self._rgb_entries[idx][0]
            raw = evar.get().strip().replace(",", ".")
            value = max(0, min(255, int(round(float(raw)))))
        except (ValueError, IndexError):
            self._refresh_fields()
            return
        rgb = [int(round(float(v.get()))) for v in self._rgb_vars]
        rgb[idx] = value
        self._set_rgb(rgb)

    def _commit_entry_hsv(self, idx):
        if self._sync:
            return
        try:
            evar = self._hsv_entries[idx][0]
            raw = evar.get().strip().replace(",", ".")
            value = max(0.0, min(1.0, float(raw)))
        except (ValueError, IndexError):
            self._refresh_fields()
            return
        hsv = [float(v.get()) for v in self._hsv_vars]
        hsv[idx] = value
        self._set_hsv(*hsv)

    def _commit_hex(self):
        if self._sync:
            return
        color = parse_hex_color(self._hex_var.get())
        if not color:
            self._refresh_fields()
            return
        if color == self.get_color():
            return
        self.set_color(color, notify=True)

    # --- пипетка ---
    def start_eyedropper(self):
        if self._picking:
            self._cancel_pick()
            return
        self._picking = True
        self._pick_armed = False
        self.dropper_btn.configure(text="Отмена")
        self.pick_hint.configure(text="Кликни в любую точку экрана.\nEsc — отмена")
        self.status.configure(text="Пипетка: выбери точку на экране…")
        try:
            self.winfo_toplevel().configure(cursor="crosshair")
        except tk.TclError:
            pass
        self._poll_pick()

    def _cancel_pick(self):
        self._picking = False
        if self._pick_job is not None:
            try:
                self.after_cancel(self._pick_job)
            except Exception:
                pass
            self._pick_job = None
        try:
            self.dropper_btn.configure(text="⌖\nПипетка")
            self.pick_hint.configure(text="")
            self.winfo_toplevel().configure(cursor="")
        except tk.TclError:
            pass
        self.status.configure(text=f"Текущий цвет: {self.get_color()}")

    def _poll_pick(self):
        self._pick_job = None
        if not self._picking:
            return
        if not self.winfo_exists():
            return
        try:
            user32 = ctypes.windll.user32
            left_down = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
            esc_down = bool(user32.GetAsyncKeyState(0x1B) & 0x8000)
        except Exception:
            # не Windows: пипетка недоступна
            self._cancel_pick()
            return
        if esc_down:
            self._cancel_pick()
            return
        if not self._pick_armed:
            if not left_down:
                self._pick_armed = True
            self._pick_job = self.after(30, self._poll_pick)
            return
        if not left_down:
            self._pick_job = self.after(30, self._poll_pick)
            return
        self._finish_pick()

    def _finish_pick(self):
        if not self._picking:
            return
        try:
            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
            pt = POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            x, y = int(pt.x), int(pt.y)
        except Exception:
            self._cancel_pick()
            return
        color = capture_pixel(x, y)
        self._cancel_pick()
        if color:
            self.set_color(color, notify=True)
            self.status.configure(
                text=f"Пипетка взяла {color} в точке ({x}, {y})")

    def destroy(self):
        if self._pick_job is not None:
            try:
                self.after_cancel(self._pick_job)
            except Exception:
                pass
            self._pick_job = None
        self._picking = False
        os_cursor = None
        try:
            self.winfo_toplevel().configure(cursor=os_cursor or "")
        except Exception:
            pass
        super().destroy()


def capture_pixel(x, y):
    """Цвет пикселя экрана в (x, y) через mss (запасной вариант — ImageGrab)."""
    if mss is not None:
        try:
            with mss.mss() as sct:
                shot = sct.grab({"left": int(x), "top": int(y),
                                 "width": 1, "height": 1})
                data = shot.bgra
                return rgb_to_hex(data[2], data[1], data[0])
        except Exception:
            pass
    if ImageGrab is not None:
        try:
            pixel = ImageGrab.grab(bbox=(int(x), int(y), int(x) + 1,
                                         int(y) + 1), all_screens=True)
            r, g, b = pixel.convert("RGB").getpixel((0, 0))
            return rgb_to_hex(r, g, b)
        except Exception:
            pass
    return None
