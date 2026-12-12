# Lila web sohbeti

Telefonda Lila'nın profil kartı görünür. Kişi kartı sağa kaydırınca ya da 💜'ye basınca 18+ onayı çıkar, sonra sohbet açılır.

Sitede Lila meraklı davranır:
- İlk mesajında adını sorar.
- Sonra 2 mesajda bir tanışma sorusu sorar: yaş, şehir, iş, hobiler, sevdikleri... Kişi bir şeyi zaten söylediyse onu sormaz.
- Kişi sayfada durup 100 saniye yazmazsa Lila bir kez kendisi yazar ("gittin mi? 🙈" gibi).

Telegram'a geçiş şöyle olur:
- Kişi **en az 20 mesaj** yazdıktan sonra, sohbet ısınmışsa Lila "bu arada telegram kullanıyo musun?" diye sorar. En geç 30. mesajda sorar.
- Kişi "var" derse Lila "o zaman telegram'dan devam edelim" der. "Yok" derse "kursana, oradan konuşalım" der.
- Bu cevaptan sonra ekranın altında mavi "Telegram'da devam et" düğmesi çıkar. Sohbet 4 mesaj daha sürer, sonra sitede kapanır.
- Kişi Telegram'a geçince Lila sitedeki bütün sohbeti hatırlar.

Bu sayıları değiştirmek istersen Mac'teki botta `WEB_TELEGRAM_EN_AZ` (20) ve `WEB_TELEGRAM_EN_COK` (30) satırlarını değiştirmen yeterli.

## Siteyi güncelle (GitHub + Coolify)

1. GitHub'da depoyu aç: **Add file → Upload files**.
2. Bu klasördeki `app.py` dosyasını ve `static` klasörünü sürükle. Aynı isimli eski dosyaların üzerine yazılır.
3. **Commit changes**.
4. Coolify'da uygulamayı aç, **Redeploy** de.

Eski oyundan kalan `static/gonullu.html` ve `oyun_lila.py` dosyaları artık kullanılmıyor. İstersen GitHub'dan silebilirsin, kalsalar da zararı yok.

## Lila'nın fotoğrafı

Fotoğrafı `lila.jpg` adıyla `static` klasörüne koy, GitHub'a yükle ve Redeploy de. Dikey bir fotoğraf en iyi sonucu verir. Fotoğraf yoksa kartta mor bir arka plan ve "L" harfi görünür.

## Mac'i siteye bağla (bir kez)

`lila_web_kur.sh` dosyasını indir ve Terminal'e yaz:

```bash
bash ~/Downloads/lila_web_kur.sh
```

Senden Coolify'daki `YONETIM_ANAHTARI` değerini ister. Gerisini kendisi yapar: botu sürüm 12'ye günceller (eski botu yedekler), siteye bağlar ve botu yeniden başlatır. Mac siteye doğrudan IP adresiyle bağlanır, yani Mac'in DNS ayarlarına dokunmana gerek yok.

- Mac açıkken kartta **"Şu an çevrimiçi"** yazar ve sohbet sitede başlar.
- Mac kapalıysa kartta **"Şu an çevrimdışı"** yazar. Beğenen kişiye doğrudan Telegram linki gösterilir.

## Yönetim

`https://myaibudy.com/yonetim?anahtar=GİZLİ_KELİMEN`

Bu sayfada Mac'in bağlı olup olmadığını, sohbet sayılarını ve son 30 sohbeti görürsün. Tüm sohbetleri JSONL olarak indirebilirsin.

## Veriler

- Her şey Coolify'daki `/data` diskinde.
- IP, isim ve e-posta tutulmaz.
- Siteden gelenler Telegram'da `oyun` davet linkinin yerlerini kullanır. Bot bu linki ilk açılışta 200 yerle oluşturur. Yer azalınca Telegram'da `/davet 200 oyun` yaz.
