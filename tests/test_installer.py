"""installer/AexisClient.iss için statik kontroller (Inno Setup'ı CI'da derlemeden önce yakalar)."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ISS = os.path.join(HERE, "..", "installer", "AexisClient.iss")
SECTIONS = {"Setup", "Types", "Components", "Tasks", "Dirs", "Files", "Icons", "INI", "InstallDelete", "Languages",
            "Messages", "CustomMessages", "LangOptions", "Registry", "Run", "UninstallDelete", "UninstallRun", "Code"}


def lines():
    with open(ISS, encoding="utf-8-sig") as f:
        return f.read().splitlines()


def test_only_valid_section_tags():
    # Inno: ilk boşluk olmayan karakteri '[' olan HER satır bölüm etiketi sayılır (dizi sabiti satır başına gelmemeli)
    bad = [(i, l) for i, l in enumerate(lines(), 1) if l.strip().startswith("[") and l.strip().strip("[]") not in SECTIONS]
    assert not bad, f"geçersiz bölüm etiketi: {bad}"


def test_utf8_bom_for_turkish_text():
    with open(ISS, "rb") as f:
        assert f.read(3) == b"\xef\xbb\xbf"


def test_setup_icon_exists():
    m = re.search(r"^SetupIconFile=(.+)$", "\n".join(lines()), re.M)
    assert m and os.path.isfile(os.path.join(os.path.dirname(ISS), m.group(1).strip().replace("\\", os.sep)))


def test_appid_escaped_and_reused_in_code():
    text = "\n".join(lines())
    assert re.search(r"^AppId=\{\{[0-9A-F-]{36}\}$", text, re.M)  # '{{' = Inno'da kaçışlı süslü parantez
    assert '#emit SetupSetting("AppId")' in text


def test_repair_uninstall_flow_present():
    text = "\n".join(lines())
    for needle in ("InitializeSetup", "TaskDialogMsgBox", "UninstallString", "ShouldSkipPage", "usPostUninstall"):
        assert needle in text
