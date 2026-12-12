# İnsan mı, yapay zekâ mı?

Kısa bir oyun ve aynı zamanda Lila için veri toplama yolu.

1. Oyuncu 10 cevap görür, her biri için "insan mı, yapay zekâ mı?" diye tahmin eder.
2. Lila'nın cevabını yakaladığında iki şey sorulur: **"Neyden anladın?"** ve **"Sence gerçek bir insan ne yazardı?"** İkisi de isteğe bağlı. Bir oyunda en fazla 3 kez sorulur; kişi 2 kez geçerse bir daha sorulmaz.
3. Oyun bitince sitede **Lila ile sohbet** açılır. Kişi 5 mesaj yazınca Lila "Telegram'a gelsene" der ve bir düğme çıkar.
4. Kişi Telegram'a geçince Lila **sitedeki sohbeti hatırlar** ve kaldığı yerden devam eder.

## Sayfalar

| Adres | Ne işe yarar |
|---|---|
| `/` | Oyun |
| `/gonullu` | Oyunu açmadan önce ilk insan cevaplarını toplamak için |
| `/yonetim?anahtar=GİZLİ` | Senin sayfan: onay, sonuçlar, web sohbetleri, eğitim verisi |

## 1) Siteyi Coolify'a kur (netcup VPS)

1. Bu klasörü özel (private) bir GitHub deposuna yükle.
2. Coolify'da: Projects → + New → Private Repository → depoyu seç.
3. **Build Pack:** Dockerfile
4. **Port:** `8080`
5. **Domain:** `https://myaibudy.com` (istersen virgülle `https://www.myaibudy.com` da ekle)
6. **Storages → + Add → Volume.** Destination Path: `/data`. Bunu eklemezsen her güncellemede veriler silinir.
7. **Environment Variables:**
   - `YONETIM_ANAHTARI` = uzun, tahmin edilmesi zor bir kelime (ör. `lila-ardahan-7392-kirmizi`)
8. **Deploy** de.

**DNS (netcup):** `@` ve `www` A kayıtlarını VPS'inin IP'sine çevir. 5–30 dakikada oturur. Sonra Coolify'da bir kez daha Deploy de, HTTPS sertifikası da gelsin.

## 2) Mac'i siteye bağla (web sohbeti için)

Sitedeki sohbette Lila'nın cevapları Mac'ten gelir. Mac siteye kendisi bağlanır, modeme ya da porta dokunmana gerek yok.

Mac'te Terminal'e yaz (anahtar yerine Coolify'daki `YONETIM_ANAHTARI` değerini koy):

```bash
echo '{"url": "https://myaibudy.com", "anahtar": "BURAYA_YONETIM_ANAHTARI"}' > ~/AI/lila/bot/web.json
```

Sonra yeni botu (sürüm 9) kur ve yeniden başlat. Bot logunda `Web köprüsü: https://myaibudy.com` satırını görmelisin. Telegram'da `/durum` yazınca "Web sitesi: bağlı ✅" çıkar.

- **Mac kapalıysa ya da uyuyorsa:** Site sohbeti açmaz, onun yerine "Telegram'da Lila ile konuş" düğmesi gösterir. Oyun her zaman çalışır.
- **Siteden gelenler** Telegram'da `oyun` davet linkinin yerlerini kullanır. Bot bu linki ilk açılışta 200 yerle kendisi oluşturur. Yer azalınca `/davet 200 oyun` yaz.

## 3) Oyunu açmadan önce: ilk cevapları doldur

Oyunun açılması için en az 3 insan ve 3 Lila cevabının onaylı olması gerekir. İyi bir başlangıç için 40–60 tanesi olsun.

- **Lila cevapları:** Mac'te `python3 ~/AI/lila/oyun_lila.py` komutunu çalıştır. Sonuç panoya kopyalanır. Yönetim sayfasındaki "Lila cevaplarını ekle" kutusuna yapıştır.
- **İlk insan cevapları:** `/gonullu` linkini birkaç arkadaşına gönder.
- Oyun açıldıktan sonra oyuncuların yazdığı "gerçek insan ne yazardı" cevapları da onaydan sonra oyuna girer. Böylece oyun kendi kendini besler.

> Kural: İnsan cevabı yerine asla yapay zekâ yazısı koyma. Yoksa hem oyun hem veri bozulur.

## Onay

Yönetim sayfasında bekleyen cevaplar görünür. Oyuncunun yazdığı cevabın altında, hangi Lila cevabının yerine yazıldığı da çıkar.

- Kötü olanları (küfür, saçma yazı, kişisel bilgi) tek tek **Reddet**.
- Sonra **"Bekleyenlerin hepsini onayla"** düğmesine bas.
- Link, e-posta, telefon ya da @kullanıcı adı içeren yazılar zaten otomatik reddedilir.
- Onaysız da oyuna girsin istersen Coolify'da `OTOMATIK_ONAY=1` ekle. Önerilmez, çünkü kötü yazılar başka oyunculara gösterilir.

## Eğitim verisi

Yönetim sayfasında dört JSONL dosyası indirilir. Bunlarda sadece onaylı insan cevapları kullanılır.

| Dosya | İçinde ne var | Ne işe yarar |
|---|---|---|
| İnsan cevapları | soru + gerçek insan cevabı | Lila'ya doğal, gündelik Türkçe öğretmek |
| DPO çiftleri | soru + insan cevabı (iyi) + Lila cevabı (kötü) | Lila'yı "daha insan gibi" yönüne itmek |
| Lila cevapları ve puanları | her Lila cevabı, kaç kişi insan sandı, neden yakalandı | Hangi üslup kandırıyor, hangisi ele veriyor |
| Web sohbetleri | sitedeki tüm sohbetler | Lila'nın sohbet kalitesini görmek |

En değerli kısım DPO çiftleri. Oyuncu Lila'yı yakalayıp "insan şöyle yazardı" dediğinde, aynı soru için hem kötü hem iyi örnek elde edilmiş olur.

## Veriler

- Her şey `/data/oyun.db` dosyasında (SQLite).
- IP, isim ve e-posta tutulmaz. Sunucu log da tutmaz.
- Onam metni oyunun ilk ekranında. Kişiye, yazdıklarının Lila'yı geliştirmek için kullanılacağını ve başka oyunculara gösterilebileceğini söylüyor.
- İleride bilimsel yayın yapmak istersen, o veriyi toplamaya başlamadan önce etik kurul onayı al.

## Bilgisayarında denemek için

```bash
YONETIM_ANAHTARI=deneme python3 app.py
# tarayıcıda: http://127.0.0.1:8080  ve  http://127.0.0.1:8080/yonetim?anahtar=deneme
```
