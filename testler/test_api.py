import json, os
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
import api

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
c = TestClient(api.app)


@pytest.mark.parametrize("yol", ["/api/saglik", "/api/ozet", "/api/segmentler", "/api/aksiyonlar", "/api/oncelik-listesi?limit=5",
                                 "/api/musteriler/15749", "/api/simulasyon", "/api/model", "/"])
def test_uc_noktalar_calisir(yol):
    assert c.get(yol).status_code == 200


def test_oncelik_listesi_sirali_ve_filtreli():
    r = c.get("/api/oncelik-listesi?limit=50").json()["satirlar"]
    kayip = [x["beklenen_kayip"] for x in r]
    assert kayip == sorted(kayip, reverse=True)
    r = c.get("/api/oncelik-listesi", params={"segment": "Şampiyonlar", "limit": 20}).json()["satirlar"]
    assert r and all(x["segment"] == "Şampiyonlar" for x in r)


def test_ozet_tutarli():
    o = c.get("/api/ozet").json(); n = c.get("/api/oncelik-listesi?limit=1").json()["toplam"]
    assert o["aktif_musteri"] == n and 0 < o["ortalama_risk"] < 1


@pytest.mark.parametrize("yol,kod", [("/api/musteriler/99999", 404), ("/api/oncelik-listesi?ara=abc", 422),
                                     ("/api/oncelik-listesi?limit=0", 422), ("/api/simulasyon?maliyet=0", 422),
                                     ("/api/simulasyon?basari=2", 422), ("/api/yok", 404)])
def test_hatali_istekler(yol, kod):
    assert c.get(yol).status_code == kod


def test_tahmin_hatalari():
    assert c.post("/api/tahmin", json={}).status_code == 422
    assert c.post("/api/tahmin", json={"customer_id": 1}).status_code == 404
    assert c.post("/api/tahmin", json={"customer_id": 15749, "ek_gun": 9999}).status_code == 422


@pytest.mark.parametrize("yol", ["/..%2F..%2Fapi.py", "/%2e%2e%2f%2e%2e%2fmusteri_analitigi.db"])
def test_dizin_disina_cikilamaz(yol):
    r = c.get(yol)
    assert r.status_code == 404


def test_sql_enjeksiyonu_etkisiz():
    r = c.get("/api/oncelik-listesi", params={"segment": "' OR 1=1 --"}).json()
    assert r["toplam"] == 0


def test_senaryo_riski_azalmaz():
    p = [c.post("/api/tahmin", json={"customer_id": 15749, "ek_gun": g}).json()["terk_olasiligi"] for g in (0, 30, 90, 180)]
    assert all(a <= b + 1e-12 for a, b in zip(p, p[1:]))


def test_api_ve_analiz_hatti_ayni_olasilik():
    m = api.model(); oz = pd.read_csv(os.path.join(KOK, "cikti_terk", "guncel_ozellikler.csv"))
    ol = pd.read_csv(os.path.join(KOK, "cikti_terk", "oncelik_listesi.csv"))
    p = m["model"].predict_proba(oz[m["ozellikler"]])[:, 1]
    t = oz[["CustomerID"]].assign(p=p).merge(ol[["CustomerID", "risk"]], on="CustomerID")
    assert len(t) == len(ol) and (t["p"] - t["risk"]).abs().max() < 1e-4


def test_simulasyon_butceyle_artar():
    a = c.get("/api/simulasyon?butce=5000").json(); b = c.get("/api/simulasyon?butce=20000").json()
    assert b["ulasilan_musteri"] > a["ulasilan_musteri"] and b["kurtarilan_ciro"] > a["kurtarilan_ciro"]
    assert a["getiri_maliyet"] >= b["getiri_maliyet"]
