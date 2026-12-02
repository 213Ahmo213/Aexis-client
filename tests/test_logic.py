import os, sys, tempfile
os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
import launcher as L


# --- RAM: 4 haneli MB değerleri ---
def test_ram_accepts_four_digit_mb():
    assert L.parse_ram("4256") == 4256

def test_ram_accepts_units():
    assert L.parse_ram("4256 MB") == 4256
    assert L.parse_ram("6gb") == 6144

def test_ram_rejects_garbage_and_extremes():
    for bad in ["", "abc", "100", "-4000", "999999"]:
        with pytest.raises(ValueError):
            L.parse_ram(bad)

def test_ram_capped_by_system_memory():
    assert L.parse_ram("7000", total_mb=8000) == 7000
    with pytest.raises(ValueError):
        L.parse_ram("7900", total_mb=8000)  # sistem RAM'inin %90'ından fazla


# --- çözünürlük ---
def test_resolution_auto_fits_screen():
    w, h = L.res_for("auto", 1920, 1080)
    assert (w, h) == (1536, 864) and w % 2 == 0 and h % 2 == 0

def test_resolution_full_and_custom():
    assert L.res_for("full", 1920, 1080) == (1920, 1080)
    assert L.res_for("custom", 1920, 1080, (1280, 720)) == (1280, 720)
    assert L.res_for("custom", 1366, 768, (4000, 4000)) == (1366, 768)  # ekrandan büyük olamaz
    assert L.res_for("auto", 640, 360) == (854, 480)  # taban


# --- süre biçimi, oyun istatistikleri ---
def test_fmt_dur():
    assert L.fmt_dur(45) == "45 sn"
    assert L.fmt_dur(180) == "3 dk"
    assert L.fmt_dur(3900) == "1 sa 5 dk"

def test_sessions_under_5s_not_counted():
    s = []
    assert L.add_session(s, "PvP", "1.21.4", 1000, 4) is False and s == []
    assert L.add_session(s, "PvP", "1.21.4", 1000, 180) is True and len(s) == 1

def test_stats_summary():
    s = []
    L.add_session(s, "PvP", "1.21.4", 1, 600)
    L.add_session(s, "Survival", "1.20.1", 2, 120)
    L.add_session(s, "PvP", "1.21.4", 3, 300)
    r = L.stats_summary(s)
    assert r["total"] == 1020 and r["count"] == 3 and r["top"] == "PvP · 1.21.4"
    assert s[0]["start"] == 3  # en yeni başta
    assert L.stats_summary([]) == {"total": 0, "count": 0, "top": None}

def test_sessions_capped_at_100():
    s = []
    for i in range(130):
        L.add_session(s, "A", "1", i, 10)
    assert len(s) == 100


# --- hesaplar: Microsoft + en fazla 3 ek çevrimdışı ---
def test_offline_limit_is_three():
    assert L.MAX_OFFLINE == 3
    assert L.can_add_offline(["a", "b"]) is True
    assert L.can_add_offline(["a", "b", "c"]) is False


# --- JVM argümanları ---
def test_jvm_args_ram_in_mb_and_unlock_first():
    a = L.build_jvm_args(4256, True)
    assert a[0] == "-Xmx4256M" and a[1] == "-Xms2048M"
    assert a.index("-XX:+UnlockExperimentalVMOptions") < a.index("-XX:G1NewSizePercent=30")

def test_jvm_args_small_ram_and_extra_and_off():
    a = L.build_jvm_args(1024, False, "-Dfoo=bar -XX:+UseZGC")
    assert a == ["-Xmx1024M", "-Xms1024M", "-Dfoo=bar", "-XX:+UseZGC"]


# --- sol menü: kayan vurgu ---
def test_ease_out_monotonic_and_bounds():
    xs = [L.ease_out(i / 10) for i in range(11)]
    assert xs[0] == 0 and xs[-1] == 1 and all(a <= b for a, b in zip(xs, xs[1:]))
    assert L.ease_out(0.5) > 0.5  # başta hızlı, sonda yavaşlar

def test_nav_y_and_hit_test():
    assert L.nav_y(0, 46, 4) == 4 and L.nav_y(5, 46, 4) == 234
    assert L.nav_index(4, 46, 4, 7) == 0 and L.nav_index(49, 46, 4, 7) == 0
    assert L.nav_index(50, 46, 4, 7) == 1 and L.nav_index(4 + 46 * 6 + 10, 46, 4, 7) == 6
    assert L.nav_index(3, 46, 4, 7) is None and L.nav_index(4 + 46 * 7, 46, 4, 7) is None


# --- arayüz ölçeği: 80-150, 1'er adım ---
def test_parse_scale_any_integer_in_range():
    assert (L.SCALE_MIN, L.SCALE_MAX) == (80, 150)
    assert L.parse_scale("91") == 91 and L.parse_scale(" 150 ") == 150 and L.parse_scale("80") == 80 and L.parse_scale("92%") == 92

def test_parse_scale_rejects_out_of_range_and_garbage():
    for bad in ["79", "151", "abc", "", "90.5", "-90"]:
        with pytest.raises(ValueError):
            L.parse_scale(bad)


# --- tema: renk paleti ---
def test_parse_hex():
    assert L.parse_hex("#2BB6FF") == "#2bb6ff" and L.parse_hex("2bb6ff") == "#2bb6ff" and L.parse_hex("#fa0") == "#ffaa00"
    for bad in ["", "#12", "#gggggg", "12345"]:
        with pytest.raises(ValueError):
            L.parse_hex(bad)

def test_hsv_roundtrip():
    h, s, v = L.hex_to_hsv(L.hsv_to_hex(0.7, 0.9, 1.0))
    assert abs(h - 0.7) < 0.01 and abs(s - 0.9) < 0.02 and abs(v - 1.0) < 0.01

def test_on_accent_text_contrast():
    assert L.on_accent("#2bb6ff") == "#04101c"  # parlak vurgu -> koyu yazı
    assert L.on_accent("#3b1a8f") == "#ffffff"  # koyu vurgu -> beyaz yazı

def _close(a, b, tol=14):
    return all(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) <= tol for i in (1, 3, 5))

def test_make_theme_default_reproduces_current_look():
    t = L.make_theme("#2bb6ff", "#0a0e1a", "#131a2d")
    assert t["BG"] == "#0a0e1a" and t["CARD"] == "#131a2d" and t["ACC"] == "#2bb6ff"
    for k, v in {"SIDE": "#0d1322", "CARD2": "#1b2542", "HOV2": "#26335c", "EDGE": "#222b44", "ACC_H": "#6fcfff", "PILL": "#0c1120"}.items():
        assert _close(t[k], v), (k, t[k], v)

def test_make_theme_on_pure_black_keeps_layers_distinct():
    t = L.make_theme("#ff4d5e", "#000000", "#000000")
    assert t["CARD2"] != t["CARD"] and t["EDGE"] != t["CARD"]

def test_three_presets_are_valid():
    assert len(L.THEMES) == 3
    for th in L.THEMES.values():
        L.make_theme(L.parse_hex(th["accent"]), L.parse_hex(th["main"]), L.parse_hex(th["fill"]))


# --- profil bazlı RAM + ikon rengi ---
def test_effective_ram_profile_overrides_global():
    c = {"ram_mb": 4096, "profile": "a", "profiles": [{"id": "a", "ram_mb": 6144}, {"id": "b"}]}
    assert L.effective_ram(c) == 6144
    c["profile"] = "b"
    assert L.effective_ram(c) == 4096  # profilde özel RAM yoksa genel ayar
    c["profile"] = "yok"
    assert L.effective_ram(c) == 4096

def test_ram_cap():
    assert L.ram_cap(8000) == 7200 and L.ram_cap(None) == 65536 and L.ram_cap(10 ** 6) == 65536

def test_prof_color_custom_and_default():
    assert L.prof_color({"name": "x", "color": "#123456"}) == "#123456"
    assert L.prof_color({"name": "x"}) in L.PALETTE

def test_content_tabs_folders():
    assert [k for k, _, _ in L.CONTENT_TABS] == ["mods", "resourcepacks", "shaderpacks"]


# --- arka planlar ---
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def test_builtin_backgrounds_exist_old_ones_gone():
    paths = [p for _, p, _ in L.BUILTIN_BG]
    assert len(paths) == 8 and all(os.path.isfile(os.path.join(ROOT, p)) for p in paths)
    assert not any(x in p for p in paths for x in ("bg1", "bg2", "bg_nether", "bg_end", "bg_cave"))
    assert not any(x in p for p in paths for x in ("pvp_duel", "pvp_koprusu", "pvp_elytra"))  # kaldırılan pvp görselleri
    assert sum(1 for _, _, logo in L.BUILTIN_BG if logo) == 5  # içinde AEXIS logosu olanlar
    assert L.has_logo("assets/aexis_mor_voxel.jpg") and not L.has_logo("assets/ay_vadisi.jpg")
