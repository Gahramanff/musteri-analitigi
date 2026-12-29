# -*- coding: utf-8 -*-
"""Müşteri analitiği API servisi (FastAPI).
Çalıştırma:  uvicorn api:app --port 8000      →  panel: http://127.0.0.1:8000   belgeler: http://127.0.0.1:8000/docs"""
import json, os
from typing import Optional, Dict

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select, func, text

from veritabani import engine, musteri, musteri_ozellik, musteri_aylik, rfm_segment, model_metrik, ayar, OZELLIKLER, KOK

app = FastAPI(title="Müşteri Analitiği API", version="1.0",
              description="RFM segmentasyonu, terk tahmini ve karar destek katmanı. BSM 401 – Elmir Gahramanov")
# Panel API ile aynı adresten sunulur; yalnızca geliştirme sunucusuna (Vite, 5173) izin verilir
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"], allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

MODEL_JSON = os.path.join(KOK, "cikti_terk", "terk_modeli.json")      # sürümden bağımsız (tercih edilir)
MODEL_YOLU = os.path.join(KOK, "cikti_terk", "terk_modeli.joblib")
_model = None


class JsonLojistik:
    """terk_modeli.json'daki standartlaştırma + lojistik regresyon katsayılarıyla tahmin (scikit-learn sürümüne bağlı değil)."""
    def __init__(self, d):
        self.mu, self.sd, self.w, self.b = (np.array(d["ortalama"]), np.array(d["olcek"]), np.array(d["katsayi"]), d["sabit"])

    def predict_proba(self, X):
        z = ((np.asarray(X, dtype=float) - self.mu) / self.sd) @ self.w + self.b
        p = 1 / (1 + np.exp(-z))
        return np.column_stack([1 - p, p])


def model():
    global _model
    if _model is None:
        if os.path.exists(MODEL_JSON):
            d = json.load(open(MODEL_JSON, encoding="utf-8"))
            _model = {"model": JsonLojistik(d), "ozellikler": d["ozellikler"], "model_adi": d["model_adi"]}
        elif os.path.exists(MODEL_YOLU):
            _model = joblib.load(MODEL_YOLU)
        else:
            raise HTTPException(503, "Model dosyası bulunamadı: önce terk_modeli.py çalıştırılmalı")
    return _model


def ayarlar():
    with engine.connect() as c:
        return {r.anahtar: json.loads(r.deger) for r in c.execute(select(ayar))}


def satirlar(sonuc):
    return [dict(r._mapping) for r in sonuc]


def risk_duzeyi(p, a):
    return "Yüksek" if p >= a["risk_yuksek"] else ("Orta" if p >= a["risk_orta"] else "Düşük")


@app.get("/api/saglik", tags=["sistem"])
def saglik():
    with engine.connect() as c:
        n = c.execute(select(func.count()).select_from(musteri)).scalar()
    return {"durum": "çalışıyor", "veritabani": engine.dialect.name, "aktif_musteri": n}


@app.get("/api/ozet", tags=["panel"], summary="Özet göstergeler")
def ozet():
    a = ayarlar()
    with engine.connect() as c:
        r = c.execute(select(func.count(), func.sum(musteri.c.deger), func.sum(musteri.c.beklenen_kayip),
                             func.avg(musteri.c.risk))).one()
        yuksek = c.execute(select(func.count()).where(musteri.c.risk >= a["risk_yuksek"])).scalar()
        rfm_n = c.execute(select(func.count()).select_from(rfm_segment)).scalar()
    return {"puanlama_tarihi": a["puanlama_tarihi"], "model": a["model_adi"], "aktif_musteri": r[0], "rfm_musteri": rfm_n,
            "toplam_yillik_deger": r[1], "toplam_beklenen_kayip": r[2], "ortalama_risk": r[3], "yuksek_riskli": yuksek,
            "temas_maliyeti": a["temas_maliyeti"], "basari_orani": a["basari_orani"]}


@app.get("/api/segmentler", tags=["panel"], summary="Segment büyüklükleri, ciro payları ve ortalama risk")
def segmentler():
    with engine.connect() as c:
        rfm = satirlar(c.execute(select(rfm_segment.c.segment, func.count().label("musteri"), func.sum(rfm_segment.c.monetary).label("ciro"),
                                        func.avg(rfm_segment.c.recency).label("ort_recency"), func.avg(rfm_segment.c.frequency).label("ort_frequency"),
                                        func.avg(rfm_segment.c.monetary).label("ort_monetary")).group_by(rfm_segment.c.segment)))
        risk = satirlar(c.execute(select(musteri.c.segment, func.count().label("aktif_musteri"), func.avg(musteri.c.risk).label("ort_risk"),
                                         func.sum(musteri.c.beklenen_kayip).label("beklenen_kayip"), func.sum(musteri.c.deger).label("yillik_deger"))
                                  .group_by(musteri.c.segment)))
    tm = sum(s["musteri"] for s in rfm); tc = sum(s["ciro"] for s in rfm)
    rmap = {r["segment"]: r for r in risk}
    for s in rfm:
        s["musteri_payi"] = s["musteri"] / tm * 100; s["ciro_payi"] = s["ciro"] / tc * 100
        s.update({k: v for k, v in rmap.get(s["segment"], {}).items() if k != "segment"})
    return sorted(rfm, key=lambda s: -s["ciro"])


@app.get("/api/aksiyonlar", tags=["panel"], summary="Aksiyon gruplarının özeti")
def aksiyonlar():
    with engine.connect() as c:
        return satirlar(c.execute(select(musteri.c.aksiyon, func.count().label("musteri"), func.avg(musteri.c.risk).label("ort_risk"),
                                         func.sum(musteri.c.deger).label("yillik_deger"), func.sum(musteri.c.beklenen_kayip).label("beklenen_kayip"))
                                  .group_by(musteri.c.aksiyon).order_by(func.sum(musteri.c.beklenen_kayip).desc())))


@app.get("/api/oncelik-listesi", tags=["panel"], summary="Beklenen kayba göre sıralı müşteri listesi")
def oncelik_listesi(limit: int = Query(50, ge=1, le=1000), offset: int = Query(0, ge=0), segment: Optional[str] = None,
                    aksiyon: Optional[str] = None, risk_duzeyi: Optional[str] = None, ara: Optional[int] = None):
    q = select(musteri); n = select(func.count()).select_from(musteri)
    for kosul in [musteri.c.segment == segment if segment else None, musteri.c.aksiyon == aksiyon if aksiyon else None,
                  musteri.c.risk_duzeyi == risk_duzeyi if risk_duzeyi else None, musteri.c.customer_id == ara if ara else None]:
        if kosul is not None:
            q = q.where(kosul); n = n.where(kosul)
    with engine.connect() as c:
        toplam = c.execute(n).scalar()
        rows = satirlar(c.execute(q.order_by(musteri.c.oncelik_sirasi).limit(limit).offset(offset)))
    return {"toplam": toplam, "satirlar": rows}


@app.get("/api/musteriler/{customer_id}", tags=["panel"], summary="Müşteri ayrıntısı: RFM, segment, risk, aylık harcama")
def musteri_detay(customer_id: int):
    with engine.connect() as c:
        m = c.execute(select(musteri).where(musteri.c.customer_id == customer_id)).first()
        r = c.execute(select(rfm_segment).where(rfm_segment.c.customer_id == customer_id)).first()
        if m is None and r is None:
            raise HTTPException(404, "Müşteri bulunamadı")
        o = c.execute(select(musteri_ozellik).where(musteri_ozellik.c.customer_id == customer_id)).first()
        ay = satirlar(c.execute(select(musteri_aylik.c.ay, musteri_aylik.c.harcama, musteri_aylik.c.fatura)
                                .where(musteri_aylik.c.customer_id == customer_id).order_by(musteri_aylik.c.ay)))
    return {"musteri": dict(m._mapping) if m else None, "rfm": dict(r._mapping) if r else None,
            "ozellikler": dict(o._mapping) if o else None, "aylik": ay,
            "not": None if m else "Bu müşteri son 12 ayda alışveriş yapmadığı için terk modelinin kitlesinde değil."}


@app.get("/api/simulasyon", tags=["karar"], summary="Bütçe simülasyonu")
def simulasyon(butce: float = Query(10000, ge=0), maliyet: float = Query(20, gt=0), basari: float = Query(0.20, ge=0, le=1)):
    with engine.connect() as c:
        df = pd.DataFrame(satirlar(c.execute(select(musteri.c.beklenen_kayip, musteri.c.risk, musteri.c.aksiyon)
                                             .order_by(musteri.c.oncelik_sirasi))))
    n_max = len(df); k = int(min(butce // maliyet, n_max))
    kum = np.concatenate([[0], df["beklenen_kayip"].cumsum().values])
    ulas = df.head(k)
    egri = [{"musteri": int(i), "net": float(basari * kum[i] - maliyet * i), "kurtarilan": float(basari * kum[i])}
            for i in np.unique(np.linspace(0, n_max, 80).astype(int))]
    net = basari * kum - maliyet * np.arange(n_max + 1); en_iyi = int(np.argmax(net))
    return {"ulasilan_musteri": k, "harcanan": k * maliyet, "beklenen_terk_eden": float(ulas["risk"].sum()),
            "yakalanan_beklenen_kayip": float(kum[k]), "kayip_payi": float(kum[k] / kum[-1] * 100) if kum[-1] else 0,
            "kurtarilan_ciro": float(basari * kum[k]), "net_kazanc": float(basari * kum[k] - k * maliyet),
            "getiri_maliyet": float(basari * kum[k] / (k * maliyet)) if k else None,
            "en_iyi_musteri_sayisi": en_iyi, "en_iyi_net": float(net[en_iyi]),
            "aksiyon_dagilimi": ulas.groupby("aksiyon").size().sort_values(ascending=False).to_dict(), "egri": egri}


class TahminIstegi(BaseModel):
    customer_id: Optional[int] = Field(None, description="Kayıtlı müşteri; öznitelikleri veritabanından alınır")
    ek_gun: int = Field(0, ge=0, le=365, description="Senaryo: müşteri bu kadar gün daha alışveriş yapmazsa")
    ozellikler: Optional[Dict[str, float]] = Field(None, description="Yeni müşteri için öznitelik değerleri (eksikler sıfır sayılır)")


@app.post("/api/tahmin", tags=["model"], summary="Terk olasılığı tahmini (senaryo destekli)")
def tahmin(istek: TahminIstegi):
    m = model(); a = ayarlar(); kol = m["ozellikler"]
    if istek.customer_id is not None:
        with engine.connect() as c:
            o = c.execute(select(musteri_ozellik).where(musteri_ozellik.c.customer_id == istek.customer_id)).first()
        if o is None:
            raise HTTPException(404, "Müşterinin öznitelikleri yok (aktif müşteri değil)")
        x = {k: float(dict(o._mapping)[k]) for k in kol}
    elif istek.ozellikler:
        x = {k: float(istek.ozellikler.get(k, 0)) for k in kol}
    else:
        raise HTTPException(422, "customer_id ya da ozellikler verilmelidir")
    if istek.ek_gun:
        g = istek.ek_gun
        x["yenilik"] += g; x["musteri_yasi"] += g
        if g >= 90:                       # son 90 günlük pencere boşalır, önceki pencereye kayar
            x["siklik_onceki90"] = x["siklik_son90"] if g < 180 else 0
            x["siklik_son90"] = 0; x["parasal_son90"] = 0
        x["trend_siklik"] = x["siklik_son90"] - x["siklik_onceki90"]
    p = float(m["model"].predict_proba(pd.DataFrame([x])[kol])[:, 1][0])
    return {"terk_olasiligi": p, "risk_duzeyi": risk_duzeyi(p, a), "kullanilan_ozellikler": x, "model": m["model_adi"]}


@app.get("/api/model", tags=["model"], summary="Model başarımı: karşılaştırma, kayan pencere, kalibrasyon, öznitelik önemi")
def model_bilgisi():
    with engine.connect() as c:
        rows = satirlar(c.execute(select(model_metrik)))
    out = {}
    for r in rows:
        out.setdefault(r["tablo"], []).append({"ad": r["satir"], **json.loads(r["veri"])})
    a = ayarlar(); out["segment_adlari"] = a.get("test_segment_adlari", {}); out["puanlama_tarihi"] = a["puanlama_tarihi"]; out["test_kesiti"] = a.get("test_kesiti"); out["model"] = a["model_adi"]
    return out


# ---- React paneli (derlenmiş dosyalar) ----
DIST = os.path.join(KOK, "panel", "dist")
if os.path.isdir(DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(DIST, "assets")), name="assets")

    @app.get("/{yol:path}", include_in_schema=False)
    def panel(yol: str):
        if yol.startswith("api/"):
            raise HTTPException(404, "Böyle bir API uç noktası yok")
        kok = os.path.realpath(DIST)
        f = os.path.realpath(os.path.join(kok, yol))
        if os.path.commonpath([kok, f]) != kok:          # dizin dışına çıkma (path traversal) girişimi
            raise HTTPException(404, "Bulunamadı")
        return FileResponse(f if yol and os.path.isfile(f) else os.path.join(kok, "index.html"))
