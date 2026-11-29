# Aexis Client — çalışma kuralları

Python 3.12 + CustomTkinter Minecraft launcher. Tek dosya: `launcher.py`. Testler: `tests/`.

## Yöntem (superpowers + caveman + ponytail)
1. **Önce tasarla, sonra yaz.** Kodlamadan önce kısa plan: ne yapılacak, varsayımlar, nasıl doğrulanacak.
2. **Önce test.** Mantığı `launcher.py` içinde saf fonksiyon yap, önce `tests/test_logic.py`'ye kırmızı test yaz, sonra geçir.
3. **Hata = önce kök neden.** Tahminle yama yapma; kanıtı topla (log, repro), sonra düzelt.
4. **Bitti demeden doğrula.** `python -m pytest tests -q` yeşil + `python -m py_compile launcher.py` + değiştirdiğin arayüzü aç/dene. Çalıştırmadığını "çalışıyor" diye yazma.
5. **En küçük eksiksiz değişiklik.** Yeni bağımlılık/soyutlama ekleme. Bilerek bırakılan kısayolu `# ponytail: ...` yorumuyla işaretle (neden + yükseltme yolu).
6. **Kısa yaz.** Cevap kısa; komut ve kod aynen. Güvenlik/yıkıcı işlem uyarılarında kısalık yok.

## Projeye özel
- Veri: `%APPDATA%\AexisClient` (profiller, `launcher.json`, `playtime.json`, loglar). Repo'ya veri/sır koyma.
- Windows'ta alt süreçler konsol açmamalı (`CREATE_NO_WINDOW`, `launcher.py` başında yama).
- Java'yı Mojang'ın çalışma ortamından al; sistemdeki `java`'ya güvenme.
- Derleme: `.github/workflows/build.yml` (testler → PyInstaller → `installer/AexisClient.iss` ile Inno Setup).
- Microsoft girişi için Azure Client ID kullanıcıdan gelir; koda gömme.

## Gözlem notu (task-observer)
Aynı hatayı/düzeltmeyi 2. kez yaşarsan `docs/LESSONS.md` dosyasına tek satır ekle: ne oldu, kök neden, kural.
