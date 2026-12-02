# Dersler
- JVM `G1NewSizePercent`/`G1ReservePercent` deneysel: `-XX:+UnlockExperimentalVMOptions` önce gelmezse Java açılmadan çıkar (cmd bir an görünür). Kural: bayrak ekleyince gerçek `java -version` ile dene.
- mll `install_fabric` varsayılan olarak sistemdeki `java`'yı çağırır ve konsol açar. Kural: `java=` parametresini ver, Popen'a `CREATE_NO_WINDOW` yamasını koru.
- Oyun penceresini `STARTUPINFO SW_HIDE` ile başlatma; oyunun kendi penceresi de gizlenebilir.
- Dosyada `http` adında fonksiyon var: `import http.server` modülün adını ezer. `from http.server import ...` kullan.
- Test ortamı (sandbox) RAM'i/ekranı küçük ve pencere yöneticisi yok: bir test sınır/küçültme yüzünden kırmızıysa önce ortamı varsay, sonra kodu suçla.
- Inno Setup: ilk boşluk olmayan karakteri `[` olan her satır bölüm etiketi sayılır ("Invalid section tag"). `[Code]` içinde dizi sabitini satır başına yazma; `TArrayOfString` değişkeni kullan. `tests/test_installer.py` bunu CI'dan önce yakalar.
- Toplu `str.replace("\"#04101c\"", "ONACC")` sabitin kendi tanım satırını da bozdu (`HOV2, ONACC = HOV2, ONACC`). Kural: toplu değiştirmeden sonra hemen `py_compile` + `pytest`.
- Tk `Canvas` öğelerine (sol menü, ana sayfa) CTk ölçeği uygulanmaz: boyut, font ve koordinatları `_get_window_scaling()` / gerçek canvas boyutuyla çarp.
- Tema değişince tek yol arayüzü yeniden kurmak (`apply_theme` → `_build`): renkler modül sabiti, CTk widget'ları kurulurken bir kere okur.
