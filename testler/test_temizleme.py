import pandas as pd
from rfm_analiz import iptal_eslestir, temizle, rfm_hesapla, isimlendir


def satir(inv, kod, adet, tarih, fiyat, mus):
    return {"Invoice": inv, "StockCode": kod, "Quantity": adet, "InvoiceDate": pd.Timestamp(tarih), "Price": fiyat, "CustomerID": mus}


def ornek():
    return pd.DataFrame([
        satir("1001", "A", 10, "2011-01-01 10:00", 2.0, 1.0),
        satir("1002", "A", 10, "2011-01-05 10:00", 2.0, 1.0),     # iptal edilecek satın alma
        satir("C1003", "A", -10, "2011-01-05 10:12", 2.0, 1.0),  # iptal
        satir("1004", "K", 5, "2011-02-01 09:00", 3.0, 2.0),
        satir("1004", "K", 5, "2011-02-01 09:00", 3.0, 2.0),     # yinelenen satır
        satir("1005", "POST", 1, "2011-02-01 09:00", 18.0, 2.0), # ürün dışı kod
        satir("1006", "L", 3, "2011-02-02 09:00", 0.0, 2.0),     # sıfır fiyat
        satir("1007", "N", 2, "2011-02-03 09:00", 4.0, None),    # müşteri yok
    ])


def test_iptal_en_son_satin_almayla_eslesir():
    df = ornek()
    assert iptal_eslestir(df) == [1]


def test_iptal_sonraki_satin_almayla_eslesmez():
    df = pd.DataFrame([satir("C1", "A", -4, "2011-01-01", 1.0, 1.0), satir("2", "A", 4, "2011-01-02", 1.0, 1.0)])
    assert iptal_eslestir(df) == []


def test_temizle_tum_adimlar():
    temiz, log = temizle(ornek())
    assert list(temiz["Invoice"]) == ["1001", "1004"]
    elenen = dict(zip(log["Adım"], log["Elenen satır"]))
    assert elenen["Yinelenen satırlar"] == 1
    assert elenen["Müşteri numarası eksik kayıtlar"] == 1
    assert elenen["İptal faturaları (C ile başlayan)"] == 1
    assert elenen["İptal edilmiş siparişin satın alma satırı"] == 1
    assert elenen["Birim fiyatı sıfır/negatif satırlar"] == 1
    assert elenen["Ürün dışı kodlar (posta, banka ücreti vb.)"] == 1


def test_temizle_tutar_ve_tip():
    temiz, _ = temizle(ornek())
    assert temiz["CustomerID"].dtype.kind == "i"
    assert (temiz["TotalPrice"] == temiz["Quantity"] * temiz["Price"]).all()


def test_rfm_hesapla():
    temiz, _ = temizle(ornek())
    r = rfm_hesapla(temiz)
    assert r.loc[1, "Frequency"] == 1 and r.loc[1, "Monetary"] == 20.0
    assert r.loc[2, "Recency"] == 1 and r.loc[1, "Recency"] == 32


def test_isimlendir_dort_farkli_ad():
    prof = pd.DataFrame({"Musteri": [100, 100, 100, 100], "Recency": [20, 30, 40, 300],
                         "Frequency": [20, 4, 3, 1], "Monetary": [9000, 900, 800, 200]})
    ad = isimlendir(prof)
    assert sorted(ad.values()) == sorted(["Şampiyonlar", "Gelişen müşteriler", "Risk altındaki müşteriler", "Kaybedilmiş müşteriler"])
    assert ad[0] == "Şampiyonlar" and ad[3] == "Kaybedilmiş müşteriler" and ad[1] == "Gelişen müşteriler"
