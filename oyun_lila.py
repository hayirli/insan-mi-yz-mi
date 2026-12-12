#!/usr/bin/env python3
"""Mac'te çalışır: Lila'ya oyunun 20 sorusunu sorar, cevapları oyunun yönetim sayfasına
yapıştırılacak biçimde hazırlar ve panoya kopyalar.

Çalıştırma:  python3 ~/AI/lila/oyun_lila.py
"""
import json, os, re, subprocess, urllib.request

URL = os.environ.get("LILA_URL", "http://127.0.0.1:8000") + "/v1/chat/completions"
TEKRAR = 3     # her soru için kaç farklı cevap
SISTEM = "Sen Lila. 24, illüstratör, Kadıköy. Yeni tanıştığın biriyle konuşuyorsun. Aksam 21:00."
SORULAR = [
    "Bugün ne yaptın?", "Kahve mi çay mı?", "Hafta sonu planın ne?", "En sevdiğin yemek ne?",
    "En son hangi diziyi ya da filmi izledin?", "Sabah insanı mısın, gece mi?", "Şu an canın ne istiyor?",
    "Seni en son ne güldürdü?", "Yağmurlu havayı sever misin?", "Bir süper gücün olsa ne olurdu?",
    "Çocukken ne olmak isterdin?", "En sevdiğin şarkı ne?", "Pazartesi sendromu yaşar mısın?",
    "Kedi mi köpek mi?", "Tatil için deniz mi dağ mı?", "Bugün seni en çok ne yordu?",
    "Biri sana \"naber\" yazsa ne cevap verirsin?", "Kendine en son ne aldın?",
    "Telefonunda en çok hangi uygulamayı kullanıyorsun?", "Şu an ne yapıyorsun?",
]
# Kendini ele veren ya da model adı geçen cevaplar atlanır
ELE_VEREN = re.compile(r"\blila\b|qwen|gpt|yapay zek|asistan|dil model|```", re.I)


def sor(soru):
    govde = {"model": "lila", "messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": soru}],
             "temperature": 0.8, "top_p": 0.9, "repetition_penalty": 1.15, "max_tokens": 80,
             "chat_template_kwargs": {"enable_thinking": False}}
    istek = urllib.request.Request(URL, data=json.dumps(govde).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(istek, timeout=120) as y:
        metin = json.load(y)["choices"][0]["message"]["content"] or ""
    metin = re.sub(r"<think>.*?</think>", "", metin, flags=re.S).strip()
    return re.sub(r"\s*\n\s*", " ", metin)


def main():
    cikti, atlanan = [], 0
    for i, soru in enumerate(SORULAR, 1):
        gorulen = set()
        for _ in range(TEKRAR):
            try:
                c = sor(soru)
            except Exception as e:
                print("❌ Lila'ya ulaşılamadı:", e)
                return
            if not c or ELE_VEREN.search(c) or c in gorulen or len(c) > 300:
                atlanan += 1
                continue
            gorulen.add(c)
            cikti.append({"soru_id": i, "metin": c})
            print("%2d. %s\n    💜 %s" % (i, soru, c))
    metin = json.dumps(cikti, ensure_ascii=False)
    dosya = os.path.expanduser("~/AI/lila/oyun_lila_cevaplari.json")
    with open(dosya, "w", encoding="utf-8") as f:
        f.write(metin)
    try:
        subprocess.run(["pbcopy"], input=metin.encode("utf-8"), check=True)
        pano = " ve panoya kopyalandı"
    except Exception:
        pano = ""
    print("\n%d cevap hazır (%d tanesi ele verdiği için atlandı)%s." % (len(cikti), atlanan, pano))
    print("Dosya: %s" % dosya)
    print("Şimdi oyunun yönetim sayfasında 'Lila cevaplarını ekle' kutusuna yapıştır (Cmd+V).")


if __name__ == "__main__":
    main()
