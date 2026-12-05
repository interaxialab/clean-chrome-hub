"""Новогодняя тема «Чистый хром»: лёгкий снег поверх окна в стиле Obsidian True OLED.

- `seasonal_theme_available` / `seasonal_theme_enabled` — логика дат (тема гаснет сама с
  `SEASONAL_THEME_END_DATE`, сравнение по локальной дате) и пользовательского переключателя.
- `SnowField` — чистая модель без Tk: падающие снежинки, накопление снега «местами»
  на верхних краях карточек/кнопок (уступы) и смахивание курсором. Тестируется без окна.
- `SnowOverlay` — прозрачное (color-key) окно без рамки поверх клиентской области Хаба,
  полностью «прозрачное» для мыши (WS_EX_TRANSPARENT), ≤ 24 FPS, пауза и скрытие,
  когда окно свёрнуто, спрятано в трей или неактивно.
- `draw_snowflake` — минималистичная снежинка для логотипа вместо точки-акцента.
"""

import ctypes
import datetime
import math
import random
import sys
import time
import tkinter as tk

from core.constants import SEASONAL_THEME_END_DATE

SNOW_COLOR = '#e8eef6'
SNOW_COLOR_DIM = '#8ea3bd'
SNOW_KEY_COLOR = '#010203'  # цвет-ключ прозрачности оверлея (на OLED-чёрном не встречается)
SNOW_FPS = 24
SNOW_IDLE_POLL_MS = 700
SWEEP_MIN_SPEED = 260.0  # px/s — медленное ведение курсора снег не трогает


def seasonal_theme_available(today=None, end_date=SEASONAL_THEME_END_DATE):
    """True, пока локальная дата строго раньше `end_date` (с 1 марта 2027 — навсегда False)."""
    if today is None:
        today = datetime.date.today()
    elif isinstance(today, datetime.datetime):
        today = today.date()
    return today < end_date


def seasonal_theme_enabled(cfg, today=None, end_date=SEASONAL_THEME_END_DATE):
    """Тема включена: дата не истекла И пользователь не выключил переключатель (по умолчанию ВКЛ)."""
    if not seasonal_theme_available(today, end_date):
        return False
    return bool((cfg or {}).get('seasonal_theme', True))


class SnowLedge:
    """Горизонтальный уступ (верхний край карточки/кнопки), на котором копится снег."""

    def __init__(self, key, x1, x2, y, bin_w=4, max_h=9.0, rng=None):
        self.key = key
        self.x1 = float(min(x1, x2))
        self.x2 = float(max(x1, x2))
        self.y = float(y)
        self.bin_w = max(2, int(bin_w))
        n = max(1, int(math.ceil((self.x2 - self.x1) / self.bin_w)))
        self.heights = [0.0] * n
        rng = rng or random.Random()
        # «Местами»: гладкая случайная липкость — снег копится сугробами, а не ровным слоем
        self.stick = self._smooth_noise(n, rng)
        self.max_h = float(max_h)

    @staticmethod
    def _smooth_noise(n, rng):
        knots = max(2, n // 12 + 2)
        pts = [rng.random() for _ in range(knots)]
        out = []
        for i in range(n):
            t = (i / max(1, n - 1)) * (knots - 1)
            k = min(int(t), knots - 2)
            f = t - k
            f = f * f * (3 - 2 * f)
            v = pts[k] * (1 - f) + pts[k + 1] * f
            # Сжимаем: часть уступа почти не держит снег, часть — хорошо
            out.append(max(0.0, min(1.0, (v - 0.35) / 0.65)))
        return out

    def bin_at(self, x):
        if x < self.x1 or x >= self.x2:
            return -1
        return min(len(self.heights) - 1, int((x - self.x1) // self.bin_w))

    def height_at(self, x):
        i = self.bin_at(x)
        return self.heights[i] if i >= 0 else 0.0

    def cap(self, i):
        return self.max_h * (0.25 + 0.75 * self.stick[i])

    def add(self, i, amount):
        """Кладёт снег в ячейку i и слегка рассыпает по соседям (сугроб без столбиков)."""
        for j, share in ((i, 0.6), (i - 1, 0.2), (i + 1, 0.2)):
            if 0 <= j < len(self.heights):
                self.heights[j] = min(self.cap(j), self.heights[j] + amount * share)

    @property
    def total(self):
        return sum(self.heights)

    def outline(self, min_h=0.6):
        """Точки многоугольника всего уступа для Canvas (None, если снега почти нет)."""
        if max(self.heights, default=0.0) < min_h:
            return None
        pts = [self.x1, self.y]
        for i, h in enumerate(self.heights):
            cx = self.x1 + (i + 0.5) * self.bin_w
            pts.extend((cx, self.y - h))
        pts.extend((self.x2, self.y))
        return pts

    def clumps(self, min_h=1.0):
        """Отдельные сугробы-«шапки»: [[x, y, ...], ...] для участков, где снега ≥ min_h.

        Тонкий слой не рисуем, чтобы не было пунктирной полоски вдоль края карточки."""
        out = []
        run = []
        for i, h in enumerate(self.heights + [0.0]):
            if h >= min_h and i < len(self.heights):
                run.append(i)
                continue
            if len(run) >= 2:
                lx = self.x1 + run[0] * self.bin_w
                rx = self.x1 + (run[-1] + 1) * self.bin_w
                pts = [lx - self.bin_w, self.y]
                for j in run:
                    pts.extend((self.x1 + (j + 0.5) * self.bin_w, self.y - self.heights[j]))
                pts.extend((rx + self.bin_w, self.y))
                out.append(pts)
            run = []
        return out


class SnowField:
    """Модель снега в координатах клиентской области окна (без зависимости от Tk)."""

    def __init__(self, width, height, max_flakes=70, rng=None, max_pile=9.0):
        self.rng = rng or random.Random()
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.max_flakes = int(max_flakes)
        self.max_pile = float(max_pile)
        self.ledges = {}
        self.flakes = []  # [x, y, size, vy, phase, dim]
        self.puffs = []   # [x, y, vx, vy, life]
        self.dirty_ledges = set()
        self.melt_per_s = 0.0
        for _ in range(self.max_flakes):
            self.flakes.append(self._new_flake(initial=True))

    # --- геометрия ---
    def set_size(self, width, height):
        self.width = max(1, int(width))
        self.height = max(1, int(height))

    def set_ledges(self, spans):
        """spans: [(key, x1, x2, y)]. Снег сохраняется, если уступ не сдвинулся и не сменил ширину."""
        new = {}
        for key, x1, x2, y in spans:
            if x2 - x1 < 8:
                continue
            old = self.ledges.get(key)
            if old and abs(old.x1 - min(x1, x2)) < 0.5 and abs(old.x2 - max(x1, x2)) < 0.5 and abs(old.y - y) < 0.5:
                new[key] = old
            else:
                new[key] = SnowLedge(key, x1, x2, y, max_h=self.max_pile, rng=self.rng)
                self.dirty_ledges.add(key)
        for key in self.ledges:
            if key not in new:
                self.dirty_ledges.add(key)
        self.ledges = new

    # --- снежинки ---
    def _new_flake(self, initial=False):
        size = self.rng.choice((2, 2, 2, 3, 3, 4))
        y = self.rng.uniform(-self.height, self.height) if initial else self.rng.uniform(-30, -4)
        return [
            self.rng.uniform(0, self.width), y, size,
            self.rng.uniform(18, 34) + size * 6,      # скорость падения, px/s
            self.rng.uniform(0, math.tau),
            size == 2 and self.rng.random() < 0.5,     # тусклая «дальняя» снежинка
        ]

    def step(self, dt):
        dt = max(0.0, min(0.1, float(dt)))
        for f in self.flakes:
            prev_y = f[1]
            f[4] += dt * 1.3
            f[0] += math.sin(f[4]) * 12 * dt
            f[1] += f[3] * dt
            if not f[5]:
                landed = self._try_land(f, prev_y)
                if landed:
                    f[:] = self._new_flake()
                    continue
            if f[1] > self.height + 6 or f[0] < -10 or f[0] > self.width + 10:
                f[:] = self._new_flake()
        alive = []
        for p in self.puffs:
            p[2] *= (1 - 1.8 * dt)
            p[3] += 420 * dt
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[4] -= dt
            if p[4] > 0 and -20 < p[0] < self.width + 20 and p[1] < self.height + 10:
                alive.append(p)
        self.puffs = alive
        if self.melt_per_s > 0:
            for key, led in self.ledges.items():
                if led.total > 0:
                    led.heights = [max(0.0, h - self.melt_per_s * dt) for h in led.heights]
                    self.dirty_ledges.add(key)

    def _try_land(self, f, prev_y):
        for key, led in self.ledges.items():
            i = led.bin_at(f[0])
            if i < 0:
                continue
            surface = led.y - led.heights[i]
            if prev_y < surface <= f[1] + 0.001:
                if self.rng.random() < led.stick[i] * 0.85:
                    self.deposit(key, f[0], amount=0.45 + f[2] * 0.12)
                    return True
        return False

    def deposit(self, key, x, amount=0.6):
        led = self.ledges.get(key)
        if not led:
            return False
        i = led.bin_at(x)
        if i < 0:
            return False
        led.add(i, amount)
        self.dirty_ledges.add(key)
        return True

    # --- смахивание ---
    def sweep(self, x, y, vx=0.0, vy=0.0, radius=26.0):
        """Смахивает снег возле курсора (x, y). Возвращает объём снятого снега (px·ячейки)."""
        removed = 0.0
        speed = math.hypot(vx, vy)
        if speed <= 0:
            vx, speed = 1.0, 1.0
        dirx = vx / speed
        for key, led in self.ledges.items():
            top = led.y - max(led.heights, default=0.0) - 12
            if not (top <= y <= led.y + 8):
                continue
            if x < led.x1 - radius or x > led.x2 + radius:
                continue
            for i, h in enumerate(led.heights):
                if h <= 0:
                    continue
                cx = led.x1 + (i + 0.5) * led.bin_w
                d = abs(cx - x)
                if d > radius:
                    continue
                k = 1.0 - (d / radius) ** 2
                take = h * min(1.0, 0.35 + k)
                led.heights[i] = h - take
                removed += take
                if take > 0.8 and len(self.puffs) < 160:
                    for _ in range(1 + int(take // 2)):
                        self.puffs.append([
                            cx + self.rng.uniform(-2, 2), led.y - h + self.rng.uniform(0, h),
                            dirx * min(520.0, speed * 0.55) + self.rng.uniform(-60, 60),
                            -self.rng.uniform(90, 220),
                            self.rng.uniform(0.5, 0.9),
                        ])
            self.dirty_ledges.add(key)
        return removed

    @property
    def total_snow(self):
        return sum(led.total for led in self.ledges.values())


def _hwnd_of(win):
    if win is None:
        return 0
    try:
        return int(win.wm_frame(), 16)
    except Exception:
        try:
            return int(win.winfo_id())
        except Exception:
            return 0


class _User32:
    """Приватный WinDLL user32 (не мутируем глобальный ctypes.windll — правило AGENTS.md §4.2)."""

    def __init__(self):
        self.ok = False
        if sys.platform != 'win32':
            return
        try:
            u = ctypes.WinDLL('user32', use_last_error=True)
            self.GetForegroundWindow = u.GetForegroundWindow
            self.GetForegroundWindow.restype = ctypes.c_void_p
            self.GetForegroundWindow.argtypes = []
            self.GetWindowLongW = u.GetWindowLongW
            self.GetWindowLongW.restype = ctypes.c_long
            self.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            self.SetWindowLongW = u.SetWindowLongW
            self.SetWindowLongW.restype = ctypes.c_long
            self.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
            self.GetAncestor = u.GetAncestor
            self.GetAncestor.restype = ctypes.c_void_p
            self.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            self.ok = True
        except Exception:
            self.ok = False


GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
GA_ROOT = 2


class SnowOverlay:
    """Снег поверх клиентской области Хаба: прозрачное окно-слой, клики проходят насквозь.

    ledge_provider() -> [(key, widget)] — виджеты, на верхних краях которых копится снег.
    """

    def __init__(self, root, ledge_provider=None, fps=SNOW_FPS, max_flakes=70):
        self.root = root
        self.ledge_provider = ledge_provider or (lambda: [])
        self.frame_ms = max(16, int(1000 / max(1, fps)))
        self.max_flakes = max_flakes
        self.field = None
        self.win = None
        self.canvas = None
        self._user32 = _User32()
        self._running = False
        self._visible = False
        self._after_id = None
        self._last_t = 0.0
        self._geom = None
        self._flake_items = []
        self._flake_dim = []
        self._puff_items = []
        self._puff_shown = 0
        self._pile_items = {}
        self._last_motion = None
        self._motion_funcid = None
        self._ledge_tick = 0
        self._click_through_hwnd = None

    # --- жизненный цикл ---
    @property
    def running(self):
        return self._running

    def start(self):
        if self._running:
            return True
        if sys.platform != 'win32':
            return False
        try:
            self._create_window()
        except Exception:
            self._destroy_window()
            return False
        self._running = True
        if self._motion_funcid is None:
            self._motion_funcid = self.root.bind_all('<Motion>', self._on_motion, add='+')
        self._last_t = time.perf_counter()
        self._schedule(10)
        return True

    def stop(self):
        self._running = False
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        self._unbind_motion()
        self._destroy_window()
        self.field = None
        self._last_motion = None

    def _unbind_motion(self):
        """Снимает только свой обработчик <Motion> с тега 'all' (чужие bind_all не трогаем)."""
        funcid = self._motion_funcid
        self._motion_funcid = None
        if not funcid:
            return
        try:
            script = self.root.tk.call('bind', 'all', '<Motion>')
            lines = str(script).splitlines()
            keep = chr(10).join(line for line in lines if funcid not in line)
            self.root.tk.call('bind', 'all', '<Motion>', keep)
            self.root.deletecommand(funcid)
        except Exception:
            pass

    def _create_window(self):
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.configure(bg=SNOW_KEY_COLOR)
        win.attributes('-transparentcolor', SNOW_KEY_COLOR)
        win.transient(self.root)
        cv = tk.Canvas(win, bg=SNOW_KEY_COLOR, highlightthickness=0, bd=0)
        cv.pack(fill='both', expand=True)
        self.win = win
        self.canvas = cv
        win.update_idletasks()

    def _make_click_through(self):
        # Только на настоящее top-level окно слоя (GA_ROOT): у спрятанного overrideredirect-окна
        # wm_frame() ещё указывает на внутреннее дочернее окно, и WS_EX_LAYERED на нём даёт чёрный экран.
        if not self._user32.ok or not self.win:
            return
        try:
            self.win.update_idletasks()
            inner = self.win.winfo_id()
            hwnd = self._user32.GetAncestor(inner, GA_ROOT)
        except Exception:
            return
        if not hwnd or hwnd == inner or hwnd == self._click_through_hwnd:
            return  # рамка ещё не создана (повторим на следующем кадре) или стиль уже применён
        try:
            ex = self._user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ex |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            self._user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)
            self._click_through_hwnd = hwnd
        except Exception:
            pass

    def _destroy_window(self):
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
        self.win = None
        self.canvas = None
        self._click_through_hwnd = None
        self._visible = False
        self._geom = None
        self._flake_items = []
        self._flake_dim = []
        self._puff_items = []
        self._puff_shown = 0
        self._pile_items = {}

    def _schedule(self, ms):
        if self._running:
            self._after_id = self.root.after(ms, self._tick)

    # --- состояние окна-владельца ---
    def _root_active(self):
        try:
            if self.root.state() in ('iconic', 'withdrawn'):
                return False
        except Exception:
            return False
        if not self._user32.ok:
            return True
        try:
            fg = self._user32.GetForegroundWindow()
            if not fg:
                return False
            # Активен сам Хаб (диалоги — отдельные окна: снег прячется, чтобы не сыпать поверх них)
            return fg in (_hwnd_of(self.root), _hwnd_of(self.win))
        except Exception:
            return True

    def _set_visible(self, on):
        if not self.win or on == self._visible:
            return
        try:
            if on:
                self.win.deiconify()
                self._make_click_through()
                self._raise_above_root()
            else:
                self.win.withdraw()
        except Exception:
            pass
        self._visible = on

    def _raise_above_root(self):
        # Слой всегда над своим окном; если Хаб «поверх всех» — слой тоже
        try:
            self.win.attributes('-topmost', bool(self.root.attributes('-topmost')))
        except Exception:
            pass
        self.win.lift(self.root)

    def _sync_geometry(self):
        r = self.root
        x, y = r.winfo_rootx(), r.winfo_rooty()
        w, h = r.winfo_width(), r.winfo_height()
        geom = (w, h, x, y)
        if geom != self._geom:
            self._geom = geom
            self.win.geometry(f'{w}x{h}+{x}+{y}')
            self._raise_above_root()
            if self.field is None:
                self.field = SnowField(w, h, max_flakes=self.max_flakes)
            else:
                self.field.set_size(w, h)
            self._refresh_ledges()

    def _refresh_ledges(self):
        if self.field is None:
            return
        try:
            if not self.root.winfo_viewable():
                return  # окно спрятано/сворачивается — снег на уступах не трогаем
        except Exception:
            return
        spans = []
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        for key, w in self.ledge_provider():
            try:
                if not w.winfo_ismapped():
                    continue
                x1 = w.winfo_rootx() - rx
                y1 = w.winfo_rooty() - ry
                spans.append((key, x1 + 3, x1 + w.winfo_width() - 3, y1))
            except Exception:
                continue
        self.field.set_ledges(spans)

    # --- цикл анимации ---
    def _tick(self):
        self._after_id = None
        if not self._running or not self.win:
            return
        if not self._root_active():
            self._set_visible(False)
            self._schedule(SNOW_IDLE_POLL_MS)
            return
        try:
            self._sync_geometry()
            self._ledge_tick += 1
            if self._ledge_tick % 12 == 0:  # ~2 раза в секунду: баннеры/раскладка могли сдвинуть уступы
                self._refresh_ledges()
        except Exception:
            self._schedule(SNOW_IDLE_POLL_MS)
            return
        self._set_visible(True)
        if self._click_through_hwnd is None:
            self._make_click_through()
        now = time.perf_counter()
        dt = now - self._last_t if self._last_t else 0.04
        if dt > 0.5:  # после паузы не телепортируем снег
            dt = 0.04
        self._last_t = now
        self.field.step(dt)
        self._render()
        self._schedule(self.frame_ms)

    def _render(self):
        c = self.canvas
        fld = self.field
        # Прямые вызовы Tcl без обёрток tkinter: ~1 вызов на снежинку за кадр
        call = c.tk.call
        path = c._w
        items, dims = self._flake_items, self._flake_dim
        while len(items) < len(fld.flakes):
            f = fld.flakes[len(items)]
            items.append(c.create_oval(0, 0, 0, 0, fill=SNOW_COLOR_DIM if f[5] else SNOW_COLOR, outline=''))
            dims.append(bool(f[5]))
        for idx, f in enumerate(fld.flakes):
            item = items[idx]
            if dims[idx] != bool(f[5]):  # цвет меняем только у пересозданной снежинки другого «слоя»
                dims[idx] = bool(f[5])
                call(path, 'itemconfigure', item, '-fill', SNOW_COLOR_DIM if f[5] else SNOW_COLOR)
            s = f[2]
            call(path, 'coords', item, f[0], f[1], f[0] + s, f[1] + s)
        puffs = fld.puffs
        while len(self._puff_items) < len(puffs):
            self._puff_items.append(c.create_oval(0, 0, 0, 0, fill=SNOW_COLOR, outline=''))
        for idx, p in enumerate(puffs):
            call(path, 'coords', self._puff_items[idx], p[0], p[1], p[0] + 3, p[1] + 3)
        for idx in range(len(puffs), self._puff_shown):  # прячем только погасшие на этом кадре
            call(path, 'coords', self._puff_items[idx], -10, -10, -10, -10)
        self._puff_shown = len(puffs)
        if fld.dirty_ledges:
            for key in list(fld.dirty_ledges):
                led = fld.ledges.get(key)
                shapes = led.clumps() if led else []
                items = self._pile_items.setdefault(key, [])
                while len(items) < len(shapes):
                    items.append(c.create_polygon(0, 0, 0, 0, 0, 0, fill=SNOW_COLOR, outline='', smooth=True))
                while len(items) > len(shapes):
                    c.delete(items.pop())
                for item, pts in zip(items, shapes):
                    c.coords(item, *pts)
                if not items:
                    self._pile_items.pop(key, None)
            fld.dirty_ledges.clear()

    # --- смахивание мышью ---
    def _on_motion(self, e):
        if not self._running or not self._visible or self.field is None:
            return
        try:
            x = e.x_root - self.root.winfo_rootx()
            y = e.y_root - self.root.winfo_rooty()
        except Exception:
            return
        now = time.perf_counter()
        prev = self._last_motion
        self._last_motion = (x, y, now)
        if not prev:
            return
        dt = now - prev[2]
        if dt <= 0 or dt > 0.2:
            return
        vx = (x - prev[0]) / dt
        vy = (y - prev[1]) / dt
        if math.hypot(vx, vy) < SWEEP_MIN_SPEED:
            return
        # Интерполируем путь курсора, чтобы быстрый взмах не «перепрыгнул» сугроб
        steps = max(1, int(math.hypot(x - prev[0], y - prev[1]) // 10))
        for k in range(1, steps + 1):
            t = k / steps
            self.field.sweep(prev[0] + (x - prev[0]) * t, prev[1] + (y - prev[1]) * t, vx, vy)


def draw_snowflake(canvas, cx, cy, r, color, width=1.4):
    """Минималистичная 6-лучевая снежинка (замена точки-акцента у логотипа)."""
    items = []
    for k in range(6):
        a = math.pi / 2 + k * math.pi / 3
        ex, ey = cx + r * math.cos(a), cy - r * math.sin(a)
        items.append(canvas.create_line(cx, cy, ex, ey, fill=color, width=width, capstyle='round'))
        bx, by = cx + r * 0.58 * math.cos(a), cy - r * 0.58 * math.sin(a)
        for s in (-1, 1):
            b = a + s * 0.75
            items.append(canvas.create_line(
                bx, by, bx + r * 0.32 * math.cos(b), by - r * 0.32 * math.sin(b),
                fill=color, width=width, capstyle='round',
            ))
    return items
