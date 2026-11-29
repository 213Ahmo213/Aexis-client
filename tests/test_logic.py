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
