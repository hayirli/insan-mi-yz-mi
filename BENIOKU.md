# Lila web sohbeti

Telefonda Lila'nın profil kartı görünür. Kişi kartı sağa kaydırınca ya da 💜'ye basınca 18+ onayı çıkar, sonra sohbet açılır.

Sitede normal sohbet edilir. Sohbet ısınınca Lila Telegram'dan devam etmeyi kendi ağzıyla önerir:
- En erken 12. mesajda, kişi uzun uzun yazıyorsa ya da sohbet 8 dakikayı geçtiyse.
- En geç 25. mesajda.
- Öneriden sonra ekranın altında mavi "Telegram'da devam et" düğmesi çıkar. Sohbet 4 mesaj daha sürer, sonra sitede kapanır.
- Kişi Telegram'a geçince Lila sitedeki bütün sohbeti hatırlar.

Bu sayıları değiştirmek istersen Mac'teki botta `WEB_TELEGRAM_EN_AZ` ve `WEB_TELEGRAM_EN_COK` satırlarını değiştirmen yeterli.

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

Senden Coolify'daki `YONETIM_ANAHTARI` değerini ister. Gerisini kendisi yapar: botu sürüm 10'a günceller (eski botu yedekler), siteye bağlar ve botu yeniden başlatır.

- Mac açıkken kartta **"Şu an çevrimiçi"** yazar ve sohbet sitede başlar.
- Mac kapalıysa kartta **"Şu an çevrimdışı"** yazar. Beğenen kişiye doğrudan Telegram linki gösterilir.

## Yönetim

`https://myaibudy.com/yonetim?anahtar=GİZLİ_KELİMEN`

Bu sayfada Mac'in bağlı olup olmadığını, sohbet sayılarını ve son 30 sohbeti görürsün. Tüm sohbetleri JSONL olarak indirebilirsin.

## Veriler

- Her şey Coolify'daki `/data` diskinde.
- IP, isim ve e-posta tutulmaz.
- Siteden gelenler Telegram'da `oyun` davet linkinin yerlerini kullanır. Bot bu linki ilk açılışta 200 yerle oluşturur. Yer azalınca Telegram'da `/davet 200 oyun` yaz.
