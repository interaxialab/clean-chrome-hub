import ctypes
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# Токены Obsidian True OLED (вдохновлено Obsidian Linear: глубокий OLED-чёрный,
# тонкие 1px контуры, спокойный slate-текст и точечный sky/emerald акцент).
OLED_TOKENS = {
    'bg': '#000000',
    'card': '#0a0c10',
    'surface': '#11141b',
    'elevated': '#161b26',
    'hover': '#1a2130',
    'border': '#1a1f2c',
    'border_strong': '#2a3347',
    'fg': '#f8fafc',
    'fg_sec': '#94a3b8',
    'muted': '#64748b',
    'accent': '#38bdf8',
    'accent_hover': '#7dd3fc',
    'accent_fg': '#041524',
    'accent_soft': '#0a1e2e',
    'accent_border': '#184261',
    'good': '#34d399',
    'good_bg': '#061c15',
    'good_border': '#134636',
    'warn': '#fbbf24',
    'warn_bg': '#1c1505',
    'warn_border': '#4d380c',
    'bad': '#f87171',
    'bad_bg': '#220a0d',
    'bad_border': '#581a22',
    'btn': '#121620',
    'btn_alt': '#0d1017',
    'btn_hover': '#1b2232',
}

# Спокойные OLED-оттенки для цветовых меток (точка + мягкий бейдж заметки без визуального шума)
OLED_TAG_COLORS = {
    'none': {'label': 'Без цвета', 'dot': '#475569', 'pill_bg': '#11141b', 'pill_fg': '#94a3b8', 'pill_bd': '#222836'},
    'green': {'label': 'Зелёный', 'dot': '#34d399', 'pill_bg': '#071f17', 'pill_fg': '#6ee7b7', 'pill_bd': '#134737'},
    'blue': {'label': 'Синий', 'dot': '#38bdf8', 'pill_bg': '#091d2e', 'pill_fg': '#7dd3fc', 'pill_bd': '#174263'},
    'yellow': {'label': 'Жёлтый', 'dot': '#fbbf24', 'pill_bg': '#211805', 'pill_fg': '#fde68a', 'pill_bd': '#523c0d'},
    'orange': {'label': 'Оранжевый', 'dot': '#fb923c', 'pill_bg': '#241206', 'pill_fg': '#fdba74', 'pill_bd': '#592c0e'},
    'red': {'label': 'Красный', 'dot': '#f87171', 'pill_bg': '#240b0e', 'pill_fg': '#fca5a5', 'pill_bd': '#5c1a22'},
    'purple': {'label': 'Фиолетовый', 'dot': '#a78bfa', 'pill_bg': '#19102b', 'pill_fg': '#d8b4fe', 'pill_bd': '#3c2569'},
    'cyan': {'label': 'Бирюзовый', 'dot': '#22d3ee', 'pill_bg': '#071f24', 'pill_fg': '#67e8f9', 'pill_bd': '#134a57'},
}


def enable_hidpi():
    """Включает чёткий HiDPI-рендеринг на Windows 10/11 (без размытия шрифтов)."""
    if sys.platform != 'win32':
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def resolve_fonts(root):
    """Подбирает лучшие доступные системные шрифты на ПК пользователя без CDN."""
    try:
        avail = {f.lower(): f for f in tkfont.families(root)}
    except Exception:
        avail = {}

    def pick(candidates, fallback):
        for c in candidates:
            if c.lower() in avail:
                return avail[c.lower()]
        return fallback

    ui = pick(['Segoe UI Variable Text', 'Inter', 'Segoe UI'], 'Segoe UI')
    display = pick(['Segoe UI Variable Display', 'Space Grotesk', 'Segoe UI'], ui)
    mono = pick(['Cascadia Code', 'Cascadia Mono', 'JetBrains Mono', 'Consolas'], 'Consolas')
    return {'ui': ui, 'display': display, 'mono': mono}


def draw_rounded_rect(canvas, x1, y1, x2, y2, radius=8, **kwargs):
    r = max(1, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [
        x1 + r, y1,
        x1 + r, y1,
        x2 - r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kwargs)


def configure_oled_ttk_styles(root, fonts, tokens=OLED_TOKENS):
    style = ttk.Style(root)
    try:
        style.theme_use('clam')
    except Exception:
        pass
    style.configure(
        'Dark.TCombobox',
        fieldbackground=tokens['surface'],
        background=tokens['elevated'],
        foreground=tokens['fg'],
        arrowcolor=tokens['fg_sec'],
        bordercolor=tokens['border'],
        darkcolor=tokens['border'],
        lightcolor=tokens['border'],
        selectbackground=tokens['surface'],
        selectforeground=tokens['fg'],
        padding=(10, 6),
    )
    style.map(
        'Dark.TCombobox',
        fieldbackground=[('readonly', tokens['surface']), ('active', tokens['elevated']), ('disabled', tokens['card'])],
        foreground=[('readonly', tokens['fg']), ('active', tokens['fg'])],
        background=[('readonly', tokens['elevated']), ('active', tokens['hover'])],
        bordercolor=[('focus', tokens['accent']), ('hover', tokens['border_strong'])],
        selectbackground=[('readonly', tokens['surface'])],
        selectforeground=[('readonly', tokens['fg'])],
    )
    style.configure(
        'OLED.Vertical.TScrollbar',
        gripcount=0,
        background='#222836',
        darkcolor=tokens['card'],
        lightcolor=tokens['card'],
        troughcolor=tokens['card'],
        bordercolor=tokens['card'],
        arrowcolor=tokens['muted'],
        arrowsize=0,
        width=8,
        relief='flat',
    )
    style.map(
        'OLED.Vertical.TScrollbar',
        background=[('active', '#354057'), ('pressed', '#4b5a78')],
    )
    root.option_add('*TCombobox*Listbox.background', tokens['surface'])
    root.option_add('*TCombobox*Listbox.foreground', tokens['fg'])
    root.option_add('*TCombobox*Listbox.selectBackground', tokens['accent'])
    root.option_add('*TCombobox*Listbox.selectForeground', tokens['accent_fg'])
    root.option_add('*TCombobox*Listbox.font', (fonts['ui'], 9))


def make_oled_menu(parent, fonts, tokens=OLED_TOKENS):
    return tk.Menu(
        parent,
        tearoff=0,
        bg=tokens['surface'],
        fg=tokens['fg'],
        activebackground=tokens['hover'],
        activeforeground='#ffffff',
        disabledforeground=tokens['muted'],
        borderwidth=1,
        activeborderwidth=0,
        relief='flat',
        font=(fonts['ui'], 9),
    )


class OledButton(tk.Canvas):
    """Скруглённая минималистичная кнопка в стиле Obsidian OLED с hover-состояниями."""

    VARIANTS = {
        'primary': {
            'bg': '#38bdf8', 'hover': '#7dd3fc', 'press': '#0ea5e9',
            'fg': '#041524', 'bd': '#38bdf8', 'bd_hover': '#7dd3fc',
        },
        'emerald': {
            'bg': '#0a241c', 'hover': '#0f3429', 'press': '#071b15',
            'fg': '#34d399', 'bd': '#154d3b', 'bd_hover': '#227259',
        },
        'secondary': {
            'bg': '#11141b', 'hover': '#1a202d', 'press': '#0c0f15',
            'fg': '#f8fafc', 'bd': '#1f2636', 'bd_hover': '#334059',
        },
        'ghost': {
            'bg': '#0a0c10', 'hover': '#151a24', 'press': '#0f131b',
            'fg': '#94a3b8', 'fg_hover': '#f8fafc', 'bd': '#1a1f2c', 'bd_hover': '#2b3448',
        },
        'subtle': {
            'bg': '#000000', 'hover': '#121620', 'press': '#0a0c10',
            'fg': '#94a3b8', 'fg_hover': '#f8fafc', 'bd': '#000000', 'bd_hover': '#1f2636',
        },
        'accent_soft': {
            'bg': '#091d2e', 'hover': '#0f2c44', 'press': '#071624',
            'fg': '#38bdf8', 'bd': '#174263', 'bd_hover': '#25618e',
        },
        'danger': {
            'bg': '#220a0d', 'hover': '#330f14', 'press': '#1a0709',
            'fg': '#fca5a5', 'bd': '#581a22', 'bd_hover': '#7d2430',
        },
    }

    def __init__(
        self, parent, text='', command=None, variant='secondary',
        height=34, radius=9, padx=14, font=None, bg_parent=None, min_width=0,
    ):
        pbg = bg_parent if bg_parent is not None else parent.cget('bg')
        self._font_spec = font or ('Segoe UI', 9, 'bold')
        self._font_obj = tkfont.Font(root=parent, font=self._font_spec)
        self._text = text
        self._command = command
        self._variant = variant
        self._height = int(height)
        self._radius = int(radius)
        self._padx = int(padx)
        self._min_width = int(min_width)
        self._hovered = False
        self._pressed = False
        self._focused = False
        self._state = 'normal'
        w = self._measure_width()
        super().__init__(
            parent, width=w, height=self._height, bg=pbg,
            highlightthickness=0, bd=0, cursor='hand2', takefocus=1,
        )
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<ButtonPress-1>', self._on_press)
        self.bind('<ButtonRelease-1>', self._on_release)
        self.bind('<FocusIn>', self._on_focus_in)
        self.bind('<FocusOut>', self._on_focus_out)
        self.bind('<Return>', self._on_key_activate)
        self.bind('<space>', self._on_key_activate)
        self.bind('<Configure>', lambda _e: self._redraw())
        self._redraw()

    def _measure_width(self):
        tw = self._font_obj.measure(self._text) if self._text else 0
        return max(self._min_width, tw + self._padx * 2 + 8)

    def set_text(self, text):
        self._text = text
        super().configure(width=self._measure_width())
        self._redraw()

    def set_variant(self, variant):
        self._variant = variant
        self._redraw()

    def config(self, **kwargs):
        return self.configure(**kwargs)

    def configure(self, **kwargs):
        redraw = False
        if 'text' in kwargs:
            self._text = kwargs.pop('text')
            kwargs['width'] = self._measure_width()
            redraw = True
        if 'state' in kwargs:
            self._state = kwargs.pop('state')
            kwargs['cursor'] = 'arrow' if self._state == 'disabled' else 'hand2'
            kwargs['takefocus'] = 0 if self._state == 'disabled' else 1
            if self._state == 'disabled':
                self._focused = False
            redraw = True
        if 'variant' in kwargs:
            self._variant = kwargs.pop('variant')
            redraw = True
        if 'command' in kwargs:
            self._command = kwargs.pop('command')
        res = super().configure(**kwargs) if kwargs else None
        if redraw:
            self._redraw()
        return res

    def _on_enter(self, _e):
        if self._state == 'disabled':
            return
        self._hovered = True
        self._redraw()

    def _on_leave(self, _e):
        self._hovered = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _e):
        if self._state == 'disabled':
            return
        self._pressed = True
        self._redraw()

    def _on_release(self, e):
        if self._state == 'disabled':
            return
        was_pressed = self._pressed
        self._pressed = False
        self._redraw()
        if was_pressed and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            if self._command:
                self._command()

    def _on_focus_in(self, _e):
        if self._state == 'disabled':
            return
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _e):
        self._focused = False
        self._redraw()

    def _on_key_activate(self, _e=None):
        if self._state == 'disabled':
            return 'break'
        if self._command:
            self._command()
        return 'break'

    def _redraw(self):
        self.delete('all')
        w = max(self.winfo_width(), int(self['width']))
        h = max(self.winfo_height(), self._height)
        pal = self.VARIANTS.get(self._variant, self.VARIANTS['secondary'])
        bd_w = 1
        if self._state == 'disabled':
            fill = '#0d1017'
            bd = '#171b24'
            fg = '#475569'
        elif self._pressed:
            fill = pal['press']
            bd = pal.get('bd_hover', pal['bd'])
            fg = pal.get('fg_hover', pal['fg'])
        elif self._hovered:
            fill = pal['hover']
            bd = pal.get('bd_hover', pal['bd'])
            fg = pal.get('fg_hover', pal['fg'])
        else:
            fill = pal['bg']
            bd = pal['bd']
            fg = pal['fg']
        if self._focused and self._state != 'disabled':
            bd = '#ffffff' if self._variant == 'primary' else OLED_TOKENS['accent']
            bd_w = 2
        draw_rounded_rect(self, 1, 1, w - 2, h - 2, radius=self._radius, fill=fill, outline=bd, width=bd_w)
        self.create_text((w - 1) / 2, (h - 1) / 2, text=self._text, fill=fg, font=self._font_spec)


class OledDotPill(tk.Canvas):
    """Минималистичная капсула со статус-точкой (● Label) для AI-сервисов и слоёв защиты."""

    def __init__(
        self, parent, text='', dot_color='#64748b', command=None,
        bg_parent=None, height=26, font=None, padx=10,
    ):
        pbg = bg_parent if bg_parent is not None else parent.cget('bg')
        self._font_spec = font or ('Segoe UI', 8, 'bold')
        self._font_obj = tkfont.Font(root=parent, font=self._font_spec)
        self._text = text
        self._meta = ''
        self._dot = dot_color
        self._fg = '#cbd5e1'
        self._fill = '#0e1118'
        self._bd = '#1b2130'
        self._command = command
        self._height = int(height)
        self._padx = int(padx)
        self._hovered = False
        super().__init__(
            parent, width=self._measure_width(), height=self._height,
            bg=pbg, highlightthickness=0, bd=0,
            cursor='hand2' if command else 'arrow',
        )
        if command:
            self.bind('<Enter>', self._on_enter)
            self.bind('<Leave>', self._on_leave)
            self.bind('<Button-1>', lambda _e: self._command())
        self._redraw()

    def _measure_width(self):
        tw = self._font_obj.measure(self._text) if self._text else 0
        if self._meta:
            tw += self._font_obj.measure(self._meta) + 6
        return tw + self._padx * 2 + 18

    def set_state(self, text=None, dot_color=None, fg=None, fill=None, border=None, meta=None):
        if text is not None:
            self._text = text
        if meta is not None:
            self._meta = meta
        if dot_color is not None:
            self._dot = dot_color
        if fg is not None:
            self._fg = fg
        if fill is not None:
            self._fill = fill
        if border is not None:
            self._bd = border
        super().configure(width=self._measure_width())
        self._redraw()

    def _on_enter(self, _e):
        self._hovered = True
        self._redraw()

    def _on_leave(self, _e):
        self._hovered = False
        self._redraw()

    def _redraw(self):
        self.delete('all')
        w = max(self.winfo_width(), int(self['width']))
        h = self._height
        bd = '#334155' if self._hovered else self._bd
        fill = '#151b27' if self._hovered else self._fill
        draw_rounded_rect(self, 1, 1, w - 2, h - 2, radius=(h - 2) // 2, fill=fill, outline=bd, width=1)
        cy = (h - 1) / 2
        dx = self._padx
        r = 3.2
        self.create_oval(dx, cy - r, dx + r * 2, cy + r, fill=self._dot, outline='')
        self.create_text(dx + 12, cy, text=self._text, fill=self._fg, font=self._font_spec, anchor='w')
        if self._meta:
            mx = dx + 12 + self._font_obj.measure(self._text) + 6
            self.create_text(mx, cy, text=self._meta, fill='#64748b', font=self._font_spec, anchor='w')


class ProfileListView(tk.Frame):
    """Минималистичный OLED-список профилей на одном Canvas:
    без рубленых труб '|', с цветной точкой, бейджем [СЕЙФ], пилюлей заметки,
    hover-подсветкой, 3px sky-индикатором выбора и поддержкой клавиатуры/ПКМ."""

    ROW_H = 54

    def __init__(
        self, parent, fonts, tokens=OLED_TOKENS,
        on_select=None, on_double_click=None, on_right_click=None,
    ):
        super().__init__(
            parent, bg=tokens['card'],
            highlightbackground=tokens['border'], highlightthickness=1,
        )
        self.fonts = fonts
        self.tokens = tokens
        self.on_select = on_select
        self.on_double_click = on_double_click
        self.on_right_click = on_right_click

        self._rows = []
        self._meta_fn = lambda _d: {'color': 'none', 'note': '', 'home_country': ''}
        self._active_country = ''
        self._selected_idx = -1
        self._hover_idx = -1

        self._f_primary = tkfont.Font(root=self, family=fonts['ui'], size=10, weight='bold')
        self._f_secondary = tkfont.Font(root=self, family=fonts['ui'], size=9)
        self._f_badge = tkfont.Font(root=self, family=fonts['mono'], size=8, weight='bold')
        self._f_hint = tkfont.Font(root=self, family=fonts['ui'], size=8, weight='bold')
        self._f_mono_letter = tkfont.Font(root=self, family=fonts['ui'], size=9, weight='bold')

        self.sb = ttk.Scrollbar(self, orient='vertical', style='OLED.Vertical.TScrollbar')
        self.sb.pack(side='right', fill='y', padx=(0, 2), pady=4)

        self.canvas = tk.Canvas(
            self, bg=tokens['card'], highlightthickness=0, bd=0,
            yscrollcommand=self.sb.set, takefocus=1,
        )
        self.canvas.pack(side='left', fill='both', expand=True)
        self.sb.config(command=self.canvas.yview)

        self.canvas.bind('<Configure>', lambda _e: self._redraw())
        self.canvas.bind('<Motion>', self._on_motion)
        self.canvas.bind('<Leave>', self._on_leave)
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<Double-Button-1>', self._on_dbl_click)
        self.canvas.bind('<Button-3>', self._on_rclick)
        self.canvas.bind('<MouseWheel>', self._on_wheel)
        self.canvas.bind('<Up>', lambda _e: self._move_selection(-1))
        self.canvas.bind('<Down>', lambda _e: self._move_selection(1))
        self.canvas.bind('<Return>', self._on_return)

    def set_items(self, rows, meta_fn, select_dir=None, active_country=''):
        self._rows = list(rows or [])
        self._meta_fn = meta_fn
        self._active_country = (active_country or '').strip().upper()
        self._hover_idx = -1
        if not self._rows:
            self._selected_idx = -1
        else:
            sel = 0
            if select_dir:
                for i, r in enumerate(self._rows):
                    if r.get('dir') == select_dir:
                        sel = i
                        break
            elif 0 <= self._selected_idx < len(self._rows):
                sel = self._selected_idx
            self._selected_idx = sel
        self._redraw()
        if self._selected_idx >= 0:
            self._ensure_visible(self._selected_idx)

    def get_selected(self):
        if 0 <= self._selected_idx < len(self._rows):
            return self._rows[self._selected_idx]
        return None

    def curselection(self):
        return (self._selected_idx,) if 0 <= self._selected_idx < len(self._rows) else ()

    def _idx_at_y(self, event_y):
        cy = self.canvas.canvasy(event_y)
        idx = int((cy - 6) // self.ROW_H)
        if 0 <= idx < len(self._rows):
            return idx
        return -1

    def _on_motion(self, e):
        idx = self._idx_at_y(e.y)
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.canvas.config(cursor='hand2' if idx >= 0 else 'arrow')
            self._redraw()

    def _on_leave(self, _e):
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.canvas.config(cursor='arrow')
            self._redraw()

    def _on_click(self, e):
        self.canvas.focus_set()
        idx = self._idx_at_y(e.y)
        if idx >= 0:
            self._selected_idx = idx
            self._redraw()
            if self.on_select:
                self.on_select(self._rows[idx])

    def _on_dbl_click(self, e):
        idx = self._idx_at_y(e.y)
        if idx >= 0:
            self._selected_idx = idx
            self._redraw()
            if self.on_double_click:
                self.on_double_click(self._rows[idx])

    def _on_rclick(self, e):
        idx = self._idx_at_y(e.y)
        if idx >= 0:
            self._selected_idx = idx
            self._redraw()
            if self.on_right_click:
                self.on_right_click(e, self._rows[idx])

    def _on_return(self, _e):
        row = self.get_selected()
        if row and self.on_double_click:
            self.on_double_click(row)

    def _move_selection(self, delta):
        if not self._rows:
            return 'break'
        nxt = max(0, min(len(self._rows) - 1, self._selected_idx + delta))
        if nxt != self._selected_idx:
            self._selected_idx = nxt
            self._redraw()
            self._ensure_visible(nxt)
            if self.on_select:
                self.on_select(self._rows[nxt])
        return 'break'

    def _on_wheel(self, e):
        if not self._rows:
            return
        total_h = len(self._rows) * self.ROW_H + 12
        if total_h <= self.canvas.winfo_height():
            return
        units = -1 if e.delta > 0 else 1
        self.canvas.yview_scroll(units * 2, 'units')

    def _ensure_visible(self, idx):
        total_h = max(1, len(self._rows) * self.ROW_H + 12)
        view_h = max(1, self.canvas.winfo_height())
        if total_h <= view_h:
            return
        top_y = idx * self.ROW_H + 6
        bot_y = top_y + self.ROW_H
        y0, y1 = self.canvas.yview()
        cur_top = y0 * total_h
        cur_bot = y1 * total_h
        if top_y < cur_top:
            self.canvas.yview_moveto(max(0.0, (top_y - 6) / total_h))
        elif bot_y > cur_bot:
            self.canvas.yview_moveto(min(1.0, (bot_y - view_h + 6) / total_h))

    def _truncate(self, font_obj, text, max_px):
        if not text or max_px <= 20:
            return ''
        if font_obj.measure(text) <= max_px:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font_obj.measure(text[:mid] + '…') <= max_px:
                lo = mid
            else:
                hi = mid - 1
        return text[:max(1, lo)] + '…'

    def _redraw(self):
        c = self.canvas
        c.delete('all')
        w = max(320, c.winfo_width())
        total_h = max(c.winfo_height(), len(self._rows) * self.ROW_H + 12)
        c.configure(scrollregion=(0, 0, w, total_h))

        if not self._rows:
            c.create_text(
                w / 2, max(80, c.winfo_height() / 2),
                text='Профили не найдены — измените фильтр или нажмите «+ Аккаунт»',
                fill=self.tokens['muted'], font=(self.fonts['ui'], 10),
            )
            return

        pad_x = 8
        for i, row in enumerate(self._rows):
            y1 = 6 + i * self.ROW_H
            y2 = y1 + self.ROW_H - 4
            is_sel = (i == self._selected_idx)
            is_hov = (i == self._hover_idx)
            meta = self._meta_fn(row['dir'])
            ckey = meta.get('color', 'none')
            tag = OLED_TAG_COLORS.get(ckey, OLED_TAG_COLORS['none'])
            note = meta.get('note', '')
            is_vault = bool(row.get('is_vault'))

            if is_sel:
                row_bg = self.tokens['surface']
                row_bd = self.tokens['border_strong']
            elif is_hov:
                row_bg = '#0e1118'
                row_bd = '#1d2433'
            else:
                row_bg = self.tokens['card']
                row_bd = ''

            if row_bg != self.tokens['card'] or row_bd:
                draw_rounded_rect(c, pad_x, y1, w - pad_x, y2, radius=9, fill=row_bg, outline=row_bd, width=1 if row_bd else 0)
            elif i > 0:
                c.create_line(pad_x + 12, y1 - 2, w - pad_x - 12, y1 - 2, fill='#131722')

            if is_sel:
                draw_rounded_rect(c, pad_x + 2, y1 + 9, pad_x + 5, y2 - 9, radius=2, fill=self.tokens['accent'], outline='')

            # Верхняя строка: Email (или имя, если без email) + бейдж СЕЙФ / Profile N
            email = row.get('email') or ''
            name = row.get('name') or ''
            has_real_email = bool(email and not email.startswith('('))
            primary_txt = email if has_real_email else (name or row['dir'])
            sub_txt = name if (has_real_email and name and name != email) else ('' if has_real_email else email)

            # Монограмма в цвете метки (первая буква профиля) вместо простой точки
            dot_cx = pad_x + 25
            dot_cy = (y1 + y2) / 2
            ring_c = tag['dot'] if ckey != 'none' else '#2d3748'
            letter_c = tag['dot'] if ckey != 'none' else self.tokens['fg_sec']
            c.create_oval(dot_cx - 13, dot_cy - 13, dot_cx + 13, dot_cy + 13, fill=self.tokens['bg'], outline=ring_c, width=1.5)
            c.create_text(dot_cx, dot_cy, text=profile_monogram(primary_txt), fill=letter_c, font=self._f_mono_letter)
            if meta.get('pinned'):
                c.create_text(dot_cx + 12, dot_cy - 12, text='★', fill=self.tokens['warn'], font=self._f_badge)

            text_x = pad_x + 48
            right_reserve = 92 if (is_sel or is_hov) else 22

            badge_txt = 'СЕЙФ' if is_vault else row['dir']
            badge_w = self._f_badge.measure(badge_txt) + 14
            bound_cc = (meta.get('home_country') or '').strip().upper()
            bound_mismatch = bool(bound_cc and self._active_country and self._active_country != '?' and bound_cc != self._active_country)
            bound_txt = f"{bound_cc} ≠ {self._active_country}" if bound_mismatch else bound_cc
            bound_w = (self._f_badge.measure(bound_txt) + 14 + 6) if bound_txt else 0
            has_proxy = bool((meta.get('proxy_url') or '').strip())
            proxy_w = (self._f_badge.measure('PROXY') + 14 + 6) if has_proxy else 0
            max_primary_w = max(80, w - text_x - right_reserve - badge_w - bound_w - proxy_w - 14)
            p_draw = self._truncate(self._f_primary, primary_txt, max_primary_w)
            p_w = self._f_primary.measure(p_draw)

            top_y = y1 + 16
            c.create_text(text_x, top_y, text=p_draw, fill=self.tokens['fg'], font=self._f_primary, anchor='w')

            bx1 = text_x + p_w + 10
            bx2 = bx1 + badge_w
            if is_vault:
                draw_rounded_rect(c, bx1, top_y - 8, bx2, top_y + 8, radius=5, fill=self.tokens['accent_soft'], outline=self.tokens['accent_border'], width=1)
                c.create_text((bx1 + bx2) / 2, top_y, text=badge_txt, fill=self.tokens['accent'], font=self._f_badge)
            else:
                draw_rounded_rect(c, bx1, top_y - 8, bx2, top_y + 8, radius=5, fill='#121620', outline='#1e2536', width=1)
                c.create_text((bx1 + bx2) / 2, top_y, text=badge_txt, fill=self.tokens['muted'], font=self._f_badge)

            cur_bx = bx2
            if bound_txt:
                cx1 = cur_bx + 6
                cx2 = cx1 + self._f_badge.measure(bound_txt) + 14
                if bound_mismatch:
                    draw_rounded_rect(c, cx1, top_y - 8, cx2, top_y + 8, radius=5, fill=self.tokens['warn_bg'], outline=self.tokens['warn_border'], width=1)
                    c.create_text((cx1 + cx2) / 2, top_y, text=bound_txt, fill=self.tokens['warn'], font=self._f_badge)
                else:
                    draw_rounded_rect(c, cx1, top_y - 8, cx2, top_y + 8, radius=5, fill='#0c1824', outline='#1b3a54', width=1)
                    c.create_text((cx1 + cx2) / 2, top_y, text=bound_txt, fill='#7dd3fc', font=self._f_badge)
                cur_bx = cx2

            if has_proxy:
                px1 = cur_bx + 6
                px2 = px1 + self._f_badge.measure('PROXY') + 14
                draw_rounded_rect(c, px1, top_y - 8, px2, top_y + 8, radius=5, fill='#19102b', outline='#3c2569', width=1)
                c.create_text((px1 + px2) / 2, top_y, text='PROXY', fill='#d8b4fe', font=self._f_badge)

            # Нижняя строка: имя профиля + аккуратная пилюля заметки
            bot_y = y1 + 35
            cur_x = text_x
            if sub_txt:
                s_max = max(60, w - cur_x - right_reserve - (160 if note else 10))
                s_draw = self._truncate(self._f_secondary, sub_txt, s_max)
                c.create_text(cur_x, bot_y, text=s_draw, fill=self.tokens['fg_sec'], font=self._f_secondary, anchor='w')
                cur_x += self._f_secondary.measure(s_draw) + 10

            if note:
                n_max = max(60, w - cur_x - right_reserve - 16)
                n_draw = self._truncate(self._f_secondary, note, n_max)
                nw = self._f_secondary.measure(n_draw) + 14
                draw_rounded_rect(c, cur_x, bot_y - 8, cur_x + nw, bot_y + 8, radius=6, fill=tag['pill_bg'], outline=tag['pill_bd'], width=1)
                c.create_text(cur_x + 7, bot_y, text=n_draw, fill=tag['pill_fg'], font=self._f_secondary, anchor='w')

            if is_sel or is_hov:
                c.create_text(
                    w - pad_x - 14, dot_cy,
                    text='Открыть ↵' if is_sel else 'Открыть',
                    fill=self.tokens['accent'] if is_sel else self.tokens['muted'],
                    font=self._f_hint, anchor='e',
                )


# ===== Графика статуса: «Кольцо защиты» + «Пульс сети» =====

RING_LEVEL_COLORS = {
    'good': '#34d399',
    'warn': '#fbbf24',
    'bad': '#f87171',
    'off': '#1e2633',
    'pending': '#1a2130',
}


def profile_monogram(text):
    """Первая буква/цифра имени профиля для монограммы (СЕЙФ · Тесты → «Т», user@x → «U»)."""
    for part in (text or '').replace('·', ' ').split():
        if part.upper() == 'СЕЙФ':
            continue
        for ch in part:
            if ch.isalnum():
                return ch.upper()
    return '•'


def shield_ring_summary(levels):
    """levels: уровни 5 слоёв ('good'|'warn'|'bad'|'off'). → (активно, всего, цвет подписи)."""
    levels = list(levels or [])
    total = len(levels)
    good = sum(1 for lv in levels if lv == 'good')
    if any(lv == 'bad' for lv in levels):
        color = RING_LEVEL_COLORS['bad']
    elif total and good == total:
        color = RING_LEVEL_COLORS['good']
    else:
        color = RING_LEVEL_COLORS['warn']
    return good, total, color


def mix_hex(c1, c2, t):
    """Линейная смесь двух #rrggbb (t=0 → c1, t=1 → c2) для мягкого «дыхания» без альфы в Tk."""
    t = max(0.0, min(1.0, float(t)))
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{round(x + (y - x) * t):02x}' for x, y in zip(a, b))


def ru_plural(n, forms):
    """Русское склонение по числу: forms = ('сбой', 'сбоя', 'сбоев') → 1 сбой, 3 сбоя, 11 сбоев."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


class LatencyHistory:
    """Кольцевая история RTT фоновых проверок IP (запрос → первый байт по TLS, мс; None — проверка не прошла)."""

    def __init__(self, maxlen=20):
        self.maxlen = max(2, int(maxlen))
        self.values = []
        self.ip_changes = 0
        self._last_ip = ''

    def add(self, ms, ip=''):
        self.values.append(None if ms is None else max(0, int(ms)))
        if len(self.values) > self.maxlen:
            del self.values[:len(self.values) - self.maxlen]
        self.note_ip(ip)

    def note_ip(self, ip):
        """Учитывает смену IP без точки на графике (IP получен, но curl не отдал тайминг)."""
        if ip:
            if self._last_ip and ip != self._last_ip:
                self.ip_changes += 1
            self._last_ip = ip

    @property
    def last(self):
        for v in reversed(self.values):
            if v is not None:
                return v
        return None

    @property
    def failures(self):
        return sum(1 for v in self.values if v is None)

    def caption(self):
        if not self.values:
            return 'Пульс сети · ожидание'
        last = self.last
        last_txt = f'{last} мс' if last is not None else 'нет ответа'
        n = len(self.values)
        parts = [f'RTT {last_txt}', f"{n} {ru_plural(n, ('проверка', 'проверки', 'проверок'))}"]
        if self.failures:
            parts.append(f"{self.failures} {ru_plural(self.failures, ('сбой', 'сбоя', 'сбоев'))}")
        parts.append(f"{self.ip_changes} {ru_plural(self.ip_changes, ('смена', 'смены', 'смен'))} IP")
        return ' · '.join(parts)


def sparkline_points(values, width, height, pad=4):
    """Точки спарклайна: [(x, y)] для успешных замеров, None — разрыв (сбой проверки).

    Возвращает (points, fails): points — список (x, y) или None; fails — x-координаты сбоев."""
    n = len(values)
    if n == 0:
        return [], []
    nums = [v for v in values if v is not None]
    lo = min(nums) if nums else 0
    hi = max(nums) if nums else 1
    span = max(1, hi - lo)
    step = (width - 2 * pad) / max(1, n - 1)
    pts, fails = [], []
    for i, v in enumerate(values):
        x = pad + i * step if n > 1 else width / 2
        if v is None:
            pts.append(None)
            fails.append(x)
            continue
        y = height - pad - (v - lo) / span * (height - 2 * pad)
        pts.append((x, y))
    return pts, fails


class _BreathMixin:
    """Медленное «дыхание» (~10 FPS) только пока виджет виден; в трее/свёрнутом окне — пауза."""

    BREATH_MS = 100
    BREATH_PERIOD = 3.2

    def _breath_init(self):
        self._breath_t = 0.0
        self._breath_after = None
        self._breath_on = True
        self.bind('<Destroy>', self._breath_destroy, add='+')
        self._breath_after = self.after(self.BREATH_MS, self._breath_tick)

    def _breath_destroy(self, e):
        if e.widget is self and self._breath_after is not None:
            try:
                self.after_cancel(self._breath_after)
            except Exception:
                pass
            self._breath_after = None

    def _breath_tick(self):
        self._breath_after = None
        try:
            visible = bool(self.winfo_viewable())
        except tk.TclError:
            return
        if visible and self._breath_on:
            import math as _m
            self._breath_t += self.BREATH_MS / 1000.0
            phase = 0.5 - 0.5 * _m.cos(2 * _m.pi * self._breath_t / self.BREATH_PERIOD)
            self._breath_apply(phase)
            delay = self.BREATH_MS
        else:
            delay = 700
        try:
            self._breath_after = self.after(delay, self._breath_tick)
        except tk.TclError:
            pass

    def _breath_apply(self, phase):
        pass


class ShieldRing(_BreathMixin, tk.Canvas):
    """Кольцо защиты: 5 сегментов = слои (VPN Guard, Kill-Switch, AI Guard, Регион ОС, WebRTC),
    в центре страна выхода и счёт активных слоёв; внутренний контур мягко «дышит»."""

    def __init__(self, parent, fonts, size=64, bg_parent=None, command=None):
        pbg = bg_parent if bg_parent is not None else parent.cget('bg')
        super().__init__(parent, width=size, height=size, bg=pbg, highlightthickness=0, bd=0,
                         cursor='hand2' if command else 'arrow')
        self._size = size
        self._fonts = fonts
        self._levels = ['pending'] * 5
        self._center = '…'
        self._center_fg = '#94a3b8'
        self._breath_color = '#1a2130'
        self._pbg = pbg
        if command:
            self.bind('<Button-1>', lambda _e: command())
        self._redraw()
        self._breath_init()

    def set_layers(self, levels):
        lv = list(levels)[:5] + ['pending'] * max(0, 5 - len(levels))
        if lv != self._levels:
            self._levels = lv
            self._redraw()

    def set_center(self, text, color):
        if (text, color) != (self._center, self._center_fg):
            self._center = text or '…'
            self._center_fg = color
            self._redraw()

    @property
    def summary(self):
        known = [lv for lv in self._levels if lv != 'pending']
        return shield_ring_summary(known)

    def _redraw(self):
        self.delete('all')
        s = self._size
        m = 5
        n = len(self._levels)
        gap = 9
        for i, lv in enumerate(self._levels):
            start = 90 - i * (360 / n) - gap / 2
            self.create_arc(m, m, s - m, s - m, start=start, extent=-(360 / n - gap), style='arc',
                            outline=RING_LEVEL_COLORS.get(lv, RING_LEVEL_COLORS['off']), width=4.5)
        good, total, sub_c = self.summary
        self._breath_color = sub_c if total else '#38bdf8'
        r = s / 2 - 13
        self._breath_id = self.create_oval(s / 2 - r, s / 2 - r, s / 2 + r, s / 2 + r, outline=self._pbg, width=1)
        self.create_text(s / 2, s / 2 - 5, text=self._center, fill=self._center_fg,
                         font=(self._fonts['mono'], 11, 'bold'))
        self.create_text(s / 2, s / 2 + 10, text=f'{good}/{total}' if total else '·',
                         fill=sub_c, font=(self._fonts['ui'], 7, 'bold'))

    def _breath_apply(self, phase):
        self.itemconfigure(self._breath_id, outline=mix_hex(self._pbg, self._breath_color, 0.15 + 0.6 * phase))


class LatencySparkline(_BreathMixin, tk.Canvas):
    """Пульс сети: спарклайн задержки последних проверок IP + подпись; последняя точка «дышит»."""

    def __init__(self, parent, fonts, width=160, height=48, bg_parent=None):
        pbg = bg_parent if bg_parent is not None else parent.cget('bg')
        super().__init__(parent, width=width, height=height, bg=pbg, highlightthickness=0, bd=0)
        self._sw = width
        self._sh = height
        self._fonts = fonts
        self._pbg = pbg
        self._values = []
        self._caption = 'Пульс сети · ожидание'
        self._dot_id = None
        self._redraw()
        self._breath_init()

    def set_history(self, history):
        self._values = list(history.values)
        self._caption = history.caption()
        self._redraw()

    def _redraw(self):
        self.delete('all')
        gh = self._sh - 14
        self.create_line(2, gh, self._sw - 2, gh, fill='#141925')
        pts, fails = sparkline_points(self._values, self._sw, gh, pad=5)
        seg = []
        for p in pts + [None]:
            if p is None:
                if len(seg) >= 2:
                    self.create_line(*[c for xy in seg for c in xy], fill='#38bdf8', width=1.5)
                seg = []
            else:
                seg.append(p)
        for fx in fails:
            self.create_line(fx, gh - 4, fx, gh, fill='#f87171', width=2)
        self._dot_id = None
        last = next((p for p in reversed(pts) if p is not None), None)
        if last:
            x, y = last
            self._dot_id = self.create_oval(x - 3, y - 3, x + 3, y + 3, fill='#38bdf8', outline='')
        self.create_text(self._sw - 2, self._sh - 1, text=self._caption, anchor='se',
                         fill='#64748b', font=(self._fonts['ui'], 7))

    def _breath_apply(self, phase):
        if self._dot_id is not None:
            self.itemconfigure(self._dot_id, fill=mix_hex('#0a3a52', '#7dd3fc', phase))
