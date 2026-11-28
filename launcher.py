import io
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from tkinter import Canvas, filedialog

import customtkinter as ctk
import minecraft_launcher_lib as mll
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageOps, ImageTk

if os.name == "nt":  # Windows: hiçbir alt süreç cmd/konsol penceresi açmasın
    _popen_init = subprocess.Popen.__init__

    def _quiet_popen(self, *a, **k):
        k["creationflags"] = k.get("creationflags", 0) | 0x08000000  # CREATE_NO_WINDOW
        _popen_init(self, *a, **k)
    subprocess.Popen.__init__ = _quiet_popen

APP = "Aexis Client"
BASE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
# Tüm veriler %APPDATA%\AexisClient içinde tutulur (masaüstü/exe yanı temiz kalır)
DATA = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AexisClient")
MC_DIR = os.path.join(DATA, "game")
INST_DIR = os.path.join(MC_DIR, "instances")
CFG = os.path.join(DATA, "launcher.json")
for _name in ("AxarLauncher", "Ae" + "xarLauncher"):  # eski adlarla oluşmuş klasör varsa taşı
    _old = os.path.join(os.path.dirname(DATA), _name)
    if os.path.isdir(_old) and not os.path.exists(DATA):
        try:
            shutil.move(_old, DATA)
        except Exception:
            pass
os.makedirs(DATA, exist_ok=True)
# eski sürümden kalan exe yanındaki dosyaları taşı
try:
    for _n in ("game", "launcher.json"):
        _o, _t = os.path.join(BASE, _n), os.path.join(DATA, _n)
        if os.path.exists(_o) and not os.path.exists(_t) and os.path.abspath(BASE) != os.path.abspath(DATA):
            shutil.move(_o, _t)
except Exception:
    pass
os.makedirs(INST_DIR, exist_ok=True)
BG_DIR = os.path.join(DATA, "backgrounds")  # kendi görsellerini buraya atabilirsin
os.makedirs(BG_DIR, exist_ok=True)
LOG_DIR = os.path.join(DATA, "logs")
LOG_FILE = os.path.join(LOG_DIR, "launch.log")
START_WAIT = 15  # oyun bu süreden önce kapanırsa "açılamadı" sayılır
BUILTIN_BG = [("Gün batımı", "assets/bg1.jpg"), ("Gece", "assets/bg2.jpg"), ("Nether", "assets/bg_nether.jpg"),
              ("End", "assets/bg_end.jpg"), ("Mağara", "assets/bg_cave.jpg")]

BG, SIDE, CARD, CARD2 = "#0a0e1a", "#0d1322", "#131a2d", "#1b2542"
ACC, ACC_H, TXT, MUT, RED = "#2bb6ff", "#6fcfff", "#e8eefc", "#8794b5", "#e5484d"
W, H, RAIL, TOP = 1200, 720, 88, 64
CW, CH = W - RAIL, H
PILL, EDGE = "#0c1120", "#222b44"

API = "https://api.modrinth.com/v2"
UA = {"User-Agent": "AexisClient/1.0"}
CATS = [("Tümü", ""), ("Optimizasyon", "optimization"), ("Dekorasyon", "decoration"), ("Ekipman", "equipment"),
        ("Yemek", "food"), ("Oyun mekaniği", "game-mechanics"), ("Kütüphane", "library"), ("Büyü", "magic"),
        ("Macera", "adventure"), ("Teknoloji", "technology"), ("Araçlar", "utility"), ("Dünya üretimi", "worldgen")]
SORTS = {"En çok indirilen": "downloads", "Takip edilen": "follows", "En yeni": "newest", "Güncellenen": "updated"}
PACK = ["fabric-api", "sodium", "lithium", "ferrite-core", "entityculling", "immediatelyfast", "iris", "modmenu"]
JVM_OPT = ["-XX:+UnlockExperimentalVMOptions", "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=200", "-XX:+DisableExplicitGC",
           "-XX:G1NewSizePercent=30", "-XX:G1ReservePercent=20"]
DEFAULTS = {"version": "1.21.1", "username": "Player", "fabric": True, "ram": 4, "jvm_opt": True,
            "bg": "auto"}


def res(p):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), p)


def load_cfg():
    c = dict(DEFAULTS)
    try:
        with open(CFG, encoding="utf-8") as f:
            c.update(json.load(f))
    except Exception:
        pass
    return c


def save_cfg(c):
    with open(CFG, "w", encoding="utf-8") as f:
        json.dump(c, f)


def http(url, binary=False, timeout=25):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        d = r.read()
    return d if binary else json.loads(d)


def api(path, **p):
    q = urllib.parse.urlencode({k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in p.items()})
    return http(f"{API}{path}?{q}")


def fmt(n):
    return f"{n/1e6:.1f}M" if n >= 1e6 else f"{n/1e3:.0f}K" if n >= 1e3 else str(n)


def bg_list():
    out = list(BUILTIN_BG)
    try:
        for f in sorted(os.listdir(BG_DIR)):
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                out.append((os.path.splitext(f)[0], os.path.join(BG_DIR, f)))
    except OSError:
        pass
    return out


def bg_file(p):
    return p if os.path.isabs(p) else res(p)


def cover(img, w, h):
    r = max(w / img.width, h / img.height)
    im = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
    l, t = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((l, t, l + w, t + h))


# ---------- örnek (instance) ve mod yönetimi: her sürümün kendi mods klasörü var ----------
def inst_dir(c):
    d = os.path.join(INST_DIR, f"{c['version']}-{'fabric' if c['fabric'] else 'vanilla'}")
    os.makedirs(os.path.join(d, "mods"), exist_ok=True)
    return d


def idx_path(c):
    return os.path.join(inst_dir(c), "aexar_mods.json")


def load_idx(c):
    try:
        with open(idx_path(c), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_idx(c, idx):
    with open(idx_path(c), "w", encoding="utf-8") as f:
        json.dump(idx, f)


def install_project(c, pid, idx, seen=None):
    """Seçili sürüme ve yükleyiciye (Fabric) uyan en yeni dosyayı + gerekli bağımlılıkları indirir."""
    seen = seen if seen is not None else set()
    if pid in seen:
        return
    seen.add(pid)
    vs = api(f"/project/{pid}/version", loaders=["fabric"], game_versions=[c["version"]])
    if not vs:
        raise RuntimeError(f"{c['version']} ile uyumlu sürüm yok")
    v = vs[0]
    for d in v.get("dependencies", []):
        dp = d.get("project_id")
        if d.get("dependency_type") == "required" and dp and dp not in idx:
            try:
                install_project(c, dp, idx, seen)
            except Exception:
                pass
    f = next((x for x in v["files"] if x.get("primary")), v["files"][0])
    path = os.path.join(inst_dir(c), "mods", f["filename"])
    if not os.path.exists(path):
        with open(path, "wb") as fh:
            fh.write(http(f["url"], binary=True, timeout=180))
    idx[pid] = f["filename"]


DL = os.path.join(DATA, "downloads.json")


def load_dl():
    try:
        with open(DL, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def add_dl(name, version):
    d = load_dl()
    d.insert(0, {"name": name, "version": version, "t": time.strftime("%d.%m.%Y %H:%M")})
    with open(DL, "w", encoding="utf-8") as f:
        json.dump(d[:100], f)


class ModRow(ctk.CTkFrame):
    def __init__(self, app, parent, hit):
        super().__init__(parent, fg_color=CARD, corner_radius=20)
        self.app, self.pid, self.title = app, hit.get("project_id") or hit.get("id"), hit["title"]
        self.grid_columnconfigure(1, weight=1)
        self.icon = ctk.CTkLabel(self, text="", image=app.ph, width=52, height=52)
        self.icon.grid(row=0, column=0, rowspan=2, padx=14, pady=12)
        app.load_icon(hit.get("icon_url"), self.icon)
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=1, sticky="sw", pady=(12, 0))
        ctk.CTkLabel(head, text=hit["title"], font=app.f_b, text_color=TXT).pack(side="left")
        meta = "   " + (hit.get("author") or "") + "  ↓" + fmt(hit.get("downloads", 0))
        ctk.CTkLabel(head, text=meta, font=app.f_s, text_color=MUT).pack(side="left", pady=(2, 0))
        d = hit.get("description", "")
        ctk.CTkLabel(self, text=d[:46] + ("…" if len(d) > 46 else ""), font=app.f_s, text_color=MUT, anchor="w").grid(row=1, column=1, sticky="nw", pady=(0, 12))
        self.btn = ctk.CTkButton(self, width=84, height=38, corner_radius=19, font=app.f_b, command=self.click)
        self.btn.grid(row=0, column=2, rowspan=2, padx=(6, 16))
        self.refresh()

    def refresh(self):
        if self.pid in load_idx(self.app.cfg):
            self.btn.configure(text="KALDIR", fg_color=CARD2, hover_color=RED, text_color=TXT, state="normal")
        else:
            self.btn.configure(text="KUR", fg_color=ACC, hover_color=ACC_H, text_color="#04101c", state="normal")

    def click(self):
        c, idx = self.app.cfg, load_idx(self.app.cfg)
        if self.pid in idx:
            try:
                os.remove(os.path.join(inst_dir(c), "mods", idx.pop(self.pid)))
            except OSError:
                pass
            save_idx(c, idx)
            self.refresh()
            return
        self.btn.configure(text="...", state="disabled")

        def run():
            try:
                i = load_idx(c)
                install_project(c, self.pid, i)
                save_idx(c, i)
                add_dl(self.title, c["version"])
                self.app.say(f"{self.title} kuruldu ✓")
            except Exception as e:
                self.app.say(f"Kurulamadı: {e}")
            self.app.ui(self.refresh)
        threading.Thread(target=run, daemon=True).start()


NAV = [("home", "⌂", "Ana Sayfa"), ("store", "▦", "Modlar"), ("library", "▤", "Profiller"), ("servers", "☰", "Sunucular"),
       ("downloads", "↓", "İndirmeler"), ("client", "⚡", "Client"), ("settings", "⚙", "Ayarlar")]


class ModCard(ModRow):
    """Modlar sayfasındaki ızgara kartı (kur/kaldır mantığı ModRow'dan gelir)."""
    def __init__(self, app, parent, hit):
        ctk.CTkFrame.__init__(self, parent, fg_color=CARD, corner_radius=22)
        self.app, self.pid, self.title = app, hit.get("project_id") or hit.get("id"), hit["title"]
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(14, 4))
        self.icon = ctk.CTkLabel(top, text="", image=app.ph, width=52, height=52)
        self.icon.pack(side="left")
        app.load_icon(hit.get("icon_url"), self.icon)
        tx = ctk.CTkFrame(top, fg_color="transparent")
        tx.pack(side="left", padx=10)
        t = hit["title"]
        ctk.CTkLabel(tx, text=t[:22] + ("…" if len(t) > 22 else ""), font=app.f_b, text_color=TXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(tx, text=f"{(hit.get('author') or '')[:16]}  ↓{fmt(hit.get('downloads', 0))}", font=app.f_s, text_color=MUT, anchor="w").pack(anchor="w")
        d = hit.get("description", "")
        ctk.CTkLabel(self, text=d[:84] + ("…" if len(d) > 84 else ""), font=app.f_s, text_color=MUT, wraplength=290, justify="left",
                     anchor="w", height=34).pack(fill="x", padx=16, pady=(2, 4))
        self.btn = ctk.CTkButton(self, height=38, corner_radius=19, font=app.f_b, command=self.click)
        self.btn.pack(fill="x", padx=14, pady=(4, 14))
        self.refresh()


class RailItem(ctk.CTkFrame):
    """Sol menüdeki ikon + yazı (Lunar Client tarzı)."""
    def __init__(self, parent, glyph, label, cmd):
        super().__init__(parent, width=68, height=62, corner_radius=18, fg_color="transparent")
        self.pack_propagate(False)
        self.on = False
        self.g = ctk.CTkLabel(self, text=glyph, font=ctk.CTkFont("Segoe UI Symbol", 20), text_color=MUT, cursor="hand2")
        self.g.pack(pady=(8, 0))
        self.l = ctk.CTkLabel(self, text=label, font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color=MUT, cursor="hand2")
        self.l.pack()
        for w in (self, self.g, self.l):
            w.bind("<Button-1>", lambda e: cmd())
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))

    def _hover(self, h):
        if not self.on:
            self.configure(fg_color=CARD if h else "transparent")

    def set(self, on):
        self.on = on
        self.configure(fg_color=CARD2 if on else "transparent")
        self.g.configure(text_color=ACC if on else MUT)
        self.l.configure(text_color=TXT if on else MUT)


class App(ctk.CTk):
    def __init__(self):
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Aexis.Client.1")
            except Exception:
                pass
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=BG)
        self.cfg = load_cfg()
        if self.cfg.get("accounts") is None:  # eski sürümden gelen kullanıcı adını ana hesap yap
            u = self.cfg.get("username", "Player")
            self.cfg["accounts"] = [u] if u != "Player" else []
        if self.cfg["accounts"]:  # her açılışta ana hesap (ilk eklenen) aktif olur
            self.cfg["username"] = self.cfg["accounts"][0]
        self.title(APP)
        self.geometry(f"{W}x{H}")
        self.resizable(False, False)
        self._set_icon()
        fam = "Segoe UI"
        self.f_b, self.f_s, self.f_h = ctk.CTkFont(fam, 14, "bold"), ctk.CTkFont(fam, 12), ctk.CTkFont(fam, 22, "bold")
        self.ph = ctk.CTkImage(Image.new("RGBA", (52, 52), (34, 46, 78, 255)), size=(52, 52))
        self.jobs = queue.Queue()
        self.after(40, self._poll)
        self.icons, self.versions, self.busy, self.cur = {}, [], False, "home"
        self.sid = self.offset = 0
        self._fc, self.slide_i, self._sid_after, self._thumbs = {}, 0, None, {}
        self.dirty, self.pack_hits, self.recent_done, self._server = True, None, False, None
        self.proc, self._stopped = None, False
        self.grid_columnconfigure(0, minsize=RAIL)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._rail()
        self.content = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.content.grid(row=0, column=1, sticky="nsew")
        self.pages = {"home": self._home(), "library": self._library(), "servers": self._servers(), "store": self._store(),
                      "downloads": self._downloads(), "client": self._client(), "settings": self._settings(), "player": self._player()}
        self._chip()
        self.show("home")
        threading.Thread(target=self._fetch_versions, daemon=True).start()

    # ---------- genel ----------
    def ui(self, fn):
        self.jobs.put(fn)  # thread'lerden arayüze güvenli geçiş

    def _poll(self):
        while True:
            try:
                fn = self.jobs.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                pass
        self.after(40, self._poll)

    def say(self, t):
        self.ui(lambda: self._say(t))

    def _say(self, t):
        self.status.configure(text=t)
        if self.cur != "home":
            self.toast.configure(text=f"   {t}   ")
            self.toast.place(relx=0.5, rely=1, y=-22, anchor="s")
            self.toast.lift()
            if getattr(self, "_tid", None):
                self.after_cancel(self._tid)
            self._tid = self.after(4000, self.toast.place_forget)

    def _set_icon(self):
        try:
            self._photo = ImageTk.PhotoImage(Image.open(res("assets/logo.png")).resize((64, 64)))
            self.wm_iconphoto(True, self._photo)
            if os.name == "nt":
                self.after(300, lambda: self.iconbitmap(res("assets/icon.ico")))  # CTk kendi ikonunu 200ms sonra koyuyor
        except Exception:
            pass

    def _fetch_versions(self):
        try:
            self.versions = [v["id"] for v in mll.utils.get_version_list() if v["type"] == "release"]
        except Exception:
            self.versions = ["1.21.4", "1.21.1", "1.20.4", "1.20.1", "1.19.4", "1.18.2", "1.16.5"]

    def load_icon(self, url, widget, size=52):
        if not url:
            return

        def put(ci):
            try:
                widget.configure(image=ci)
            except Exception:
                pass
        if (url, size) in self.icons:
            return put(self.icons[(url, size)])

        def run():
            try:
                im = Image.open(io.BytesIO(http(url, binary=True))).convert("RGBA").resize((size, size), Image.LANCZOS)
                ci = ctk.CTkImage(im, size=(size, size))
                self.icons[(url, size)] = ci
                self.ui(lambda: put(ci))
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def _btn(self, p, text, cmd, w=100, kind="soft"):
        st = {"soft": (CARD2, "#26335c", TXT), "acc": (ACC, ACC_H, "#04101c"), "white": ("#ffffff", "#dbe6f5", "#0a0e1a"), "red": (CARD2, RED, TXT)}[kind]
        return ctk.CTkButton(p, text=text, width=w, height=36, corner_radius=18, fg_color=st[0], hover_color=st[1], text_color=st[2], font=self.f_b, command=cmd)

    def _head(self, p, title, sub=""):
        h = ctk.CTkFrame(p, fg_color="transparent")
        h.pack(fill="x", padx=20, pady=(6, 8))
        b = ctk.CTkFrame(h, fg_color="transparent")
        b.pack(side="left")
        ctk.CTkLabel(b, text=title, font=self.f_h, text_color=TXT).pack(anchor="w")
        if sub:
            ctk.CTkLabel(b, text=sub, font=self.f_s, text_color=MUT).pack(anchor="w")
        return h

    def _card(self, p):
        c = ctk.CTkFrame(p, fg_color=CARD, corner_radius=20)
        c.pack(fill="x", pady=4, padx=4)
        return c

    def show(self, name):
        self.cur = name
        for p in self.pages.values():
            p.place_forget()
        for k, b in self.nav.items():
            b.set(k == name)
        self.user_btn.configure(fg_color=CARD2 if name == "player" else PILL)
        pg = self.pages[name]
        if name == "home":
            pg.place(x=0, y=0, relwidth=1, relheight=1)
            self.toast.place_forget()
        else:
            pg.place(x=0, y=TOP, relwidth=1, relheight=(H - TOP) / H)
        self.after(60, self._tint)
        if name == "home":
            self._arm_slide()
        elif name == "store":
            if self.dirty:
                self.dirty = False
                self.search(True)
        elif name == "settings":
            self.refresh_bg_picker()
        elif name == "player":
            self.refresh_accounts()
        elif name == "library":
            self.refresh_library()
        elif name == "servers":
            self.refresh_servers()
        elif name == "downloads":
            self.refresh_downloads()
        elif name == "client":
            self._load_pack()

    # ---------- sol menü (ince, ikonlu) + hesap hapı ----------
    def _rail(self):
        r = ctk.CTkFrame(self, width=RAIL, corner_radius=0, fg_color=SIDE)
        r.grid(row=0, column=0, sticky="nsew")
        r.grid_propagate(False)
        r.pack_propagate(False)
        logo = ctk.CTkImage(Image.open(res("assets/logo.png")), size=(46, 46))
        ctk.CTkButton(r, text="", image=logo, width=58, height=58, corner_radius=18, fg_color="transparent", hover_color=CARD,
                      command=lambda: self.show("home")).pack(pady=(18, 18))
        self.nav = {}
        for k, g, t in NAV:
            it = RailItem(r, g, t, lambda k=k: self.show(k))
            it.pack(pady=3, padx=10)
            self.nav[k] = it

    def _chip(self):
        self.user_btn = ctk.CTkButton(self, text="", image=self.ph_user(), compound="left", anchor="w", width=214, height=52, corner_radius=26,
                                      fg_color=PILL, hover_color=CARD2, border_width=1, border_color=EDGE, font=self.f_b,
                                      command=lambda: self.show("player"))
        self.user_btn.place(relx=1, x=-18, y=6, anchor="ne")
        self.toast = ctk.CTkLabel(self, text="", height=34, corner_radius=17, fg_color=PILL, text_color=TXT, font=self.f_s)
        self.refresh_user()

    def ph_user(self):
        return ctk.CTkImage(Image.new("RGBA", (40, 40), (34, 46, 78, 255)), size=(40, 40))

    def refresh_user(self):
        n = self.cfg["username"]
        accs = self.cfg.get("accounts", [])
        self.user_btn.configure(text=f"  {n[:12]}\n  {'Ana hesap' if accs and n == accs[0] else 'Çevrimdışı'}")
        self.load_icon(f"https://minotar.net/helm/{urllib.parse.quote(n)}/64.png", self.user_btn, 40)

    def refresh_ver(self):
        self.ver_btn.configure(text=f"{self.cfg['version']}  ▾")

    def pick_version(self):
        win = ctk.CTkToplevel(self, fg_color=BG)
        win.title("Sürüm seç")
        win.geometry("440x480")
        win.resizable(False, False)
        win.after(100, win.grab_set)
        ctk.CTkLabel(win, text="Sürüm seç", font=self.f_h, text_color=TXT).pack(pady=(18, 2))
        ctk.CTkLabel(win, text="Modlar her sürüm için ayrı klasörde tutulur.", font=self.f_s, text_color=MUT).pack()
        fr = ctk.CTkScrollableFrame(win, fg_color="transparent")
        fr.pack(fill="both", expand=True, padx=14, pady=12)
        for i in range(4):
            fr.grid_columnconfigure(i, weight=1)
        for i, v in enumerate(self.versions or [self.cfg["version"]]):
            cur = v == self.cfg["version"]
            ctk.CTkButton(fr, text=v, height=34, corner_radius=17, fg_color=ACC if cur else CARD, hover_color=ACC_H if cur else CARD2,
                          text_color="#04101c" if cur else TXT, command=lambda v=v: (self.set_version(v), win.destroy())
                          ).grid(row=i // 4, column=i % 4, padx=4, pady=4, sticky="ew")

    def set_version(self, v):
        self.cfg["version"] = v
        save_cfg(self.cfg)
        self.refresh_ver()
        self.dirty = True
        self._draw_home()
        self._pack_rows()

    # ---------- ana sayfa ----------
    def _home(self):
        f = ctk.CTkFrame(self.content, fg_color=BG, corner_radius=0)
        self.cv = Canvas(f, width=CW, height=CH, highlightthickness=0, bd=0, bg=BG)
        self.cv.pack(fill="both", expand=True)
        p = ctk.CTkFrame(self.cv, corner_radius=32, fg_color=PILL, border_width=1, border_color=EDGE)
        row = ctk.CTkFrame(p, fg_color="transparent")
        row.pack(anchor="w", padx=24, pady=(18, 0))
        ctk.CTkLabel(row, text="●", text_color="#3ddc84", font=self.f_s, width=16).pack(side="left")
        self.status = ctk.CTkLabel(row, text="Hazır", font=self.f_b, text_color=TXT, width=360, anchor="w")
        self.status.pack(side="left")
        self.bar = ctk.CTkProgressBar(p, width=392, height=6, progress_color=ACC, fg_color=CARD2)
        self.bar.set(0)
        self.bar.pack(anchor="w", padx=24, pady=(8, 14))
        r2 = ctk.CTkFrame(p, fg_color="transparent")
        r2.pack(padx=18, pady=(0, 10))
        self.ver_btn = ctk.CTkButton(r2, width=124, height=58, corner_radius=29, fg_color=CARD2, hover_color="#26335c", font=self.f_b, command=self.pick_version)
        self.ver_btn.pack(side="left")
        self.play = ctk.CTkButton(r2, text="▶   OYNA", width=252, height=58, corner_radius=29, fg_color=ACC, hover_color=ACC_H,
                                  text_color="#04101c", font=ctk.CTkFont("Segoe UI", 19, "bold"), command=self.start)
        self.play.pack(side="left", padx=(10, 0))
        r3 = ctk.CTkFrame(p, fg_color="transparent")
        r3.pack(padx=18, pady=(0, 18))
        self.stop_btn = ctk.CTkButton(r3, text="■  Durdur", width=190, height=42, corner_radius=21, fg_color=CARD2, hover_color=RED,
                                      font=self.f_b, state="disabled", command=self.stop_game)
        self.stop_btn.pack(side="left")
        ctk.CTkButton(r3, text="▤  Logları görüntüle", width=206, height=42, corner_radius=21, fg_color=CARD2, hover_color="#26335c",
                      font=self.f_b, command=self.open_game_logs).pack(side="left", padx=(10, 0))
        self.panel = p
        self._tiles = [("Mod Kütüphanesi", "Modrinth'ten tek tıkla kur", "assets/bg_cave.jpg", "store"),
                       ("Sunucular", "Tek tıkla katıl", "assets/bg_nether.jpg", "servers"),
                       ("Aexis Client", "Performans paketi", "assets/bg_end.jpg", "client")]
        self._tile_imgs = {}
        self._draw_home()
        return f

    def _tile(self, path, w=176, h=104):
        if path in self._tile_imgs:
            return self._tile_imgs[path]
        base = cover(Image.open(res(path)).convert("RGB"), w, h).convert("RGBA")
        ov = Image.new("RGBA", (w, h), (4, 8, 18, 0))
        ov.putalpha(Image.linear_gradient("L").resize((w, h)).point(lambda v: int(v * 0.82)))
        im = Image.alpha_composite(base, ov)
        m = Image.new("L", (w * 4, h * 4), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), radius=88, fill=255)
        m = m.resize((w, h), Image.LANCZOS)
        inner = Image.new("L", (w * 4, h * 4), 0)
        ImageDraw.Draw(inner).rounded_rectangle((8, 8, w * 4 - 9, h * 4 - 9), radius=80, fill=255)
        ring = ImageChops.subtract(m, inner.resize((w, h), Image.LANCZOS))
        hov = Image.composite(Image.new("RGBA", (w, h), (43, 182, 255, 255)), ImageEnhance.Brightness(im).enhance(1.28), ring)
        n = im.copy()
        n.putalpha(m)
        hov.putalpha(m)
        self._tile_imgs[path] = (ImageTk.PhotoImage(n), ImageTk.PhotoImage(hov))
        return self._tile_imgs[path]

    def _frame(self, path):
        """Arka planı pencereye göre kırpar, okunaklı olsun diye sol ve alt tarafı karartır."""
        if path in self._fc:
            return self._fc[path]
        try:
            img = Image.open(bg_file(path)).convert("RGBA")
        except Exception:
            img = Image.open(res("assets/bg1.jpg")).convert("RGBA")
        img = cover(img, CW, CH)
        v = Image.linear_gradient("L").resize((CW, CH)).point(lambda p: int(p * 0.62))
        h = ImageOps.invert(Image.linear_gradient("L").rotate(90, expand=True).resize((CW, CH))).point(lambda p: int(p * 0.5))
        ov = Image.new("RGBA", (CW, CH), (6, 10, 22, 0))
        ov.putalpha(ImageChops.lighter(v, h))
        rgb = Image.alpha_composite(img, ov).convert("RGB")
        if len(self._fc) >= 6:
            self._fc.pop(next(iter(self._fc)))
        self._fc[path] = rgb
        return rgb

    def _bg_choice(self):
        lst = [p for _, p in bg_list()]
        b = self.cfg["bg"]
        if b == "auto" or (os.path.isabs(b) and not os.path.exists(b)):
            return lst[self.slide_i % len(lst)]
        return b

    def _arm_slide(self):
        if self._sid_after:
            self.after_cancel(self._sid_after)
            self._sid_after = None
        if self.cfg["bg"] == "auto" and self.cur == "home":
            self._sid_after = self.after(9000, self._next_bg)

    def _next_bg(self):
        self._sid_after = None
        lst = [p for _, p in bg_list()]
        if self.cfg["bg"] != "auto" or self.cur != "home" or len(lst) < 2:
            return
        self.slide_i = (self.slide_i + 1) % len(lst)
        self._fade(self._bgrgb, self._frame(lst[self.slide_i]), 1)

    def _fade(self, a, b, i):
        try:
            self._bg = ImageTk.PhotoImage(Image.blend(a, b, i / 8) if i < 8 else b)
            self.cv.itemconfigure(self._bg_item, image=self._bg)
        except Exception:
            return
        if i < 8:
            self.after(35, lambda: self._fade(a, b, i + 1))
        else:
            self._bgrgb = b
            self.after(30, self._tint)
            self._arm_slide()

    def _draw_home(self):
        cv = self.cv
        cv.delete("all")
        self.refresh_ver()
        self._bgrgb = self._frame(self._bg_choice())
        self._bg = ImageTk.PhotoImage(self._bgrgb)
        self._bg_item = cv.create_image(0, 0, image=self._bg, anchor="nw")
        big = ctk.CTkFont("Segoe UI", 70, "bold")
        cv.create_text(67, CH - 357, text="AEXIS", font=big, fill="#0a2a48", anchor="w")
        cv.create_text(64, CH - 360, text="AEXIS", font=big, fill="#ffffff", anchor="w")
        mode = "Fabric" if self.cfg["fabric"] else "Vanilla"
        cv.create_text(66, CH - 306, text="Minecraft'ı kendi tarzınla başlat", font=ctk.CTkFont("Segoe UI", 16), fill="#e3f1ff", anchor="w")
        cv.create_text(66, CH - 278, text=f"{self.cfg['version']} · {mode} · {self.cfg['ram']} GB RAM", font=ctk.CTkFont("Segoe UI", 13, "bold"), fill="#6fcfff", anchor="w")
        cv.create_window(40, CH - 40, anchor="sw", window=self.panel)
        x0 = CW - 40 - 3 * 176 - 2 * 14
        for i, (t, sub, pth, pg) in enumerate(self._tiles):
            n, hv = self._tile(pth)
            x, y, tag = x0 + i * 190, CH - 40 - 104, f"tile{i}"
            it = cv.create_image(x, y, image=n, anchor="nw", tags=tag)
            cv.create_text(x + 14, y + 78, text=t, anchor="w", font=ctk.CTkFont("Segoe UI", 12, "bold"), fill="#ffffff", tags=tag)
            cv.create_text(x + 14, y + 94, text=sub, anchor="w", font=ctk.CTkFont("Segoe UI", 9), fill="#cfdcf2", tags=tag)
            cv.tag_bind(tag, "<Button-1>", lambda e, k=pg: self.show(k))
            cv.tag_bind(tag, "<Enter>", lambda e, it=it, hv=hv: (cv.itemconfigure(it, image=hv), cv.config(cursor="hand2")))
            cv.tag_bind(tag, "<Leave>", lambda e, it=it, n=n: (cv.itemconfigure(it, image=n), cv.config(cursor="")))
        self.after(120, self._tint)
        self._arm_slide()

    def _tint(self):
        """Hap köşelerini altındaki arka plan rengine uydurur (CTk gerçek saydamlık desteklemiyor)."""
        ws = [getattr(self, "panel", None), getattr(self, "user_btn", None)]
        for w in ws:
            if w is None:
                continue
            try:
                if self.cur != "home":
                    w.configure(bg_color=BG)
                    continue
                x, y = w.winfo_rootx() - self.cv.winfo_rootx(), w.winfo_rooty() - self.cv.winfo_rooty()
                reg = self._bgrgb.crop((max(0, x - 4), max(0, y - 4), min(CW, x + w.winfo_width() + 4), min(CH, y + w.winfo_height() + 4)))
                w.configure(bg_color="#%02x%02x%02x" % reg.resize((1, 1), Image.BOX).getpixel((0, 0)))
            except Exception:
                pass

    # ---------- profiller (kurulu sürümler) ----------
    def _library(self):
        f = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        self._head(f, "Profiller", "Kurulu sürümlerin burada listelenir • Seç'e basınca oyun o sürümle açılır")
        self.lib_box = ctk.CTkFrame(f, fg_color="transparent")
        self.lib_box.pack(fill="x", padx=16)
        return f

    def installed_versions(self):
        """MC_DIR/versions içindeki kurulu sürümler: [(sürüm, fabric_kurulu_mu)], yeniden eskiye."""
        vd, vers = os.path.join(MC_DIR, "versions"), {}
        try:
            for n in os.listdir(vd):
                if not os.path.isfile(os.path.join(vd, n, n + ".json")):
                    continue
                if re.fullmatch(r"\d+\.\d+(\.\d+)?", n):
                    vers.setdefault(n, False)
                elif n.startswith("fabric-loader-") and re.fullmatch(r"\d+\.\d+(\.\d+)?", n.rsplit("-", 1)[1]):
                    vers[n.rsplit("-", 1)[1]] = True
        except OSError:
            pass
        return sorted(vers.items(), key=lambda kv: [int(x) for x in kv[0].split(".")], reverse=True)

    def refresh_library(self):
        box = self.lib_box
        for w in box.winfo_children():
            w.destroy()
        items = self.installed_versions()
        if not items:
            ctk.CTkLabel(box, text="Henüz kurulu sürüm yok. Oyna'ya basınca seçili sürüm indirilir ve burada görünür.",
                         font=self.f_s, text_color=MUT).pack(anchor="w", pady=10)
        for v, fab in items:
            md = os.path.join(INST_DIR, f"{v}-fabric", "mods")
            cnt = len([x for x in os.listdir(md) if x.endswith((".jar", ".disabled"))]) if fab and os.path.isdir(md) else 0
            on = v == self.cfg["version"]
            c = self._card(box)
            ctk.CTkLabel(c, text=v, font=ctk.CTkFont("Segoe UI", 18, "bold"), text_color=ACC if on else TXT).pack(side="left", padx=(20, 12), pady=16)
            ctk.CTkLabel(c, text="FABRIC" if fab else "VANILLA", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color=ACC if fab else MUT,
                         fg_color=CARD2, corner_radius=12, width=76, height=24).pack(side="left")
            if fab:
                ctk.CTkLabel(c, text=f"{cnt} mod", font=self.f_s, text_color=MUT).pack(side="left", padx=12)
            if on:
                ctk.CTkLabel(c, text="AKTİF", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color="#04101c", fg_color=ACC, corner_radius=18, width=84, height=36).pack(side="right", padx=14)
            else:
                self._btn(c, "Seç", lambda v=v, fab=fab: self.set_profile(v, fab), 84, "acc").pack(side="right", padx=14)

    def set_profile(self, v, fab):
        self.cfg["version"], self.cfg["fabric"] = v, fab
        save_cfg(self.cfg)
        self.dirty, self.pack_hits = True, None
        self._draw_home()
        self.refresh_library()
        self.say(f"{v} seçildi" + (" (Fabric)" if fab else ""))

    # ---------- sunucular ----------
    def _servers(self):
        f = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        h = self._head(f, "Sunucular", "Kayıtlı sunucuların — tek tıkla katıl")
        self._btn(h, "＋  Sunucu ekle", self.add_server, 150, "acc").pack(side="right")
        self.srv_box = ctk.CTkFrame(f, fg_color="transparent")
        self.srv_box.pack(fill="x", padx=16)
        return f

    def refresh_servers(self):
        for w in self.srv_box.winfo_children():
            w.destroy()
        srv = self.cfg.get("servers", [])
        if not srv:
            ctk.CTkLabel(self.srv_box, text="Henüz sunucu yok. “Sunucu ekle” ile adres gir.", font=self.f_s, text_color=MUT).pack(anchor="w", pady=10)
        for i, sv in enumerate(srv):
            c = self._card(self.srv_box)
            tx = ctk.CTkFrame(c, fg_color="transparent")
            tx.pack(side="left", padx=18, pady=12)
            ctk.CTkLabel(tx, text=sv["name"], font=self.f_b, text_color=TXT).pack(anchor="w")
            ctk.CTkLabel(tx, text=sv["ip"], font=self.f_s, text_color=MUT).pack(anchor="w")
            st = ctk.CTkLabel(c, text="● …", font=self.f_s, text_color=MUT)
            st.pack(side="left", padx=20)
            self._btn(c, "Sil", lambda i=i: self.del_server(i), 70, "red").pack(side="right", padx=(6, 14))
            self._btn(c, "Katıl", lambda ip=sv["ip"]: self.start(ip), 90, "acc").pack(side="right")
            threading.Thread(target=self._ping, args=(sv["ip"], st), daemon=True).start()

    def _ping(self, ip, lab):
        try:
            d = http(f"https://api.mcsrvstat.us/3/{urllib.parse.quote(ip)}")
            if d.get("online"):
                pl = d.get("players", {})
                t, col = f"● Çevrimiçi  {pl.get('online', 0)}/{pl.get('max', 0)}", "#3ddc84"
            else:
                t, col = "● Çevrimdışı", RED
        except Exception:
            t, col = "● Bilinmiyor", MUT
        self.ui(lambda: lab.configure(text=t, text_color=col))

    def add_server(self):
        win = ctk.CTkToplevel(self, fg_color=BG)
        win.title("Sunucu ekle")
        win.geometry("360x250")
        win.resizable(False, False)
        win.after(100, win.grab_set)
        n = ctk.CTkEntry(win, placeholder_text="Sunucu adı", width=280, height=40, corner_radius=20)
        n.pack(pady=(28, 10))
        a = ctk.CTkEntry(win, placeholder_text="Adres (örn. play.sunucu.com)", width=280, height=40, corner_radius=20)
        a.pack(pady=6)

        def ok():
            if a.get().strip():
                self.cfg.setdefault("servers", []).append({"name": n.get().strip() or a.get().strip(), "ip": a.get().strip()})
                save_cfg(self.cfg)
                win.destroy()
                self.refresh_servers()
        self._btn(win, "Kaydet", ok, 140, "acc").pack(pady=18)

    def del_server(self, i):
        self.cfg["servers"].pop(i)
        save_cfg(self.cfg)
        self.refresh_servers()

    # ---------- modlar (Modrinth, kart ızgarası) ----------
    def _store(self):
        f = ctk.CTkFrame(self.content, fg_color=BG, corner_radius=0)
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x", padx=22, pady=(4, 4))
        self.q = ctk.CTkEntry(top, placeholder_text="Mod ara…  (Enter)", height=42, width=380, corner_radius=21, fg_color=CARD, border_color=CARD2)
        self.q.pack(side="left")
        self.q.bind("<Return>", lambda e: self.search(True))
        self.sort = ctk.CTkOptionMenu(top, values=list(SORTS), width=160, height=42, corner_radius=21, fg_color=CARD, button_color=CARD2,
                                      command=lambda v: self.search(True))
        self.sort.pack(side="left", padx=10)
        self.info = ctk.CTkLabel(top, text="", font=self.f_s, text_color=MUT)
        self.info.pack(side="right", padx=6)
        chips = ctk.CTkScrollableFrame(f, orientation="horizontal", height=46, fg_color="transparent")
        chips.pack(fill="x", padx=14)
        self.cat, self.chips = "", {}
        for t, slug in CATS:
            b = ctk.CTkButton(chips, text=t, width=len(t) * 8 + 32, height=32, corner_radius=16, font=self.f_s, command=lambda s=slug: self.set_cat(s))
            b.pack(side="left", padx=3)
            self.chips[slug] = b
        self.set_cat("", False)
        self.list = ctk.CTkScrollableFrame(f, fg_color="transparent")
        self.list.pack(fill="both", expand=True, padx=14, pady=(2, 8))
        for c in range(3):
            self.list.grid_columnconfigure(c, weight=1, uniform="cards")
        return f

    def set_cat(self, slug, go=True):
        self.cat = slug
        for s, b in self.chips.items():
            b.configure(fg_color=ACC if s == slug else CARD, text_color="#04101c" if s == slug else TXT, hover_color=ACC_H if s == slug else CARD2)
        if go:
            self.search(True)

    def search(self, reset=False):
        if reset:
            self.offset = 0
            for w in self.list.winfo_children():
                w.destroy()
        self.sid += 1
        sid, off, c = self.sid, self.offset, dict(self.cfg)
        q, cat, srt = self.q.get().strip(), self.cat, SORTS[self.sort.get()]
        self.info.configure(text=f"{c['version']} • Fabric için aranıyor…")

        def run():
            try:
                facets = [["project_type:mod"], [f"versions:{c['version']}"], ["categories:fabric"]]
                if cat:
                    facets.append([f"categories:{cat}"])
                d = api("/search", query=q, facets=facets, index=srt, limit=21, offset=off)
                if sid == self.sid:
                    self.ui(lambda: self._rows(d["hits"], d["total_hits"], c))
            except Exception as e:
                self.ui(lambda: self.info.configure(text=f"Modrinth'e bağlanılamadı: {e}"))
        threading.Thread(target=run, daemon=True).start()

    def _rows(self, hits, total, c):
        for w in list(self.list.winfo_children()):
            if getattr(w, "is_more", False):
                w.destroy()
        base = self.offset
        for i, h in enumerate(hits):
            n = base + i
            ModCard(self, self.list, h).grid(row=n // 3, column=n % 3, padx=6, pady=6, sticky="nsew")
        self.offset += len(hits)
        self.info.configure(text=f"{c['version']} • Fabric ile uyumlu {total} mod")
        if self.offset < total:
            m = self._btn(self.list, "Daha fazla yükle", lambda: self.search(False), 170)
            m.is_more = True
            m.grid(row=(self.offset + 2) // 3, column=0, columnspan=3, pady=12)

    # ---------- indirmeler ----------
    def _downloads(self):
        f = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        h = self._head(f, "İndirmeler", "Kurduğun modların geçmişi")
        self._btn(h, "Temizle", lambda: (open(DL, "w").write("[]"), self.refresh_downloads()), 100, "red").pack(side="right")
        self.dl_box = ctk.CTkFrame(f, fg_color="transparent")
        self.dl_box.pack(fill="x", padx=16)
        return f

    def refresh_downloads(self):
        for w in self.dl_box.winfo_children():
            w.destroy()
        d = load_dl()
        if not d:
            ctk.CTkLabel(self.dl_box, text="Henüz indirme yok.", font=self.f_s, text_color=MUT).pack(anchor="w", pady=10)
        for e in d:
            c = self._card(self.dl_box)
            ctk.CTkLabel(c, text="↓", font=self.f_b, text_color=ACC).pack(side="left", padx=(18, 10), pady=14)
            ctk.CTkLabel(c, text=e["name"], font=self.f_b, text_color=TXT).pack(side="left")
            ctk.CTkLabel(c, text=f"{e['version']}   •   {e['t']}", font=self.f_s, text_color=MUT).pack(side="right", padx=18)

    # ---------- Aexis Client ----------
    def _client(self):
        f = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        self._head(f, "Aexis Client", "Performans ve oyun ayarları")
        card = ctk.CTkFrame(f, fg_color=CARD, corner_radius=20)
        card.pack(fill="x", padx=20, pady=6)
        r = ctk.CTkFrame(card, fg_color="transparent")
        r.pack(fill="x", padx=18, pady=(16, 6))
        ctk.CTkLabel(r, text="Ayrılan RAM", font=self.f_b, text_color=TXT).pack(side="left")
        self.ram_l = ctk.CTkLabel(r, text=f"{self.cfg['ram']} GB", font=self.f_b, text_color=ACC)
        self.ram_l.pack(side="right")
        sl = ctk.CTkSlider(card, from_=2, to=16, number_of_steps=14, progress_color=ACC, button_color=ACC_H, command=self._ram)
        sl.set(self.cfg["ram"])
        sl.pack(fill="x", padx=18, pady=(0, 10))
        for key, t in [("fabric", "Fabric ile başlat (modlar için gerekli)"), ("jvm_opt", "JVM optimizasyon bayrakları (G1GC)")]:
            sw = ctk.CTkSwitch(card, text=t, font=self.f_s, progress_color=ACC, command=lambda k=key: self._flag(k))
            sw.pack(anchor="w", padx=18, pady=7)
            sw.select() if self.cfg[key] else sw.deselect()
            setattr(self, "sw_" + key, sw)
        ctk.CTkFrame(card, height=8, fg_color="transparent").pack()
        hd = ctk.CTkFrame(f, fg_color="transparent")
        hd.pack(fill="x", padx=20, pady=(14, 4))
        ctk.CTkLabel(hd, text="Aexis Performans Paketi", font=self.f_b, text_color=TXT).pack(side="left")
        self.pack_btn = self._btn(hd, "Hepsini Kur", self.install_pack, 120, "acc")
        self.pack_btn.pack(side="right")
        self.pack_box = ctk.CTkFrame(f, fg_color="transparent")
        self.pack_box.pack(fill="x", padx=16)
        return f

    def _ram(self, v):
        self.cfg["ram"] = int(v)
        self.ram_l.configure(text=f"{int(v)} GB")
        save_cfg(self.cfg)
        self._draw_home()

    def _flag(self, k):
        self.cfg[k] = bool(getattr(self, "sw_" + k).get())
        save_cfg(self.cfg)
        if k == "fabric":
            self.dirty = True
            self._pack_rows()
            self._draw_home()

    def _load_pack(self):
        if self.pack_hits is not None:
            return self._pack_rows()

        def run():
            try:
                self.pack_hits = sorted(api("/projects", ids=PACK), key=lambda h: PACK.index(h["slug"]) if h["slug"] in PACK else 99)
                self.ui(self._pack_rows)
            except Exception as e:
                self.say(f"Paket yüklenemedi: {e}")
        threading.Thread(target=run, daemon=True).start()

    def _pack_rows(self):
        if not self.pack_hits:
            return
        for w in self.pack_box.winfo_children():
            w.destroy()
        for h in self.pack_hits:
            ModRow(self, self.pack_box, h).pack(fill="x", pady=4, padx=4)

    def install_pack(self):
        if not self.pack_hits:
            return
        self.pack_btn.configure(state="disabled", text="Kuruluyor…")
        c = dict(self.cfg)

        def run():
            idx = load_idx(c)
            for i, h in enumerate(self.pack_hits):
                self.say(f"Kuruluyor: {h['title']} ({i + 1}/{len(self.pack_hits)})")
                self.ui(lambda i=i: self.bar.set((i + 1) / len(self.pack_hits)))
                try:
                    install_project(c, h["id"], idx)
                    save_idx(c, idx)
                    add_dl(h["title"], c["version"])
                except Exception as e:
                    self.say(f"{h['title']}: {e}")
            self.say("Aexis paketi hazır ✓")
            self.ui(lambda: (self.pack_btn.configure(state="normal", text="Hepsini Kur"), self._pack_rows()))
        threading.Thread(target=run, daemon=True).start()

    # ---------- ayarlar / oyuncu ----------
    def _settings(self):
        f = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        self._head(f, "Ayarlar", "Görünüm ve klasörler")
        card = ctk.CTkFrame(f, fg_color=CARD, corner_radius=20)
        card.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(card, text="Arka plan", font=self.f_b, text_color=TXT).pack(anchor="w", padx=18, pady=(16, 2))
        ctk.CTkLabel(card, text="Otomatik modda tüm görseller sırayla döner. Kendi görsellerini arka plan klasörüne atarsan listeye eklenir.",
                     font=self.f_s, text_color=MUT, wraplength=720, justify="left").pack(anchor="w", padx=18)
        self.bg_grid = ctk.CTkFrame(card, fg_color="transparent")
        self.bg_grid.pack(anchor="w", padx=14, pady=10)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(anchor="w", padx=18, pady=(0, 16))
        self._btn(row, "Kendi görselim…", self.custom_bg, 150).pack(side="left", padx=(0, 8))
        self._btn(row, "Arka plan klasörü", lambda: self.open_dir(BG_DIR), 160).pack(side="left")
        card2 = ctk.CTkFrame(f, fg_color=CARD, corner_radius=20)
        card2.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(card2, text="Klasörler", font=self.f_b, text_color=TXT).pack(anchor="w", padx=18, pady=(16, 4))
        row = ctk.CTkFrame(card2, fg_color="transparent")
        row.pack(anchor="w", padx=18, pady=(0, 18))
        self._btn(row, "Mods klasörü", lambda: self.open_dir(os.path.join(inst_dir(self.cfg), "mods")), 130).pack(side="left", padx=(0, 8))
        self._btn(row, "Oyun klasörü", lambda: self.open_dir(MC_DIR), 130).pack(side="left", padx=(0, 8))
        self._btn(row, "Başlatma logu", self.open_log, 140).pack(side="left")
        return f

    def _thumb(self, p):
        if p not in self._thumbs:
            try:
                im = cover(Image.open(bg_file(p)).convert("RGB"), 132, 74)
            except Exception:
                im = Image.new("RGB", (132, 74), (34, 46, 78))
            self._thumbs[p] = ctk.CTkImage(im, size=(132, 74))
        return self._thumbs[p]

    def refresh_bg_picker(self):
        for w in self.bg_grid.winfo_children():
            w.destroy()
        items = [("Otomatik (slayt)", "auto", BUILTIN_BG[2][1])] + [(n, p, p) for n, p in bg_list()]
        for i, (n, p, tp) in enumerate(items):
            on = self.cfg["bg"] == p
            ctk.CTkButton(self.bg_grid, text=n[:18], image=self._thumb(tp), compound="top", width=150, height=112, corner_radius=18,
                          fg_color=ACC if on else CARD2, hover_color=ACC_H if on else "#26335c", text_color="#04101c" if on else TXT,
                          font=self.f_s, command=lambda p=p: self.set_bg(p)).grid(row=i // 4, column=i % 4, padx=4, pady=4)

    # ---------- hesaplar (en fazla 5, ilk eklenen ana hesap) ----------
    def _player(self):
        f = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        self._head(f, "Hesaplar", "En fazla 5 hesap kaydedebilirsin • ilk eklenen ana hesaptır")
        act = ctk.CTkFrame(f, fg_color=CARD, corner_radius=20)
        act.pack(fill="x", padx=20, pady=6)
        self.av = ctk.CTkLabel(act, text="", width=72, height=72, image=ctk.CTkImage(Image.new("RGBA", (72, 72), (34, 46, 78, 255)), size=(72, 72)))
        self.av.pack(side="left", padx=20, pady=18)
        col = ctk.CTkFrame(act, fg_color="transparent")
        col.pack(side="left")
        ctk.CTkLabel(col, text="AKTİF HESAP", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=ACC).pack(anchor="w")
        self.act_name = ctk.CTkLabel(col, text="", font=ctk.CTkFont("Segoe UI", 24, "bold"), text_color=TXT)
        self.act_name.pack(anchor="w")
        self.act_sub = ctk.CTkLabel(col, text="", font=self.f_s, text_color=MUT)
        self.act_sub.pack(anchor="w")
        add = ctk.CTkFrame(f, fg_color=CARD, corner_radius=20)
        add.pack(fill="x", padx=20, pady=6)
        r = ctk.CTkFrame(add, fg_color="transparent")
        r.pack(fill="x", padx=18, pady=(16, 6))
        self.name = ctk.CTkEntry(r, placeholder_text="Yeni hesap adı", width=280, height=40, corner_radius=20, fg_color=BG, border_color=CARD2)
        self.name.pack(side="left")
        self.name.bind("<Return>", lambda e: self.add_account())
        self.add_btn = self._btn(r, "Kaydet", self.add_account, 110, "acc")
        self.add_btn.pack(side="left", padx=10)
        self.acc_count = ctk.CTkLabel(r, text="", font=self.f_b, text_color=MUT)
        self.acc_count.pack(side="right")
        self.acc_err = ctk.CTkLabel(add, text="", font=self.f_s, text_color=RED, anchor="w")
        self.acc_err.pack(fill="x", padx=22, pady=(0, 12))
        ctk.CTkLabel(f, text="Kayıtlı hesaplar", font=self.f_b, text_color=TXT).pack(anchor="w", padx=22, pady=(12, 2))
        self.acc_box = ctk.CTkFrame(f, fg_color="transparent")
        self.acc_box.pack(fill="x", padx=16)
        return f

    def _head_url(self, n, size):
        return f"https://minotar.net/helm/{urllib.parse.quote(n)}/{size}.png"

    def refresh_accounts(self):
        accs, cur = self.cfg.get("accounts", []), self.cfg["username"]
        self.act_name.configure(text=cur)
        self.act_sub.configure(text="Ana hesap" if accs and cur == accs[0] else "Çevrimdışı hesap")
        self.load_icon(self._head_url(cur, 72), self.av, 72)
        self.acc_count.configure(text=f"{len(accs)}/5")
        self.add_btn.configure(state="normal" if len(accs) < 5 else "disabled")
        for w in self.acc_box.winfo_children():
            w.destroy()
        if not accs:
            ctk.CTkLabel(self.acc_box, text="Henüz hesap yok. Yukarıdan bir ad yazıp Kaydet'e bas, ilk hesap ana hesabın olur.",
                         font=self.f_s, text_color=MUT).pack(anchor="w", pady=10)
        for i, n in enumerate(accs):
            c = self._card(self.acc_box)
            av = ctk.CTkLabel(c, text="", width=40, height=40, image=self.ph_user())
            av.pack(side="left", padx=(16, 10), pady=12)
            self.load_icon(self._head_url(n, 40), av, 40)
            ctk.CTkLabel(c, text=n, font=self.f_b, text_color=TXT).pack(side="left")
            if i == 0:
                ctk.CTkLabel(c, text="ANA HESAP", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color=ACC, fg_color=CARD2, corner_radius=12, width=86, height=24).pack(side="left", padx=10)
            self._btn(c, "Sil", lambda n=n: self.del_account(n), 70, "red").pack(side="right", padx=(6, 14))
            if n == cur:
                ctk.CTkLabel(c, text="AKTİF", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color="#04101c", fg_color=ACC, corner_radius=18, width=84, height=36).pack(side="right")
            else:
                self._btn(c, "Giriş", lambda n=n: self.login_account(n), 84, "acc").pack(side="right")

    def add_account(self):
        n, accs = self.name.get().strip(), self.cfg.setdefault("accounts", [])
        if not n:
            err = "Bir hesap adı yaz."
        elif len(accs) >= 5:
            err = "En fazla 5 hesap ekleyebilirsin."
        elif not re.fullmatch(r"[A-Za-z0-9_]{3,16}", n):
            err = "Ad 3-16 karakter olmalı (harf, rakam, _)."
        elif n.lower() in [a.lower() for a in accs]:
            err = "Bu hesap zaten kayıtlı."
        else:
            err = ""
        self.acc_err.configure(text=err)
        if err:
            return
        accs.append(n)
        self.cfg["username"] = accs[0]  # yeni hesap eklenince son kalınan hesap değil, ana hesap aktif olur
        save_cfg(self.cfg)
        self.name.delete(0, "end")
        self.refresh_user()
        self.refresh_accounts()
        self.say(f"{n} eklendi ✓")

    def login_account(self, n):
        self.cfg["username"] = n
        save_cfg(self.cfg)
        self.refresh_user()
        self.refresh_accounts()
        self.say(f"{n} hesabıyla giriş yapıldı ✓")

    def del_account(self, n):
        accs = self.cfg["accounts"]
        accs.remove(n)
        if self.cfg["username"] == n:
            self.cfg["username"] = accs[0] if accs else "Player"
        save_cfg(self.cfg)
        self.refresh_user()
        self.refresh_accounts()

    def set_bg(self, p):
        self.cfg["bg"] = p
        save_cfg(self.cfg)
        self._fc.clear()
        self._draw_home()
        if self.cur == "settings":
            self.refresh_bg_picker()

    def custom_bg(self):
        p = filedialog.askopenfilename(filetypes=[("Görsel", "*.png *.jpg *.jpeg *.webp")])
        if p:
            dst = os.path.join(BG_DIR, os.path.basename(p))
            try:
                if os.path.abspath(p) != os.path.abspath(dst):
                    shutil.copy(p, dst)
                self._thumbs.pop(dst, None)
                self.set_bg(dst)
            except OSError:
                self.set_bg(p)

    def _tail(self, path, n=14):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return "\n".join(f.read().splitlines()[-n:])
        except OSError:
            return ""

    def open_log(self):
        if not os.path.exists(LOG_FILE):
            return self.say("Henüz başlatma logu yok")
        if os.name == "nt":
            os.startfile(LOG_FILE)
        else:
            subprocess.Popen(["xdg-open", LOG_FILE])

    def show_crash(self, code, tail):
        win = ctk.CTkToplevel(self, fg_color=BG)
        win.title("Minecraft açılamadı")
        win.geometry("700x420")
        win.after(100, win.lift)
        ctk.CTkLabel(win, text=f"Minecraft açılamadı (çıkış kodu {code})", font=self.f_h, text_color=TXT).pack(anchor="w", padx=22, pady=(20, 2))
        ctk.CTkLabel(win, text="Java'nın son çıktısı:", font=self.f_s, text_color=MUT).pack(anchor="w", padx=22)
        tb = ctk.CTkTextbox(win, fg_color=CARD, corner_radius=14, font=ctk.CTkFont("Consolas", 12), wrap="word")
        tb.pack(fill="both", expand=True, padx=22, pady=10)
        tb.insert("1.0", tail or "(log boş)")
        tb.configure(state="disabled")
        row = ctk.CTkFrame(win, fg_color="transparent")
        row.pack(pady=(0, 16))
        self._btn(row, "Tüm logu aç", self.open_log, 130).pack(side="left", padx=6)
        self._btn(row, "Kapat", win.destroy, 100, "acc").pack(side="left", padx=6)

    def open_dir(self, d):
        os.makedirs(d, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(d)
            else:
                subprocess.Popen(["xdg-open", d])
        except OSError:
            self.say("Klasör açılamadı")

    def open_game_logs(self):
        self.open_dir(os.path.join(inst_dir(self.cfg), "logs"))  # oyunun log klasörü (latest.log burada)

    # ---------- oyunu başlat ----------
    def start(self, server=None):
        if self.busy:
            return
        self.busy, self._server, self._stopped = True, server, False
        self.play.configure(state="disabled", text="…")
        threading.Thread(target=self.run_game, daemon=True).start()

    def stop_game(self):
        p = self.proc
        if not p or p.poll() is not None:
            return
        self._stopped = True
        self.say("Oyun durduruluyor…")

        def run():
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        threading.Thread(target=run, daemon=True).start()

    def run_game(self):
        c, server = dict(self.cfg), self._server
        mc, name = c["version"], c["username"]
        st = {"max": 1}
        cb = {"setStatus": self.say, "setMax": lambda m: st.update(max=m),
              "setProgress": lambda v: self.ui(lambda: self.bar.set(v / max(st["max"], 1)))}
        lf = None
        try:
            self.say(f"{mc} indiriliyor…")
            mll.install.install_minecraft_version(mc, MC_DIR, callback=cb)
            vid, java = mc, None
            try:  # Mojang'ın kendi Java'sı: bilgisayarda Java kurulu olması gerekmez
                info = mll.runtime.get_version_runtime_information(mc, MC_DIR)
                if info:
                    self.say("Java hazırlanıyor…")
                    mll.runtime.install_jvm_runtime(info["name"], MC_DIR, callback=cb)
                    java = mll.runtime.get_executable_path(info["name"], MC_DIR)
            except Exception as e:
                self.say(f"Java indirilemedi, sistem Java'sı denenecek ({e})")
            if c["fabric"]:
                self.say("Fabric kuruluyor…")
                loader = mll.fabric.get_latest_loader_version()
                mll.fabric.install_fabric(mc, MC_DIR, loader_version=loader, callback=cb, java=java)
                vid = f"fabric-loader-{loader}-{mc}"
            game_java = java
            if java and os.name == "nt" and java.lower().endswith("java.exe"):  # oyun için konsolsuz javaw
                jw = java[:-8] + "javaw.exe"
                if os.path.isfile(jw):
                    game_java = jw
            ram = int(c["ram"])
            opts = {"username": name, "uuid": str(uuid.uuid3(uuid.NAMESPACE_DNS, "OfflinePlayer:" + name)), "token": "0",
                    "gameDirectory": inst_dir(c), "launcherName": "AexisClient",
                    "jvmArguments": [f"-Xmx{ram}G", f"-Xms{min(2, ram)}G"] + (JVM_OPT if c["jvm_opt"] else [])}
            if game_java:
                opts["executablePath"] = game_java
            if server:  # sunucuya doğrudan bağlan
                host, _, port = server.partition(":")
                opts.update({"quickPlayMultiplayer": server, "server": host})
                if port:
                    opts["port"] = port
            cmd = mll.command.get_minecraft_command(vid, MC_DIR, opts)
            self.say("Başlatılıyor…")
            os.makedirs(LOG_DIR, exist_ok=True)
            lf = open(LOG_FILE, "w", encoding="utf-8", errors="replace")
            lf.write("KOMUT: " + " ".join(cmd) + "\n\n")
            lf.flush()
            kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
            p = subprocess.Popen(cmd, cwd=inst_dir(c), stdout=lf, stderr=subprocess.STDOUT, **kw)
            self.proc = p
            self.ui(lambda: self.stop_btn.configure(state="normal"))
            try:
                code = p.wait(timeout=START_WAIT)
            except subprocess.TimeoutExpired:
                code = None
            if code is not None:  # kısa sürede kapandı
                lf.close()
                if self._stopped:
                    self.say("Oyun durduruldu")
                    return
                tail = self._tail(LOG_FILE)
                self.say(f"Minecraft açılamadı (kod {code})")
                self.ui(lambda: self.show_crash(code, tail))
                return
            self.ui(lambda: (self.bar.set(1), self.play.configure(state="disabled", text="●  Çalışıyor")))
            self.say("Minecraft çalışıyor")  # launcher açık kalır, oyun bitene kadar izler
            code = p.wait()
            if self._stopped:
                self.say("Oyun durduruldu")
            elif code != 0:
                self.say(f"Oyun kapandı (kod {code}) — Logları görüntüle")
            else:
                self.say("Oyun kapandı")
        except Exception as e:
            self.say("Java bulunamadı (indirme başarısız olmuş olabilir), internetini kontrol edip tekrar dene" if isinstance(e, FileNotFoundError) else f"Hata: {e}")
        finally:
            if lf and not lf.closed:
                lf.close()
            self.proc, self.busy = None, False
            self.ui(lambda: (self.play.configure(state="normal", text="▶   OYNA"), self.stop_btn.configure(state="disabled")))


if __name__ == "__main__":
    App().mainloop()
