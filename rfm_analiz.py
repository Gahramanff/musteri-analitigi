# -*- coding: utf-8 -*-
"""
BSM 401 - Veri Odaklı Müşteri Analitiği Tasarımı

Kullanım:
    pip install pandas numpy scikit-learn matplotlib openpyxl
    python rfm_analiz.py --input online_retail_II.xlsx --out cikti --k 4          
    # küme sayısını önerir    # seçilen k ile segmentler

Çıktılar (--out klasörü):
    01_temizleme_ozeti.csv     Her temizleme adımında elenen satır sayısı
    02_veri_ozeti.csv          Temizlenmiş verinin genel özeti
    03_rfm_istatistik.csv      Ham ve log-dönüşümlü RFM istatistikleri (çarpıklık dahil)
    04_kume_secimi.csv         k = 2..8 için inertia, silhouette, Davies-Bouldin, Calinski-Harabasz
    05_segment_profili.csv     Seçilen k için segment profilleri (yalnızca --k verilince)
    06_kural_tabanli.csv       Kuantil tabanlı RFM skoru ile karşılaştırma (yalnızca --k verilince)
    musteri_segmentleri.csv    Müşteri bazında R, F, M ve segment
    sonuclar.json              Tüm temel sayılar 
    fig_*.png                  Grafikler
"""
import argparse, json, os, sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import (silhouette_score, davies_bouldin_score,
                             calinski_harabasz_score, adjusted_rand_score)

SEED = 42
RES = {}

# ---------- grafik biçimi ----------
for f in fm.findSystemFonts():
    if "LiberationSerif" in f or "Times" in f:
        fm.fontManager.addfont(f)
plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Liberation Serif", "Times New Roman", "DejaVu Serif"],
    "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#D9D9D9", "grid.linewidth": 0.5, "figure.dpi": 100,
})
PAL = ["#404040", "#7F7F7F", "#A6A6A6", "#1F4E79", "#9C5B1B", "#3B7A57", "#8B3A62", "#BFBFBF"]


def kaydet(fig, out, ad):
    fig.tight_layout()
    fig.savefig(os.path.join(out, ad), dpi=300, facecolor="white")
    plt.close(fig)


# ---------- 1. veri okuma ----------
def oku(yol):
    if yol.lower().endswith((".xlsx", ".xls")):
        sayfalar = pd.read_excel(yol, sheet_name=None)          # iki sayfa: 2009-2010 ve 2010-2011
        df = pd.concat(sayfalar.values(), ignore_index=True)
        RES["excel_sayfa_sayisi"] = len(sayfalar)
    else:
        df = pd.read_csv(yol, encoding="utf-8", encoding_errors="replace")
    df = df.rename(columns={"Customer ID": "CustomerID", "Invoice ": "Invoice", "UnitPrice": "Price"})
    gerekli = {"Invoice", "StockCode", "Quantity", "InvoiceDate", "Price", "CustomerID"}
    eksik = gerekli - set(df.columns)
    if eksik:
        sys.exit("Eksik sütun(lar): %s. Bulunan sütunlar: %s" % (eksik, list(df.columns)))
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["Invoice"] = df["Invoice"].astype(str)
    df["StockCode"] = df["StockCode"].astype(str)
    return df


# ---------- 2. temizleme ----------
NON_PRODUCT = ["POST", "D", "M", "BANK CHARGES", "AMAZONFEE", "DOT", "CRUK", "S", "B", "ADJUST", "ADJUST2", "TEST001", "TEST002"]

def iptal_eslestir(ham):
    """İptal faturası satırını (C...) aynı müşteri, ürün ve miktardaki, iptalden önceki en son satın alma satırıyla eşleştirir.
    Eşleşen satın alma satırları gerçekleşmemiş satıştır; çıkarılmazsa müşteri değeri şişer (ör. 80.995 adetlik iptal edilmiş sipariş)."""
    h = ham[ham["CustomerID"].notna()].copy()
    c = h[h["Invoice"].str.startswith("C") & (h["Quantity"] < 0)][["CustomerID", "StockCode", "Quantity", "InvoiceDate"]].copy()
    c["Quantity"] = -c["Quantity"]; c = c.rename(columns={"InvoiceDate": "iptal_tarihi"})
    p = h[~h["Invoice"].str.startswith("C") & (h["Quantity"] > 0)][["CustomerID", "StockCode", "Quantity", "InvoiceDate"]].reset_index()
    m = c.reset_index(names="cidx").merge(p, on=["CustomerID", "StockCode", "Quantity"])
    m = m[m["InvoiceDate"] <= m["iptal_tarihi"]].sort_values("InvoiceDate")
    m = m.groupby("cidx").tail(1)                                   # her iptal için en son satın alma
    return m["index"].drop_duplicates().tolist()


def temizle(df):
    log = []
    def adim(ad, d_once, d_sonra):
        log.append({"Adım": ad, "Elenen satır": len(d_once) - len(d_sonra), "Kalan satır": len(d_sonra)})
    log.append({"Adım": "Ham veri", "Elenen satır": 0, "Kalan satır": len(df)})
    RES["ham_satir"] = int(len(df))
    RES["ham_eksik_musteri_orani"] = float(df["CustomerID"].isna().mean())
    RES["ham_iptal_fatura_satiri"] = int(df["Invoice"].str.startswith("C").sum())
    RES["ham_tekrar_satir"] = int(df.duplicated().sum())

    d = df.drop_duplicates(); adim("Yinelenen satırlar", df, d); df = d
    d = df.dropna(subset=["CustomerID"]); adim("Müşteri numarası eksik kayıtlar", df, d); df = d
    eslesen = iptal_eslestir(df)           # iptal faturalarıyla eşleşen satın alma satırları (C satırları silinmeden önce bulunur)
    d = df[~df["Invoice"].str.startswith("C")]; adim("İptal faturaları (C ile başlayan)", df, d); df = d
    d = df.drop(index=eslesen, errors="ignore"); adim("İptal edilmiş siparişin satın alma satırı", df, d); df = d
    d = df[df["Quantity"] > 0]; adim("Miktarı sıfır/negatif satırlar", df, d); df = d
    d = df[df["Price"] > 0]; adim("Birim fiyatı sıfır/negatif satırlar", df, d); df = d
    d = df[~df["StockCode"].str.upper().isin(NON_PRODUCT)]; adim("Ürün dışı kodlar (posta, banka ücreti vb.)", df, d); df = d

    df = df.copy()
    df["CustomerID"] = df["CustomerID"].astype(int)
    df["TotalPrice"] = df["Quantity"] * df["Price"]
    RES["temiz_satir"] = int(len(df))
    RES["temiz_orani"] = float(len(df) / RES["ham_satir"])
    return df, pd.DataFrame(log)


def veri_ozeti(df):
    ulke = df.groupby("Country")["TotalPrice"].sum().sort_values(ascending=False) if "Country" in df else None
    o = {
        "Başlangıç tarihi": df["InvoiceDate"].min().strftime("%Y-%m-%d"),
        "Bitiş tarihi": df["InvoiceDate"].max().strftime("%Y-%m-%d"),
        "Benzersiz müşteri": int(df["CustomerID"].nunique()),
        "Benzersiz fatura": int(df["Invoice"].nunique()),
        "Benzersiz ürün (stok kodu)": int(df["StockCode"].nunique()),
        "Toplam ciro": round(float(df["TotalPrice"].sum()), 2),
        "Fatura başına ortalama tutar": round(float(df.groupby("Invoice")["TotalPrice"].sum().mean()), 2),
        "Müşteri başına ortalama fatura": round(df["Invoice"].nunique() / df["CustomerID"].nunique(), 2),
    }
    if ulke is not None:
        o["Ülke sayısı"] = int(df["Country"].nunique())
        o["En büyük ülke"] = str(ulke.index[0])
        o["En büyük ülkenin ciro payı (%)"] = round(float(ulke.iloc[0] / ulke.sum() * 100), 1)
    RES["veri_ozeti"] = o
    return o


def aylik_grafik(df, out):
    m = df.set_index("InvoiceDate").resample("MS").agg(ciro=("TotalPrice", "sum"), musteri=("CustomerID", "nunique"))
    fig, ax = plt.subplots(figsize=(6.3, 2.8))
    ax.bar(m.index, m["ciro"] / 1e3, width=22, color="#7F7F7F")
    ax.set_ylabel("Aylık ciro (bin £)")
    ax.set_xlabel("Ay")
    ax2 = ax.twinx(); ax2.plot(m.index, m["musteri"], color="#1F4E79", lw=1.4, marker="o", ms=3)
    ax2.set_ylabel("Aktif müşteri sayısı", color="#1F4E79"); ax2.grid(False)
    ax2.spines["right"].set_visible(True)
    kaydet(fig, out, "fig_1_aylik_ciro.png")
    RES["aylik_en_yuksek_ay"] = m["ciro"].idxmax().strftime("%Y-%m")


# ---------- 3. RFM ----------
def rfm_hesapla(df):
    ref = df["InvoiceDate"].max().normalize() + pd.Timedelta(days=1)
    g = df.groupby("CustomerID").agg(
        Recency=("InvoiceDate", lambda s: (ref - s.max().normalize()).days),
        Frequency=("Invoice", "nunique"),
        Monetary=("TotalPrice", "sum"),
    )
    RES["referans_tarih"] = ref.strftime("%Y-%m-%d")
    RES["musteri_sayisi"] = int(len(g))
    return g


def rfm_istatistik(rfm, out):
    log = np.log1p(rfm)
    rows = []
    for c in rfm.columns:
        s = rfm[c]; l = log[c]
        rows.append({"Metrik": c, "Ortalama": s.mean(), "Medyan": s.median(), "Std": s.std(), "Min": s.min(),
                     "Maks": s.max(), "Çarpıklık (ham)": s.skew(), "Çarpıklık (log)": l.skew()})
    t = pd.DataFrame(rows).round(2)
    t.to_csv(os.path.join(out, "03_rfm_istatistik.csv"), index=False, encoding="utf-8-sig")
    RES["rfm_istatistik"] = t.to_dict(orient="records")
    RES["monetary_ust_yuzde1_esigi"] = float(rfm["Monetary"].quantile(0.99))
    RES["monetary_ust_yuzde1_ciro_payi"] = float(rfm.loc[rfm["Monetary"] >= rfm["Monetary"].quantile(0.99), "Monetary"].sum() / rfm["Monetary"].sum())

    fig, ax = plt.subplots(2, 3, figsize=(6.5, 3.8))
    ad = {"Recency": "Yenilik (gün)", "Frequency": "Sıklık (fatura)", "Monetary": "Parasal değer (£)"}
    for j, c in enumerate(rfm.columns):
        ax[0, j].hist(rfm[c], bins=40, color="#7F7F7F"); ax[0, j].set_title(ad[c] + " – ham", fontsize=8)
        ax[1, j].hist(log[c], bins=40, color="#1F4E79"); ax[1, j].set_title(ad[c] + " – log(1+x)", fontsize=8)
        ax[1, j].set_xlabel("Değer"); ax[0, j].set_ylabel("Müşteri sayısı" if j == 0 else "")
        ax[1, j].set_ylabel("Müşteri sayısı" if j == 0 else "")
    kaydet(fig, out, "fig_2_rfm_dagilim.png")


# ---------- 4. küme sayısı seçimi ----------
def kume_secimi(X, out, kmax=8):
    rows = []
    for k in range(2, kmax + 1):
        km = KMeans(n_clusters=k, n_init=10, random_state=SEED).fit(X)
        rows.append({"k": k, "Inertia": km.inertia_, "Silhouette": silhouette_score(X, km.labels_),
                     "Davies-Bouldin": davies_bouldin_score(X, km.labels_),
                     "Calinski-Harabasz": calinski_harabasz_score(X, km.labels_)})
    t = pd.DataFrame(rows)
    t.round(4).to_csv(os.path.join(out, "04_kume_secimi.csv"), index=False, encoding="utf-8-sig")
    RES["kume_secimi"] = t.round(4).to_dict(orient="records")
    aday = t[(t.k >= 3) & (t.k <= 6)]
    RES["onerilen_k_silhouette_3_6"] = int(aday.loc[aday["Silhouette"].idxmax(), "k"])
    RES["onerilen_k_davies_bouldin_3_6"] = int(aday.loc[aday["Davies-Bouldin"].idxmin(), "k"])

    fig, ax = plt.subplots(1, 3, figsize=(6.5, 2.4))
    ax[0].plot(t.k, t.Inertia, marker="o", color="#404040"); ax[0].set_title("Dirsek (inertia)", fontsize=8)
    ax[1].plot(t.k, t.Silhouette, marker="o", color="#1F4E79"); ax[1].set_title("Silhouette (yüksek iyi)", fontsize=8)
    ax[2].plot(t.k, t["Davies-Bouldin"], marker="o", color="#9C5B1B"); ax[2].set_title("Davies-Bouldin (düşük iyi)", fontsize=8)
    for a in ax: a.set_xlabel("Küme sayısı (k)")
    kaydet(fig, out, "fig_3_kume_secimi.png")
    return t


# ---------- 5. segmentler ----------
def isimlendir(prof):
    """Ortalama RFM değerlerine göre ÖNERİ isim üretir; rapora geçmeden önce yorumlanmalıdır.
    En iyi toplam sıra -> Şampiyonlar, en kötü -> Kaybedilmiş; aradakiler yenilik ortalamasına göre
    (genel ortalamadan yakın -> Gelişen, uzak -> Risk altındaki)."""
    skor = (prof["Recency"].rank(ascending=True) + prof["Frequency"].rank(ascending=False)
            + prof["Monetary"].rank(ascending=False))
    sira = skor.rank(method="first").astype(int)
    k = len(prof)
    genel_r = (prof["Recency"] * prof["Musteri"]).sum() / prof["Musteri"].sum()
    adlar = {}
    orta = sorted([i for i, s_ in sira.items() if 1 < s_ < k], key=lambda i: prof.loc[i, "Recency"])
    for idx, s_ in sira.items():
        if s_ == 1: adlar[idx] = "Şampiyonlar"
        elif s_ == k: adlar[idx] = "Kaybedilmiş müşteriler"
        elif len(orta) == 2: adlar[idx] = "Gelişen müşteriler" if idx == orta[0] else "Risk altındaki müşteriler"
        elif prof.loc[idx, "Recency"] <= genel_r: adlar[idx] = "Gelişen müşteriler"
        else: adlar[idx] = "Risk altındaki müşteriler"
    return adlar


def segmentle(rfm, X, k, out):
    km = KMeans(n_clusters=k, n_init=10, random_state=SEED).fit(X)
    rfm = rfm.copy(); rfm["Kume"] = km.labels_
    prof = rfm.groupby("Kume").agg(Musteri=("Recency", "size"), Recency=("Recency", "mean"),
                                    Frequency=("Frequency", "mean"), Monetary=("Monetary", "mean"),
                                    Monetary_toplam=("Monetary", "sum"))
    prof["Musteri_yuzde"] = prof["Musteri"] / prof["Musteri"].sum() * 100
    prof["Ciro_yuzde"] = prof["Monetary_toplam"] / prof["Monetary_toplam"].sum() * 100
    prof["Medyan_Recency"] = rfm.groupby("Kume")["Recency"].median()
    prof["Medyan_Frequency"] = rfm.groupby("Kume")["Frequency"].median()
    prof["Medyan_Monetary"] = rfm.groupby("Kume")["Monetary"].median()
    prof["Onerilen_ad"] = pd.Series(isimlendir(prof))
    prof = prof.sort_values("Ciro_yuzde", ascending=False)
    prof.round(2).to_csv(os.path.join(out, "05_segment_profili.csv"), encoding="utf-8-sig")
    RES["secilen_k"] = k
    RES["silhouette_secilen_k"] = float(silhouette_score(X, km.labels_))
    RES["davies_bouldin_secilen_k"] = float(davies_bouldin_score(X, km.labels_))
    RES["segment_profili"] = prof.round(2).reset_index().to_dict(orient="records")

    ad = prof["Onerilen_ad"].to_dict()
    rfm["Segment"] = rfm["Kume"].map(ad)
    rfm.to_csv(os.path.join(out, "musteri_segmentleri.csv"), encoding="utf-8-sig")

    sirali = list(prof.index)
    renk = {c: PAL[i % len(PAL)] for i, c in enumerate(sirali)}

    # PCA dağılımı
    p = PCA(n_components=2, random_state=SEED).fit(X); Z = p.transform(X)
    RES["pca_aciklanan_varyans"] = [float(v) for v in p.explained_variance_ratio_]
    fig, ax = plt.subplots(figsize=(4.6, 3.4))
    for c in sirali:
        mk = km.labels_ == c
        ax.scatter(Z[mk, 0], Z[mk, 1], s=5, alpha=.55, color=renk[c], label=ad[c], linewidths=0)
    ax.set_xlabel("Birinci bileşen (%%%.0f)" % (p.explained_variance_ratio_[0] * 100))
    ax.set_ylabel("İkinci bileşen (%%%.0f)" % (p.explained_variance_ratio_[1] * 100))
    ax.legend(markerscale=3, fontsize=7, frameon=False)
    kaydet(fig, out, "fig_4_pca_kumeler.png")

    # müşteri ve ciro payı
    fig, ax = plt.subplots(figsize=(5.2, 2.8))
    x = np.arange(len(sirali)); w = .38
    ax.bar(x - w/2, prof.loc[sirali, "Musteri_yuzde"], w, color="#A6A6A6", label="Müşteri payı (%)")
    ax.bar(x + w/2, prof.loc[sirali, "Ciro_yuzde"], w, color="#1F4E79", label="Ciro payı (%)")
    ax.set_xticks(x); ax.set_xticklabels([ad[c] for c in sirali], fontsize=7, rotation=15, ha="right")
    ax.set_ylabel("Pay (%)"); ax.legend(frameon=False, fontsize=7)
    kaydet(fig, out, "fig_5_segment_paylari.png")

    # RFM kutu grafikleri
    fig, ax = plt.subplots(1, 3, figsize=(6.5, 2.6))
    for j, (c, t) in enumerate([("Recency", "Yenilik (gün)"), ("Frequency", "Sıklık (fatura)"), ("Monetary", "Parasal değer (£)")]):
        data = [rfm.loc[rfm.Kume == s, c] for s in sirali]
        bp = ax[j].boxplot(data, showfliers=False, patch_artist=True, widths=.6)
        for patch, s in zip(bp["boxes"], sirali): patch.set_facecolor(renk[s]); patch.set_alpha(.8)
        for med in bp["medians"]: med.set_color("white")
        ax[j].set_xticks(range(1, len(sirali) + 1)); ax[j].set_xticklabels([ad[s].replace(" ", "\n", 1) for s in sirali], fontsize=5.5)
        ax[j].set_title(t, fontsize=8)
    kaydet(fig, out, "fig_6_rfm_kutu.png")

    # kural tabanlı karşılaştırma
    q = pd.DataFrame(index=rfm.index)
    q["R"] = pd.qcut(rfm["Recency"], 5, labels=[5, 4, 3, 2, 1]).astype(int)
    q["F"] = pd.qcut(rfm["Frequency"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    q["M"] = pd.qcut(rfm["Monetary"], 5, labels=[1, 2, 3, 4, 5]).astype(int)
    q["RFM_skor"] = q.R + q.F + q.M
    def kural(s):
        if s >= 13: return "Şampiyonlar"
        if s >= 10: return "Sadık müşteriler"
        if s >= 7: return "Potansiyel"
        if s >= 5: return "Kaybedilme riski"
        return "Kaybedilmiş"
    q["KuralSegment"] = q["RFM_skor"].map(kural)
    kt = q.groupby("KuralSegment").size().rename("Musteri").to_frame()
    kt["Yuzde"] = (kt["Musteri"] / kt["Musteri"].sum() * 100).round(1)
    kt["Ciro_yuzde"] = (rfm.groupby(q["KuralSegment"])["Monetary"].sum() / rfm["Monetary"].sum() * 100).round(1)
    kt.to_csv(os.path.join(out, "06_kural_tabanli.csv"), encoding="utf-8-sig")
    RES["kural_tabanli"] = kt.reset_index().to_dict(orient="records")
    RES["ARI_kmeans_vs_kural"] = float(adjusted_rand_score(rfm["Segment"], q["KuralSegment"]))
    RES["ust_yuzde20_ciro_payi"] = float(rfm["Monetary"].sort_values(ascending=False).head(int(len(rfm) * .2)).sum() / rfm["Monetary"].sum())


# ---------- ana akış ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default="cikti")
    ap.add_argument("--k", type=int, default=None, help="Seçilen küme sayısı (ilk çalıştırmada boş bırakın)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    print("Veri okunuyor...")
    df = oku(a.input)
    df, log = temizle(df)
    log.to_csv(os.path.join(a.out, "01_temizleme_ozeti.csv"), index=False, encoding="utf-8-sig")
    RES["temizleme_adimlari"] = log.to_dict(orient="records")
    g = log.copy()
    for c in ("Elenen satır", "Kalan satır"):
        g[c] = g[c].map(lambda v: f"{v:,}".replace(",", "."))
    print("\nVERİ TEMİZLEME ÖZETİ")
    print(g.to_string(index=False, justify="right", formatters={"Adım": lambda v: v.ljust(44), "Elenen satır": lambda v: v.rjust(13), "Kalan satır": lambda v: v.rjust(13)}))

    pd.Series(veri_ozeti(df)).to_csv(os.path.join(a.out, "02_veri_ozeti.csv"), header=["Değer"], encoding="utf-8-sig")
    aylik_grafik(df, a.out)

    rfm = rfm_hesapla(df)
    rfm_istatistik(rfm, a.out)
    X = StandardScaler().fit_transform(np.log1p(rfm[["Recency", "Frequency", "Monetary"]]))

    t = kume_secimi(X, a.out)
    print("\nKÜME SEÇİMİ ÖLÇÜTLERİ (silhouette ve CH: yüksek iyi; Davies-Bouldin ve inertia: düşük iyi)")
    print(t.round(3).to_string(index=False, justify="right", col_space=16))
    print("Silhouette'e göre önerilen k (3-6):", RES["onerilen_k_silhouette_3_6"],
          "| Davies-Bouldin'e göre:", RES["onerilen_k_davies_bouldin_3_6"])

    if a.k:
        segmentle(rfm, X, a.k, a.out)
        p = pd.read_csv(os.path.join(a.out, "05_segment_profili.csv")).sort_values("Ciro_yuzde", ascending=False)
        ad = p["Onerilen_ad"] if "Onerilen_ad" in p else p["Kume"].astype(str)
        t1 = pd.DataFrame({"Küme": p["Kume"], "Önerilen ad": ad, "Müşteri": p["Musteri"], "Müşteri %": p["Musteri_yuzde"].round(1),
                           "Ciro %": p["Ciro_yuzde"].round(1)})
        t2 = pd.DataFrame({"Küme": p["Kume"], "Ort.Recency": p["Recency"].round(0), "Ort.Frequency": p["Frequency"].round(1),
                           "Ort.Monetary": p["Monetary"].round(0), "Med.Recency": p["Medyan_Recency"], "Med.Frequency": p["Medyan_Frequency"],
                           "Med.Monetary": p["Medyan_Monetary"].round(0)})
        print("\nSEGMENT PROFİLİ (ciroya göre sıralı)")
        print(t1.to_string(index=False, justify="right", formatters={"Önerilen ad": lambda v: str(v).ljust(26)}))
        print()
        print(t2.to_string(index=False, justify="right"))
    else:
        print("\nKüme sayısını seçmek için --k N ile yeniden çalıştırın.")

    json.dump(RES, open(os.path.join(a.out, "sonuclar.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2, default=str)
    print("\nBitti. Çıktılar:", os.path.abspath(a.out))


if __name__ == "__main__":
    main()
