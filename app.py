#!/usr/bin/env python3
"""Lila web sohbeti.

Telefonda Lila'nın profil kartı görünür. Kişi beğenince sohbet açılır.
En az 20 mesajdan sonra Lila "Telegram kullanıyor musun?" diye sorar ve oraya çağırır; Telegram'da sohbeti hatırlar.

Lila'nın cevapları Mac'teki bottan gelir: bot bu siteye kendisi bağlanır (/kopru),
Mac'te port açmaya gerek yoktur. Mac kapalıysa site doğrudan Telegram linkini gösterir.

Sadece standart Python kullanır. Veriler tek dosyada: $VERI/oyun.db
Çalıştırma:  YONETIM_ANAHTARI=gizli python3 app.py   (port 8080)
"""
import html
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
STATIK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

SOHBET_SINIRI = 60          # sitede kişinin en fazla mesajı (Lila en geç 30. mesajda Telegram'ı sorar)
DAVET_SONRASI = 4           # Lila Telegram'ı önerdikten sonra sitede en fazla bu kadar mesaj daha
SOHBET_AYNI_ANDA = 20       # cevap bekleyen sohbet bu kadarsa yeni sohbet açılmaz
KOPRU_CANLI_SN = 45         # Mac bu kadar saniyedir bağlanmadıysa "Lila burada değil"
ALINDI_SN = 90              # Mac bir işi aldı ama bu sürede cevaplamadıysa tekrar verilir
BIRLESTIR_SN = float(os.environ.get("BIRLESTIR_SN", "2"))   # art arda mesajları bekleme
DURTME_SN = float(os.environ.get("DURTME_SN", "100"))        # kişi bu kadar saniye yazmazsa Lila bir kez kendisi yazar
TR = timezone(timedelta(hours=3))

ACILIS = ["selam 👋 sağa kaydırmışsın bakıyorum 😄 ben Lila, senin adın ne?",
          "selaam 😊 eşleştik! ben Lila, sen?",
          "hey 👋 ben Lila. sana nasıl hitap edeyim?"]

SEMA = """
CREATE TABLE IF NOT EXISTS sohbetler(
  oturum TEXT PRIMARY KEY, baslangic TEXT, alindi REAL DEFAULT 0, cevaplanan INTEGER DEFAULT 0,
  telegram TEXT, kapali INTEGER DEFAULT 0, davet_n INTEGER DEFAULT 0, son_bakis REAL DEFAULT 0,
  durtme INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sohbet(
  id INTEGER PRIMARY KEY AUTOINCREMENT, oturum TEXT, rol TEXT, metin TEXT, zaman TEXT, t REAL);
CREATE INDEX IF NOT EXISTS sohbet_o ON sohbet(oturum, id);
"""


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
            var = [r[1] for r in self.db.execute("PRAGMA table_info(sohbetler)")]
            for sutun, tur in (("davet_n", "INTEGER DEFAULT 0"), ("son_bakis", "REAL DEFAULT 0"),
                               ("durtme", "INTEGER DEFAULT 0")):
                if sutun not in var:
                    self.db.execute("ALTER TABLE sohbetler ADD COLUMN %s %s" % (sutun, tur))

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
YENI = threading.Condition()        # yeni mesaj gelince Mac'i uyandırır
KOPRU = {"son": 0.0}


def temiz(s, uzunluk=400):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:uzunluk]


# ------------------------------- sohbet -------------------------------
def kopru_canli():
    return time.time() - KOPRU["son"] < KOPRU_CANLI_SN


def durum():
    return {"lila_burada": kopru_canli(), "link": LILA_LINK}


def sohbet_ozet(oturum, son=0):
    s = V.bir("SELECT * FROM sohbetler WHERE oturum=?", oturum)
    if not s:
        return None
    mesajlar = V.hepsi("SELECT id, rol, metin FROM sohbet WHERE oturum=? AND id>? ORDER BY id", oturum, son)
    su = V.bir("SELECT MAX(id) m, MAX(t) t FROM sohbet WHERE oturum=? AND rol='user'", oturum)
    bekliyor = bool(su["m"]) and su["m"] > s["cevaplanan"]
    return {"oturum": oturum, "lila_burada": True, "mesajlar": [dict(m) for m in mesajlar],
            "yaziyor": bekliyor and not s["kapali"],
            "gecikti": bekliyor and time.time() - (su["t"] or 0) > 120,
            "kapali": bool(s["kapali"]), "link": LILA_LINK,
            "telegram": "%s?start=%s" % (TG_BOT, s["telegram"]) if s["telegram"] else None}


def basla(veri):
    if veri.get("onam") is not True:
        return None
    acik = V.bir("SELECT COUNT(*) n FROM sohbetler s WHERE kapali=0 AND "
                 "(SELECT MAX(id) FROM sohbet m WHERE m.oturum=s.oturum AND m.rol='user') > s.cevaplanan")["n"]
    if not kopru_canli() or acik >= SOHBET_AYNI_ANDA:
        return {"lila_burada": False, "link": LILA_LINK}
    oturum = secrets.token_hex(12)
    V.yap("INSERT INTO sohbetler(oturum, baslangic) VALUES(?,?)", oturum, simdi())
    V.yap("INSERT INTO sohbet(oturum,rol,metin,zaman,t) VALUES(?,?,?,?,?)",
          oturum, "assistant", random.choice(ACILIS), simdi(), time.time())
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
    """Cevap bekleyen sohbetleri verir ve 'alındı' diye işaretler."""
    simdi_t = time.time()
    isler = []
    with KILIT:
        for x in V.hepsi("SELECT s.oturum, s.alindi, s.cevaplanan, s.telegram, MAX(m.id) son, MAX(m.t) t FROM sohbetler s "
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
                          "kullanici_mesaji": sum(1 for g in gecmis if g["rol"] == "user"),
                          "telegram": x["telegram"]})
        # Kişi sayfada ama bir süredir yazmıyor: Lila bir kez kendisi yazsın
        for x in V.hepsi(
                "SELECT s.oturum, s.cevaplanan FROM sohbetler s WHERE s.kapali=0 AND s.durtme=0 AND s.telegram IS NULL "
                "AND s.son_bakis > ? AND (s.alindi=0 OR s.alindi < ?) "
                "AND EXISTS(SELECT 1 FROM sohbet m WHERE m.oturum=s.oturum AND m.rol='user') "
                "AND (SELECT rol FROM sohbet m WHERE m.oturum=s.oturum ORDER BY id DESC LIMIT 1)='assistant' "
                "AND (SELECT MAX(t) FROM sohbet m WHERE m.oturum=s.oturum) < ?",
                simdi_t - 15, simdi_t - ALINDI_SN, simdi_t - DURTME_SN):
            V.yap("UPDATE sohbetler SET alindi=?, durtme=1 WHERE oturum=?", simdi_t, x["oturum"])
            gecmis = V.hepsi("SELECT rol, metin, zaman, t FROM sohbet WHERE oturum=? ORDER BY id", x["oturum"])
            isler.append({"oturum": x["oturum"], "son_id": x["cevaplanan"], "gecmis": [dict(g) for g in gecmis],
                          "kullanici_mesaji": sum(1 for g in gecmis if g["rol"] == "user"),
                          "telegram": None, "tur": "durtme"})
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
    if not V.bir("SELECT 1 FROM sohbetler WHERE oturum=?", oturum):
        return None
    for m in (veri.get("metinler") or [])[:3]:
        m = str(m or "").strip()[:800]
        if m:
            V.yap("INSERT INTO sohbet(oturum,rol,metin,zaman,t) VALUES(?,?,?,?,?)",
                  oturum, "assistant", m, simdi(), time.time())
    tg = veri.get("telegram")
    tg = tg if tg and re.fullmatch(r"[A-Za-z0-9_-]{1,60}", str(tg)) else None
    n = V.bir("SELECT COUNT(*) n FROM sohbet WHERE oturum=? AND rol='user'", oturum)["n"]
    V.yap("UPDATE sohbetler SET cevaplanan=MAX(cevaplanan, ?), alindi=0 WHERE oturum=?",
          int(veri.get("son_id") or 0), oturum)
    if tg:                                   # Lila Telegram'ı önerdi; sohbet biraz daha açık kalır
        V.yap("UPDATE sohbetler SET telegram=?, davet_n=? WHERE oturum=? AND telegram IS NULL", tg, n, oturum)
    s = V.bir("SELECT telegram, davet_n FROM sohbetler WHERE oturum=?", oturum)
    if s["telegram"] and n - s["davet_n"] >= DAVET_SONRASI:
        V.yap("UPDATE sohbetler SET kapali=1 WHERE oturum=?", oturum)
    return {"tamam": True}


# ------------------------------ yönetim ------------------------------
CSS = """body{font-family:-apple-system,system-ui,sans-serif;max-width:900px;margin:20px auto;padding:0 16px;color:#222;background:#faf9f7}
h1{font-size:22px}h2{font-size:17px;margin-top:28px}table{border-collapse:collapse;width:100%;background:#fff;margin-bottom:14px}
td{border-bottom:1px solid #eee;padding:6px 8px;font-size:14px;vertical-align:top}
.k{display:inline-block;background:#fff;padding:10px 14px;border-radius:8px;margin:0 8px 8px 0;box-shadow:0 1px 2px #0001}
.k b{font-size:22px;display:block}.gri{color:#888;font-size:13px}.lila{color:#6d4fc0;font-weight:600;width:50px}
.kisi{color:#2e8b57;font-weight:600;width:50px}"""


def e(x):
    return html.escape("" if x is None else str(x))


def yonetim_sayfasi():
    a = e(ANAHTAR)
    toplam = V.bir("SELECT COUNT(*) n FROM sohbetler")["n"]
    yazan = V.bir("SELECT COUNT(DISTINCT oturum) n FROM sohbet WHERE rol='user'")["n"]
    tg = V.bir("SELECT COUNT(*) n FROM sohbetler WHERE telegram IS NOT NULL")["n"]
    bugun = V.bir("SELECT COUNT(*) n FROM sohbetler WHERE baslangic>=?", simdi()[:10])["n"]
    h = "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>" \
        "<title>Lila · Yönetim</title><style>%s</style><h1>Lila · Yönetim</h1>" % CSS
    h += "".join("<span class=k><b>%s</b>%s</span>" % (e(v), e(t)) for v, t in [
        ("bağlı ✅" if kopru_canli() else "bağlı değil ❌", "Mac (Lila)"), (toplam, "beğenip sohbet açan"),
        (yazan, "en az bir mesaj yazan"), (tg, "Telegram'a çağrılan"), (bugun, "bugün")])
    h += "<p><a href='/yonetim/veri?anahtar=%s'>Tüm sohbetleri indir (JSONL)</a></p>" % a
    h += "<h2>Son sohbetler</h2>"
    for so in V.hepsi("SELECT * FROM sohbetler WHERE EXISTS(SELECT 1 FROM sohbet m WHERE m.oturum=sohbetler.oturum "
                      "AND m.rol='user') ORDER BY baslangic DESC LIMIT 30"):
        h += "<p class=gri>%s%s</p><table>" % (e(so["baslangic"]), " · Telegram'a çağrıldı" if so["telegram"] else "")
        for m in V.hepsi("SELECT rol, metin FROM sohbet WHERE oturum=? ORDER BY id", so["oturum"]):
            lila = m["rol"] == "assistant"
            h += "<tr><td class=%s>%s</td><td>%s</td></tr>" % ("lila" if lila else "kisi", "Lila" if lila else "Kişi",
                                                              e(m["metin"]))
        h += "</table>"
    return h


def veri_cikti():
    satir = []
    for so in V.hepsi("SELECT * FROM sohbetler ORDER BY baslangic"):
        mesajlar = [{"role": m["rol"], "content": m["metin"]} for m in V.hepsi(
            "SELECT rol, metin FROM sohbet WHERE oturum=? ORDER BY id", so["oturum"])]
        if any(m["role"] == "user" for m in mesajlar):
            satir.append({"baslangic": so["baslangic"], "telegram_daveti": bool(so["telegram"]), "mesajlar": mesajlar})
    return "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in satir).encode("utf-8")


# ------------------------------- sunucu ------------------------------
TURLER = {".html": "text/html; charset=utf-8", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
          ".webp": "image/webp", ".svg": "image/svg+xml", ".ico": "image/x-icon"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass                                     # IP adresi dahil hiçbir şey kaydedilmez

    def gonder(self, govde, tur="text/html; charset=utf-8", kod=200, ek=None):
        if isinstance(govde, str):
            govde = govde.encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(govde)))
        for k, v in (ek or {"Cache-Control": "no-store"}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(govde)

    def json(self, obj, kod=200):
        self.gonder(json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8", kod)

    def dosya(self, ad):
        yol = os.path.join(STATIK, ad)
        if not os.path.isfile(yol):
            return self.gonder("Bulunamadı", "text/plain; charset=utf-8", 404)
        with open(yol, "rb") as f:
            uzanti = os.path.splitext(ad)[1].lower()
            ek = {"Cache-Control": "no-store"} if uzanti == ".html" else {"Cache-Control": "public, max-age=3600"}
            self.gonder(f.read(), TURLER.get(uzanti, "application/octet-stream"), ek=ek)

    def yetkili(self, q):
        return bool(ANAHTAR) and q.get("anahtar") == ANAHTAR

    def kopru_yetkili(self):
        return bool(KOPRU_ANAHTARI) and secrets.compare_digest(self.headers.get("X-Anahtar", ""), KOPRU_ANAHTARI)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):
            return self.dosya("index.html")
        if re.fullmatch(r"/[A-Za-z0-9_-]+\.(jpg|jpeg|png|webp|svg|ico)", u.path):
            return self.dosya(u.path[1:])
        if u.path == "/api/durum":
            return self.json(durum())
        if u.path == "/api/sohbet":
            V.yap("UPDATE sohbetler SET son_bakis=? WHERE oturum=?", time.time(), q.get("oturum"))
            r = sohbet_ozet(q.get("oturum"), int(q.get("son") or 0))
            return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
        if u.path == "/kopru/bekleyen":
            if not self.kopru_yetkili():
                return self.json({"hata": "yetkisiz"}, 403)
            return self.json(kopru_bekle(float(q.get("bekle") or 25)))
        if u.path == "/yonetim" and self.yetkili(q):
            return self.gonder(yonetim_sayfasi())
        if u.path == "/yonetim/veri" and self.yetkili(q):
            return self.gonder(veri_cikti(), "application/x-ndjson; charset=utf-8", ek={
                "Content-Disposition": "attachment; filename=lila-sohbetler-%s.jsonl" % datetime.now(TR).strftime("%Y-%m-%d")})
        if u.path == "/saglik":
            return self.gonder("tamam", "text/plain")
        self.gonder("Bulunamadı", "text/plain; charset=utf-8", 404)

    def do_POST(self):
        u = urlparse(self.path)
        n = min(int(self.headers.get("Content-Length", 0)), 100000)
        ham = self.rfile.read(n).decode("utf-8", "replace")
        try:
            veri = json.loads(ham or "{}")
            if u.path == "/api/basla":
                r = basla(veri)
                return self.json(r) if r else self.json({"hata": "onam gerekli"}, 400)
            if u.path == "/api/sohbet":
                r = sohbet_yaz(veri)
                return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
            if u.path == "/kopru/cevap":
                if not self.kopru_yetkili():
                    return self.json({"hata": "yetkisiz"}, 403)
                r = kopru_cevap(veri)
                return self.json(r) if r else self.json({"hata": "geçersiz"}, 400)
        except Exception as ex:
            return self.json({"hata": str(ex)[:200]}, 400)
        self.gonder("Bulunamadı", "text/plain; charset=utf-8", 404)


def main():
    global V
    if not ANAHTAR:
        print("UYARI: YONETIM_ANAHTARI ayarlanmadı; yönetim sayfası ve Mac bağlantısı kapalı.")
    V = Veri()
    print("Lila sitesi hazır: http://0.0.0.0:%d" % PORT, flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()


if __name__ == "__main__":
    main()
