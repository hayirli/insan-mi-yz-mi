#!/usr/bin/env python3
"""İnsan mı, yapay zekâ mı? — oyun + veri toplama + Lila ile web sohbeti.

Oyuncu 10 cevabın insan mı yapay zekâ mı olduğunu tahmin eder. Lila'yı yakalayınca
"gerçek bir insan ne yazardı?" sorusuna cevap verebilir (eğitim verisi). Oyun bitince
sitede Lila ile kısa sohbet eder; Lila birkaç mesaj sonra Telegram'a çağırır.

Lila'nın cevapları Mac'ten gelir: Mac'teki bot bu sunucuya kendisi bağlanır (/kopru),
böylece Mac'te port açmaya gerek kalmaz.

Sadece standart Python kullanır. Veriler tek dosyada: $VERI/oyun.db
Çalıştırma:  YONETIM_ANAHTARI=gizli python3 app.py   (port 8080)
"""
import csv
import html
import io
import json
import os
import random
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

VERI = os.environ.get("VERI", os.path.join(os.path.dirname(os.path.abspath(__file__)), "veri"))
PORT = int(os.environ.get("PORT", "8080"))
ANAHTAR = os.environ.get("YONETIM_ANAHTARI", "")
KOPRU_ANAHTARI = os.environ.get("KOPRU_ANAHTARI", "") or ANAHTAR   # Mac'teki botun anahtarı
LILA_LINK = os.environ.get("LILA_LINK", "https://t.me/Lila_Subot?start=oyun")
TG_BOT = LILA_LINK.split("?")[0]
OTOMATIK_ONAY = os.environ.get("OTOMATIK_ONAY", "") == "1"   # oyuncuların yazdıkları onaysız oyuna girsin mi
TUR_SAYISI = 10
YAZMA_SINIRI = 5            # bir oyunda en fazla kaç "insan ne yazardı" kaydı
SOHBET_SINIRI = 12          # web sohbetinde kullanıcının en fazla mesajı
SOHBET_AYNI_ANDA = 20       # cevap bekleyen sohbet bu kadarsa yeni sohbet açılmaz
KOPRU_CANLI_SN = 45         # Mac bu kadar saniyedir bağlanmadıysa Lila "burada değil"
ALINDI_SN = 90              # Mac bir işi aldı ama bu kadar sürede cevaplamadıysa tekrar verilir
BIRLESTIR_SN = float(os.environ.get("BIRLESTIR_SN", "2"))   # art arda mesajları bekleme
# Kişisel bilgi ya da reklam içeren yazılar otomatik reddedilir
KISISEL = re.compile(r"https?://|www\.|\S+@\S+\.\w+|\.(com|net|org)\b|(?:\d[\s.-]?){10,}|@\w{3,}|t\.me/", re.I)
STATIK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

SORULAR = [
    "Bugün ne yaptın?", "Kahve mi çay mı?", "Hafta sonu planın ne?", "En sevdiğin yemek ne?",
    "En son hangi diziyi ya da filmi izledin?", "Sabah insanı mısın, gece mi?", "Şu an canın ne istiyor?",
    "Seni en son ne güldürdü?", "Yağmurlu havayı sever misin?", "Bir süper gücün olsa ne olurdu?",
    "Çocukken ne olmak isterdin?", "En sevdiğin şarkı ne?", "Pazartesi sendromu yaşar mısın?",
    "Kedi mi köpek mi?", "Tatil için deniz mi dağ mı?", "Bugün seni en çok ne yordu?",
    "Biri sana \"naber\" yazsa ne cevap verirsin?", "Kendine en son ne aldın?",
    "Telefonunda en çok hangi uygulamayı kullanıyorsun?", "Şu an ne yapıyorsun?",
]

SEMA = """
CREATE TABLE IF NOT EXISTS sorular(id INTEGER PRIMARY KEY, metin TEXT);
CREATE TABLE IF NOT EXISTS cevaplar(
  id INTEGER PRIMARY KEY AUTOINCREMENT, soru_id INTEGER, metin TEXT, kaynak TEXT,
  durum TEXT DEFAULT 'bekliyor', gonullu TEXT, zaman TEXT);
CREATE TABLE IF NOT EXISTS oturumlar(
  id TEXT PRIMARY KEY, baslangic TEXT, bitis TEXT, skor INTEGER,
  yas TEXT, cinsiyet TEXT, yz_siklik TEXT, ipucu TEXT, yorum TEXT);
CREATE TABLE IF NOT EXISTS oturum_cevap(oturum TEXT, cevap_id INTEGER, sira INTEGER);
CREATE TABLE IF NOT EXISTS tahminler(
  id INTEGER PRIMARY KEY AUTOINCREMENT, oturum TEXT, cevap_id INTEGER, tahmin TEXT,
  dogru INTEGER, sure_ms INTEGER, zaman TEXT, UNIQUE(oturum, cevap_id));
CREATE TABLE IF NOT EXISTS sohbetler(
  oturum TEXT PRIMARY KEY, baslangic TEXT, alindi REAL DEFAULT 0, cevaplanan INTEGER DEFAULT 0,
  telegram TEXT, kapali INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sohbet(
  id INTEGER PRIMARY KEY AUTOINCREMENT, oturum TEXT, rol TEXT, metin TEXT, zaman TEXT, t REAL);
CREATE INDEX IF NOT EXISTS sohbet_o ON sohbet(oturum, id);
"""
YENI_SUTUNLAR = [("cevaplar", "yerine", "INTEGER"), ("tahminler", "nedenler", "TEXT")]


TR = timezone(timedelta(hours=3))          # Türkiye saati (yaz saati yok)


def simdi():
    return datetime.now(TR).strftime("%Y-%m-%d %H:%M:%S")


class Veri:
    def __init__(self):
        os.makedirs(VERI, exist_ok=True)
        self.db = sqlite3.connect(os.path.join(VERI, "oyun.db"), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.kilit = threading.Lock()
        with self.kilit:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SEMA)
            for tablo, sutun, tur in YENI_SUTUNLAR:
                if sutun not in [r[1] for r in self.db.execute("PRAGMA table_info(%s)" % tablo)]:
                    self.db.execute("ALTER TABLE %s ADD COLUMN %s %s" % (tablo, sutun, tur))
            if not self.db.execute("SELECT 1 FROM sorular").fetchone():
                self.db.executemany("INSERT INTO sorular VALUES(?,?)", list(enumerate(SORULAR, 1)))

    def yap(self, sql, *p):
        with self.kilit:
            return self.db.execute(sql, p).lastrowid

    def bir(self, sql, *p):
        with self.kilit:
            return self.db.execute(sql, p).fetchone()

    def hepsi(self, sql, *p):
        with self.kilit:
            return self.db.execute(sql, p).fetchall()


V = None
KILIT = threading.Lock()            # köprü işleri için
YENI = threading.Condition()        # yeni web mesajı gelince Mac'i uyandırır
KOPRU = {"son": 0.0}


def temiz(s, uzunluk=400):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:uzunluk]


# ------------------------------- oyun -------------------------------
def basla():
    insan = V.hepsi("SELECT c.id, s.metin soru, c.metin FROM cevaplar c JOIN sorular s ON s.id=c.soru_id "
                    "WHERE c.durum='onayli' AND c.kaynak='insan'")
    lila = V.hepsi("SELECT c.id, s.metin soru, c.metin FROM cevaplar c JOIN sorular s ON s.id=c.soru_id "
                   "WHERE c.durum='onayli' AND c.kaynak='lila'")
    if len(insan) < 3 or len(lila) < 3:
        return None
    yarim = TUR_SAYISI // 2
    n_insan = min(len(insan), max(TUR_SAYISI - len(lila), yarim + random.choice([-1, 0, 1])))
    n_lila = min(len(lila), TUR_SAYISI - n_insan)
    secilen = random.sample(insan, n_insan) + random.sample(lila, n_lila)
    random.shuffle(secilen)
    oturum = secrets.token_hex(12)
    V.yap("INSERT INTO oturumlar(id, baslangic) VALUES(?,?)", oturum, simdi())
    for i, c in enumerate(secilen):
        V.yap("INSERT INTO oturum_cevap VALUES(?,?,?)", oturum, c["id"], i)
    # Veritabanı numarası yerine sıra numarası gider: numaradan kaynak tahmin edilemesin
    return {"oturum": oturum, "turlar": [{"id": i, "soru": c["soru"], "cevap": c["metin"]} for i, c in enumerate(secilen)]}


def tahmin(veri):
    oturum, sira, t = veri.get("oturum"), int(veri.get("id", -1)), veri.get("tahmin")
    oc = V.bir("SELECT cevap_id FROM oturum_cevap WHERE oturum=? AND sira=?", oturum, sira)
    if t not in ("insan", "yz") or not oc:
        return None
    cid = oc["cevap_id"]
    kaynak = V.bir("SELECT kaynak FROM cevaplar WHERE id=?", cid)["kaynak"]
    dogru = int((t == "insan") == (kaynak == "insan"))
    try:
        V.yap("INSERT INTO tahminler(oturum,cevap_id,tahmin,dogru,sure_ms,zaman) VALUES(?,?,?,?,?,?)",
              oturum, cid, t, dogru, int(veri.get("sure_ms") or 0), simdi())
    except sqlite3.IntegrityError:
        dogru = V.bir("SELECT dogru FROM tahminler WHERE oturum=? AND cevap_id=?", oturum, cid)["dogru"]
    skor = V.bir("SELECT SUM(dogru) s FROM tahminler WHERE oturum=?", oturum)["s"] or 0
    V.yap("UPDATE oturumlar SET skor=?, bitis=? WHERE id=?", skor, simdi(), oturum)
    return {"dogru": bool(dogru), "kaynak": kaynak}


def anket(veri):
    oturum = veri.get("oturum")
    if not V.bir("SELECT 1 FROM oturumlar WHERE id=?", oturum):
        return None
    ipucu = veri.get("ipucu") or []
    V.yap("UPDATE oturumlar SET yas=?, cinsiyet=?, yz_siklik=?, ipucu=?, yorum=? WHERE id=?",
          temiz(veri.get("yas"), 20), temiz(veri.get("cinsiyet"), 20), temiz(veri.get("yz_siklik"), 30),
          ",".join(temiz(x, 30) for x in ipucu[:10]), temiz(veri.get("yorum"), 600), oturum)
    return {"tamam": True}


def istatistik():
    r = V.bir("SELECT COUNT(DISTINCT oturum) n, AVG(dogru) o FROM tahminler")
    yz = V.bir("SELECT AVG(1-dogru) o FROM tahminler t JOIN cevaplar c ON c.id=t.cevap_id WHERE c.kaynak='lila'")
    skorlar = V.hepsi("SELECT skor FROM oturumlar WHERE skor IS NOT NULL AND "
                      "(SELECT COUNT(*) FROM tahminler t WHERE t.oturum=oturumlar.id) >= ?", TUR_SAYISI)
    return {"oyuncu": r["n"] or 0, "dogru_orani": round((r["o"] or 0) * 100),
            "yz_insan_sanilma": round((yz["o"] or 0) * 100),
            "ortalama_skor": round(sum(s["skor"] for s in skorlar) / len(skorlar), 1) if skorlar else None,
            "lila_link": LILA_LINK, "lila_burada": kopru_canli()}


def gonullu(veri):
    gid = secrets.token_hex(6)
    n = 0
    for k, v in (veri.get("cevaplar") or {}).items():
        metin = temiz(v, 300)
        if metin and str(k).isdigit() and V.bir("SELECT 1 FROM sorular WHERE id=?", int(k)):
            V.yap("INSERT INTO cevaplar(soru_id,metin,kaynak,durum,gonullu,zaman) VALUES(?,?,?,?,?,?)",
                  int(k), metin, "insan", ilk_durum(metin), gid, simdi())
            n += 1
    return {"kaydedilen": n}


def ilk_durum(metin):
    if KISISEL.search(metin) or len(metin) < 2:
        return "red"
    return "onayli" if OTOMATIK_ONAY else "bekliyor"


def yaz(veri):
    """Oyuncu Lila'yı yakaladı: neden anladı, gerçek bir insan ne yazardı."""
    oturum, sira = veri.get("oturum"), int(veri.get("id", -1))
    oc = V.bir("SELECT cevap_id FROM oturum_cevap WHERE oturum=? AND sira=?", oturum, sira)
    if not oc:
        return None
    cid = oc["cevap_id"]
    c = V.bir("SELECT soru_id, kaynak FROM cevaplar WHERE id=?", cid)
    t = V.bir("SELECT id FROM tahminler WHERE oturum=? AND cevap_id=?", oturum, cid)
    if not t or c["kaynak"] != "lila":
        return None
    nedenler = ",".join(temiz(x, 30) for x in (veri.get("nedenler") or [])[:8] if temiz(x, 30))
    if nedenler:
        V.yap("UPDATE tahminler SET nedenler=? WHERE id=?", nedenler, t["id"])
    metin = temiz(veri.get("metin"), 300)
    yazilan = V.bir("SELECT COUNT(*) n FROM cevaplar WHERE gonullu=? AND yerine IS NOT NULL", oturum)["n"]
    if metin and yazilan < YAZMA_SINIRI and not V.bir(
            "SELECT 1 FROM cevaplar WHERE gonullu=? AND yerine=?", oturum, cid):
        V.yap("INSERT INTO cevaplar(soru_id,metin,kaynak,durum,gonullu,zaman,yerine) VALUES(?,?,?,?,?,?,?)",
              c["soru_id"], metin, "insan", ilk_durum(metin), oturum, simdi(), cid)
        return {"tamam": True, "kaydedildi": True}
    return {"tamam": True, "kaydedildi": False}


# ---------------------------- web sohbeti ----------------------------
def kopru_canli():
    return time.time() - KOPRU["son"] < KOPRU_CANLI_SN


def acilis(m, k):
    """Lila'nın ilk mesajı: oyuncu onu kaç kez yakaladı."""
    if not m:
        return "selam 👋 ben Lila. oyun nasıldı? 😄"
    if k == m:
        return random.choice(["selam 👋 ben Lila. beni her seferinde yakalamışsın 😅 nasıl anladın ya?",
                              "selam 👋 ben Lila. hepsinde yakaladın beni 🙈 neyden anladın?"])
    if k == 0:
        return random.choice(["selam 👋 ben Lila. beni bir kere bile yakalayamadın 😌 şaşırdın mı?",
                              "selam 👋 ben Lila. hiç yakalayamadın beni 😌 hangisi insan sandın en çok?"])
    return random.choice(["selam 👋 ben Lila. %d kerede %d kere yakaladın beni 😄 nasıl anladın?" % (m, k),
                          "selam 👋 ben Lila. %d kere yakaladın beni 🙈 neyden anladın ya?" % k])


def sohbet_ozet(oturum, son=0):
    s = V.bir("SELECT * FROM sohbetler WHERE oturum=?", oturum)
    if not s:
        return None
    mesajlar = V.hepsi("SELECT id, rol, metin FROM sohbet WHERE oturum=? AND id>? ORDER BY id", oturum, son)
    su = V.bir("SELECT MAX(id) m, MAX(t) t FROM sohbet WHERE oturum=? AND rol='user'", oturum)
    bekliyor = bool(su["m"]) and su["m"] > s["cevaplanan"]
    return {"lila_burada": True, "mesajlar": [dict(m) for m in mesajlar],
            "yaziyor": bekliyor and not s["kapali"],
            "gecikti": bekliyor and time.time() - (su["t"] or 0) > 120,
            "kapali": bool(s["kapali"]), "link": LILA_LINK,
            "telegram": "%s?start=%s" % (TG_BOT, s["telegram"]) if s["telegram"] else None}


def sohbet_basla(veri):
    oturum = veri.get("oturum")
    n = V.bir("SELECT COUNT(*) n FROM tahminler WHERE oturum=?", oturum)["n"]
    if n < TUR_SAYISI:
        return None                                   # önce oyunu bitirmeli
    if not V.bir("SELECT 1 FROM sohbetler WHERE oturum=?", oturum):
        acik = V.bir("SELECT COUNT(*) n FROM sohbetler s WHERE kapali=0 AND "
                     "(SELECT MAX(id) FROM sohbet m WHERE m.oturum=s.oturum AND m.rol='user') > s.cevaplanan")["n"]
        if not kopru_canli() or acik >= SOHBET_AYNI_ANDA:
            return {"lila_burada": False, "link": LILA_LINK}
        r = V.bir("SELECT COUNT(*) m, SUM(t.dogru) k FROM tahminler t JOIN cevaplar c ON c.id=t.cevap_id "
                  "WHERE t.oturum=? AND c.kaynak='lila'", oturum)
        V.yap("INSERT INTO sohbetler(oturum, baslangic) VALUES(?,?)", oturum, simdi())
        V.yap("INSERT INTO sohbet(oturum,rol,metin,zaman,t) VALUES(?,?,?,?,?)",
              oturum, "assistant", acilis(r["m"], r["k"] or 0), simdi(), time.time())
    return sohbet_ozet(oturum)


def sohbet_yaz(veri):
    oturum, metin = veri.get("oturum"), temiz(veri.get("metin"), 400)
    s = V.bir("SELECT * FROM sohbetler WHERE oturum=?", oturum)
    if not s or not metin:
        return None
    if s["kapali"]:
        return {"kapali": True}
    n = V.bir("SELECT COUNT(*) n FROM sohbet WHERE oturum=? AND rol='user'", oturum)["n"]
    if n >= SOHBET_SINIRI:
        V.yap("UPDATE sohbetler SET kapali=1 WHERE oturum=?", oturum)
        return {"kapali": True}
    mid = V.yap("INSERT INTO sohbet(oturum,rol,metin,zaman,t) VALUES(?,?,?,?,?)",
                oturum, "user", metin, simdi(), time.time())
    with YENI:
        YENI.notify_all()
    return {"tamam": True, "id": mid}


# ------------------------- köprü (Mac'teki bot) -------------------------
def kopru_isleri():
    """Cevap bekleyen web sohbetlerini verir ve 'alındı' diye işaretler."""
    simdi_t = time.time()
    isler = []
    with KILIT:
        for x in V.hepsi("SELECT s.oturum, s.alindi, s.cevaplanan, MAX(m.id) son, MAX(m.t) t FROM sohbetler s "
                         "JOIN sohbet m ON m.oturum=s.oturum AND m.rol='user' WHERE s.kapali=0 "
                         "GROUP BY s.oturum HAVING MAX(m.id) > s.cevaplanan"):
            if x["alindi"] and simdi_t - x["alindi"] < ALINDI_SN:
                continue
            if simdi_t - (x["t"] or 0) < BIRLESTIR_SN:
                continue                               # kişi hâlâ yazıyor olabilir
            V.yap("UPDATE sohbetler SET alindi=? WHERE oturum=?", simdi_t, x["oturum"])
            gecmis = V.hepsi("SELECT rol, metin, zaman, t FROM sohbet WHERE oturum=? AND id<=? ORDER BY id",
                             x["oturum"], x["son"])
            isler.append({"oturum": x["oturum"], "son_id": x["son"], "gecmis": [dict(g) for g in gecmis],
                          "kullanici_mesaji": sum(1 for g in gecmis if g["rol"] == "user")})
    return isler


def kopru_bekle(sn):
    KOPRU["son"] = time.time()
    bitis = time.time() + max(0.0, min(sn, 25.0))
    while True:
        isler = kopru_isleri()
        kalan = bitis - time.time()
        if isler or kalan <= 0:
            return {"isler": isler}
        with YENI:
            YENI.wait(min(1.0, kalan))
        KOPRU["son"] = time.time()


def kopru_cevap(veri):
    oturum = veri.get("oturum")
    s = V.bir("SELECT * FROM sohbetler WHERE oturum=?", oturum)
    if not s:
        return None
    for m in (veri.get("metinler") or [])[:3]:
        m = str(m or "").strip()[:800]
        if m:
            V.yap("INSERT INTO sohbet(oturum,rol,metin,zaman,t) VALUES(?,?,?,?,?)",
                  oturum, "assistant", m, simdi(), time.time())
    tg = veri.get("telegram")
    tg = tg if tg and re.fullmatch(r"[A-Za-z0-9_-]{1,60}", str(tg)) else None
    V.yap("UPDATE sohbetler SET cevaplanan=MAX(cevaplanan, ?), alindi=0, telegram=COALESCE(?, telegram), "
          "kapali=CASE WHEN ? IS NOT NULL THEN 1 ELSE kapali END WHERE oturum=?",
          int(veri.get("son_id") or 0), tg, tg, oturum)
    return {"tamam": True}


# ------------------------------ yönetim ------------------------------
CSS = """body{font-family:-apple-system,system-ui,sans-serif;max-width:1100px;margin:20px auto;padding:0 16px;color:#222;background:#faf9f7}
h1{font-size:22px}h2{font-size:17px;margin-top:28px}table{border-collapse:collapse;width:100%;background:#fff}
td,th{border-bottom:1px solid #eee;padding:6px 8px;text-align:left;font-size:14px;vertical-align:top}th{color:#555;font-size:13px}
.k{display:inline-block;background:#fff;padding:10px 14px;border-radius:8px;margin:0 8px 8px 0;box-shadow:0 1px 2px #0001}
.k b{font-size:22px;display:block}button{font:inherit;padding:4px 10px;border:0;border-radius:6px;cursor:pointer}
.ok{background:#2e8b57;color:#fff}.red{background:#c0392b;color:#fff}textarea{width:100%;min-height:120px;font:inherit}
.gri{color:#888;font-size:13px}.lila{color:#6d4fc0;font-weight:600}.insan{color:#2e8b57;font-weight:600}"""


def e(x):
    return html.escape("" if x is None else str(x))


def yonetim_sayfasi(q):
    a = e(ANAHTAR)
    st = istatistik()
    bekleyen = V.hepsi("SELECT c.*, s.metin soru, l.metin lila_metin FROM cevaplar c JOIN sorular s ON s.id=c.soru_id "
                       "LEFT JOIN cevaplar l ON l.id=c.yerine "
                       "WHERE c.durum='bekliyor' ORDER BY c.kaynak, c.soru_id LIMIT 300")
    sayilar = {(r["kaynak"], r["durum"]): r["n"] for r in V.hepsi(
        "SELECT kaynak, durum, COUNT(*) n FROM cevaplar GROUP BY kaynak, durum")}
    madde = V.hepsi(
        "SELECT c.id, c.kaynak, s.metin soru, c.metin, COUNT(t.id) n, AVG(t.dogru) d, AVG(t.sure_ms) ms "
        "FROM cevaplar c JOIN sorular s ON s.id=c.soru_id LEFT JOIN tahminler t ON t.cevap_id=c.id "
        "WHERE c.durum='onayli' GROUP BY c.id ORDER BY n>0 DESC, d ASC")
    ipucu = {}
    for r in V.hepsi("SELECT ipucu FROM oturumlar WHERE ipucu IS NOT NULL AND ipucu!=''"):
        for x in r["ipucu"].split(","):
            ipucu[x] = ipucu.get(x, 0) + 1
    h = "<!doctype html><meta charset=utf-8><title>Yönetim</title><style>%s</style><h1>İnsan mı, yapay zekâ mı? · Yönetim</h1>" % CSS
    h += "".join("<span class=k><b>%s</b>%s</span>" % (e(v), e(t)) for v, t in [
        (st["oyuncu"], "oyuncu"), ("%%%d" % st["dogru_orani"], "doğru tahmin"),
        ("%%%d" % st["yz_insan_sanilma"], "Lila'nın insan sanılma oranı"),
        (st["ortalama_skor"] if st["ortalama_skor"] is not None else "—", "ortalama skor (10 üzerinden)"),
        ("%d / %d" % (sayilar.get(("insan", "onayli"), 0), sayilar.get(("lila", "onayli"), 0)), "oyundaki cevap: insan / Lila"),
        (V.bir("SELECT COUNT(*) n FROM cevaplar WHERE yerine IS NOT NULL")["n"], "\"insan ne yazardı\" cevabı"),
        (V.bir("SELECT COUNT(*) n FROM sohbetler")["n"], "web sohbeti"),
        (V.bir("SELECT COUNT(*) n FROM sohbetler WHERE telegram IS NOT NULL")["n"], "Telegram'a çağrılan"),
        ("bağlı ✅" if kopru_canli() else "bağlı değil ❌", "Mac (Lila)")])
    h += ("<p><a href='/yonetim/csv?anahtar=%s&tablo=tahminler'>Tahminler (CSV)</a> · "
          "<a href='/yonetim/csv?anahtar=%s&tablo=oturumlar'>Anketler (CSV)</a> · "
          "<a href='/yonetim/csv?anahtar=%s&tablo=cevaplar'>Cevaplar (CSV)</a></p>") % (a, a, a)
    h += ("<p><b>Eğitim verisi:</b> <a href='/yonetim/veri?anahtar={a}&tur=insan'>İnsan cevapları</a> · "
          "<a href='/yonetim/veri?anahtar={a}&tur=dpo'>DPO çiftleri</a> · "
          "<a href='/yonetim/veri?anahtar={a}&tur=lila'>Lila cevapları ve puanları</a> · "
          "<a href='/yonetim/veri?anahtar={a}&tur=sohbet'>Web sohbetleri</a> "
          "<span class=gri>(JSONL)</span></p>").format(a=a)
    if ipucu:
        h += "<h2>Oyuncular neye bakarak karar verdi</h2><p>%s</p>" % " · ".join(
            "%s: <b>%d</b>" % (e(k), v) for k, v in sorted(ipucu.items(), key=lambda x: -x[1]))
    h += "<h2>Onay bekleyen cevaplar (%d)</h2>" % len(bekleyen)
    if bekleyen:
        h += ("<p class=gri>Kişisel bilgi (isim, adres, telefon), küfür ya da saçma yazıları reddet. "
              "Link, e-posta ve telefon içerenler zaten otomatik reddedildi.</p>"
              "<form method=post action='/yonetim/toplu?anahtar=%s'><button class=ok>Bekleyenlerin hepsini onayla</button> "
              "<span class=gri>(önce aşağıdan kötüleri reddet)</span></form><br><table>") % a
        h += "<tr><th>Kaynak</th><th>Soru</th><th>Cevap</th><th></th></tr>"
        for c in bekleyen:
            if c["lila_metin"]:
                c = dict(c)
                c["metin"] = "%s<br><span class=gri>Lila'nın cevabı yerine: %s</span>" % (e(c["metin"]), e(c["lila_metin"]))
            else:
                c = dict(c)
                c["metin"] = e(c["metin"])
            h += ("<tr><td class=%s>%s</td><td>%s</td><td>%s</td><td style='white-space:nowrap'>"
                  "<form method=post action='/yonetim/durum?anahtar=%s' style='display:inline'>"
                  "<input type=hidden name=id value=%d><button class=ok name=durum value=onayli>Onayla</button> "
                  "<button class=red name=durum value=red>Reddet</button></form></td></tr>") % (
                c["kaynak"], "Lila" if c["kaynak"] == "lila" else "İnsan", e(c["soru"]), c["metin"], a, c["id"])
        h += "</table>"
    h += ("<h2>Lila cevaplarını ekle</h2><form method=post action='/yonetim/lila?anahtar=%s'>"
          "<p class=gri>Mac'teki oyun_lila.py'nin çıktısını buraya yapıştır. Onay bekleyenlere düşer.</p>"
          "<textarea name=json placeholder='[{\"soru_id\": 1, \"metin\": \"...\"}]'></textarea>"
          "<p><button class=ok>Ekle</button></p></form>") % a
    h += "<h2>Oyundaki cevaplar: en çok kim yanıltıyor</h2><table><tr><th>Kaynak</th><th>Soru</th><th>Cevap</th>" \
         "<th>Tahmin</th><th>Doğru</th><th>Süre</th><th></th></tr>"
    for m in madde:
        h += ("<tr><td class=%s>%s</td><td>%s</td><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>"
              "<form method=post action='/yonetim/durum?anahtar=%s'><input type=hidden name=id value=%d>"
              "<button name=durum value=red>Çıkar</button></form></td></tr>") % (
            m["kaynak"], "Lila" if m["kaynak"] == "lila" else "İnsan", e(m["soru"]), e(m["metin"]), m["n"],
            "%%%d" % round(m["d"] * 100) if m["d"] is not None else "—",
            "%.1f sn" % (m["ms"] / 1000.0) if m["ms"] else "—", a, m["id"])
    h += "</table>"
    sohbetler = V.hepsi("SELECT * FROM sohbetler ORDER BY baslangic DESC LIMIT 10")
    if sohbetler:
        h += "<h2>Son web sohbetleri</h2>"
        for so in sohbetler:
            h += "<p class=gri>%s%s</p><table>" % (e(so["baslangic"]), " · Telegram'a çağrıldı" if so["telegram"] else "")
            for m in V.hepsi("SELECT rol, metin FROM sohbet WHERE oturum=? ORDER BY id", so["oturum"]):
                h += "<tr><td class=%s style='width:60px'>%s</td><td>%s</td></tr>" % (
                    "lila" if m["rol"] == "assistant" else "insan", "Lila" if m["rol"] == "assistant" else "Kişi",
                    e(m["metin"]))
            h += "</table>"
    h += "<p class=gri>Gönüllü linki: <a href='/gonullu'>/gonullu</a></p>"
    return h


def veri_cikti(tur):
    """Eğitim için JSONL. Sadece onaylı insan cevapları kullanılır."""
    satir = []
    if tur == "insan":
        for r in V.hepsi("SELECT s.metin soru, c.metin FROM cevaplar c JOIN sorular s ON s.id=c.soru_id "
                         "WHERE c.kaynak='insan' AND c.durum='onayli' ORDER BY c.id"):
            satir.append({"soru": r["soru"], "cevap": r["metin"]})
    elif tur == "dpo":
        # 1) oyuncunun Lila'nın yerine yazdığı cevap
        for r in V.hepsi("SELECT s.metin soru, c.metin iyi, l.metin kotu FROM cevaplar c "
                         "JOIN cevaplar l ON l.id=c.yerine JOIN sorular s ON s.id=c.soru_id "
                         "WHERE c.durum='onayli' ORDER BY c.id"):
            satir.append({"prompt": r["soru"], "chosen": r["iyi"], "rejected": r["kotu"], "kaynak": "yeniden_yazim"})
        # 2) oyuncuların çoğunun yakaladığı Lila cevabı, aynı sorudaki insan cevaplarıyla
        for l in V.hepsi("SELECT c.soru_id, s.metin soru, c.metin FROM cevaplar c JOIN sorular s ON s.id=c.soru_id "
                         "JOIN tahminler t ON t.cevap_id=c.id WHERE c.kaynak='lila' "
                         "GROUP BY c.id HAVING COUNT(t.id) >= 3 AND AVG(t.dogru) >= 0.7"):
            for i in V.hepsi("SELECT metin FROM cevaplar WHERE soru_id=? AND kaynak='insan' AND durum='onayli' "
                             "AND yerine IS NULL ORDER BY RANDOM() LIMIT 2", l["soru_id"]):
                satir.append({"prompt": l["soru"], "chosen": i["metin"], "rejected": l["metin"], "kaynak": "havuz"})
    elif tur == "lila":
        for r in V.hepsi("SELECT s.metin soru, c.metin, c.durum, COUNT(t.id) n, AVG(1.0 - t.dogru) ins, "
                         "GROUP_CONCAT(t.nedenler) ned FROM cevaplar c JOIN sorular s ON s.id=c.soru_id "
                         "LEFT JOIN tahminler t ON t.cevap_id=c.id WHERE c.kaynak='lila' GROUP BY c.id ORDER BY c.id"):
            ned = {}
            for x in (r["ned"] or "").split(","):
                if x:
                    ned[x] = ned.get(x, 0) + 1
            satir.append({"soru": r["soru"], "cevap": r["metin"], "durum": r["durum"], "gosterim": r["n"],
                          "insan_sanilma": round(r["ins"], 2) if r["n"] else None, "nedenler": ned})
    elif tur == "sohbet":
        for so in V.hepsi("SELECT * FROM sohbetler ORDER BY baslangic"):
            satir.append({"baslangic": so["baslangic"], "telegram_daveti": bool(so["telegram"]),
                          "mesajlar": [{"role": m["rol"], "content": m["metin"]} for m in V.hepsi(
                              "SELECT rol, metin FROM sohbet WHERE oturum=? ORDER BY id", so["oturum"])]})
    return "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in satir).encode("utf-8")


def csv_cikti(tablo):
    sql = {"tahminler": "SELECT t.oturum, t.cevap_id, c.kaynak, c.soru_id, t.tahmin, t.dogru, t.sure_ms, t.zaman "
                        "FROM tahminler t JOIN cevaplar c ON c.id=t.cevap_id ORDER BY t.id",
           "oturumlar": "SELECT id, baslangic, bitis, skor, yas, cinsiyet, yz_siklik, ipucu, yorum FROM oturumlar",
           "cevaplar": "SELECT c.id, c.soru_id, s.metin soru, c.metin, c.kaynak, c.durum FROM cevaplar c "
                       "JOIN sorular s ON s.id=c.soru_id ORDER BY c.id"}[tablo]
    rows = V.hepsi(sql)
    f = io.StringIO()
    w = csv.writer(f)
    if rows:
        w.writerow(rows[0].keys())
        w.writerows([tuple(r) for r in rows])
    return ("﻿" + f.getvalue()).encode("utf-8")


# ------------------------------- sunucu ------------------------------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass                                     # IP adresi dahil hiçbir şey kaydedilmez

    def gonder(self, govde, tur="text/html; charset=utf-8", kod=200, ek=None):
        if isinstance(govde, str):
            govde = govde.encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(govde)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (ek or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(govde)

    def json(self, obj, kod=200):
        self.gonder(json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8", kod)

    def dosya(self, ad):
        with open(os.path.join(STATIK, ad), "rb") as f:
            self.gonder(f.read(), "text/html; charset=utf-8" if ad.endswith(".html") else "application/octet-stream")

    def yetkili(self, q):
        return ANAHTAR and q.get("anahtar") == ANAHTAR

    def kopru_yetkili(self):
        return bool(KOPRU_ANAHTARI) and secrets.compare_digest(self.headers.get("X-Anahtar", ""), KOPRU_ANAHTARI)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):
            return self.dosya("index.html")
        if u.path == "/gonullu":
            return self.dosya("gonullu.html")
        if u.path == "/api/istatistik":
            return self.json(istatistik())
        if u.path == "/api/sorular":
            return self.json([{"id": r["id"], "metin": r["metin"]} for r in V.hepsi("SELECT * FROM sorular ORDER BY id")])
        if u.path == "/yonetim" and self.yetkili(q):
            return self.gonder(yonetim_sayfasi(q))
        if u.path == "/yonetim/csv" and self.yetkili(q) and q.get("tablo") in ("tahminler", "oturumlar", "cevaplar"):
            return self.gonder(csv_cikti(q["tablo"]), "text/csv; charset=utf-8", ek={
                "Content-Disposition": "attachment; filename=%s-%s.csv" % (q["tablo"], datetime.now(TR).strftime("%Y-%m-%d"))})
        if u.path == "/api/sohbet":
            r = sohbet_ozet(q.get("oturum"), int(q.get("son") or 0))
            return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
        if u.path == "/kopru/bekleyen":
            if not self.kopru_yetkili():
                return self.json({"hata": "yetkisiz"}, 403)
            return self.json(kopru_bekle(float(q.get("bekle") or 25)))
        if u.path == "/yonetim/veri" and self.yetkili(q) and q.get("tur") in ("insan", "dpo", "lila", "sohbet"):
            return self.gonder(veri_cikti(q["tur"]), "application/x-ndjson; charset=utf-8", ek={
                "Content-Disposition": "attachment; filename=%s-%s.jsonl" % (q["tur"], datetime.now(TR).strftime("%Y-%m-%d"))})
        if u.path == "/saglik":
            return self.gonder("tamam", "text/plain")
        self.gonder("Bulunamadı", "text/plain; charset=utf-8", 404)

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        n = min(int(self.headers.get("Content-Length", 0)), 200000)
        ham = self.rfile.read(n).decode("utf-8", "replace")
        try:
            if u.path.startswith("/api/"):
                veri = json.loads(ham or "{}")
                if u.path == "/api/basla":
                    if veri.get("onam") is not True:
                        return self.json({"hata": "onam gerekli"}, 400)
                    r = basla()
                    return self.json(r) if r else self.json({"hata": "Oyun henüz hazır değil."}, 503)
                if u.path == "/api/tahmin":
                    r = tahmin(veri)
                    return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
                if u.path == "/api/anket":
                    r = anket(veri)
                    return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
                if u.path == "/api/yaz":
                    r = yaz(veri)
                    return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
                if u.path == "/api/sohbet/basla":
                    r = sohbet_basla(veri)
                    return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
                if u.path == "/api/sohbet":
                    r = sohbet_yaz(veri)
                    return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
                if u.path == "/api/gonullu":
                    if veri.get("onam") is not True:
                        return self.json({"hata": "onam gerekli"}, 400)
                    return self.json(gonullu(veri))
            if u.path == "/kopru/cevap":
                if not self.kopru_yetkili():
                    return self.json({"hata": "yetkisiz"}, 403)
                r = kopru_cevap(json.loads(ham or "{}"))
                return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
            if u.path.startswith("/yonetim/") and self.yetkili(q):
                f = {k: v[0] for k, v in parse_qs(ham, keep_blank_values=True).items()}
                if u.path == "/yonetim/durum" and f.get("durum") in ("onayli", "red"):
                    V.yap("UPDATE cevaplar SET durum=? WHERE id=?", f["durum"], int(f["id"]))
                elif u.path == "/yonetim/toplu":
                    V.yap("UPDATE cevaplar SET durum='onayli' WHERE durum='bekliyor'")
                elif u.path == "/yonetim/lila":
                    liste = json.loads(f.get("json") or "[]")
                    for x in liste:
                        if V.bir("SELECT 1 FROM sorular WHERE id=?", int(x["soru_id"])) and temiz(x.get("metin")):
                            V.yap("INSERT INTO cevaplar(soru_id,metin,kaynak,zaman) VALUES(?,?,?,?)",
                                  int(x["soru_id"]), temiz(x["metin"], 300), "lila", simdi())
                self.send_response(303)
                self.send_header("Location", "/yonetim?anahtar=%s" % ANAHTAR)
                self.end_headers()
                return
        except Exception as ex:
            return self.json({"hata": str(ex)[:200]}, 400)
        self.gonder("Bulunamadı", "text/plain; charset=utf-8", 404)


def main():
    global V
    if not ANAHTAR:
        print("UYARI: YONETIM_ANAHTARI ayarlanmadı, yönetim sayfası kapalı.")
    V = Veri()
    print("Oyun hazır: http://0.0.0.0:%d" % PORT, flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()


if __name__ == "__main__":
    main()
