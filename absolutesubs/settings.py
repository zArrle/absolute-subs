"""The settings window. Every change is saved at once, and subtitles on the screen follow it."""
import math
import os
import random
import sys
import tkinter as tk
import webbrowser
from tkinter import ttk

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk

from . import __version__, config, texts, words
from .fonts import FAMILY, find_font, has_letters
from .log import log_quietly
from .programs import GAMES as PROGRAMS
from .starrail import LOOKS
from .startup import only_one
from .voices import GAMES
from .window import enable_dpi_awareness, installed

BACK, FIELD, LINE = "#1d202b", "#2a2e3c", "#343949"
TEXT, DIM, GOLD = "#ece5d8", "#9ba1b0", "#e6b450"
W, SCENE, SCENES = 460, 188, 112  # at 100 % scaling: the picture above; each of them if there are two games
LEFT = 24
NAMES = {"genshin": "Genshin Impact", "starrail": "Honkai: Star Rail"}
SHORT = {"genshin": "Genshin", "starrail": "Star Rail"}


def last_games():
    """The games played last (their files), newest first."""
    import json

    try:
        with open(os.path.join(config.USER, "learned", "games.json"), encoding="utf-8") as fh:
            return [x for x in json.load(fh) if isinstance(x, str)]
    except (OSError, ValueError):
        return []


def games_here():
    """[(game, its file)] of the games on this computer; Genshin if none is found."""
    found = {}
    for exe in last_games() + [installed(p) for p in PROGRAMS]:
        game = GAMES.get(os.path.basename(exe or "").lower(), (None,))[0]
        if game and os.path.basename(exe) in PROGRAMS and os.path.isfile(exe):
            found.setdefault(game, exe)
    return [(g, found[g]) for g in NAMES if g in found] or [("genshin", None)]


def scene(w, h, night=False):
    """A quiet evening to show the subtitles on, or the night after it (drawn here, not taken from a game)."""
    top, low = ((14, 17, 42), (92, 78, 142)) if night else ((38, 46, 84), (206, 140, 118))
    hills = ((62, 54, 104), (44, 40, 82), (28, 27, 58)) if night else ((132, 98, 120), (86, 72, 104), (47, 46, 74))
    im = Image.new("RGB", (1, h))
    for y in range(h):
        t = min(1.0, y / (h * 0.62)) ** 1.5
        im.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, low)))
    im = im.resize((w, h))
    rng, S = random.Random(9 if night else 4), 4
    if night:
        stars = Image.new("L", (w * S, h * S), 0)
        for _ in range(90):
            x, y, r = rng.uniform(0, w * S), rng.uniform(0, h * S * 0.62), rng.uniform(0.3, 1.0) * S * w / 460
            ImageDraw.Draw(stars).ellipse([x - r, y - r, x + r, y + r], fill=rng.randrange(90, 256))
        im.paste((236, 236, 255), mask=stars.resize((w, h), Image.BOX))
    else:
        glow = Image.new("L", (w, h), 0)
        ImageDraw.Draw(glow).ellipse([w * 0.55, h * 0.12, w * 0.55 + h * 0.3, h * 0.42], fill=255)
        im.paste((255, 214, 170), mask=glow.filter(ImageFilter.GaussianBlur(h * 0.07)).point(lambda v: v * 3 // 5))
        im.paste((255, 238, 212), mask=glow.filter(ImageFilter.GaussianBlur(h * 0.006)))
    for k, colour in enumerate(hills):
        y, points = h * (0.58 + 0.12 * k), [(0, h)]
        for i in range(0, 41):
            y = min(h * (0.72 + 0.12 * k), max(h * (0.46 + 0.13 * k), y + rng.uniform(-1, 1) * h * (0.055 - 0.012 * k)))
            points.append((w * i / 40, y))
        hill = Image.new("L", (w * S, h * S), 0)              # drawn larger, so its edge is smooth
        ImageDraw.Draw(hill).polygon([(x * S, y * S) for x, y in points + [(w, h)]], fill=255)
        im.paste(colour, mask=hill.resize((w, h), Image.BOX))
    shade = Image.linear_gradient("L").resize((w, h)).point(lambda v: max(0, v - 96) * 3 // 4)
    im.paste((22, 24, 36), mask=shade)
    return im


def globe(back, name, font, f, lit=False):
    """The button for the language of the window, on this piece of the picture: a globe and the language in its own
    words, so everybody finds it, whatever the rest is written in."""
    (w, h), S, ink = back.size, 4, (236, 229, 216)
    big = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle([0, 0, w * S - 1, h * S - 1], h * S // 2, fill=(20, 22, 32, 225 if lit else 150))
    r, x, y, line = 6 * f * S, 16 * f * S, h * S / 2, max(S, round(1.1 * f * S))
    for wide in (r, r * 0.45):
        d.ellipse([x - wide, y - r, x + wide, y + r], outline=ink, width=line)
    d.line([x - r, y, x + r, y], fill=ink, width=line)
    x, r = (w - 14 * f) * S, 3.4 * f * S
    d.polygon([(x - r, y - r / 2), (x + r, y - r / 2), (x, y + r / 2)], fill=(230, 180, 80))
    out = back.convert("RGBA")
    out.alpha_composite(big.resize((w, h), Image.LANCZOS))
    ImageDraw.Draw(out).text((round(28 * f), h / 2), name, font=font, fill=ink, anchor="lm")
    return out.convert("RGB")


class Window:
    def __init__(self):
        enable_dpi_awareness()
        self.cfg = config.load()
        r = self.root = tk.Tk()
        r.withdraw()
        r.configure(bg=BACK)
        r.resizable(False, False)
        self.f = f = max(1.0, r.winfo_fpixels("1i") / 96.0)
        icon = os.path.join(config.PROGRAM, "absolutesubs", "icon.ico")
        icon = icon if sys.platform == "win32" and os.path.exists(icon) else None
        if icon:
            r.iconbitmap(default=icon)
        self.games = games_here()
        self._scenes, self._images, self.body = [], {}, None
        self.preview = tk.Label(r, bd=0, bg=BACK, takefocus=True)
        self.preview.pack()
        self.lit = False                         # the globe on it, under the pointer
        for event in ("<Motion>", "<Leave>", "<Button-1>"):
            self.preview.bind(event, self._over_globe)
        for event, lit in (("<FocusIn>", True), ("<FocusOut>", False)):
            self.preview.bind(event, lambda _, lit=lit: self._light(lit))
        for event in ("<space>", "<Return>", "<Down>"):
            self.preview.bind(event, self._offer)
        self.menu, self.marked = tk.Menu(r, tearoff=False, bd=0, relief="flat"), tk.StringVar(r)
        for code, name in words.LANGUAGES.items():
            self.menu.add_radiobutton(label=name, value=code, variable=self.marked,
                                      command=lambda code=code: self._choose(code))
        self._speak(words.chosen(self.cfg))
        r.update_idletasks()                     # only now is its frame made: with everything in it, so never tiny
        if icon:
            self._dress(icon)
        over = r.winfo_reqheight() - self._room()
        if over > 0:                             # a low screen: the pictures give way
            w, h = self._scenes[0].size
            self._paint(max(h * 2 // 3, h - math.ceil(over / len(self.games))))
            self._draw()
            r.update_idletasks()
        self.size = w, h = r.winfo_reqwidth(), r.winfo_reqheight()
        self._stand((r.winfo_screenwidth() - w) // 2, max(0, (r.winfo_screenheight() - h) // 2 - int(20 * f)))
        r.title("Absolute Subs")                 # (only now can it be found, by a second click on the icon: see main)
        r.deiconify()
        r.attributes("-topmost", True)           # over the game and everything else, whoever has the keyboard now...
        r.lift()
        r.after(50, r.focus_force)
        r.after(600, lambda: r.attributes("-topmost", False))    # ...but it doesn't have to stay there
        r.bind("<Map>", lambda e: e.widget is r and r.after(50, self._whole))

    def _room(self):
        """How high it may be: the screen without the taskbar and the window's own title."""
        height = self.root.winfo_screenheight()
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes as wt

            free = wt.RECT()
            if ctypes.WinDLL("user32").SystemParametersInfoW(0x30, 0, ctypes.byref(free), 0):
                height = free.bottom - free.top
        return height - int(32 * self.f)

    def _paint(self, h):
        """The evening and the night, this high."""
        self._scenes = [scene(int(W * self.f), h, night=game == "starrail") for game, _ in self.games]

    def _stand(self, x, y):
        self.place = "{}x{}+{}+{}".format(*self.size, x, y)
        self.root.geometry(self.place)

    def _whole(self):
        """Whenever it has been shown: a window that had been put away could come back with nothing but its title."""
        r = self.root
        if r.state() == "normal" and (r.winfo_width() < self.size[0] - 2 or r.winfo_height() < self.size[1] - 2):
            r.geometry(self.place)

    def _dress(self, icon):
        """A dark title, and the icon in the very sizes of the title and the taskbar: Windows would stretch the small
        one for the taskbar."""
        import ctypes
        from ctypes import wintypes as wt

        self.root.update_idletasks()
        u = ctypes.WinDLL("user32")
        u.GetParent.argtypes, u.GetParent.restype = [wt.HWND], wt.HWND
        u.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
        u.LoadImageW.restype = wt.HANDLE
        u.SendMessageW.argtypes, u.SendMessageW.restype = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], ctypes.c_ssize_t
        hwnd, on = u.GetParent(self.root.winfo_id()), ctypes.c_int(1)
        ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(wt.HWND(hwnd), 20, ctypes.byref(on), 4)
        for which, size in ((0, 16), (1, 24)):
            n = round(size * self.f)
            u.SendMessageW(hwnd, 0x80, which, u.LoadImageW(None, icon, 1, n, n, 0x10))

    # ---------- the language of the window ----------
    def _speak(self, language):
        """Everything in it, in this language."""
        f = self.f
        self.language, self.words = language, words.of(language)
        self.font = (FAMILY.get(language, "Segoe UI"), 10)
        if self.body:
            self.body.destroy()
        self._images.clear()
        self.body = tk.Frame(self.root, bg=BACK)
        self.body.pack(fill="both")
        self.rows = tk.Frame(self.body, bg=BACK)
        self.rows.pack(fill="x", padx=int(LEFT * f), pady=(int(10 * f), int(4 * f)))
        self._build()
        if not self._scenes:
            self._paint(int((SCENES if len(self.games) > 1 else SCENE) * f))
        self._draw()

    def _put_globe(self, whole):
        """...on the picture; where it is goes into self.button."""
        f, name = self.f, words.LANGUAGES[self.language]
        font = self._font(self.games[0][1], self.language, name)
        font = ImageFont.truetype(font, round(11.5 * f)) if font else ImageFont.load_default(round(11 * f))
        w, h = int(font.getlength(name)) + int(53 * f), int(24 * f)
        x, y = whole.width - int(10 * f) - w, int(8 * f)
        self.button = x, y, x + w, y + h
        whole.paste(globe(whole.crop(self.button), name, font, f, self.lit), (x, y))

    def _light(self, lit):
        if lit != self.lit:
            self.lit = lit
            self._show()

    def _over_globe(self, e):
        """The pointer has moved over the picture above, or clicked there."""
        x0, y0, x1, y1 = self.button
        there = x0 <= e.x < x1 and y0 <= e.y < y1 and e.type != tk.EventType.Leave
        self.preview.config(cursor="hand2" if there else "")
        self._light(there)
        if there and e.type == tk.EventType.ButtonPress:
            self._offer()

    def _offer(self, _=None):
        """All of them, each in its own words."""
        self.marked.set(self.language)
        self.menu.config(bg=FIELD, fg=TEXT, activebackground=GOLD, activeforeground=BACK, selectcolor=GOLD, font=self.font)
        try:
            self.menu.tk_popup(self.preview.winfo_rootx() + self.button[0],
                               self.preview.winfo_rooty() + self.button[3] + int(2 * self.f))
        finally:
            self.menu.grab_release()

    def _choose(self, language):
        """The one of Windows is followed again when it is chosen here."""
        self.lit = False
        if language == self.language:
            return self._show()
        self._keep(window_language="" if language == words.language() else language)
        self._speak(language)
        r = self.root
        r.update_idletasks()
        self.size = r.winfo_reqwidth(), r.winfo_reqheight()
        self._stand(r.winfo_x(), r.winfo_y())

    # ---------- rows ----------
    def _row(self, key):
        f = self.f
        if self.rows.winfo_children():
            tk.Frame(self.rows, bg=LINE, height=max(1, int(f))).pack(fill="x")
        row = tk.Frame(self.rows, bg=BACK, height=int(46 * f))
        row.pack(fill="x")
        row.pack_propagate(False)
        tk.Label(row, text=self.words[key], bg=BACK, fg=TEXT, font=self.font).pack(side="left")
        return row

    def _field(self, key):
        """A row whose control is as wide as those of the other rows."""
        box = tk.Frame(self._row(key), bg=BACK, width=int(210 * self.f), height=int(30 * self.f))
        box.pack(side="right")
        box.pack_propagate(False)
        return box

    def _build(self):
        f, cfg = self.f, self.cfg
        # language
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("S.TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TEXT, arrowcolor=GOLD,
                        bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, selectbackground=FIELD,
                        selectforeground=TEXT, padding=(int(5 * f), 0), arrowsize=int(13 * f))
        style.map("S.TCombobox", fieldbackground=[("readonly", FIELD)], background=[("active", LINE)],
                  bordercolor=[("focus", GOLD)])
        for option, value in (("background", FIELD), ("foreground", TEXT), ("selectBackground", GOLD),
                              ("selectForeground", BACK), ("font", self.font), ("borderWidth", 0)):
            self.root.option_add(f"*TCombobox*Listbox.{option}", value)
        have = [x for x in words.LANGUAGES if any(
            os.path.exists(os.path.join(texts.folder(GAMES[p.lower()][0]), f"{x}.json.gz")) for p in PROGRAMS)]
        codes = [""] + have
        box = ttk.Combobox(self._field("language"), style="S.TCombobox", state="readonly", font=self.font,
                           height=len(codes), values=[self.words["as_game"]] + [words.LANGUAGES[x] for x in have])
        box.current(codes.index(cfg["text_language"]) if cfg["text_language"] in codes else 0)
        box.pack(fill="both", expand=True)

        def language(_):
            box.selection_clear()
            self._save(text_language=codes[box.current()])

        box.bind("<<ComboboxSelected>>", language)
        # size
        row = self._field("size")
        self.percent = tk.Label(row, bg=BACK, fg=DIM, font=self.font, width=6, anchor="e")
        self.percent.pack(side="right")
        self._slider(row, 0.7, 1.6, cfg["text_scale"])
        # what the characters call you
        row = self._field("nickname")
        row.config(bg=FIELD, highlightthickness=max(1, int(f)), highlightbackground=FIELD)
        name = tk.Entry(row, bg=FIELD, fg=TEXT, insertbackground=TEXT, relief="flat", font=self.font,
                        highlightthickness=0)
        name.pack(fill="both", expand=True, padx=int(5 * f))
        hint = self.words["nickname_hint"]

        def show_hint(_=None):
            row.config(highlightbackground=FIELD)
            if not name.get():
                name.config(fg=DIM)
                name.insert(0, hint)

        def hide_hint(_):
            if name.get() == hint and name.cget("fg") == DIM:
                name.delete(0, "end")
            name.config(fg=TEXT)
            row.config(highlightbackground=GOLD)

        def typed(_):
            if name.get().strip() != self.cfg["nickname"]:
                self._save(nickname=name.get().strip())

        name.insert(0, cfg["nickname"])
        show_hint()
        name.bind("<FocusIn>", hide_hint)
        name.bind("<FocusOut>", show_hint)
        name.bind("<KeyRelease>", typed)
        # on or off
        for key, field in (("names", "show_speaker"), ("enemies", "ordinary_enemies"), ("background", None),
                           ("recordings", "in_recordings")):
            row = self._row(key)
            if field:
                self._switch(row, bool(cfg[field]), lambda on, field=field: self._save(**{field: on}))
            else:                                                 # for each of the games on this computer by itself
                for game, _ in reversed(self.games):
                    self._switch(row, bool(config.of(cfg, game)["background"]),
                                 lambda on, game=game: self._save(game, background=on),
                                 SHORT[game] if len(self.games) > 1 else None)
        if sys.platform == "win32" and not config.PORTABLE:       # (that would leave a trace in Windows)
            from . import startup

            self._switch(self._row("windows"), startup.with_windows(), startup.set_with_windows)
        # the bottom
        foot = tk.Frame(self.body, bg=BACK)
        foot.pack(fill="x", padx=int(LEFT * f), pady=(int(6 * f), int(16 * f)))
        small = (self.font[0], 9)
        tk.Label(foot, text=self.words["hello"], bg=BACK, fg=DIM, font=small, justify="left").pack(side="left")
        new = texts.newer_program()
        link = tk.Label(foot, text=self.words["new"].format(new) if new else f"v{__version__}", bg=BACK,
                        fg=GOLD if new else DIM, font=small, cursor="hand2")
        link.pack(side="right")
        link.bind("<Button-1>", lambda _: webbrowser.open(texts.PAGE + ("/releases/latest" if new else "")))

    def _switch(self, row, on, changed, name=None):
        """At the right end of a row. name: there are several, and this is written below it."""
        f = self.f
        w, h = int(40 * f), int(22 * f)
        look = {}
        for state in (False, True):
            big = Image.new("RGBA", (w * 4, h * 4), (0, 0, 0, 0))
            d = ImageDraw.Draw(big)
            d.rounded_rectangle([0, 0, w * 4 - 1, h * 4 - 1], h * 2, fill=GOLD if state else "#454b5e")
            r, x = h * 4 * 0.38, (w * 4 - h * 2) if state else h * 2
            d.ellipse([x - r, h * 2 - r, x + r, h * 2 + r], fill="#ffffff" if state else "#c3c8d4")
            look[state] = ImageTk.PhotoImage(big.resize((w, h), Image.LANCZOS), master=self.root)
        self._images[f"switch {len(self._images)}"] = look
        whole = row
        if name:
            whole = tk.Frame(row, bg=BACK, cursor="hand2")
            whole.pack(side="right", padx=(int(14 * f), 0))
            tk.Label(whole, text=name, bg=BACK, fg=DIM, font=(self.font[0], 8), bd=0, pady=0).pack(side="bottom")
        button = tk.Label(whole, image=look[on], bg=BACK, cursor="hand2", takefocus=True, bd=0)
        button.pack(side="top" if name else "right")
        state = [on]

        def flip(_):
            state[0] = not state[0]
            button.config(image=look[state[0]])
            changed(state[0])

        for part in (whole, *whole.winfo_children()):
            part.bind("<Button-1>", flip)
        button.bind("<space>", flip)

    def _slider(self, row, low, high, value):
        f = self.f
        w, h, pad = int(158 * f), int(30 * f), int(8 * f)
        c = tk.Canvas(row, width=w, height=h, bg=BACK, highlightthickness=0, cursor="hand2")
        c.place(x=-pad + int(7 * f), y=0)
        y, r, t = h / 2, 7 * f, max(2, int(3 * f))
        c.create_line(pad, y, w - pad, y, fill="#454b5e", width=t, capstyle="round")
        done = c.create_line(pad, y, pad, y, fill=GOLD, width=t, capstyle="round")
        knob = ImageTk.PhotoImage(self._dot(int(2 * r)), master=self.root)
        self._images["knob"] = knob
        dot = c.create_image(pad, y, image=knob)

        def show(v):
            x = pad + (v - low) / (high - low) * (w - 2 * pad)
            c.coords(done, pad, y, x, y)
            c.coords(dot, x, y)
            self.percent.config(text=f"{round(v * 100)} %")

        def move(e):
            v = low + min(1.0, max(0.0, (e.x - pad) / (w - 2 * pad))) * (high - low)
            v = round(v * 20) / 20
            if v != self.cfg["text_scale"]:
                show(v)
                self._save(text_scale=v)

        show(min(high, max(low, float(value))))
        c.bind("<Button-1>", move)
        c.bind("<B1-Motion>", move)

    @staticmethod
    def _dot(size):
        big = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
        ImageDraw.Draw(big).ellipse([2, 2, size * 4 - 3, size * 4 - 3], fill="#ffffff")
        return big.resize((size, size), Image.LANCZOS)

    # ---------- the picture above ----------
    def _draw(self):
        """The same words the way each of the games shows them."""
        w, h = self._scenes[0].size
        whole = Image.new("RGB", (w, h * len(self.games)))
        k = w / 1080.0                   # as if the middle of the game's picture were shown
        who, sample = self.words["sample_who"], self.words["sample"]
        for n, ((game, exe), back) in enumerate(zip(self.games, self._scenes)):
            font = self._font(exe, self.cfg["text_language"] or "EN", who + sample)
            strip = LOOKS[game](config.of(self.cfg, game), font, w, 3 * h, k, int(1.7 * h)).render(
                [{"speaker": who, "text": sample, "battle": True}])
            box = strip.getbbox() or (0, 0, w, h)
            words_ = strip.crop((0, box[1], w, min(box[3], box[1] + h)))
            shot = back.convert("RGBA")
            shot.alpha_composite(words_, (0, max(0, min(h - words_.height, int(h * 0.62) - words_.height // 2))))
            if len(self.games) > 1:
                name = ImageFont.truetype(font, int(10.5 * self.f)) if font else ImageFont.load_default(int(10 * self.f))
                ImageDraw.Draw(shot).text((int(14 * self.f), int(9 * self.f)), NAMES[game], font=name, fill=(236, 229, 216, 200))
            whole.paste(shot.convert("RGB"), (0, n * h))
        self.picture = whole
        self._show()

    def _show(self):
        self.shown = self.picture.copy()
        self._put_globe(self.shown)
        self._images["preview"] = ImageTk.PhotoImage(self.shown, master=self.root)
        self.preview.config(image=self._images["preview"])

    def _font(self, exe, language, text):
        """The font of the subtitles; if it can't write this (which is in the language of the window), another one."""
        fonts = [find_font(self.cfg, exe, language), find_font(self.cfg, exe, self.language), find_font({}, None, self.language)]
        return next((x for x in fonts if x and has_letters(x, text)), fonts[0])

    def _keep(self, game=None, **changes):
        """game: only in this one"""
        config.change(self.cfg, game, changes)
        try:
            config.save(game, **changes)
        except OSError as e:
            print(f"couldn't save the settings: {e}")

    def _save(self, game=None, **changes):
        self._keep(game, **changes)
        self._draw()


def main():
    if not only_one("AbsoluteSubsSettings"):
        if sys.platform == "win32":      # it is open already: bring it to the front
            import ctypes

            u = ctypes.WinDLL("user32")
            u.FindWindowW.restype = ctypes.c_void_p
            hwnd = u.FindWindowW("TkTopLevel", "Absolute Subs")
            if hwnd and u.IsWindowVisible(ctypes.c_void_p(hwnd)):
                if u.IsIconic(ctypes.c_void_p(hwnd)):
                    u.ShowWindow(ctypes.c_void_p(hwnd), 9)
                for place in (-1, -2):           # over everything, and then an ordinary window again
                    u.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(place), 0, 0, 0, 0, 0x13)
                u.SetForegroundWindow(ctypes.c_void_p(hwnd))
        return 0
    log_quietly("settings")
    if sys.platform == "win32":          # a button of its own in the taskbar, with our icon instead of Python's
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p("zArrle.AbsoluteSubs"))
    Window().root.mainloop()
    return 0
