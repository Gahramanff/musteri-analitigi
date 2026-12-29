import numpy as np
import pandas as pd
import terk_modeli as tm


def veri():
    rows = []
    for mus, tarihler in {1: ["2010-01-10", "2010-03-10", "2010-05-10", "2010-07-10"], 2: ["2010-02-01", "2010-08-01"],
                          3: ["2009-01-01"]}.items():
        for i, t in enumerate(tarihler):
            rows.append({"Invoice": f"{mus}{i}", "StockCode": "A", "Quantity": 2, "InvoiceDate": pd.Timestamp(t), "Price": 5.0,
                         "CustomerID": mus, "TotalPrice": 10.0})
    df = pd.DataFrame(rows)
    inv = df.groupby(["CustomerID", "Invoice"]).agg(tarih=("InvoiceDate", "min"), tutar=("TotalPrice", "sum")).reset_index()
    iade = pd.DataFrame(columns=["CustomerID", "Invoice", "tarih"])
    return df, inv, iade


def test_oznitelikler_yalnizca_gecmisten():
    tm._ONBELLEK.clear()
    df, inv, iade = veri()
    f = tm._ozellik_uret(df, inv, iade, "2010-06-01", 90).set_index("CustomerID")
    assert f.loc[1, "siklik"] == 3 and f.loc[1, "parasal"] == 30.0       # 10 Temmuz alışverişi sayılmaz
    assert f.loc[1, "yenilik"] == (pd.Timestamp("2010-06-01") - pd.Timestamp("2010-05-10")).days


def test_etiket_90_gun():
    df, inv, iade = veri()
    f = tm._ozellik_uret(df, inv, iade, "2010-06-01", 90).set_index("CustomerID")
    assert f.loc[1, "terk"] == 0        # 10 Temmuz'da geri geldi
    assert f.loc[2, "terk"] == 0        # 1 Ağustos'ta geri geldi
    g = tm._ozellik_uret(df, inv, iade, "2010-06-01", 30).set_index("CustomerID")
    assert g.loc[2, "terk"] == 1        # 30 günlük pencerede gelmedi


def test_aktif_olmayan_musteri_kitlede_yok():
    df, inv, iade = veri()
    f = tm._ozellik_uret(df, inv, iade, "2010-06-01", 90)
    assert 3 not in set(f["CustomerID"])   # bir yıldan uzun süredir gelmiyor


def test_kesit_listesi_etiket_penceresi_veride():
    df, _, _ = veri()
    son = df["InvoiceDate"].max().normalize()
    for k in tm.kesit_listesi(df, 30, baslangic="2010-02-01"):
        assert k + pd.Timedelta(days=30) <= son + pd.Timedelta(days=1)


def test_aksiyon_kurallari():
    d = pd.DataFrame({"risk": [0.9, 0.9, 0.5, 0.1, 0.1], "deger": [1000.0, 10.0, 1000.0, 1000.0, 10.0]})
    d = pd.concat([d] + [pd.DataFrame({"risk": [0.5], "deger": [100.0]})] * 5, ignore_index=True)
    aks, risk_d, deg_d, q80, q50 = tm.aksiyon_ata(d)
    assert aks[0] == "Kişisel arama + özel teklif"
    assert aks[1] == "Otomatik e-posta (düşük maliyet)"
    assert aks[2] == "Hesap yöneticisi takibi"
    assert aks[3] == "Sadakat / VIP programı"
    assert risk_d[0] == "Yüksek" and risk_d[2] == "Orta" and risk_d[3] == "Düşük"


def test_segment_adlari_dort_farkli():
    d = pd.DataFrame({"yenilik": [10, 12, 30, 35, 100, 110, 300, 320], "siklik": [20, 22, 4, 5, 3, 3, 1, 1],
                      "parasal": [9e3, 8e3, 900, 950, 700, 600, 100, 90]})
    ad = tm.segment_adlari(d, np.array([0, 0, 1, 1, 2, 2, 3, 3]))
    assert len(set(ad.values())) == 4 and ad[0] == "Şampiyonlar" and ad[3] == "Kaybedilmiş müşteriler"


def test_olc_metrikleri():
    y = pd.Series([0, 0, 1, 1]); p = np.array([0.1, 0.4, 0.6, 0.9])
    m = tm.olc(y, p)
    assert m["ROC-AUC"] == 1.0 and m["F1"] == 1.0 and m["TP"] == 2
