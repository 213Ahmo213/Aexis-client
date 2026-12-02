import colorsys
import io
import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from tkinter import Canvas, Menu, filedialog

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
BUILTIN_BG = [("Mor Voxel", "assets/aexis_mor_voxel.jpg", True),
              ("Neon Dünya", "assets/aexis_neon_dunya.jpg", True), ("Neon Pixel", "assets/aexis_neon_pixel.jpg", True),
              ("Mor-Siyah", "assets/aexis_mor_siyah.jpg", True), ("Ay Vadisi", "assets/ay_vadisi.jpg", False),
              ("Aurora Gölü", "assets/aurora_golu.jpg", False), ("Kiraz Vadisi", "assets/kiraz_vadisi.jpg", False),
              ("Kızıl Ay", "assets/kizil_ay_kalesi.jpg", True)]  # 3. alan: görselin içinde AEXIS logosu var mı

BG, SIDE, CARD, CARD2 = "#120a0c", "#181012", "#241417", "#361f24"
ACC, ACC_H, TXT, MUT, RED = "#e23140", "#ec7983", "#e8eefc", "#8794b5", "#e5484d"
W, H, SW, RW = 1340, 780, 236, 288
CW, CH = W - SW - RW, H
PILL, EDGE = "#150d0f", "#3b2227"
HOV2, ONACC = "#4a2c32", "#ffffff"  # tema: kart üstü hover rengi, vurgu üstündeki yazı rengi

API = "https://api.modrinth.com/v2"
UA = {"User-Agent": "AexisClient/1.0"}
CATS = [("Tümü", ""), ("Optimizasyon", "optimization"), ("Dekorasyon", "decoration"), ("Ekipman", "equipment"),
        ("Yemek", "food"), ("Oyun mekaniği", "game-mechanics"), ("Kütüphane", "library"), ("Büyü", "magic"),
        ("Macera", "adventure"), ("Teknoloji", "technology"), ("Araçlar", "utility"), ("Dünya üretimi", "worldgen")]
SORTS = {"En çok indirilen": "downloads", "Takip edilen": "follows", "En yeni": "newest", "Güncellenen": "updated"}
PACK = ["fabric-api", "sodium", "lithium", "ferrite-core", "entityculling", "immediatelyfast", "iris", "modmenu"]
JVM_OPT = ["-XX:+UnlockExperimentalVMOptions", "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=200", "-XX:+DisableExplicitGC",
           "-XX:G1NewSizePercent=30", "-XX:G1ReservePercent=20"]
RED_THEME = {"accent": "#e23140", "main": "#120a0c", "fill": "#241417"}  # varsayılan kızıl tema
DEFAULTS = {"version": "1.21.1", "username": "Player", "fabric": True, "ram_mb": 4096, "jvm_opt": True, "extra_jvm": "",
            "bg": "auto", "ms_client_id": "", "theme": dict(RED_THEME), "theme_red_v2": True, "res_mode": "auto", "res_w": 1280, "res_h": 720, "scale": 100,
            "minimize": False, "autostart": False}


def res(p):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), p)


def load_cfg():
    c = dict(DEFAULTS)
    try:
        with open(CFG, encoding="utf-8") as f:
            saved = json.load(f)
        c.update(saved)
        if "ram_mb" not in saved and "ram" in saved:  # eski GB ayarını MB'a çevir
            c["ram_mb"] = int(saved["ram"]) * 1024
        if not saved.get("theme_red_v2"):  # bu sürümde eski kurulumları bir kez kızıl temaya geçir
            c["theme"] = dict(RED_THEME)
            c["theme_red_v2"] = True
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
    out = [(n, p) for n, p, _ in BUILTIN_BG]
    try:
        for f in sorted(os.listdir(BG_DIR)):
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                out.append((os.path.splitext(f)[0], os.path.join(BG_DIR, f)))
    except OSError:
        pass
    return out


def has_logo(p):
    return any(p == q and logo for _, q, logo in BUILTIN_BG)


def bg_file(p):
    return p if os.path.isabs(p) else res(p)


def cover(img, w, h):
    r = max(w / img.width, h / img.height)
    im = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
    l, t = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((l, t, l + w, t + h))


# ---------- örnek (instance) ve mod yönetimi: her sürümün kendi mods klasörü var ----------
# ---------- saf mantık (tests/test_logic.py ile test edilir) ----------
MAX_OFFLINE = 3  # Microsoft hesabına ek olarak en fazla 3 çevrimdışı hesap
STATS = os.path.join(DATA, "playtime.json")


def ram_cap(total_mb=None):
    """Ayrılabilecek en yüksek RAM (MB): sistem RAM'inin %90'ı, en çok 64 GB."""
    return min(65536, int(total_mb * 0.9)) if total_mb else 65536


def parse_ram(text, total_mb=None):
    """'4256', '4256 MB', '6gb' -> MB. Sistem RAM'inin %90'ını geçemez."""
    m = re.fullmatch(r"\s*(\d+)\s*(mb|m|gb|g)?\s*", str(text).lower())
    if not m:
        raise ValueError("RAM'i sayı olarak yaz (örn. 4256)")
    mb = int(m.group(1)) * (1024 if (m.group(2) or "mb").startswith("g") else 1)
    cap = ram_cap(total_mb)
    if mb < 512:
        raise ValueError("En az 512 MB")
    if mb > cap:
        raise ValueError(f"En fazla {cap} MB")
    return mb


def res_for(mode, sw, sh, custom=(1280, 720)):
    ev = lambda v: v - v % 2
    if mode == "full":
        return ev(sw), ev(sh)
    if mode == "custom":
        return ev(min(custom[0], sw)), ev(min(custom[1], sh))
    return max(ev(int(sw * 0.8)), 854), max(ev(int(sh * 0.8)), 480)  # otomatik: ekranın %80'i


def fmt_dur(sec):
    sec = int(sec)
    if sec < 60:
        return f"{sec} sn"
    m = sec // 60
    if m < 60:
        return f"{m} dk"
    return f"{m // 60} sa {m % 60} dk" if m % 60 else f"{m // 60} sa"


def add_session(sessions, profile, version, start, sec, min_sec=5):
    if sec < min_sec:  # 5 sn'den kısa oturumlar sayılmaz
        return False
    sessions.insert(0, {"profile": profile, "version": version, "start": start, "sec": int(sec)})
    del sessions[100:]
    return True


def stats_summary(sessions):
    tot = {}
    for x in sessions:
        k = f"{x['profile']} · {x['version']}"
        tot[k] = tot.get(k, 0) + x["sec"]
    return {"total": sum(x["sec"] for x in sessions), "count": len(sessions), "top": max(tot, key=tot.get) if tot else None}


def can_add_offline(accounts):
    return len(accounts) < MAX_OFFLINE


def build_jvm_args(ram_mb, opt, extra=""):
    return [f"-Xmx{ram_mb}M", f"-Xms{min(2048, ram_mb)}M"] + (JVM_OPT if opt else []) + shlex.split(extra or "")


def total_ram_mb():
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("tp", "ap", "tf", "af", "tv", "av", "ae")]
            m = MS()
            m.l = ctypes.sizeof(m)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.tp // 1048576)
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 1048576
    except Exception:
        return None


NAV_ROW, NAV_H, NAV_PAD = 46, 42, 4  # sol menü satır yüksekliği, kutu yüksekliği, üst boşluk (tasarım px)


def ease_out(t):
    return 1 - (1 - t) ** 3


def nav_y(i, row, pad=4):
    return pad + i * row


def nav_index(y, row, pad, n):
    i = (y - pad) // row
    return int(i) if y >= pad and 0 <= i < n else None


SCALE_MIN, SCALE_MAX = 80, 150
THEMES = {"Mavi": {"accent": "#2bb6ff", "main": "#0a0e1a", "fill": "#131a2d"},
          "Mor": {"accent": "#a259ff", "main": "#0d0a1a", "fill": "#1a1330"},
          "Kızıl": {"accent": "#e23140", "main": "#120a0c", "fill": "#241417"}}


def parse_scale(text):
    m = re.fullmatch(r"\s*(\d{1,3})\s*%?\s*", str(text))
    if not m:
        raise ValueError(f"Sayı yaz ({SCALE_MIN}–{SCALE_MAX})")
    v = int(m.group(1))
    if not SCALE_MIN <= v <= SCALE_MAX:
        raise ValueError(f"{SCALE_MIN}–{SCALE_MAX} arası olmalı")
    return v


def parse_hex(text):
    t = str(text).strip().lstrip("#").lower()
    if re.fullmatch(r"[0-9a-f]{3}", t):
        t = "".join(c * 2 for c in t)
    if not re.fullmatch(r"[0-9a-f]{6}", t):
        raise ValueError("Renk kodu: #RRGGBB")
    return "#" + t


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in rgb)


def mix(a, b, t):
    return _hex(tuple(round(x + (y - x) * t) for x, y in zip(_rgb(a), _rgb(b))))


def shade(c, mult, add=0):
    return _hex(tuple(round(v * mult + add) for v in _rgb(c)))


def hsv_to_hex(h, s, v):
    return _hex(tuple(round(x * 255) for x in colorsys.hsv_to_rgb(h, s, v)))


def hex_to_hsv(c):
    return colorsys.rgb_to_hsv(*(v / 255 for v in _rgb(c)))


def on_accent(c):
    r, g, b = _rgb(c)
    return "#04101c" if (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.5 else "#ffffff"  # parlak vurgu -> koyu yazı


def make_theme(accent, main, fill):
    """3 renkten tüm arayüz paletini türetir: butonlar (accent), ana renk (main), dolgu/kartlar (fill)."""
    return {"ACC": accent, "ACC_H": mix(accent, "#ffffff", 0.35), "ONACC": on_accent(accent),
            "BG": main, "SIDE": mix(main, "#ffffff", 0.025), "PILL": mix(main, "#ffffff", 0.012),
            "CARD": fill, "CARD2": shade(fill, 1.42, 3), "HOV2": shade(fill, 1.9, 6), "EDGE": shade(fill, 1.55, 3)}


def set_theme(t):
    global BG, SIDE, PILL, CARD, CARD2, HOV2, EDGE, ACC, ACC_H, ONACC
    BG, SIDE, PILL, CARD, CARD2, HOV2, EDGE, ACC, ACC_H, ONACC = (t[k] for k in ("BG", "SIDE", "PILL", "CARD", "CARD2", "HOV2", "EDGE", "ACC", "ACC_H", "ONACC"))


def offline_uuid(name):
    return str(uuid.uuid3(uuid.NAMESPACE_DNS, "OfflinePlayer:" + name))


def skin_url(name, h):
    return f"https://minotar.net/armor/body/{urllib.parse.quote(name)}/{h}.png"


def set_autostart(on):
    """Windows ile başlat: sadece kurulu (exe) sürümde çalışır."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "AexisClient", 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            try:
                winreg.DeleteValue(k, "AexisClient")
            except FileNotFoundError:
                pass
    return True


def load_sessions():
    try:
        with open(STATS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_sessions(sess):
    with open(STATS, "w", encoding="utf-8") as f:
        json.dump(sess, f)


PALETTE = ["#2bb6ff", "#ff8a3d", "#8b7cff", "#1fd49a", "#ff5d73", "#f5c542", "#e056fd", "#5ad1ff"]
MS_REDIRECT = "http://localhost"


def new_profile(name, version, fabric, folder=None):
    pid = f"p{int(time.time() * 1000)}"
    return {"id": pid, "name": name, "version": version, "fabric": fabric, "dir": folder or pid}


def prof_by_id(c, pid):
    return next((p for p in c.get("profiles") or [] if p["id"] == pid), None)


def prof_color(p):
    return p.get("color") or PALETTE[sum(ord(ch) for ch in p["name"]) % len(PALETTE)]


def effective_ram(c):
    """Aktif profilin kendi RAM'i varsa o, yoksa genel ayar (MB)."""
    p = prof_by_id(c, c.get("profile"))
    return (p or {}).get("ram_mb") or c["ram_mb"]


CONTENT_TABS = [("mods", "Modlar", (".jar", ".disabled")), ("resourcepacks", "Texture Pack", (".zip",)), ("shaderpacks", "Shader", (".zip",))]


def prof_initials(name):
    w = [x for x in re.split(r"[\s\-_.]+", name) if x]
    return ((w[0][0] + w[1][0]) if len(w) > 1 else name[:2]).upper() or "?"


def inst_dir(c):
    p = prof_by_id(c, c.get("profile"))
    name = p["dir"] if p else f"{c['version']}-{'fabric' if c['fabric'] else 'vanilla'}"
    d = os.path.join(INST_DIR, name)
    os.makedirs(os.path.join(d, "mods"), exist_ok=True)
    return d


class _CallbackHandler(BaseHTTPRequestHandler):
    """Microsoft girişinden dönen adresi yakalayan küçük yerel sunucu."""
    def do_GET(self):
        self.server.url = f"http://localhost:{self.server.server_port}{self.path}"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("<html><body style='font-family:Segoe UI,sans-serif;background:#0a0e1a;color:#e8eefc;text-align:center;padding-top:90px'>"
                         "<h2>Giriş tamamlandı ✓</h2><p>Bu sekmeyi kapatıp Aexis Client'a dönebilirsin.</p></body></html>".encode("utf-8"))

    def log_message(self, *a):
        pass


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
            self.btn.configure(text="KUR", fg_color=ACC, hover_color=ACC_H, text_color=ONACC, state="normal")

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


NAV = [("home", "⌂", "Ana Sayfa"), ("servers", "☰", "Sunucular"), ("store", "▦", "Mod Kütüphanesi"), ("downloads", "↓", "İndirmeler"),
       ("player", "☺", "Oyuncu"), ("settings", "⚙", "Ayarlar")]
ORDER = ["home", "profile", "servers", "store", "downloads", "client", "player", "settings"]  # sayfa kayma yönü için sıra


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
        ctk.CTkLabel(self, text=d[:84] + ("…" if len(d) > 84 else ""), font=app.f_s, text_color=MUT, wraplength=330, justify="left",
                     anchor="w", height=34).pack(fill="x", padx=16, pady=(2, 4))
        self.btn = ctk.CTkButton(self, height=38, corner_radius=19, font=app.f_b, command=self.click)
        self.btn.pack(fill="x", padx=14, pady=(4, 14))
        self.refresh()


class ThemeDialog(ctk.CTkToplevel):
    """Renk paleti: butonlar / ana renk / dolgu için 3 renk seçilir (renk karesi + renk tonu çubuğu)."""
    SLOTS = [("accent", "Butonlar"), ("main", "Ana renk"), ("fill", "Dolgu")]

    def __init__(self, app):
        super().__init__(app, fg_color=BG)
        self.app, self.work, self.slot = app, dict(app.cfg["theme"]), "accent"
        sf = app._get_window_scaling()
        self.cw, self.chh, self.hh, self.ph = int(300 * sf), int(190 * sf), int(18 * sf), int(66 * sf)
        self.title("Tema ayarla")
        self.geometry("360x660")
        self.resizable(False, False)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text="Tema ayarla", font=app.f_h, text_color=TXT).pack(pady=(18, 0))
        ctk.CTkLabel(self, text="Bir bölüm seç; rengi kareden ve renk çubuğundan belirle.", font=app.f_s, text_color=MUT, wraplength=320).pack()
        pr = ctk.CTkFrame(self, fg_color="transparent")
        pr.pack(pady=(12, 4))
        for name in THEMES:
            app._btn(pr, name, lambda n=name: self._preset(n), 90).pack(side="left", padx=3)
        sl = ctk.CTkFrame(self, fg_color="transparent")
        sl.pack(pady=6)
        self.slot_btns = {}
        for k, t in self.SLOTS:
            b = ctk.CTkButton(sl, text=t, width=100, height=36, corner_radius=18, font=app.f_b, command=lambda k=k: self._pick(k))
            b.pack(side="left", padx=3)
            self.slot_btns[k] = b
        self.sv = Canvas(self, width=self.cw, height=self.chh, highlightthickness=0, bd=0, cursor="crosshair")
        self.sv.pack(pady=(8, 6))
        self.hue = Canvas(self, width=self.cw, height=self.hh, highlightthickness=0, bd=0, cursor="hand2")
        self.hue.pack(pady=(0, 8))
        for cv, fn in ((self.sv, self._sv_event), (self.hue, self._hue_event)):
            cv.bind("<Button-1>", fn)
            cv.bind("<B1-Motion>", fn)
        self.hex = ctk.CTkEntry(self, width=120, height=36, corner_radius=18, justify="center", fg_color=CARD, border_color=CARD2)
        self.hex.pack()
        self.hex.bind("<Return>", self._hex_event)
        self.prev = Canvas(self, width=self.cw, height=self.ph, highlightthickness=0, bd=0)
        self.prev.pack(pady=10)
        bt = ctk.CTkFrame(self, fg_color="transparent")
        bt.pack(pady=4)
        app._btn(bt, "Uygula", self._apply, 110, "acc").pack(side="left", padx=4)
        app._btn(bt, "Sıfırla", lambda: self._preset("Mavi"), 100).pack(side="left", padx=4)
        app._btn(bt, "İptal", self.destroy, 90).pack(side="left", padx=4)
        hx = Image.linear_gradient("L").rotate(90, expand=True).resize((self.cw, self.hh))  # solda 0 -> sağda 255
        full = Image.new("L", (self.cw, self.hh), 255)
        self._hue_img = ImageTk.PhotoImage(Image.merge("HSV", (hx, full, full)).convert("RGB"))
        self._pick("accent")

    def _make_sv(self):
        w, h = self.cw, self.chh
        base = Image.new("RGB", (w, h), _rgb(hsv_to_hex(self.h, 1, 1)))
        mx = ImageOps.invert(Image.linear_gradient("L").rotate(90, expand=True).resize((w, h)))  # solda beyaz
        im = Image.composite(Image.new("RGB", (w, h), (255, 255, 255)), base, mx)
        return ImageTk.PhotoImage(Image.composite(Image.new("RGB", (w, h), (0, 0, 0)), im, Image.linear_gradient("L").resize((w, h))))  # altta siyah

    def _pick(self, k):
        self.slot = k
        self.h, self.s, self.v = hex_to_hsv(self.work[k])
        self.h = min(self.h, 0.999)
        self._redraw()

    def _redraw(self):
        self._sv_img = self._make_sv()
        self.sv.delete("all")
        self.sv.create_image(0, 0, image=self._sv_img, anchor="nw")
        x, y = self.s * self.cw, (1 - self.v) * self.chh
        self.sv.create_oval(x - 8, y - 8, x + 8, y + 8, outline="#000000", width=3)
        self.sv.create_oval(x - 7, y - 7, x + 7, y + 7, outline="#ffffff", width=2)
        self.hue.delete("all")
        self.hue.create_image(0, 0, image=self._hue_img, anchor="nw")
        hx = self.h * self.cw
        self.hue.create_rectangle(hx - 3, 0, hx + 3, self.hh, fill="#ffffff", outline="#000000")
        self.work[self.slot] = hsv_to_hex(self.h, self.s, self.v)
        self.hex.delete(0, "end")
        self.hex.insert(0, self.work[self.slot])
        for k, b in self.slot_btns.items():
            on = k == self.slot
            b.configure(fg_color=self.work[k], hover_color=self.work[k], text_color=on_accent(self.work[k]) if k != "main" else "#ffffff",
                        border_width=3 if on else 0, border_color="#ffffff")
        t = make_theme(self.work["accent"], self.work["main"], self.work["fill"])
        p, w, h = self.prev, self.cw, self.ph
        p.delete("all")
        p.configure(bg=t["BG"])
        p.create_rectangle(0, 0, int(w * 0.26), h, fill=t["SIDE"], outline="")
        p.create_rectangle(10, 12, int(w * 0.26) - 10, 28, fill=t["CARD2"], outline=t["ACC"])
        p.create_rectangle(10, 36, int(w * 0.26) - 10, 46, fill=t["CARD"], outline="")
        p.create_rectangle(int(w * 0.30), 8, w - 8, h - 8, fill=t["CARD"], outline=t["EDGE"])
        p.create_rectangle(int(w * 0.34), h // 2 - 12, int(w * 0.34) + 78, h // 2 + 12, fill=t["ACC"], outline="")
        p.create_text(int(w * 0.34) + 39, h // 2, text="Oyna", fill=t["ONACC"], font=("Segoe UI", 9, "bold"))
        p.create_rectangle(int(w * 0.34) + 90, h // 2 - 12, w - 20, h // 2 + 12, fill=t["CARD2"], outline="")

    def _sv_event(self, e):
        self.s = max(0.0, min(1.0, e.x / self.cw))
        self.v = 1 - max(0.0, min(1.0, e.y / self.chh))
        self._redraw()

    def _hue_event(self, e):
        self.h = max(0.0, min(0.999, e.x / self.cw))
        self._redraw()

    def _hex_event(self, e=None):
        try:
            self.h, self.s, self.v = hex_to_hsv(parse_hex(self.hex.get()))
            self.h = min(self.h, 0.999)
        except ValueError:
            pass
        self._redraw()

    def _preset(self, name):
        self.work = dict(THEMES[name])
        self._pick(self.slot)

    def _apply(self):
        t = dict(self.work)
        self.destroy()
        self.app.after(40, lambda: self.app.apply_theme(t))


class App(ctk.CTk):
    def __init__(self):
        if os.name == "nt":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Aexis.Client.1")
            except Exception:
                pass
        ctk.set_appearance_mode("dark")
        cfg0 = load_cfg()
        try:
            set_theme(make_theme(*(parse_hex(cfg0["theme"][k]) for k in ("accent", "main", "fill"))))  # kayıtlı tema
        except Exception:
            pass
        sc0 = cfg0.get("scale", 100) / 100  # arayüz ölçeği (Ayarlar > Görünüm), açılışta uygulanır
        ctk.set_widget_scaling(sc0)
        ctk.set_window_scaling(sc0)
        super().__init__(fg_color=BG)
        self.cfg = load_cfg()
        if self.cfg.get("accounts") is None:  # eski sürümden gelen kullanıcı adını ana hesap yap
            u = self.cfg.get("username", "Player")
            self.cfg["accounts"] = [u] if u != "Player" else []
        # profil göçü: eski tek sürümlü kurulum "Varsayılan" profile dönüşür (modlar korunur)
        if not self.cfg.get("profiles"):
            legacy = f"{self.cfg['version']}-{'fabric' if self.cfg['fabric'] else 'vanilla'}"
            pr = new_profile("Varsayılan", self.cfg["version"], self.cfg["fabric"], legacy)
            self.cfg["profiles"], self.cfg["profile"] = [pr], pr["id"]
        ap = prof_by_id(self.cfg, self.cfg.get("profile")) or self.cfg["profiles"][0]
        self.cfg["profile"], self.cfg["version"], self.cfg["fabric"] = ap["id"], ap["version"], ap["fabric"]
        # her açılışta ana hesap (ilk eklenen) aktif olur
        self.cfg["use_ms"] = False
        if self.cfg["accounts"]:
            self.cfg["username"] = self.cfg["accounts"][0]
        elif self.cfg.get("ms"):
            self.cfg["use_ms"] = True
        if str(self.cfg.get("bg", "auto")).startswith("assets/") and self.cfg["bg"] not in [q for _, q, _ in BUILTIN_BG]:
            self.cfg["bg"] = "auto"  # kaldırılan eski arka plan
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
        self.pf_tab = "mods"  # profil sayfasında açık içerik sekmesi
        self.sid = self.offset = 0
        self._fc, self.slide_i, self._sid_after, self._thumbs = {}, 0, None, {}
        self.dirty, self.pack_hits, self.recent_done, self._server = True, None, False, None
        self.sessions = load_sessions()
        self.proc, self._stopped, self._shown, self._slide_id, self._ms_busy, self._del_armed = None, False, None, 0, False, False
        self._build("home")
        threading.Thread(target=self._fetch_versions, daemon=True).start()

    def _build(self, page="home"):
        sf = self._get_window_scaling()
        self.grid_columnconfigure(0, minsize=int(SW * sf))
        self.grid_columnconfigure(1, weight=1)
        self.grid_columnconfigure(2, minsize=int(RW * sf))
        self.grid_rowconfigure(0, weight=1)
        self._shown, self.dirty = None, True
        self._sidebar()
        self.content = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.content.grid(row=0, column=1, sticky="nsew")
        self._rightpanel()
        self.pages = {"home": self._home(), "profile": self._profile(), "servers": self._servers(), "store": self._store(),
                      "downloads": self._downloads(), "client": self._client(), "settings": self._settings(), "player": self._player()}
        self.toast = ctk.CTkLabel(self, text="", height=34, corner_radius=17, fg_color=PILL, text_color=TXT, font=self.f_s)
        self.refresh_chips()
        self.refresh_user()
        self.show(page, False)
        if self.busy:  # oyun çalışırken arayüz yeniden kurulduysa düğmeler doğru durumda kalsın
            self.play.configure(state="disabled", text="●  Çalışıyor" if self.proc else "…")
            self.stop_btn.configure(state="normal" if self.proc else "disabled")

    def apply_theme(self, t):
        """Seçilen 3 renkten paleti türetir, kaydeder ve arayüzü yeni renklerle yeniden kurar."""
        self.cfg["theme"] = {k: parse_hex(t[k]) for k in ("accent", "main", "fill")}
        save_cfg(self.cfg)
        set_theme(make_theme(**self.cfg["theme"]))
        self._rebuild()

    def _rebuild(self):
        """Arayüzü olduğu sayfada baştan kurar (tema / ölçek değişince)."""
        page = self.cur
        self._slide_id += 1
        for attr in ("_rs", "_sid_after"):
            if getattr(self, attr, None):
                self.after_cancel(getattr(self, attr))
                setattr(self, attr, None)
        self.configure(fg_color=BG)
        for w in self.winfo_children():
            w.destroy()
        self._build(page)

    def theme_dialog(self):
        ThemeDialog(self)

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
        st = {"soft": (CARD2, HOV2, TXT), "acc": (ACC, ACC_H, ONACC), "white": ("#ffffff", "#dbe6f5", "#0a0e1a"), "red": (CARD2, RED, TXT)}[kind]
        return ctk.CTkButton(p, text=text, width=w, height=36, corner_radius=18, fg_color=st[0], hover_color=st[1], text_color=st[2], font=self.f_b, command=cmd)

    def _head(self, p, title, sub=""):
        h = ctk.CTkFrame(p, fg_color="transparent")
        h.pack(fill="x", padx=20, pady=(20, 8))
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

    def show(self, name, animate=True):
        old, self.cur = self._shown, name
        self._nav_to(name, animate and old is not None)
        if name == "home":
            self.toast.place_forget()
            self._arm_slide()
        elif name == "profile":
            self.refresh_profile()
        elif name == "store":
            if self.dirty:
                self.dirty = False
                self.search(True)
        elif name == "settings":
            self.refresh_bg_picker()
        elif name == "player":
            self.refresh_accounts()
        elif name == "servers":
            self.refresh_servers()
        elif name == "downloads":
            self.refresh_downloads()
        elif name == "client":
            self._load_pack()
        self._slide_id += 1
        if old is None or old == name or not animate:
            for p in self.pages.values():
                p.place_forget()
            self.pages[name].place(x=0, y=0, relwidth=1, relheight=1)
        else:
            self._slide(old, name, self._slide_id)
        self._shown = name
        self.after(80, self._tint)

    def _slide(self, old, new, sid):
        """Sayfalar arası yumuşak dikey kayma: aşağı inerken yeni sayfa alttan, yukarı çıkarken üstten gelir."""
        for k, p in self.pages.items():
            if k not in (old, new):
                p.place_forget()
        hh = max(self.content.winfo_height(), 200)
        sign = 1 if ORDER.index(new) > ORDER.index(old) else -1
        po, pn = self.pages[old], self.pages[new]
        pn.place(x=0, y=sign * hh, relwidth=1, relheight=1)
        n = 14

        def step(i):
            if sid != self._slide_id:
                return
            e = ease_out(i / n)
            po.place(x=0, y=int(-sign * hh * e), relwidth=1, relheight=1)
            pn.place(x=0, y=int(sign * hh * (1 - e)), relwidth=1, relheight=1)
            if i < n:
                self.after(15, lambda: step(i + 1))
            else:
                po.place_forget()
                pn.place(x=0, y=0, relwidth=1, relheight=1)
        step(1)

    # ---------- sol menü + profiller ----------
    def _sidebar(self):
        sb = ctk.CTkFrame(self, width=SW, corner_radius=0, fg_color=SIDE)
        sb.grid(row=0, column=0, sticky="nsew")
        sb.grid_propagate(False)
        logo = ctk.CTkImage(Image.open(res("assets/logo.png")), size=(44, 44))
        ctk.CTkLabel(sb, text="  AEXIS", image=logo, compound="left", font=ctk.CTkFont("Segoe UI", 21, "bold"), text_color=TXT).pack(anchor="w", padx=16, pady=(20, 0))
        ctk.CTkLabel(sb, text="CLIENT", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=ACC).pack(anchor="w", padx=22, pady=(0, 14))
        sf = self._get_window_scaling()
        self._nrow, self._nh, self._npad = int(NAV_ROW * sf), int(NAV_H * sf), int(NAV_PAD * sf)
        nw = int((SW - 24) * sf)
        self.navcv = Canvas(sb, width=nw, height=len(NAV) * self._nrow + 2 * self._npad, bg=SIDE, highlightthickness=0, bd=0)
        self.navcv.pack(padx=12, pady=2)
        self._ind_img = self._pill_img(nw, self._nh, sf)
        self._ind = self.navcv.create_image(0, self._npad, image=self._ind_img, anchor="nw", state="hidden")
        self._nav_anim, self._nav_y = 0, float(self._npad)
        fnt = ctk.CTkFont("Segoe UI", int(14 * sf), "bold")
        self._nav_txt = {}
        for i, (k, g, t) in enumerate(NAV):
            self._nav_txt[k] = self.navcv.create_text(int(20 * sf), nav_y(i, self._nrow, self._npad) + self._nh // 2, text=f"{g}   {t}", anchor="w", font=fnt, fill=TXT)
        self.navcv.bind("<Button-1>", self._nav_click)
        self.navcv.bind("<Motion>", lambda e: self.navcv.config(cursor="hand2" if nav_index(e.y, self._nrow, self._npad, len(NAV)) is not None else ""))
        ctk.CTkFrame(sb, height=1, fg_color=EDGE).pack(fill="x", padx=18, pady=(12, 0))
        ctk.CTkLabel(sb, text="PROFİLLER", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color=MUT).pack(anchor="w", padx=22, pady=(12, 4))
        self.chip_box = ctk.CTkFrame(sb, fg_color="transparent")
        self.chip_box.pack(fill="x", padx=14)
        self.chip_lbl = ctk.CTkLabel(sb, text="", font=ctk.CTkFont("Segoe UI", 11), text_color=MUT, anchor="w")
        self.chip_lbl.pack(fill="x", padx=22, pady=(4, 0))

    def _pill_img(self, w, h, sf):
        S = 4
        im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        box = (0, 0, w * S - 1, h * S - 1)
        d.rounded_rectangle(box, radius=h * S // 2, fill=_rgb(CARD2) + (255,))
        d.rounded_rectangle(box, radius=h * S // 2, outline=_rgb(ACC) + (255,), width=max(1, int(S * sf)))
        return ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS))

    def _nav_click(self, e):
        i = nav_index(e.y, self._nrow, self._npad, len(NAV))
        if i is not None:
            self.show(NAV[i][0])

    def _nav_to(self, name, animate=True):
        """Etkin öğenin kutusu menüde yumuşakça kayar; menüde olmayan sayfada (profil) gizlenir."""
        for k, tid in self._nav_txt.items():
            self.navcv.itemconfigure(tid, fill=ACC if k == name else TXT)
        self._nav_anim += 1
        keys = [k for k, _, _ in NAV]
        if name not in keys:
            self.navcv.itemconfigure(self._ind, state="hidden")
            return
        ty, y0, aid = float(nav_y(keys.index(name), self._nrow, self._npad)), self._nav_y, self._nav_anim
        self.navcv.itemconfigure(self._ind, state="normal")

        def step(i):
            if aid != self._nav_anim:
                return
            self._nav_y = y0 + (ty - y0) * ease_out(i / 14)
            self.navcv.coords(self._ind, 0, self._nav_y)
            if i < 14:
                self.after(15, lambda: step(i + 1))
        if animate and y0 != ty:
            step(1)
        else:
            self._nav_y = ty
            self.navcv.coords(self._ind, 0, ty)

    def refresh_chips(self):
        for w in self.chip_box.winfo_children():
            w.destroy()
        ps = self.cfg["profiles"]
        for i, p in enumerate(ps):
            on = p["id"] == self.cfg["profile"]
            ctk.CTkButton(self.chip_box, text=prof_initials(p["name"]), width=44, height=44, corner_radius=14, fg_color=prof_color(p),
                          hover_color=prof_color(p), text_color="#06101e", font=ctk.CTkFont("Segoe UI", 14, "bold"),
                          border_width=3 if on else 0, border_color="#ffffff", command=lambda pid=p["id"]: self.select_profile(pid)
                          ).grid(row=i // 4, column=i % 4, padx=4, pady=4)
        n = len(ps)
        ctk.CTkButton(self.chip_box, text="+", width=44, height=44, corner_radius=14, fg_color="transparent", hover_color=CARD2, border_width=1,
                      border_color=MUT, text_color=MUT, font=ctk.CTkFont("Segoe UI", 20), command=self.add_profile_dialog
                      ).grid(row=n // 4, column=n % 4, padx=4, pady=4)
        ap = prof_by_id(self.cfg, self.cfg["profile"])
        self.chip_lbl.configure(text=f"{ap['name']} · {ap['version']} · {'Fabric' if ap['fabric'] else 'Vanilla'}")

    def select_profile(self, pid, go=True):
        p = prof_by_id(self.cfg, pid)
        if not p:
            return
        self.cfg["profile"], self.cfg["version"], self.cfg["fabric"] = pid, p["version"], p["fabric"]
        save_cfg(self.cfg)
        self.dirty, self.pack_hits, self._del_armed = True, None, False
        self.refresh_chips()
        self._draw_home()
        if hasattr(self, "sw_fabric"):
            self.sw_fabric.select() if p["fabric"] else self.sw_fabric.deselect()
        if go:
            self.show("profile")
        else:
            self.refresh_profile()

    def _store_profile(self):
        """Aktif sürüm/Fabric değişikliğini aktif profile yazar."""
        p = prof_by_id(self.cfg, self.cfg["profile"])
        if p:
            p["version"], p["fabric"] = self.cfg["version"], self.cfg["fabric"]
        save_cfg(self.cfg)
        self.refresh_chips()

    def add_profile_dialog(self):
        win = ctk.CTkToplevel(self, fg_color=BG)
        win.title("Yeni profil")
        win.geometry("420x400")
        win.resizable(False, False)
        win.after(100, win.grab_set)
        ctk.CTkLabel(win, text="Yeni profil", font=self.f_h, text_color=TXT).pack(pady=(20, 2))
        ctk.CTkLabel(win, text="Her profilin kendi sürümü ve mod klasörü olur.", font=self.f_s, text_color=MUT).pack()
        name = ctk.CTkEntry(win, placeholder_text="Profil adı (örn. PvP, Survival)", width=300, height=42, corner_radius=21, fg_color=CARD, border_color=CARD2)
        name.pack(pady=(18, 10))
        vers = self.versions or [self.cfg["version"]]
        ver = ctk.CTkOptionMenu(win, values=vers, width=300, height=42, corner_radius=21, fg_color=CARD, button_color=CARD2)
        ver.set(self.cfg["version"] if self.cfg["version"] in vers else vers[0])
        ver.pack(pady=6)
        fab = ctk.CTkSwitch(win, text="Fabric (modlar için)", font=self.f_s, progress_color=ACC)
        fab.select()
        fab.pack(pady=14)

        def ok():
            n = name.get().strip() or f"Profil {len(self.cfg['profiles']) + 1}"
            p = new_profile(n[:24], ver.get(), bool(fab.get()))
            self.cfg["profiles"].append(p)
            win.destroy()
            self.select_profile(p["id"])
        self._btn(win, "Oluştur", ok, 150, "acc").pack(pady=14)

    def ph_user(self):
        return ctk.CTkImage(Image.new("RGBA", (40, 40), (34, 46, 78, 255)), size=(40, 40))

    # ---------- sağ panel: başlangıç, oynanan hesap, haberler ----------
    def _rightpanel(self):
        r = ctk.CTkScrollableFrame(self, width=RW - 30, fg_color=SIDE, corner_radius=0)
        r.grid(row=0, column=2, sticky="nsew")
        c1 = ctk.CTkFrame(r, fg_color=CARD, corner_radius=20)
        c1.pack(fill="x", padx=4, pady=(14, 6))
        ctk.CTkLabel(c1, text="Başlangıç", font=self.f_b, text_color=TXT).pack(anchor="w", padx=16, pady=(14, 4))
        self.gs_box = ctk.CTkFrame(c1, fg_color="transparent")
        self.gs_box.pack(fill="x", padx=14, pady=(0, 12))
        c2 = ctk.CTkFrame(r, fg_color=CARD, corner_radius=20)
        c2.pack(fill="x", padx=4, pady=6)
        ctk.CTkLabel(c2, text="Oynanan hesap", font=self.f_b, text_color=TXT).pack(anchor="w", padx=16, pady=(14, 8))
        row = ctk.CTkFrame(c2, fg_color=BG, corner_radius=16)
        row.pack(fill="x", padx=12)
        self.acc_av = ctk.CTkLabel(row, text="", width=44, height=44, image=self.ph_user())
        self.acc_av.pack(side="left", padx=(10, 8), pady=10)
        self.acc_menu_btn = ctk.CTkButton(row, text="▾", width=34, height=34, corner_radius=17, fg_color=CARD2, hover_color=HOV2,
                                          text_color=TXT, font=ctk.CTkFont("Segoe UI", 14, "bold"), command=self.acc_menu)
        self.acc_menu_btn.pack(side="right", padx=(0, 10))  # önce sağa yaslanır, yazı sıkıştırmasın
        col = ctk.CTkFrame(row, fg_color="transparent")
        col.pack(side="left")
        self.acc_name = ctk.CTkLabel(col, text="", font=self.f_b, text_color=TXT, anchor="w")
        self.acc_name.pack(anchor="w")
        self.acc_type = ctk.CTkLabel(col, text="", font=self.f_s, text_color=MUT, anchor="w")
        self.acc_type.pack(anchor="w")
        self.ms_btn = ctk.CTkButton(c2, text="", height=40, corner_radius=20, fg_color=ACC, hover_color=ACC_H, text_color=ONACC, font=self.f_b)
        self.ms_btn.pack(fill="x", padx=12, pady=(10, 14))
        c4 = ctk.CTkFrame(r, fg_color=CARD, corner_radius=20)
        c4.pack(fill="x", padx=4, pady=6)
        ctk.CTkLabel(c4, text="Hızlı erişim", font=self.f_b, text_color=TXT).pack(anchor="w", padx=16, pady=(14, 6))
        g = ctk.CTkFrame(c4, fg_color="transparent")
        g.pack(padx=8, pady=(0, 14))
        for i, (t, k) in enumerate([("Modlar", "store"), ("Sunucular", "servers"), ("İndirmeler", "downloads"), ("Ayarlar", "settings")]):
            self._btn(g, t, lambda k=k: self.show(k), 106).grid(row=i // 2, column=i % 2, padx=3, pady=3)
        ctk.CTkLabel(r, text="“Oyun seninle daha güzel.”", font=self.f_s, text_color=MUT).pack(pady=10)

    def active_account(self):
        c = self.cfg
        if c.get("use_ms") and c.get("ms"):
            return c["ms"]["name"], "Microsoft hesabı"
        main = c.get("accounts") and c["username"] == c["accounts"][0]
        return c["username"], "Çevrimdışı • Ana hesap" if main else "Çevrimdışı"

    def refresh_user(self):
        n, t = self.active_account()
        main = self.cfg.get("accounts") and self.cfg["username"] == self.cfg["accounts"][0]
        self.acc_name.configure(text=n[:14])
        self.acc_type.configure(text="Microsoft" if self.cfg.get("use_ms") and self.cfg.get("ms") else ("Ana hesap" if main else "Çevrimdışı"))
        self.load_icon(self._head_url(n, 44), self.acc_av, 44)
        if self.cfg.get("ms"):
            self.ms_btn.configure(text="Hesapları yönet", fg_color=CARD2, hover_color=HOV2, text_color=TXT, command=lambda: self.show("player"))
        else:
            self.ms_btn.configure(text="Microsoft hesabını bağla", fg_color=ACC, hover_color=ACC_H, text_color=ONACC, command=self.ms_login)
        for w in self.gs_box.winfo_children():
            w.destroy()
        for txt, done, cmd in [("İlk profilini oluştur", len(self.cfg["profiles"]) > 0, None),
                               ("Microsoft hesabını bağla", bool(self.cfg.get("ms")), self.ms_login),
                               ("İlk modunu kur", bool(load_dl()), lambda: self.show("store"))]:
            lab = ctk.CTkLabel(self.gs_box, text=f"{'✓' if done else '○'}   {txt}", font=self.f_s, text_color=ACC if done else TXT, anchor="w")
            lab.pack(fill="x", pady=3)
            if cmd and not done:
                lab.configure(cursor="hand2")
                lab.bind("<Button-1>", lambda e, cmd=cmd: cmd())

    def acc_menu(self):
        m = Menu(self, tearoff=0, bg=CARD, fg=TXT, activebackground=ACC, activeforeground=ONACC, bd=0, font=("Segoe UI", 10))
        for a in self.cfg.get("accounts", []):
            m.add_command(label=f"{a}   (Çevrimdışı)", command=lambda a=a: self.login_account(a))
        if self.cfg.get("ms"):
            m.add_command(label=f"{self.cfg['ms']['name']}   (Microsoft)", command=self.login_ms)
        if self.cfg.get("accounts") or self.cfg.get("ms"):
            m.add_separator()
        m.add_command(label="Hesapları yönet…", command=lambda: self.show("player"))
        m.tk_popup(self.acc_menu_btn.winfo_rootx(), self.acc_menu_btn.winfo_rooty() + self.acc_menu_btn.winfo_height())

    def refresh_ver(self):
        self.ver_btn.configure(text=f"{self.cfg['version']}  ▾")

    def pick_version(self):
        COLS = 4
        win = ctk.CTkToplevel(self, fg_color=BG)
        win.title("Sürüm seç")
        win.geometry("560x520")
        win.resizable(False, False)
        win.after(100, win.grab_set)
        ctk.CTkLabel(win, text="Sürüm seç", font=self.f_h, text_color=TXT).pack(pady=(18, 2))
        ctk.CTkLabel(win, text="Seçili profilin sürümü değişir.", font=self.f_s, text_color=MUT).pack()
        fr = ctk.CTkScrollableFrame(win, fg_color="transparent")
        fr.pack(fill="both", expand=True, padx=(16, 6), pady=12)  # sağda scrollbar'a pay bırak
        for i in range(COLS):
            fr.grid_columnconfigure(i, weight=1, uniform="ver")  # tüm sütunlar eşit genişlik
        for i, v in enumerate(self.versions or [self.cfg["version"]]):
            cur = v == self.cfg["version"]
            rp = 12 if i % COLS == COLS - 1 else 5  # son sütun scrollbar'ın altına girmesin
            ctk.CTkButton(fr, text=v, width=90, height=34, corner_radius=17, fg_color=ACC if cur else CARD, hover_color=ACC_H if cur else CARD2,
                          text_color=ONACC if cur else TXT, command=lambda v=v: (self.set_version(v), win.destroy())
                          ).grid(row=i // COLS, column=i % COLS, padx=(5, rp), pady=4, sticky="ew")

    def set_version(self, v):
        self.cfg["version"] = v
        self._store_profile()
        self.refresh_ver()
        self.dirty = True
        self._draw_home()
        self._pack_rows()
        if self.cur == "profile":
            self.refresh_profile()

    # ---------- ana sayfa ----------
    def _home(self):
        f = ctk.CTkFrame(self.content, fg_color=BG, corner_radius=0)
        self.cv = Canvas(f, width=CW, height=CH, highlightthickness=0, bd=0, bg=BG)
        self.cv.pack(fill="both", expand=True)
        self.cw, self.ch, self._rs = CW, CH, None  # canvas'ın gerçek boyutu (DPI / ölçek farkına uyar)
        self.cv.bind("<Configure>", self._cv_resize)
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
        self.ver_btn = ctk.CTkButton(r2, width=124, height=58, corner_radius=29, fg_color=CARD2, hover_color=HOV2, font=self.f_b, command=self.pick_version)
        self.ver_btn.pack(side="left")
        self.play = ctk.CTkButton(r2, text="▶   OYNA", width=252, height=58, corner_radius=29, fg_color=ACC, hover_color=ACC_H,
                                  text_color=ONACC, font=ctk.CTkFont("Segoe UI", 19, "bold"), command=self.start)
        self.play.pack(side="left", padx=(10, 0))
        r3 = ctk.CTkFrame(p, fg_color="transparent")
        r3.pack(padx=18, pady=(0, 18))
        self.stop_btn = ctk.CTkButton(r3, text="■  Durdur", width=190, height=42, corner_radius=21, fg_color=CARD2, hover_color=RED,
                                      font=self.f_b, state="disabled", command=self.stop_game)
        self.stop_btn.pack(side="left")
        ctk.CTkButton(r3, text="▤  Logları görüntüle", width=206, height=42, corner_radius=21, fg_color=CARD2, hover_color=HOV2,
                      font=self.f_b, command=self.open_game_logs).pack(side="left", padx=(10, 0))
        self.panel = p
        self._draw_home()
        return f

    def _frame(self, path):
        """Arka planı pencereye göre kırpar, okunaklı olsun diye sol ve alt tarafı karartır."""
        key = (path, self.cw, self.ch)
        if key in self._fc:
            return self._fc[key]
        try:
            img = Image.open(bg_file(path)).convert("RGBA")
        except Exception:
            img = Image.open(res("assets/kizil_ay_kalesi.jpg")).convert("RGBA")
        cw, ch = self.cw, self.ch
        img = cover(img, cw, ch)
        v = Image.linear_gradient("L").resize((cw, ch)).point(lambda p: int(p * 0.62))
        h = ImageOps.invert(Image.linear_gradient("L").rotate(90, expand=True).resize((cw, ch))).point(lambda p: int(p * 0.5))
        ov = Image.new("RGBA", (cw, ch), (6, 10, 22, 0))
        ov.putalpha(ImageChops.lighter(v, h))
        rgb = Image.alpha_composite(img, ov).convert("RGB")
        if len(self._fc) >= 6:
            self._fc.pop(next(iter(self._fc)))
        self._fc[key] = rgb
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
        self._hero(lst[self.slide_i])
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

    def _cv_resize(self, e):
        if abs(e.width - self.cw) > 3 or abs(e.height - self.ch) > 3:
            self.cw, self.ch = e.width, e.height
            if self._rs:
                self.after_cancel(self._rs)
            self._rs = self.after(120, self._draw_home)

    def _draw_home(self):
        cv, f = self.cv, self.ch / CH  # f: tasarım boyutuna göre ölçek
        cv.delete("all")
        self.refresh_ver()
        self._bgrgb = self._frame(self._bg_choice())
        self._bg = ImageTk.PhotoImage(self._bgrgb)
        self._bg_item = cv.create_image(0, 0, image=self._bg, anchor="nw")
        big = ctk.CTkFont("Segoe UI", int(70 * f), "bold")
        cv.create_text(int(67 * f), self.ch - int(357 * f), text="AEXIS", font=big, fill="#0a2a48", anchor="w", tags="hero")
        cv.create_text(int(64 * f), self.ch - int(360 * f), text="AEXIS", font=big, fill="#ffffff", anchor="w", tags="hero")
        mode = "Fabric" if self.cfg["fabric"] else "Vanilla"
        cv.create_text(int(66 * f), self.ch - int(306 * f), text="Minecraft'ı kendi tarzınla başlat", font=ctk.CTkFont("Segoe UI", int(16 * f)), fill="#e3f1ff", anchor="w", tags="hero")
        cv.create_text(int(66 * f), self.ch - int(278 * f), text=f"{self.cfg['version']} · {mode} · {effective_ram(self.cfg)} MB RAM", font=ctk.CTkFont("Segoe UI", int(13 * f), "bold"), fill="#6fcfff", anchor="w")
        cv.create_window(int(40 * f), self.ch - int(40 * f), anchor="sw", window=self.panel)
        self._hero(self._bg_choice())
        self.after(120, self._tint)
        self._arm_slide()

    def _hero(self, path):
        self.cv.itemconfigure("hero", state="hidden" if has_logo(path) else "normal")  # görselde AEXIS logosu varsa üstüne yazma

    def _tint(self):
        """Hap köşelerini altındaki arka plan rengine uydurur (CTk gerçek saydamlık desteklemiyor)."""
        ws = [getattr(self, "panel", None)]
        for w in ws:
            if w is None:
                continue
            try:
                if self.cur != "home":
                    w.configure(bg_color=BG)
                    continue
                x, y = w.winfo_rootx() - self.cv.winfo_rootx(), w.winfo_rooty() - self.cv.winfo_rooty()
                ww, hh, k = w.winfo_width(), w.winfo_height(), 14
                tot = [0, 0, 0]
                for cx, cy in ((x, y), (x + ww - k, y), (x, y + hh - k), (x + ww - k, y + hh - k)):
                    cx, cy = max(0, min(cx, self.cw - k)), max(0, min(cy, self.ch - k))
                    px = self._bgrgb.crop((cx, cy, cx + k, cy + k)).resize((1, 1), Image.BOX).getpixel((0, 0))
                    tot = [t + v for t, v in zip(tot, px)]
                w.configure(bg_color="#%02x%02x%02x" % tuple(t // 4 for t in tot))
            except Exception:
                pass

    # ---------- profil sayfası ----------
    def _profile(self):
        f = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        hd = ctk.CTkFrame(f, fg_color=CARD, corner_radius=22)
        hd.pack(fill="x", padx=20, pady=(20, 8))
        self.pf_icon = ctk.CTkLabel(hd, text="", width=76, height=76, corner_radius=22, font=ctk.CTkFont("Segoe UI", 26, "bold"), text_color="#06101e")
        self.pf_icon.pack(side="left", padx=18, pady=18)
        col = ctk.CTkFrame(hd, fg_color="transparent")
        col.pack(side="left")
        self.pf_name = ctk.CTkLabel(col, text="", font=ctk.CTkFont("Segoe UI", 24, "bold"), text_color=TXT, anchor="w")
        self.pf_name.pack(anchor="w")
        self.pf_sub = ctk.CTkLabel(col, text="", font=self.f_s, text_color=MUT, anchor="w")
        self.pf_sub.pack(anchor="w")
        self._btn(hd, "⚙", self.profile_settings, 44).pack(side="right", padx=(0, 18))  # sağdan sola: önce dişli, sonra Oyna
        self._btn(hd, "▶  Oyna", self.start, 110, "acc").pack(side="right", padx=(0, 8))
        row = ctk.CTkFrame(f, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(6, 4))
        self.pf_tabs = {}
        for k, t, _ in CONTENT_TABS:
            b = ctk.CTkButton(row, text=t, width=len(t) * 8 + 40, height=34, corner_radius=17, font=self.f_s, command=lambda k=k: self._pf_set_tab(k))
            b.pack(side="left", padx=(0, 6))
            self.pf_tabs[k] = b
        self._btn(row, "Aexis Paketi", lambda: self.show("client"), 120).pack(side="right")
        self._btn(row, "Klasörü aç", lambda: self.open_dir(os.path.join(inst_dir(self.cfg), self.pf_tab)), 110).pack(side="right", padx=(0, 8))
        self.pf_box = ctk.CTkFrame(f, fg_color="transparent")
        self.pf_box.pack(fill="x", padx=16, pady=(8, 0))
        return f

    def _pf_set_tab(self, k):
        self.pf_tab = k
        self.refresh_profile()

    def refresh_profile(self):
        p = prof_by_id(self.cfg, self.cfg["profile"])
        self.pf_icon.configure(text=prof_initials(p["name"]), fg_color=prof_color(p))
        self.pf_name.configure(text=p["name"])
        base = inst_dir(self.cfg)
        found = {}
        for k, _, ext in CONTENT_TABS:
            d = os.path.join(base, k)
            os.makedirs(d, exist_ok=True)
            found[k] = sorted(x for x in os.listdir(d) if x.endswith(ext))
        self.pf_sub.configure(text=f"{p['version']}  •  {'Fabric' if p['fabric'] else 'Vanilla'}  •  {len(found['mods'])} mod  •  {effective_ram(self.cfg)} MB RAM")
        for k, t, _ in CONTENT_TABS:
            on = k == self.pf_tab
            self.pf_tabs[k].configure(text=f"{t} ({len(found[k])})", fg_color=ACC if on else CARD, hover_color=ACC_H if on else CARD2, text_color=ONACC if on else TXT)
        sub, files = self.pf_tab, found[self.pf_tab]
        d = os.path.join(base, sub)
        for w in self.pf_box.winfo_children():
            w.destroy()
        if not files:
            msg = {"mods": "Bu profilde mod yok. Mod Kütüphanesi'nden kurabilirsin.",
                   "resourcepacks": "Texture pack yok. “Klasörü aç” ile .zip dosyalarını buraya at.",
                   "shaderpacks": "Shader yok. “Klasörü aç” ile .zip dosyalarını buraya at."}[sub]
            ctk.CTkLabel(self.pf_box, text=msg, font=self.f_s, text_color=MUT).pack(anchor="w", pady=8)
        for fn in files:
            on = not fn.endswith(".disabled")
            c = self._card(self.pf_box)
            ctk.CTkLabel(c, text=fn.replace(".disabled", ""), font=self.f_s, text_color=TXT if on else MUT).pack(side="left", padx=(18, 8), pady=14)
            ctk.CTkLabel(c, text=f"{os.path.getsize(os.path.join(d, fn)) / 1048576:.1f} MB", font=self.f_s, text_color=MUT).pack(side="left")
            self._btn(c, "Sil", lambda fn=fn: self.del_content_file(sub, fn), 70, "red").pack(side="right", padx=(6, 14))
            if sub == "mods":  # ponytail: texture/shader için aç-kapa yok; Minecraft bunları oyun içinden seçtiriyor
                sw = ctk.CTkSwitch(c, text="", width=44, progress_color=ACC, command=lambda fn=fn: self.toggle_mod_file(fn))
                sw.pack(side="right")
                sw.select() if on else sw.deselect()

    def del_content_file(self, sub, fn):
        if sub == "mods":
            return self.del_mod_file(fn)
        try:
            os.remove(os.path.join(inst_dir(self.cfg), sub, fn))
        except OSError:
            pass
        self.refresh_profile()

    def del_profile(self, btn, win=None):
        """İki basışlı silme: ilk basış onay ister, ikincisi siler."""
        if len(self.cfg["profiles"]) <= 1:
            return self.say("En az bir profil kalmalı")
        if not self._del_armed:
            self._del_armed = True
            btn.configure(text="Emin misin? Tekrar bas", fg_color=RED)

            def reset():
                self._del_armed = False
                try:
                    btn.configure(text="Profili sil", fg_color=CARD2)
                except Exception:  # pencere kapanmış olabilir
                    pass
            self.after(4000, reset)
            return
        p = prof_by_id(self.cfg, self.cfg["profile"])
        self.cfg["profiles"] = [x for x in self.cfg["profiles"] if x["id"] != p["id"]]
        shutil.rmtree(os.path.join(INST_DIR, p["dir"]), ignore_errors=True)
        self._del_armed = False
        if win:
            win.destroy()
        self.select_profile(self.cfg["profiles"][0]["id"])
        self.say(f"{p['name']} profili silindi")

    # ---------- profil ayarları (sadece aktif profile özel) ----------
    def profile_settings(self):
        p = prof_by_id(self.cfg, self.cfg["profile"])
        win = ctk.CTkToplevel(self, fg_color=BG)
        win.title(f"{p['name']} · Ayarlar")
        win.geometry("720x480")
        win.resizable(False, False)
        win.after(100, win.grab_set)
        side = ctk.CTkFrame(win, fg_color=SIDE, corner_radius=0, width=200)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ctk.CTkLabel(side, text="PROFİL AYARLARI", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color=MUT).pack(anchor="w", padx=20, pady=(22, 8))
        body = ctk.CTkFrame(win, fg_color="transparent")
        body.pack(side="left", fill="both", expand=True, padx=26, pady=22)
        pages = {"Genel": self._pset_general, "Java and memory": self._pset_memory}
        btns = {}

        def go(n):
            for w in body.winfo_children():
                w.destroy()
            for k, b in btns.items():
                on = k == n
                b.configure(fg_color=ACC if on else "transparent", text_color=ONACC if on else TXT, hover_color=ACC_H if on else CARD2)
            pages[n](body, win)
        for n in pages:
            b = ctk.CTkButton(side, text=n, anchor="w", height=38, corner_radius=14, font=self.f_b, command=lambda n=n: go(n))
            b.pack(fill="x", padx=12, pady=3)
            btns[n] = b
        go("Genel")

    def _pset_general(self, body, win):
        p = prof_by_id(self.cfg, self.cfg["profile"])
        ctk.CTkLabel(body, text="Genel", font=self.f_h, text_color=TXT).pack(anchor="w")
        ctk.CTkLabel(body, text="İkon", font=self.f_b, text_color=TXT).pack(anchor="w", pady=(18, 6))
        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(anchor="w")
        prev = ctk.CTkLabel(row, text=prof_initials(p["name"]), width=64, height=64, corner_radius=18, fg_color=prof_color(p),
                            text_color="#06101e", font=ctk.CTkFont("Segoe UI", 22, "bold"))
        prev.pack(side="left", padx=(0, 16))
        grid = ctk.CTkFrame(row, fg_color="transparent")
        grid.pack(side="left")

        def pick(col):
            p["color"] = col
            save_cfg(self.cfg)
            prev.configure(fg_color=col)
            self.refresh_chips()
            self.refresh_profile()
        for i, col in enumerate(PALETTE):
            ctk.CTkButton(grid, text="", width=28, height=28, corner_radius=14, fg_color=col, hover_color=col,
                          command=lambda c=col: pick(c)).grid(row=i // 4, column=i % 4, padx=3, pady=3)
        ctk.CTkLabel(body, text="Sürüm", font=self.f_b, text_color=TXT).pack(anchor="w", pady=(20, 6))
        vers = self.versions or [p["version"]]
        if p["version"] not in vers:
            vers = [p["version"]] + vers
        om = ctk.CTkOptionMenu(body, values=vers, width=240, height=38, corner_radius=19, fg_color=CARD, button_color=CARD2, command=self.set_version)
        om.set(p["version"])
        om.pack(anchor="w")
        ctk.CTkLabel(body, text="Profili sil", font=self.f_b, text_color=TXT).pack(anchor="w", pady=(22, 2))
        ctk.CTkLabel(body, text="Profilin klasörü, modları ve ayarları kalıcı olarak silinir.", font=self.f_s, text_color=MUT).pack(anchor="w")
        btn = self._btn(body, "Profili sil", None, 140, "red")
        btn.configure(command=lambda: self.del_profile(btn, win))
        btn.pack(anchor="w", pady=10)

    def _pset_memory(self, body, win):
        p = prof_by_id(self.cfg, self.cfg["profile"])
        tot = total_ram_mb()
        steps = max(1, (ram_cap(tot) - 512) // 256)
        top = 512 + steps * 256  # kaydırıcı 256 MB adımlarla 512 MB'tan üst sınıra gider
        ctk.CTkLabel(body, text="Java and memory", font=self.f_h, text_color=TXT).pack(anchor="w")
        info = ctk.CTkLabel(body, text=(f"Sistem RAM: {tot} MB • en fazla {ram_cap(tot)} MB" if tot else "Bu profil açılırken kullanılacak RAM"),
                            font=self.f_s, text_color=MUT, anchor="w")
        info.pack(anchor="w", pady=(2, 14))
        card = ctk.CTkFrame(body, fg_color=CARD, corner_radius=18)
        card.pack(fill="x")
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=20, pady=(16, 0))
        use = ctk.CTkSwitch(top_row, text="Bu profil için özel RAM", font=self.f_b, progress_color=ACC)
        use.pack(side="left")
        ent = ctk.CTkEntry(top_row, width=90, height=34, corner_radius=17, justify="center", fg_color=BG, border_color=CARD2)
        ent.pack(side="right")
        ctk.CTkLabel(top_row, text="MB", font=self.f_s, text_color=MUT).pack(side="right", padx=(0, 6))
        sl = ctk.CTkSlider(card, from_=512, to=top, number_of_steps=steps, progress_color=ACC, button_color=ACC_H, button_hover_color=ACC_H)
        sl.pack(fill="x", padx=20, pady=(14, 4))
        lim = ctk.CTkFrame(card, fg_color="transparent")
        lim.pack(fill="x", padx=20, pady=(0, 14))
        ctk.CTkLabel(lim, text="512 MB", font=self.f_s, text_color=MUT).pack(side="left")
        ctk.CTkLabel(lim, text=f"{top / 1024:.1f} GB", font=self.f_s, text_color=MUT).pack(side="right")
        ctk.CTkLabel(body, text=f"Kapalıyken genel ayardaki değer kullanılır ({self.cfg['ram_mb']} MB). Genel değer: Ayarlar › Oyun.",
                     font=self.f_s, text_color=MUT, anchor="w", wraplength=440, justify="left").pack(anchor="w", pady=(10, 0))

        def show_val(v):
            ent.configure(state="normal")
            ent.delete(0, "end")
            ent.insert(0, str(v))
            sl.set(min(max(v, 512), top))

        def commit(v):
            p["ram_mb"] = v
            save_cfg(self.cfg)
            self._draw_home()
            self.refresh_profile()

        def set_enabled(on):
            st = "normal" if on else "disabled"
            sl.configure(state=st)
            ent.configure(state=st)

        def toggle():
            if use.get():
                set_enabled(True)
                commit(int(round(sl.get())))
            else:
                p.pop("ram_mb", None)
                save_cfg(self.cfg)
                show_val(self.cfg["ram_mb"])
                set_enabled(False)
                self._draw_home()
                self.refresh_profile()
        use.configure(command=toggle)

        def dragging(v):  # sürüklerken sadece sayıyı göster, bırakınca kaydet
            ent.delete(0, "end")
            ent.insert(0, str(int(round(v))))
        sl.configure(command=dragging)
        sl.bind("<ButtonRelease-1>", lambda e: commit(int(round(sl.get()))) if use.get() else None, add="+")

        def typed(e=None):
            try:
                if not use.get():
                    return
                try:
                    v = parse_ram(ent.get(), tot)
                except ValueError as err:
                    info.configure(text=str(err), text_color=RED)
                    show_val(p.get("ram_mb") or self.cfg["ram_mb"])
                    return
                info.configure(text=f"Sistem RAM: {tot} MB • en fazla {ram_cap(tot)} MB" if tot else "Bu profil açılırken kullanılacak RAM", text_color=MUT)
                if v != p.get("ram_mb"):
                    show_val(v)
                    commit(v)
            except Exception:  # pencere kapanırken FocusOut gelebilir
                pass
        ent.bind("<Return>", typed)
        ent.bind("<FocusOut>", typed)
        cur = p.get("ram_mb")
        show_val(cur or self.cfg["ram_mb"])
        if cur:
            use.select()
        else:
            use.deselect()
            set_enabled(False)

    def _rename_idx(self, old, new):
        idx = load_idx(self.cfg)
        for k, v in list(idx.items()):
            if v == old:
                if new:
                    idx[k] = new
                else:
                    del idx[k]
        save_idx(self.cfg, idx)

    def toggle_mod_file(self, fn):
        d = os.path.join(inst_dir(self.cfg), "mods")
        new = fn[:-9] if fn.endswith(".disabled") else fn + ".disabled"
        try:
            os.rename(os.path.join(d, fn), os.path.join(d, new))
            self._rename_idx(fn, new)
        except OSError:
            pass
        self.refresh_profile()

    def del_mod_file(self, fn):
        try:
            os.remove(os.path.join(inst_dir(self.cfg), "mods", fn))
            self._rename_idx(fn, None)
        except OSError:
            pass
        self.refresh_profile()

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
        self.q = ctk.CTkEntry(top, placeholder_text="Mod ara…  (Enter)", height=42, width=300, corner_radius=21, fg_color=CARD, border_color=CARD2)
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
        for c in range(2):
            self.list.grid_columnconfigure(c, weight=1, uniform="cards")
        return f

    def set_cat(self, slug, go=True):
        self.cat = slug
        for s, b in self.chips.items():
            b.configure(fg_color=ACC if s == slug else CARD, text_color=ONACC if s == slug else TXT, hover_color=ACC_H if s == slug else CARD2)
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
                d = api("/search", query=q, facets=facets, index=srt, limit=20, offset=off)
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
            ModCard(self, self.list, h).grid(row=n // 2, column=n % 2, padx=6, pady=6, sticky="nsew")
        self.offset += len(hits)
        self.info.configure(text=f"{c['version']} • Fabric ile uyumlu {total} mod")
        if self.offset < total:
            m = self._btn(self.list, "Daha fazla yükle", lambda: self.search(False), 170)
            m.is_more = True
            m.grid(row=(self.offset + 1) // 2, column=0, columnspan=2, pady=12)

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
        sw = ctk.CTkSwitch(card, text="Fabric ile başlat (modlar için gerekli)", font=self.f_s, progress_color=ACC, command=lambda: self._flag("fabric"))
        sw.pack(anchor="w", padx=18, pady=(16, 6))
        sw.select() if self.cfg["fabric"] else sw.deselect()
        self.sw_fabric = sw
        ctk.CTkLabel(card, text="RAM, çözünürlük ve Java ayarları: Ayarlar sayfasında.", font=self.f_s, text_color=MUT).pack(anchor="w", padx=18, pady=(0, 14))
        hd = ctk.CTkFrame(f, fg_color="transparent")
        hd.pack(fill="x", padx=20, pady=(14, 4))
        ctk.CTkLabel(hd, text="Aexis Performans Paketi", font=self.f_b, text_color=TXT).pack(side="left")
        self.pack_btn = self._btn(hd, "Hepsini Kur", self.install_pack, 120, "acc")
        self.pack_btn.pack(side="right")
        self.pack_box = ctk.CTkFrame(f, fg_color="transparent")
        self.pack_box.pack(fill="x", padx=16)
        return f

    def _flag(self, k):
        self.cfg[k] = bool(getattr(self, "sw_" + k).get())
        save_cfg(self.cfg)
        if k == "fabric":
            self._store_profile()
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
        f = ctk.CTkFrame(self.content, fg_color=BG, corner_radius=0)
        self._head(f, "Ayarlar", "Değişiklikler otomatik kaydedilir ve sonraki oyun başlatmada uygulanır")
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.pack(fill="x", padx=20, pady=(0, 6))
        body = ctk.CTkFrame(f, fg_color="transparent")
        body.pack(fill="both", expand=True)
        self.tabs, self.tab_btns = {}, {}
        for name, build in [("Oyun", self._tab_game), ("Java", self._tab_java), ("Klasörler", self._tab_dirs), ("Görünüm", self._tab_look), ("Launcher", self._tab_launcher)]:
            pg = ctk.CTkScrollableFrame(body, fg_color="transparent", corner_radius=0)
            build(pg)
            self.tabs[name] = pg
            b = ctk.CTkButton(bar, text=name, width=len(name) * 9 + 34, height=34, corner_radius=17, font=self.f_b, command=lambda n=name: self._set_tab(n))
            b.pack(side="left", padx=3)
            self.tab_btns[name] = b
        self._set_tab("Oyun")
        return f

    def _set_tab(self, n):
        for p in self.tabs.values():
            p.pack_forget()
        self.tabs[n].pack(fill="both", expand=True, padx=14)
        for k, b in self.tab_btns.items():
            on = k == n
            b.configure(fg_color=ACC if on else CARD, text_color=ONACC if on else TXT, hover_color=ACC_H if on else CARD2)
        if n == "Görünüm":
            self.refresh_bg_picker()

    def _srow(self, parent, title, sub="", wrap=300):
        c = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=18)
        c.pack(fill="x", padx=6, pady=5)
        t = ctk.CTkFrame(c, fg_color="transparent")
        t.pack(side="left", padx=20, pady=16)
        ctk.CTkLabel(t, text=title, font=self.f_b, text_color=TXT, anchor="w").pack(anchor="w")
        lab = ctk.CTkLabel(t, text=sub, font=self.f_s, text_color=MUT, anchor="w", justify="left", wraplength=wrap)
        lab.pack(anchor="w")
        return c, lab

    def _sswitch(self, parent, title, sub, key, cb=None):
        c, _ = self._srow(parent, title, sub)
        sw = ctk.CTkSwitch(c, text="", width=48, progress_color=ACC, command=lambda: self._set_flag(key, sw, cb))
        sw.pack(side="right", padx=20)
        sw.select() if self.cfg.get(key) else sw.deselect()
        return sw

    def _set_flag(self, key, sw, cb):
        self.cfg[key] = bool(sw.get())
        save_cfg(self.cfg)
        if cb:
            cb(sw)

    def _tab_game(self, pg):
        self._tot_ram = total_ram_mb()
        c, self.ram_sub = self._srow(pg, "Ayrılan RAM (MB)", f"Sistem RAM: {self._tot_ram} MB • 4 haneli değer yazabilirsin (örn. 4256)" if self._tot_ram else "4 haneli değer yazabilirsin (örn. 4256)")
        self.ram_ent = ctk.CTkEntry(c, width=110, height=38, corner_radius=19, justify="center", fg_color=BG, border_color=CARD2)
        self.ram_ent.insert(0, str(self.cfg["ram_mb"]))
        self.ram_ent.pack(side="right", padx=20)
        self.ram_ent.bind("<Return>", lambda e: self._save_ram())
        self.ram_ent.bind("<FocusOut>", lambda e: self._save_ram())
        c2, self.res_sub = self._srow(pg, "Çözünürlük", "", wrap=230)
        w = ctk.CTkFrame(c2, fg_color="transparent")
        w.pack(side="right", padx=20)
        self.res_btns = {}
        for m, t in [("auto", "Otomatik"), ("full", "Tam ekran"), ("custom", "Özel")]:
            b = ctk.CTkButton(w, text=t, width=len(t) * 8 + 26, height=34, corner_radius=17, font=self.f_s, command=lambda m=m: self._set_res(m))
            b.pack(side="left", padx=2)
            self.res_btns[m] = b
        self.res_w = ctk.CTkEntry(w, width=68, height=34, corner_radius=17, justify="center", fg_color=BG, border_color=CARD2)
        ctk.CTkLabel(w, text="×", text_color=MUT).pack(side="left", padx=(8, 0))
        self.res_w.pack(side="left", padx=4)
        self.res_h = ctk.CTkEntry(w, width=68, height=34, corner_radius=17, justify="center", fg_color=BG, border_color=CARD2)
        self.res_h.pack(side="left")
        for e in (self.res_w, self.res_h):
            e.bind("<Return>", lambda ev: self._save_res())
            e.bind("<FocusOut>", lambda ev: self._save_res())
        self._set_res(self.cfg["res_mode"], save=False)

    def _save_ram(self):
        try:
            self.cfg["ram_mb"] = parse_ram(self.ram_ent.get(), self._tot_ram)
            self.ram_sub.configure(text_color=MUT)
            save_cfg(self.cfg)
            self._draw_home()
        except ValueError as e:
            self.ram_sub.configure(text=str(e), text_color=RED)
        self.ram_ent.delete(0, "end")
        self.ram_ent.insert(0, str(self.cfg["ram_mb"]))

    def _set_res(self, mode, save=True):
        self.cfg["res_mode"] = mode
        for m, b in self.res_btns.items():
            b.configure(fg_color=ACC if m == mode else CARD2, text_color=ONACC if m == mode else TXT, hover_color=ACC_H if m == mode else HOV2)
        for e, v in ((self.res_w, self.cfg["res_w"]), (self.res_h, self.cfg["res_h"])):
            e.configure(state="normal")
            e.delete(0, "end")
            e.insert(0, str(v))
            e.configure(state="normal" if mode == "custom" else "disabled")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = res_for(mode, sw, sh, (self.cfg["res_w"], self.cfg["res_h"]))
        self.res_sub.configure(text={"auto": f"Ekrana göre otomatik: {w} × {h} (ekranın %80'i)", "full": f"Ekran boyutu: {w} × {h}", "custom": f"Özel: {w} × {h}"}[mode])
        if save:
            save_cfg(self.cfg)

    def _save_res(self):
        try:
            self.cfg["res_w"], self.cfg["res_h"] = int(self.res_w.get()), int(self.res_h.get())
        except ValueError:
            pass
        if self.cfg["res_mode"] == "custom":
            self._set_res("custom")

    def _tab_java(self, pg):
        self._sswitch(pg, "JVM optimizasyon bayrakları", "G1GC ayarları: oyundaki takılmaları azaltır", "jvm_opt")
        c, _ = self._srow(pg, "Ek JVM argümanları", "Örn: -XX:+UseZGC (boş bırakabilirsin)")
        e = ctk.CTkEntry(c, width=280, height=38, corner_radius=19, fg_color=BG, border_color=CARD2)
        e.insert(0, self.cfg.get("extra_jvm", ""))
        e.pack(side="right", padx=20)
        save = lambda ev=None: (self.cfg.update(extra_jvm=e.get().strip()), save_cfg(self.cfg))
        e.bind("<Return>", save)
        e.bind("<FocusOut>", save)
        self._srow(pg, "Java", "Oyunun sürümüne uygun Java, Mojang'dan otomatik indirilir. Bilgisayarında Java kurulu olması gerekmez.")

    def _tab_dirs(self, pg):
        for t, sub, fn in [("Mods klasörü", "Aktif profilin modları", lambda: self.open_dir(os.path.join(inst_dir(self.cfg), "mods"))),
                           ("Oyun klasörü", "Profiller ve oyun dosyaları", lambda: self.open_dir(MC_DIR)),
                           ("Loglar", "Oyunun log klasörü", self.open_game_logs),
                           ("Başlatma logu", "launch.log (Java'nın son çıktısı)", self.open_log),
                           ("Arka plan klasörü", "Kendi görsellerini buraya at", lambda: self.open_dir(BG_DIR))]:
            c, _ = self._srow(pg, t, sub)
            self._btn(c, "AÇ", fn, 90).pack(side="right", padx=20)

    def _tab_look(self, pg):
        c0, _ = self._srow(pg, "Tema", "Buton, ana renk ve dolgu renklerini renk paletinden seç")
        self._btn(c0, "Tema ayarla", self.theme_dialog, 130, "acc").pack(side="right", padx=20)
        card = ctk.CTkFrame(pg, fg_color=CARD, corner_radius=18)
        card.pack(fill="x", padx=6, pady=5)
        ctk.CTkLabel(card, text="Arka plan", font=self.f_b, text_color=TXT).pack(anchor="w", padx=20, pady=(16, 2))
        ctk.CTkLabel(card, text="Otomatik modda tüm görseller sırayla döner.", font=self.f_s, text_color=MUT).pack(anchor="w", padx=20)
        self.bg_grid = ctk.CTkFrame(card, fg_color="transparent")
        self.bg_grid.pack(anchor="w", padx=16, pady=10)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(anchor="w", padx=20, pady=(0, 16))
        self._btn(row, "Kendi görselim…", self.custom_bg, 150).pack(side="left", padx=(0, 8))
        self._btn(row, "Arka plan klasörü", lambda: self.open_dir(BG_DIR), 160).pack(side="left")
        c, self.scale_sub = self._srow(pg, "Arayüz ölçeği", f"%{SCALE_MIN}–%{SCALE_MAX} arası, 1'er adım. Anında uygulanır.", wrap=230)
        w = ctk.CTkFrame(c, fg_color="transparent")
        w.pack(side="right", padx=20)
        self.scale_ent = ctk.CTkEntry(w, width=54, height=34, corner_radius=17, justify="center", fg_color=BG, border_color=CARD2)
        self.scale_ent.pack(side="right", padx=(8, 0))
        self.scale_sl = ctk.CTkSlider(w, from_=SCALE_MIN, to=SCALE_MAX, number_of_steps=SCALE_MAX - SCALE_MIN, width=150, progress_color=ACC,
                                      button_color=ACC_H, command=self._slide_scale)
        self.scale_sl.pack(side="right")
        self.scale_sl.set(self.cfg["scale"])
        self.scale_ent.insert(0, str(self.cfg["scale"]))
        self.scale_ent.bind("<Return>", self._type_scale)
        self.scale_ent.bind("<FocusOut>", self._type_scale)
        self.scale_sl.bind("<ButtonRelease-1>", self._release_scale, add="+")  # sürüklerken değil, bırakınca uygula
        self._scale_fit(self.cfg["scale"])

    def _slide_scale(self, v):
        self.scale_ent.delete(0, "end")  # sürüklerken sadece sayıyı göster
        self.scale_ent.insert(0, str(int(round(v))))

    def _release_scale(self, e=None):
        self._set_scale(int(round(self.scale_sl.get())))

    def _type_scale(self, e=None):
        try:
            v = parse_scale(self.scale_ent.get())
        except ValueError as err:
            self.scale_sub.configure(text=str(err), text_color=RED)
            self.scale_ent.delete(0, "end")
            self.scale_ent.insert(0, str(self.cfg["scale"]))
            return
        self.scale_sl.set(v)
        self._set_scale(v)

    def _scale_fit(self, v):
        fit = W * v / 100 <= self.winfo_screenwidth() and H * v / 100 <= self.winfo_screenheight() - 40
        if not fit:
            self.scale_sub.configure(text="Bu ölçek ekranına sığmayabilir.", text_color=RED)

    def _set_scale(self, v):
        """Ölçeği kaydeder ve yeniden başlatmadan hemen uygular."""
        if v == self.cfg["scale"]:
            return
        self.cfg["scale"] = v
        save_cfg(self.cfg)
        ctk.set_widget_scaling(v / 100)
        ctk.set_window_scaling(v / 100)
        self.geometry(f"{W}x{H}")
        self.after(30, self._rebuild)  # kaydırıcı kendi olayının içinde yok edilmesin

    def restart(self):
        subprocess.Popen([sys.executable] + ([] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])]))
        self.destroy()

    def _tab_launcher(self, pg):
        self._sswitch(pg, "Oyun açılınca küçült", "Oyun kapanınca launcher geri gelir", "minimize")
        self._sswitch(pg, "Windows ile başlat", "Bilgisayar açılınca Aexis Client kendiliğinden başlar (kurulu sürümde)", "autostart", self._autostart_cb)
        c, _ = self._srow(pg, "Microsoft girişi", "Satın alınmış Minecraft hesabı için Azure Client ID gerekir")
        self._btn(c, "Hesabı bağla", self.ms_login, 130, "acc").pack(side="right", padx=(6, 20))
        self._btn(c, "Client ID", self.ms_dialog, 100).pack(side="right")

    def _autostart_cb(self, sw):
        if not set_autostart(self.cfg["autostart"]):
            self.cfg["autostart"] = False
            sw.deselect()
            save_cfg(self.cfg)
            self.say("Windows ile başlat sadece kurulu (exe) sürümde çalışır")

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
        items = [("Otomatik (slayt)", "auto", BUILTIN_BG[0][1])] + [(n, p, p) for n, p in bg_list()]
        for i, (n, p, tp) in enumerate(items):
            on = self.cfg["bg"] == p
            ctk.CTkButton(self.bg_grid, text="", image=self._thumb(tp), width=150, height=92, corner_radius=18,
                          fg_color=ACC if on else CARD2, hover_color=ACC_H if on else HOV2, text_color=ONACC if on else TXT,
                          font=self.f_s, command=lambda p=p: self.set_bg(p)).grid(row=i // 4, column=i % 4, padx=4, pady=4)

    # ---------- Microsoft hesabı bağlama ----------
    def ms_login(self):
        if not self.cfg.get("ms_client_id", "").strip():
            return self.ms_dialog()
        if self._ms_busy:
            return
        self._ms_busy = True
        threading.Thread(target=self._ms_run, daemon=True).start()

    def ms_dialog(self):
        win = ctk.CTkToplevel(self, fg_color=BG)
        win.title("Microsoft hesabı bağla")
        win.geometry("600x560")
        win.resizable(False, False)
        win.after(100, win.grab_set)
        ctk.CTkLabel(win, text="Microsoft hesabı bağla", font=self.f_h, text_color=TXT).pack(anchor="w", padx=24, pady=(22, 4))
        steps = ("Microsoft girişi için ücretsiz bir Azure uygulaması gerekir (bir kere yapılır):\n\n"
                 "1. Aşağıdaki düğmeyle Azure'da yeni uygulama kaydı aç.\n"
                 "2. Name: Aexis Client  •  Supported account types: “Personal Microsoft accounts only”.\n"
                 "3. Redirect URI: platform “Public client/native (mobile & desktop)”, adres: http://localhost\n"
                 "4. Kayıttan sonra Authentication sekmesinde “Allow public client flows” = Yes yap.\n"
                 "5. Overview'daki “Application (client) ID” değerini aşağıya yapıştır.\n\n"
                 "Not: Microsoft yeni uygulamaların Minecraft servisini kullanması için onay isteyebilir "
                 "(aka.ms/AppRegInfo). Onaysız uygulamada giriş “Invalid app registration” hatası verebilir.")
        ctk.CTkLabel(win, text=steps, font=self.f_s, text_color=MUT, justify="left", wraplength=550, anchor="w").pack(anchor="w", padx=24)
        self._btn(win, "Azure'da uygulama kaydı aç", lambda: webbrowser.open("https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/CreateApplicationBlade"), 240).pack(anchor="w", padx=24, pady=12)
        ent = ctk.CTkEntry(win, placeholder_text="Application (client) ID", width=550, height=42, corner_radius=21, fg_color=CARD, border_color=CARD2)
        ent.pack(padx=24)
        if self.cfg.get("ms_client_id"):
            ent.insert(0, self.cfg["ms_client_id"])

        def go():
            cid = ent.get().strip()
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", cid):
                return self.say("Client ID 36 karakterlik bir kimlik olmalı")
            self.cfg["ms_client_id"] = cid
            save_cfg(self.cfg)
            win.destroy()
            self.ms_login()
        self._btn(win, "Kaydet ve giriş yap", go, 190, "acc").pack(pady=18)

    def _ms_run(self):
        cid = self.cfg["ms_client_id"].strip()
        try:
            srv = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
            srv.url, srv.timeout = None, 1
            redirect = f"http://localhost:{srv.server_port}"
            url, state, verifier = mll.microsoft_account.get_secure_login_data(cid, redirect)
            webbrowser.open(url)
            self.say("Tarayıcıda Microsoft girişini tamamla…")
            t0 = time.time()
            while not srv.url and time.time() - t0 < 240:
                srv.handle_request()
            srv.server_close()
            if not srv.url:
                raise TimeoutError()
            code = mll.microsoft_account.parse_auth_code_url(srv.url, state)
            self.say("Microsoft hesabı doğrulanıyor…")
            d = mll.microsoft_account.complete_login(cid, None, redirect, code, verifier)
            self.cfg["ms"] = {"name": d["name"], "id": d["id"], "refresh": d["refresh_token"]}
            self.cfg["use_ms"] = True
            save_cfg(self.cfg)
            self.say(f"Microsoft hesabı bağlandı: {d['name']} ✓")
            self.ui(lambda: (self.refresh_user(), self.refresh_accounts()))
        except Exception as e:
            self.say(self._ms_error(e))
        finally:
            self._ms_busy = False

    def _ms_error(self, e):
        n = type(e).__name__
        if n == "AzureAppNotPermitted":
            return "Bu Azure uygulaması Minecraft servisi için onaylı değil (aka.ms/AppRegInfo)"
        if n == "AccountNotOwnMinecraft":
            return "Bu Microsoft hesabında Minecraft Java Edition yok"
        if n == "InvalidRefreshToken":
            return "Microsoft oturumu süresi dolmuş, hesabı yeniden bağla"
        if n == "TimeoutError":
            return "Microsoft girişi zaman aşımına uğradı"
        if n in ("KeyError", "AssertionError"):
            return "Microsoft girişi tamamlanmadı veya reddedildi"
        return f"Microsoft girişi başarısız: {e}"

    def login_ms(self):
        if not self.cfg.get("ms"):
            return
        self.cfg["use_ms"] = True
        save_cfg(self.cfg)
        self.refresh_user()
        self.refresh_accounts()
        self.say(f"{self.cfg['ms']['name']} (Microsoft) hesabıyla giriş yapıldı ✓")

    def ms_logout(self):
        self.cfg["ms"], self.cfg["use_ms"] = None, False
        save_cfg(self.cfg)
        self.refresh_user()
        self.refresh_accounts()
        self.say("Microsoft hesabının bağlantısı kesildi")

    # ---------- hesaplar (en fazla 5, ilk eklenen ana hesap) ----------
    def _player(self):
        f = ctk.CTkScrollableFrame(self.content, fg_color=BG, corner_radius=0)
        self._head(f, "Oyuncu", f"Microsoft hesabına ek olarak en fazla {MAX_OFFLINE} çevrimdışı hesap • ilk eklenen ana hesaptır")
        top = ctk.CTkFrame(f, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=4)
        left = ctk.CTkFrame(top, fg_color=CARD, corner_radius=22, width=250, height=440)
        left.pack(side="left", padx=6, anchor="n")
        left.pack_propagate(False)
        self.skin = ctk.CTkLabel(left, text="", width=120, height=240, image=ctk.CTkImage(Image.new("RGBA", (120, 240), (34, 46, 78, 255)), size=(120, 240)))
        self.skin.pack(pady=(18, 6))
        self.pl_name = ctk.CTkLabel(left, text="", font=ctk.CTkFont("Segoe UI", 20, "bold"), text_color=TXT)
        self.pl_name.pack()
        self.pl_sub = ctk.CTkLabel(left, text="", font=self.f_s, text_color=MUT)
        self.pl_sub.pack(pady=(2, 0))
        self.pl_uuid = ctk.CTkLabel(left, text="", font=ctk.CTkFont("Consolas", 10), text_color=MUT)
        self.pl_uuid.pack(pady=(6, 0))
        self.ms_out_btn = self._btn(left, "ÇIKIŞ YAP", self.ms_logout, 130, "red")
        right = ctk.CTkFrame(top, fg_color="transparent")
        right.pack(side="left", fill="both", expand=True, padx=6)
        tiles = ctk.CTkFrame(right, fg_color="transparent")
        tiles.pack(fill="x")
        self.st = {}
        for i, (k, cap) in enumerate([("total", "Toplam oyun süresi"), ("count", "Oyun oturumu"), ("top", "En çok oynanan")]):
            t = ctk.CTkFrame(tiles, fg_color=CARD, corner_radius=18)
            t.grid(row=0, column=i, padx=4, sticky="nsew")
            tiles.grid_columnconfigure(i, weight=1, uniform="t")
            self.st[k] = ctk.CTkLabel(t, text="", font=ctk.CTkFont("Segoe UI", 18, "bold"), text_color=TXT, anchor="w", wraplength=150, justify="left")
            self.st[k].pack(anchor="w", padx=16, pady=(14, 0))
            ctk.CTkLabel(t, text=cap, font=self.f_s, text_color=MUT, anchor="w").pack(anchor="w", padx=16, pady=(0, 14))
        ctk.CTkLabel(right, text="OYUN GEÇMİŞİ", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=ACC).pack(anchor="w", padx=8, pady=(16, 4))
        self.hist_box = ctk.CTkFrame(right, fg_color="transparent")
        self.hist_box.pack(fill="x")
        ctk.CTkLabel(right, text="Süreler yalnızca Aexis Client'ın başlattığı oyunlardan hesaplanır; 5 saniyeden kısa oturumlar sayılmaz.",
                     font=ctk.CTkFont("Segoe UI", 10), text_color=MUT, wraplength=520, justify="left", anchor="w").pack(anchor="w", padx=8, pady=8)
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

    def load_skin(self, url, widget, h):
        """Tam boy skin görseli: yüksekliğe göre orantılı yükler."""
        def put(ci, w):
            try:
                widget.configure(image=ci, width=w, height=h)
            except Exception:
                pass
        key = (url, "skin")
        if key in self.icons:
            return put(*self.icons[key])

        def run():
            try:
                im = Image.open(io.BytesIO(http(url, binary=True))).convert("RGBA")
                w = max(1, int(im.width * h / im.height))
                ci = ctk.CTkImage(im.resize((w, h), Image.LANCZOS), size=(w, h))
                self.icons[key] = (ci, w)
                self.ui(lambda: put(ci, w))
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def refresh_stats(self):
        r = stats_summary(self.sessions)
        self.st["total"].configure(text=fmt_dur(r["total"]))
        self.st["count"].configure(text=str(r["count"]))
        self.st["top"].configure(text=r["top"] or "—")
        for w in self.hist_box.winfo_children():
            w.destroy()
        if not self.sessions:
            ctk.CTkLabel(self.hist_box, text="Henüz oyun oturumu yok.", font=self.f_s, text_color=MUT).pack(anchor="w", padx=8, pady=6)
        for x in self.sessions[:12]:
            c = ctk.CTkFrame(self.hist_box, fg_color=CARD, corner_radius=16)
            c.pack(fill="x", pady=3)
            col = ctk.CTkFrame(c, fg_color="transparent")
            col.pack(side="left", padx=16, pady=10)
            ctk.CTkLabel(col, text=f"{x['profile']} · {x['version']}", font=self.f_b, text_color=TXT, anchor="w").pack(anchor="w")
            ctk.CTkLabel(col, text=time.strftime("%d.%m.%Y %H:%M", time.localtime(x["start"])), font=self.f_s, text_color=MUT, anchor="w").pack(anchor="w")
            ctk.CTkLabel(c, text=fmt_dur(x["sec"]), font=self.f_s, text_color=MUT).pack(side="right", padx=16)

    def refresh_accounts(self):
        accs, use_ms, ms = self.cfg.get("accounts", []), self.cfg.get("use_ms"), self.cfg.get("ms")
        cur, is_ms = self.cfg["username"], bool(self.cfg.get("use_ms") and ms)
        an, _ = self.active_account()
        self.pl_name.configure(text=an)
        self.pl_sub.configure(text="Minecraft: Java Edition sahibi ✓" if is_ms else "Çevrimdışı hesap", text_color=ACC if is_ms else MUT)
        self.pl_uuid.configure(text=ms["id"] if is_ms else offline_uuid(an))
        self.load_skin(skin_url(an, 240), self.skin, 240)
        if is_ms:
            self.ms_out_btn.pack(pady=(10, 0))
        else:
            self.ms_out_btn.pack_forget()
        self.refresh_stats()
        self.acc_count.configure(text=f"{len(accs)}/{MAX_OFFLINE}")
        self.add_btn.configure(state="normal" if can_add_offline(accs) else "disabled")
        for w in self.acc_box.winfo_children():
            w.destroy()
        if not accs:
            ctk.CTkLabel(self.acc_box, text="Henüz çevrimdışı hesap yok. Yukarıdan bir ad yazıp Kaydet'e bas, ilk hesap ana hesabın olur.",
                         font=self.f_s, text_color=MUT).pack(anchor="w", pady=10)
        for i, n in enumerate(accs):
            c = self._card(self.acc_box)
            av = ctk.CTkLabel(c, text="", width=34, height=70, image=self.ph_user())
            av.pack(side="left", padx=(16, 10), pady=8)
            self.load_skin(skin_url(n, 70), av, 70)
            ctk.CTkLabel(c, text=n, font=self.f_b, text_color=TXT).pack(side="left")
            if i == 0:
                ctk.CTkLabel(c, text="ANA HESAP", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color=ACC, fg_color=CARD2, corner_radius=12, width=86, height=24).pack(side="left", padx=10)
            self._btn(c, "Sil", lambda n=n: self.del_account(n), 70, "red").pack(side="right", padx=(6, 14))
            if n == cur and not use_ms:
                ctk.CTkLabel(c, text="AKTİF", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=ONACC, fg_color=ACC, corner_radius=18, width=84, height=36).pack(side="right")
            else:
                self._btn(c, "Giriş", lambda n=n: self.login_account(n), 84, "acc").pack(side="right")
        ctk.CTkLabel(self.acc_box, text="Microsoft", font=self.f_b, text_color=TXT).pack(anchor="w", padx=6, pady=(14, 2))
        c = self._card(self.acc_box)
        if ms:
            av = ctk.CTkLabel(c, text="", width=34, height=70, image=self.ph_user())
            av.pack(side="left", padx=(16, 10), pady=8)
            self.load_skin(skin_url(ms["name"], 70), av, 70)
            ctk.CTkLabel(c, text=ms["name"], font=self.f_b, text_color=TXT).pack(side="left")
            ctk.CTkLabel(c, text="MICROSOFT", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#04101c", fg_color="#7fe0a8", corner_radius=12, width=86, height=24).pack(side="left", padx=10)
            self._btn(c, "Çıkış", self.ms_logout, 80, "red").pack(side="right", padx=(6, 14))
            if use_ms:
                ctk.CTkLabel(c, text="AKTİF", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=ONACC, fg_color=ACC, corner_radius=18, width=84, height=36).pack(side="right")
            else:
                self._btn(c, "Giriş", self.login_ms, 84, "acc").pack(side="right")
        else:
            ctk.CTkLabel(c, text="Satın aldığın Minecraft hesabıyla çevrimiçi sunuculara gir.", font=self.f_s, text_color=MUT).pack(side="left", padx=18, pady=16)
            self._btn(c, "Hesabı bağla", self.ms_login, 130, "acc").pack(side="right", padx=14)

    def add_account(self):
        n, accs = self.name.get().strip(), self.cfg.setdefault("accounts", [])
        if not n:
            err = "Bir hesap adı yaz."
        elif not can_add_offline(accs):
            err = f"En fazla {MAX_OFFLINE} çevrimdışı hesap ekleyebilirsin."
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
        self.cfg["username"], self.cfg["use_ms"] = accs[0], False  # yeni hesap eklenince son kalınan hesap değil, ana hesap aktif olur
        save_cfg(self.cfg)
        self.name.delete(0, "end")
        self.refresh_user()
        self.refresh_accounts()
        self.say(f"{n} eklendi ✓")

    def login_account(self, n):
        self.cfg["username"], self.cfg["use_ms"] = n, False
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
        self._res = res_for(self.cfg["res_mode"], self.winfo_screenwidth(), self.winfo_screenheight(), (self.cfg["res_w"], self.cfg["res_h"]))
        self.play.configure(state="disabled", text="…")
        threading.Thread(target=self.run_game, daemon=True).start()

    def _record(self, c, t0):
        pr = prof_by_id(c, c.get("profile"))
        if add_session(self.sessions, pr["name"] if pr else c["version"], c["version"], int(t0), time.time() - t0):
            save_sessions(self.sessions)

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
        cb = {"setStatus": lambda *_: None, "setMax": lambda m: st.update(max=m),  # ham lib mesajlarını (Download <hash> vb.) gizle
              "setProgress": lambda v: self.ui(lambda: self.bar.set(v / max(st["max"], 1)))}
        lf = None
        try:
            self.say("Minecraft Derleniyor")
            mll.install.install_minecraft_version(mc, MC_DIR, callback=cb)
            vid, java = mc, None
            try:  # Mojang'ın kendi Java'sı: bilgisayarda Java kurulu olması gerekmez
                info = mll.runtime.get_version_runtime_information(mc, MC_DIR)
                if info:
                    self.say("Java yükleniyor")
                    mll.runtime.install_jvm_runtime(info["name"], MC_DIR, callback=cb)
                    java = mll.runtime.get_executable_path(info["name"], MC_DIR)
            except Exception as e:
                self.say(f"Java indirilemedi, sistem Java'sı denenecek ({e})")
            self.say("launcher Ayarlanıyor")
            if c["fabric"]:
                loader = mll.fabric.get_latest_loader_version()
                mll.fabric.install_fabric(mc, MC_DIR, loader_version=loader, callback=cb, java=java)
                vid = f"fabric-loader-{loader}-{mc}"
            game_java = java
            if java and os.name == "nt" and java.lower().endswith("java.exe"):  # oyun için konsolsuz javaw
                jw = java[:-8] + "javaw.exe"
                if os.path.isfile(jw):
                    game_java = jw
            uname, uid, token = name, offline_uuid(name), "0"
            if c.get("use_ms") and c.get("ms"):  # Microsoft hesabıyla çevrimiçi giriş
                d = mll.microsoft_account.complete_refresh(c.get("ms_client_id", "").strip(), None, MS_REDIRECT, c["ms"]["refresh"])
                uname, uid, token = d["name"], d["id"], d["access_token"]
                self.cfg["ms"] = {"name": d["name"], "id": d["id"], "refresh": d["refresh_token"]}
                save_cfg(self.cfg)
            opts = {"username": uname, "uuid": uid, "token": token,
                    "gameDirectory": inst_dir(c), "launcherName": "AexisClient",
                    "jvmArguments": build_jvm_args(effective_ram(c), c["jvm_opt"], c.get("extra_jvm", "")),
                    "customResolution": True, "resolutionWidth": str(self._res[0]), "resolutionHeight": str(self._res[1])}
            if game_java:
                opts["executablePath"] = game_java
            if server:  # sunucuya doğrudan bağlan
                host, _, port = server.partition(":")
                opts.update({"quickPlayMultiplayer": server, "server": host})
                if port:
                    opts["port"] = port
            cmd = mll.command.get_minecraft_command(vid, MC_DIR, opts)
            self.say("Oyun Başlatılıyor")
            os.makedirs(LOG_DIR, exist_ok=True)
            lf = open(LOG_FILE, "w", encoding="utf-8", errors="replace")
            lf.write("KOMUT: " + " ".join(cmd) + "\n\n")
            lf.flush()
            kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
            p = subprocess.Popen(cmd, cwd=inst_dir(c), stdout=lf, stderr=subprocess.STDOUT, **kw)
            self.proc, t0 = p, time.time()
            self.ui(lambda: self.stop_btn.configure(state="normal"))
            try:
                code = p.wait(timeout=START_WAIT)
            except subprocess.TimeoutExpired:
                code = None
            if code is not None:  # kısa sürede kapandı
                lf.close()
                self._record(c, t0)
                if self._stopped:
                    self.say("Oyun durduruldu")
                    return
                tail = self._tail(LOG_FILE)
                self.say(f"Minecraft açılamadı (kod {code})")
                self.ui(lambda: self.show_crash(code, tail))
                return
            self.ui(lambda: (self.bar.set(1), self.play.configure(state="disabled", text="●  Çalışıyor")))
            self.say("Minecraft çalışıyor")  # launcher açık kalır, oyun bitene kadar izler
            if c.get("minimize"):
                self.ui(self.iconify)
            code = p.wait()
            self._record(c, t0)
            if c.get("minimize"):
                self.ui(self.deiconify)
            if self._stopped:
                self.say("Oyun durduruldu")
            elif code != 0:
                self.say(f"Oyun kapandı (kod {code}) — Logları görüntüle")
            else:
                self.say("Oyun kapandı")
        except Exception as e:
            self.say("Java bulunamadı (indirme başarısız olmuş olabilir), internetini kontrol edip tekrar dene" if isinstance(e, FileNotFoundError)
                     else self._ms_error(e) if type(e).__name__ in ("InvalidRefreshToken", "AccountNotOwnMinecraft", "AzureAppNotPermitted") else f"Hata: {e}")
        finally:
            if lf and not lf.closed:
                lf.close()
            self.proc, self.busy = None, False
            self.ui(lambda: (self.play.configure(state="normal", text="▶   OYNA"), self.stop_btn.configure(state="disabled")))


if __name__ == "__main__":
    App().mainloop()
