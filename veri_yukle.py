# -*- coding: utf-8 -*-
"""Analiz çıktılarını (cikti/, cikti_terk/) veritabanına yükler.
Kullanım:  python veri_yukle.py   (rfm_analiz.py ve terk_modeli.py çalıştırıldıktan sonra)"""
import json, os, sys
import pandas as pd
from sqlalchemy import insert, delete
from veritabani import engine, meta, musteri, musteri_ozellik, musteri_aylik, rfm_segment, model_metrik, ayar, OZELLIKLER, KOK, DB_URL

RFM = os.path.join(KOK, "cikti")
TERK = os.path.join(KOK, "cikti_terk")


def oku(klasor, ad, **kw):
    yol = os.path.join(klasor, ad)
    if not os.path.exists(yol):
        sys.exit(f"Bulunamadı: {yol}\nÖnce rfm_analiz.py ve terk_modeli.py betiklerini çalıştırın (BENIOKU.txt).")
    return pd.read_csv(yol, encoding="utf-8-sig", **kw)


def kayitlar(df):
    return [{k: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)) for k, v in r.items()} for r in df.to_dict(orient="records")]


def main():
    ol = oku(TERK, "oncelik_listesi.csv").rename(columns={"CustomerID": "customer_id", "Segment": "segment"})
    ol = ol[["customer_id", "oncelik_sirasi", "segment", "yenilik", "siklik", "deger", "risk", "beklenen_kayip", "risk_duzeyi", "deger_duzeyi", "aksiyon"]]
    oz = oku(TERK, "guncel_ozellikler.csv").rename(columns={"CustomerID": "customer_id"})[["customer_id"] + OZELLIKLER + ["seg"]]
    ay = oku(TERK, "musteri_aylik.csv").rename(columns={"CustomerID": "customer_id"})
    rs = oku(RFM, "musteri_segmentleri.csv")
    rs = rs.rename(columns={"CustomerID": "customer_id", "Recency": "recency", "Frequency": "frequency", "Monetary": "monetary",
                            "Kume": "kume", "Segment": "segment"})
    if "customer_id" not in rs.columns:
        rs = rs.rename(columns={rs.columns[0]: "customer_id"})
    if "segment" not in rs.columns:          # eski çıktılarda ad sütunu farklı olabilir
        rs["segment"] = rs.get("Ad", rs["kume"].astype(str))
    rs = rs[["customer_id", "recency", "frequency", "monetary", "kume", "segment"]]
    sonuc = json.load(open(os.path.join(TERK, "terk_sonuclar.json"), encoding="utf-8"))

    metrik = []
    for ad, r in sonuc.get("model_karsilastirma", {}).items():
        metrik.append({"tablo": "karsilastirma", "satir": ad, "veri": json.dumps(r, ensure_ascii=False)})
    for r in sonuc.get("kayan_degerlendirme", []):
        metrik.append({"tablo": "kayan", "satir": r["Test kesiti"], "veri": json.dumps(r, ensure_ascii=False)})
    for r in sonuc.get("kalibrasyon", []):
        metrik.append({"tablo": "kalibrasyon", "satir": r["Model"], "veri": json.dumps(r, ensure_ascii=False)})
    for r in sonuc.get("duyarlilik_ufuk", []):
        metrik.append({"tablo": "ufuk", "satir": f'{r["Ufuk (gün)"]} {r["Model"]}', "veri": json.dumps(r, ensure_ascii=False)})
    for r in sonuc.get("ozellik_onemi", [])[:10]:
        metrik.append({"tablo": "onem", "satir": r["Öznitelik"], "veri": json.dumps(r, ensure_ascii=False)})
    k = sonuc.get("karar", {})
    ayarlar = {"puanlama_tarihi": k.get("guncel_puanlama_tarihi"), "model_adi": sonuc.get("secilen_model_adi", "Lojistik regresyon"),
               "temas_maliyeti": k.get("temas_maliyeti"), "basari_orani": k.get("basari_orani"),
               "risk_yuksek": 0.70, "risk_orta": 0.40, "deger_q80": k.get("deger_esik_yuksek_q80"), "deger_q50": k.get("deger_esik_dusuk_q50"),
               "test_kesiti": sonuc.get("duzenek", {}).get("test_kesiti"), "test_segment_adlari": sonuc.get("segment_adlari", {})}

    meta.drop_all(engine); meta.create_all(engine)
    with engine.begin() as c:
        for tablo, df in ((musteri, ol), (musteri_ozellik, oz), (musteri_aylik, ay), (rfm_segment, rs)):
            rows = kayitlar(df)
            for i in range(0, len(rows), 5000):
                c.execute(insert(tablo), rows[i:i + 5000])
        c.execute(insert(model_metrik), metrik)
        c.execute(insert(ayar), [{"anahtar": a, "deger": json.dumps(v)} for a, v in ayarlar.items()])
    print(f"Veritabanı hazır ({DB_URL.split('@')[-1]}): {len(ol)} aktif müşteri, {len(rs)} RFM müşterisi, {len(ay)} aylık kayıt.")


if __name__ == "__main__":
    main()
