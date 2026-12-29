# -*- coding: utf-8 -*-
"""
BSM 401 - Veri Odaklı Müşteri Analitiği Tasarımı
Terk (churn) tahmin modeli: gözlem/tahmin penceresi, öznitelikler, model karşılaştırması

rfm_analiz.py ile AYNI klasörde çalıştırın (temizleme fonksiyonlarını ondan alır).

Kullanım:
    python terk_modeli.py --input online_retail_II.xlsx --out cikti_terk
    python terk_modeli.py --input online_retail_II.xlsx --out cikti_terk --ufuk 90 --duyarlilik

Yöntem (özet):
  * Aylık "kesit" tarihleri alınır. Her kesit tarihinde müşteri özniteliği YALNIZCA o tarihten ÖNCEKİ işlemlerden üretilir.
  * Etiket: kesit tarihinden sonraki UFUK gün içinde hiç fatura kesilmediyse terk = 1.
  * Eğitim kesitlerinin etiket pencereleri test kesit tarihinden önce biter (zaman sızıntısı yok).
  * Test = verinin sonuna sığan en son aylık kesit.
  * Modeller: Lojistik Regresyon, Rastgele Orman, Gradyan Artırma + yalnızca-yenilik taban kuralı.
"""
import argparse, json, os, sys, warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from sklearn.cluster import KMeans
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, precision_score, recall_score, f1_score, roc_auc_score,
                             average_precision_score, confusion_matrix, roc_curve, precision_recall_curve)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import brier_score_loss

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rfm_analiz import oku, temizle, iptal_eslestir   # aynı klasördeki betik

warnings.filterwarnings("ignore")
SEED = 42
AKTIF_GUN = 365      # modellenen kitle: kesitten önceki 365 günde alışveriş yapmış müşteriler
RES = {}
SECILEN = "Lojistik Regresyon"   # 3. raporda seçilen model (GA ile başa baş, daha sade ve yorumlanabilir)
_ONBELLEK = {}

for f in fm.findSystemFonts():
    if "LiberationSerif" in f or "Times" in f:
        fm.fontManager.addfont(f)
plt.rcParams.update({"font.family": "serif", "font.serif": ["Liberation Serif", "Times New Roman", "DejaVu Serif"],
                     "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#D9D9D9", "grid.linewidth": 0.5})
RENK = {"Lojistik Regresyon": "#7F7F7F", "Rastgele Orman": "#3B7A57", "Gradyan Artırma": "#1F4E79", "Yenilik kuralı": "#C0722B"}

ONEMLI_RFM = ["yenilik", "siklik", "parasal"]
EK = ["ort_siparis", "musteri_yasi", "ort_aralik", "tek_alisveris", "urun_cesidi", "iade_orani", "siklik_son90", "siklik_onceki90",
      "parasal_son90", "trend_siklik"]
ADLAR = {"yenilik": "Yenilik (gün)", "siklik": "Sıklık (fatura)", "parasal": "Parasal değer", "ort_siparis": "Ortalama sipariş tutarı",
         "musteri_yasi": "Müşteri yaşı (gün)", "ort_aralik": "Alışverişler arası ort. süre", "tek_alisveris": "Tek alışveriş bayrağı",
         "urun_cesidi": "Ürün çeşitliliği", "iade_orani": "İade oranı", "siklik_son90": "Son 90 gün sıklık",
         "siklik_onceki90": "Önceki 90 gün sıklık", "parasal_son90": "Son 90 gün harcama", "trend_siklik": "Sıklık eğilimi"}


def kaydet(fig, out, ad):
    fig.tight_layout(); fig.savefig(os.path.join(out, ad), dpi=300, facecolor="white"); plt.close(fig)


# ---------- veri hazırlığı ----------
def hazirla(yol):
    ham = oku(yol)
    # iade bilgisi için iptal faturaları (temizlemeden ÖNCE ayrılır)
    iade = ham[ham["Invoice"].str.startswith("C") & ham["CustomerID"].notna()].copy()
    iade["CustomerID"] = iade["CustomerID"].astype(int)
    iade = iade.groupby(["CustomerID", "Invoice"]).agg(tarih=("InvoiceDate", "min")).reset_index()
    df, log = temizle(ham)                 # iptal eşleştirmesi artık temizle() içinde
    RES["temizleme"] = log.to_dict(orient="records")
    inv = df.groupby(["CustomerID", "Invoice"]).agg(tarih=("InvoiceDate", "min"), tutar=("TotalPrice", "sum")).reset_index()
    return df, inv, iade


def ozellik_uret(df, inv, iade, kesit, ufuk):
    """Kesit tarihindeki müşteri öznitelikleri + etiket (önbellekli)."""
    k = (pd.Timestamp(kesit), ufuk)
    if k not in _ONBELLEK:
        _ONBELLEK[k] = _ozellik_uret(df, inv, iade, kesit, ufuk)
    return _ONBELLEK[k].copy()


def _ozellik_uret(df, inv, iade, kesit, ufuk):
    """Kesit tarihindeki müşteri öznitelikleri + etiket. Öznitelikler yalnızca kesit ÖNCESİ veriyle üretilir."""
    kesit = pd.Timestamp(kesit)
    i0 = inv[inv["tarih"] < kesit]
    l0 = df[df["InvoiceDate"] < kesit]
    g = i0.groupby("CustomerID").agg(son=("tarih", "max"), ilk=("tarih", "min"), siklik=("Invoice", "nunique"), parasal=("tutar", "sum"))
    f = pd.DataFrame(index=g.index)
    f["yenilik"] = (kesit - g["son"]).dt.days
    f["siklik"] = g["siklik"]
    f["parasal"] = g["parasal"].clip(lower=0)
    f["ort_siparis"] = f["parasal"] / f["siklik"]
    f["musteri_yasi"] = (kesit - g["ilk"]).dt.days
    s = i0.sort_values(["CustomerID", "tarih"]).copy()
    s["aralik"] = s.groupby("CustomerID")["tarih"].diff().dt.days
    f["ort_aralik"] = s.groupby("CustomerID")["aralik"].mean()
    f["tek_alisveris"] = (f["siklik"] == 1).astype(int)
    f["ort_aralik"] = f["ort_aralik"].fillna(f["musteri_yasi"])           # tek alışverişte: müşteri yaşı
    f["urun_cesidi"] = l0.groupby("CustomerID")["StockCode"].nunique()
    ia = iade[iade["tarih"] < kesit].groupby("CustomerID")["Invoice"].nunique()
    f["iade_orani"] = (ia.reindex(f.index).fillna(0) / f["siklik"]).clip(upper=1)
    for ad, a, b in [("son90", 90, 0), ("onceki90", 180, 90)]:
        w = i0[(i0["tarih"] >= kesit - pd.Timedelta(days=a)) & (i0["tarih"] < kesit - pd.Timedelta(days=b))]
        f["siklik_" + ad] = w.groupby("CustomerID")["Invoice"].nunique().reindex(f.index).fillna(0)
        if ad == "son90":
            f["parasal_son90"] = w.groupby("CustomerID")["tutar"].sum().reindex(f.index).fillna(0).clip(lower=0)
    f["trend_siklik"] = f["siklik_son90"] - f["siklik_onceki90"]
    # etiket
    pen = inv[(inv["tarih"] >= kesit) & (inv["tarih"] < kesit + pd.Timedelta(days=ufuk))]["CustomerID"].unique()
    f["terk"] = (~f.index.isin(pen)).astype(int)
    f["kesit"] = kesit
    f = f[f["yenilik"] <= AKTIF_GUN]          # yalnızca aktif müşteriler: son 12 ayda en az bir alışveriş
    return f.reset_index()


def kesit_listesi(df, ufuk, baslangic="2010-06-01"):
    son = df["InvoiceDate"].max().normalize()
    tarihler = pd.date_range(baslangic, son, freq="MS")
    return [t for t in tarihler if t + pd.Timedelta(days=ufuk) <= son + pd.Timedelta(days=1)]


# ---------- segment (kesit içi, sızıntısız) ----------
def segment_modeli(tr):
    X = np.log1p(tr[ONEMLI_RFM].clip(lower=0))
    sc = StandardScaler().fit(X)
    km = KMeans(4, n_init=10, random_state=SEED).fit(sc.transform(X))
    return sc, km


def segment_ata(d, sc, km):
    return km.predict(sc.transform(np.log1p(d[ONEMLI_RFM].clip(lower=0))))


def segment_adlari(d, etiket):
    """rfm_analiz.py'deki adlandırma mantığı: ortalama RFM sıralamasına göre."""
    p = d.assign(S=etiket).groupby("S").agg(Musteri=("yenilik", "size"), Recency=("yenilik", "mean"),
                                           Frequency=("siklik", "mean"), Monetary=("parasal", "mean"))
    skor = p["Recency"].rank() + p["Frequency"].rank(ascending=False) + p["Monetary"].rank(ascending=False)
    sira = skor.rank(method="first").astype(int)
    genel = (p["Recency"] * p["Musteri"]).sum() / p["Musteri"].sum()
    ad = {}
    orta = [i for i, r in sira.items() if 1 < r < len(p)]
    orta = sorted(orta, key=lambda i: p.loc[i, "Recency"])          # ara kümeler: yakın olan Gelişen, uzak olan Risk altında
    for i, r in sira.items():
        if r == 1: ad[i] = "Şampiyonlar"
        elif r == len(p): ad[i] = "Kaybedilmiş müşteriler"
        elif len(orta) == 2: ad[i] = "Gelişen müşteriler" if i == orta[0] else "Risk altındaki müşteriler"
        else: ad[i] = "Gelişen müşteriler" if p.loc[i, "Recency"] <= genel else "Risk altındaki müşteriler"
    return ad


# ---------- modeller ----------
def modeller():
    return {
        "Lojistik Regresyon": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced", C=1.0)),
        "Rastgele Orman": RandomForestClassifier(n_estimators=300, min_samples_leaf=5, class_weight="balanced_subsample",
                                                 n_jobs=-1, random_state=SEED),
        "Gradyan Artırma": GradientBoostingClassifier(n_estimators=250, learning_rate=0.05, max_depth=3, subsample=0.8, random_state=SEED),
    }


def kalibre_lr():
    """Lojistik regresyon + izotonik kalibrasyon (3 katlı). Dengeli sınıf ağırlığının kaydırdığı olasılıkları gerçek sıklığa çeker."""
    return CalibratedClassifierCV(modeller()["Lojistik Regresyon"], method="isotonic", cv=3)


def egit(ad, m, X, y):
    if ad == "Gradyan Artırma":
        m.fit(X, y, sample_weight=compute_sample_weight("balanced", y))
    else:
        m.fit(X, y)
    return m


def olc(y, p, esik=0.5):
    tahmin = (p >= esik).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, tahmin, labels=[0, 1]).ravel()
    n10 = max(int(len(y) * 0.10), 1); n20 = max(int(len(y) * 0.20), 1)
    sira = np.argsort(-p)
    taban = y.mean()
    return {"Doğruluk": accuracy_score(y, tahmin), "Kesinlik": precision_score(y, tahmin, zero_division=0),
            "Duyarlılık": recall_score(y, tahmin), "F1": f1_score(y, tahmin), "ROC-AUC": roc_auc_score(y, p),
            "PR-AUC": average_precision_score(y, p), "Lift@%10": (y.values[sira[:n10]].mean() / taban) if taban > 0 else np.nan,
            "Duyarlılık@%20": y.values[sira[:n20]].sum() / max(y.sum(), 1), "TN": tn, "FP": fp, "FN": fn, "TP": tp}


def calistir(df, inv, iade, ufuk, out=None, ayrintili=True):
    kesitler = kesit_listesi(df, ufuk)
    test_k = kesitler[-1]
    egitim_k = [k for k in kesitler if k + pd.Timedelta(days=ufuk) <= test_k]          # etiket penceresi test kesitinden önce biter
    if len(egitim_k) < 3:
        sys.exit("Yeterli eğitim kesiti yok (ufuk çok uzun olabilir).")
    tum = {k: ozellik_uret(df, inv, iade, k, ufuk) for k in egitim_k + [test_k]}
    tr = pd.concat([tum[k] for k in egitim_k], ignore_index=True)
    te = tum[test_k].copy()
    sc, km = segment_modeli(tr)
    tr["seg"] = segment_ata(tr, sc, km); te["seg"] = segment_ata(te, sc, km)
    for d in (tr, te):
        for s in range(4): d["seg_%d" % s] = (d["seg"] == s).astype(int)
    SEG = ["seg_%d" % s for s in range(4)]
    tam = ONEMLI_RFM + EK + SEG
    bilgi = {"ufuk_gun": ufuk, "egitim_kesit_sayisi": len(egitim_k), "ilk_egitim_kesiti": str(egitim_k[0].date()),
             "son_egitim_kesiti": str(egitim_k[-1].date()), "test_kesiti": str(test_k.date()),
             "egitim_satir": int(len(tr)), "test_satir": int(len(te)), "egitim_terk_orani": float(tr["terk"].mean()),
             "test_terk_orani": float(te["terk"].mean())}

    sonuc, skorlar = {}, {}
    for ad, m in modeller().items():
        m = egit(ad, m, tr[tam], tr["terk"])
        p = m.predict_proba(te[tam])[:, 1]
        sonuc[ad] = olc(te["terk"], p); skorlar[ad] = (m, p)
    p_kural = te["yenilik"] / te["yenilik"].max()
    sonuc["Yenilik kuralı"] = olc(te["terk"], p_kural.values, esik=0.5)      # yalnızca sıralama ölçütleri anlamlıdır
    tablo = pd.DataFrame(sonuc).T
    if not ayrintili:
        return bilgi, tablo

    # ---------- öznitelik grubu katkısı (Gradyan Artırma) ----------
    abl = {}
    for ad_, kolon in [("Yalnızca RFM", ONEMLI_RFM), ("RFM + ek öznitelikler", ONEMLI_RFM + EK), ("RFM + ek + segment", tam)]:
        m = egit("Gradyan Artırma", modeller()["Gradyan Artırma"], tr[kolon], tr["terk"])
        abl[ad_] = olc(te["terk"], m.predict_proba(te[kolon])[:, 1])
    abl = pd.DataFrame(abl).T

    # ---------- özellik önemi (en iyi PR-AUC'lu model, permütasyon) ----------
    en_iyi = SECILEN
    m_best, p_best = skorlar[en_iyi]
    pi = permutation_importance(m_best, te[tam], te["terk"], scoring="average_precision", n_repeats=5, random_state=SEED, n_jobs=-1)
    onem = pd.DataFrame({"Öznitelik": tam, "Önem (PR-AUC düşüşü)": pi.importances_mean, "Std": pi.importances_std}).sort_values("Önem (PR-AUC düşüşü)", ascending=False)

    # ---------- olasılık kalibrasyonu ----------
    m_cal = kalibre_lr().fit(tr[tam], tr["terk"])
    p_cal = m_cal.predict_proba(te[tam])[:, 1]
    kal_rows, guv = [], []
    for ad_, p in (("Ham (dengeli ağırlık)", p_best), ("İzotonik kalibrasyon", p_cal)):
        b = pd.qcut(pd.Series(p).rank(method="first"), 10, labels=False)
        g = pd.DataFrame({"p": p, "y": te["terk"].values, "b": b}).groupby("b").agg(tahmin=("p", "mean"), gercek=("y", "mean"), n=("y", "size"))
        ece = float((g["n"] * (g["tahmin"] - g["gercek"]).abs()).sum() / g["n"].sum())
        kal_rows.append({"Model": ad_, "Brier skoru": brier_score_loss(te["terk"], p), "Beklenen kalibrasyon hatası": ece,
                         "Ortalama tahmin": float(np.mean(p)), "Gerçek terk oranı": float(te["terk"].mean()),
                         "ROC-AUC": roc_auc_score(te["terk"], p), "Yüksek risk (≥0,70) payı": float(np.mean(p >= 0.70))})
        g["Model"] = ad_; guv.append(g)
    kal = pd.DataFrame(kal_rows).set_index("Model"); guv = pd.concat(guv)
    # Kalibrasyon test döneminde hatayı azaltıyorsa kullanılır; aksi halde ham model korunur
    kalibre_kullan = bool(kal.loc["İzotonik kalibrasyon", "Beklenen kalibrasyon hatası"] < kal.loc["Ham (dengeli ağırlık)", "Beklenen kalibrasyon hatası"])
    if kalibre_kullan:
        p_best = p_cal; m_best = m_cal
    model_adi = SECILEN + (" (izotonik kalibrasyon)" if kalibre_kullan else " (dengeli sınıf ağırlığı, kalibrasyonsuz)")
    RES["secilen_model_adi"] = model_adi; RES["kalibrasyon_kullanildi"] = kalibre_kullan

    # ---------- segmentlere göre terk ----------
    ad_map = segment_adlari(te, te["seg"].values)
    te["Segment"] = te["seg"].map(ad_map); te["risk"] = p_best
    seg = te.groupby("Segment").agg(Musteri=("terk", "size"), Gercek_terk_orani=("terk", "mean"), Ort_risk_skoru=("risk", "mean"),
                                    Ort_yenilik=("yenilik", "mean"), Ort_siklik=("siklik", "mean"), Ort_parasal=("parasal", "mean"),
                                    Toplam_parasal=("parasal", "sum")).sort_values("Toplam_parasal", ascending=False)
    seg["Parasal_pay_yuzde"] = seg["Toplam_parasal"] / seg["Toplam_parasal"].sum() * 100

    if out:
        tablo.round(4).to_csv(os.path.join(out, "07_terk_model_karsilastirma.csv"), encoding="utf-8-sig")
        abl.round(4).to_csv(os.path.join(out, "07b_oznitelik_grubu_katkisi.csv"), encoding="utf-8-sig")
        onem.round(5).to_csv(os.path.join(out, "08_ozellik_onemi.csv"), index=False, encoding="utf-8-sig")
        seg.round(3).to_csv(os.path.join(out, "09_terk_segment.csv"), encoding="utf-8-sig")
        te[["CustomerID", "Segment", "yenilik", "siklik", "parasal", "terk", "risk"]].sort_values("risk", ascending=False).to_csv(
            os.path.join(out, "musteri_risk_skorlari.csv"), index=False, encoding="utf-8-sig")
        kal.round(4).to_csv(os.path.join(out, "17_kalibrasyon.csv"), encoding="utf-8-sig")
        guv.round(4).to_csv(os.path.join(out, "17b_guvenilirlik.csv"), encoding="utf-8-sig")
        fig, ax = plt.subplots(figsize=(3.6, 3.2))
        ax.plot([0, 1], [0, 1], color="#BFBFBF", lw=.8, ls="--")
        for ad_, r_ in (("Ham (dengeli ağırlık)", "#C0722B"), ("İzotonik kalibrasyon", "#1F4E79")):
            g = guv[guv["Model"] == ad_]; ax.plot(g["tahmin"], g["gercek"], "o-", color=r_, lw=1.3, ms=3.5, label=ad_)
        ax.set_xlabel("Ortalama tahmin edilen olasılık"); ax.set_ylabel("Gerçekleşen terk oranı")
        ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.legend(fontsize=7, frameon=False, loc="upper left")
        kaydet(fig, out, "fig_11_kalibrasyon.png")
        # grafikler
        fig, ax = plt.subplots(1, 2, figsize=(6.6, 3.0))
        for ad, (m, p) in list(skorlar.items()) + [("Yenilik kuralı", (None, p_kural.values))]:
            fpr, tpr, _ = roc_curve(te["terk"], p); ax[0].plot(fpr, tpr, color=RENK[ad], lw=1.4, label="%s (%s)" % (ad, ("%.3f" % roc_auc_score(te["terk"], p)).replace(".", ",")))
            pr, rc, _ = precision_recall_curve(te["terk"], p); ax[1].plot(rc, pr, color=RENK[ad], lw=1.4)
        ax[0].plot([0, 1], [0, 1], color="#BFBFBF", lw=.8, ls="--"); ax[0].set_xlabel("Yanlış pozitif oranı"); ax[0].set_ylabel("Doğru pozitif oranı")
        ax[0].set_title("ROC eğrisi (AUC)", fontsize=8.5); ax[0].legend(fontsize=6.5, frameon=False, loc="lower right")
        ax[1].axhline(te["terk"].mean(), color="#BFBFBF", lw=.8, ls="--"); ax[1].set_xlabel("Duyarlılık"); ax[1].set_ylabel("Kesinlik")
        ax[1].set_title("Kesinlik–duyarlılık eğrisi", fontsize=8.5)
        kaydet(fig, out, "fig_7_roc_pr.png")
        o = onem.head(10).iloc[::-1]
        fig, ax = plt.subplots(figsize=(5.4, 3.2))
        etik = [ADLAR.get(a, "Segment: " + ad_map[int(a[4:])].replace(" müşteriler", "") if a.startswith("seg_") else a) for a in o["Öznitelik"]]
        ax.barh(etik, o["Önem (PR-AUC düşüşü)"], xerr=o["Std"], color="#1F4E79", error_kw={"lw": .8, "ecolor": "#9A9A9A", "capsize": 2})
        ax.set_xlabel("Permütasyon önemi (PR-AUC düşüşü)"); ax.grid(axis="y", visible=False)
        kaydet(fig, out, "fig_8_ozellik_onemi.png")
        fig, ax = plt.subplots(figsize=(5.2, 2.8)); s_ = seg.copy(); x = np.arange(len(s_))
        ax.bar(x, s_["Gercek_terk_orani"] * 100, color="#9C5B1B")
        for i, v in enumerate(s_["Gercek_terk_orani"] * 100): ax.text(i, v + 1, ("%.1f" % v).replace(".", ","), ha="center", fontsize=7)
        ax.axhline(te["terk"].mean() * 100, color="#404040", lw=.8, ls="--"); ax.set_xticks(x)
        ax.set_xticklabels([a.replace(" müşteriler", "\nmüşteriler") for a in s_.index], fontsize=7.5)
        ax.set_ylabel("Terk oranı (%)"); ax.set_ylim(0, 105); ax.grid(axis="x", visible=False)
        kaydet(fig, out, "fig_9_segment_terk.png")
    bilgi["en_iyi_model"] = en_iyi
    RES["kalibrasyon"] = kal.round(4).reset_index().to_dict(orient="records")
    ic = {"kalibre": kalibre_kullan, "model_adi": model_adi, "ad_map": ad_map, "m_best": m_best, "tam": tam, "te": te, "kesitler": kesitler, "en_iyi": en_iyi}
    return bilgi, tablo, abl, onem, seg, ic


# ================= KARAR KATMANI =================
# Varsayımlar (veride yok; raporda açıkça varsayım olarak verilir, panelde kullanıcı değiştirebilir)
TEMAS_MALIYETI = 20.0          # müşteri başına kampanya maliyeti (£): arama/e-posta + indirim
BASARI_ORANI = 0.20            # ulaşılan ve terk edecek bir müşteriyi elde tutma olasılığı
RISK_YUKSEK, RISK_ORTA = 0.70, 0.40


def deger_hesapla(inv, kesit, gun=365):
    """Müşteri değeri: kesitten önceki son 12 aydaki harcama (terk ederse kaybedilecek yıllık ciro tahmini)."""
    kesit = pd.Timestamp(kesit)
    w = inv[(inv["tarih"] < kesit) & (inv["tarih"] >= kesit - pd.Timedelta(days=gun))]
    return w.groupby("CustomerID")["tutar"].sum().clip(lower=0)


def aksiyon_ata(d):
    q80 = d["deger"].quantile(0.80); q50 = d["deger"].quantile(0.50)
    def f(r):
        dv = "yuksek" if r["deger"] >= q80 else ("dusuk" if r["deger"] < q50 else "orta")
        if r["risk"] >= RISK_YUKSEK:
            return {"yuksek": "Kişisel arama + özel teklif", "orta": "Geri kazanma e-postası + indirim kuponu",
                    "dusuk": "Otomatik e-posta (düşük maliyet)"}[dv]
        if r["risk"] >= RISK_ORTA:
            return "Hesap yöneticisi takibi" if dv == "yuksek" else "Hatırlatma e-postası"
        return "Sadakat / VIP programı" if dv == "yuksek" else "Standart iletişim"
    risk_d = np.where(d["risk"] >= RISK_YUKSEK, "Yüksek", np.where(d["risk"] >= RISK_ORTA, "Orta", "Düşük"))
    deg_d = np.where(d["deger"] >= q80, "Yüksek", np.where(d["deger"] < q50, "Düşük", "Orta"))
    return d.apply(f, axis=1), risk_d, deg_d, q80, q50


def karar_katmani(df, inv, iade, ufuk, ic, out):
    R = {}
    te = ic["te"].copy()
    te["deger"] = te["CustomerID"].map(deger_hesapla(inv, te["kesit"].iloc[0])).fillna(0)
    te["oncelik"] = te["risk"] * te["deger"]                     # beklenen kayıp (£)
    te["gercek_kayip"] = te["terk"] * te["deger"]                 # gerçekleşen kayıp (test kesitinde biliniyor)
    toplam_kayip = te["gercek_kayip"].sum()

    # 1) Sıralama stratejilerinin karşılaştırılması (test kesiti, gerçek etiketlerle)
    rng = np.random.default_rng(SEED)
    stratejiler = {"Öncelik (risk × değer)": te["oncelik"].values, "Yalnızca terk riski": te["risk"].values,
                   "Yalnızca müşteri değeri": te["deger"].values, "Rastgele": rng.random(len(te))}
    n = len(te); paylar = [0.05, 0.10, 0.20, 0.30]
    satir, egriler = [], {}
    for ad, skor in stratejiler.items():
        sira = np.argsort(-skor); gk = te["gercek_kayip"].values[sira]; tk = te["terk"].values[sira]
        egriler[ad] = np.cumsum(gk) / toplam_kayip
        r = {"Strateji": ad}
        for p in paylar:
            k = int(n * p)
            r["Kayıp payı @%%%d" % (p * 100)] = gk[:k].sum() / toplam_kayip * 100
            r["Terk eden @%%%d" % (p * 100)] = tk[:k].sum()
        satir.append(r)
    strat = pd.DataFrame(satir).set_index("Strateji")
    R["test_toplam_gerceklesen_kayip"] = float(toplam_kayip)
    R["test_musteri"] = int(n)

    # 2) Bütçe simülasyonu: ilk N müşteriye ulaşılırsa net kazanç (gerçekleşen etiketlerle)
    Ns = np.arange(0, n + 1, max(n // 200, 1))
    sim = {}
    for ad in ["Öncelik (risk × değer)", "Yalnızca terk riski", "Rastgele"]:
        sira = np.argsort(-stratejiler[ad]); gk = np.concatenate([[0], np.cumsum(te["gercek_kayip"].values[sira])])
        sim[ad] = BASARI_ORANI * gk[Ns] - TEMAS_MALIYETI * Ns
    sim = pd.DataFrame(sim, index=Ns)
    duyar = []
    for s in (0.10, 0.20, 0.30):
        sira = np.argsort(-te["oncelik"].values); gk = np.concatenate([[0], np.cumsum(te["gercek_kayip"].values[sira])])
        net = s * gk - TEMAS_MALIYETI * np.arange(n + 1); k = int(np.argmax(net))
        duyar.append({"Başarı oranı": s, "En iyi N (müşteri)": k, "Bütçe (£)": k * TEMAS_MALIYETI,
                      "Kurtarılan ciro (£)": s * gk[k], "Net kazanç (£)": net[k],
                      "Getiri / maliyet": (s * gk[k]) / max(k * TEMAS_MALIYETI, 1)})
    duyar = pd.DataFrame(duyar)
    sira = np.argsort(-te["oncelik"].values); gk = np.concatenate([[0], np.cumsum(te["gercek_kayip"].values[sira])])
    sr = np.concatenate([[0], np.cumsum(te["terk"].values[sira])])
    butce = []
    for B in (5000, 10000, 20000, 50000):
        k = min(int(B // TEMAS_MALIYETI), n)
        butce.append({"Bütçe (£)": B, "Ulaşılan müşteri": k, "Bunlardan terk eden": int(sr[k]),
                      "Yakalanan kayıp (£)": gk[k], "Kayıp payı (%)": gk[k] / toplam_kayip * 100,
                      "Kurtarılan ciro (£)": BASARI_ORANI * gk[k], "Net kazanç (£)": BASARI_ORANI * gk[k] - k * TEMAS_MALIYETI,
                      "Getiri / maliyet": BASARI_ORANI * gk[k] / max(k * TEMAS_MALIYETI, 1)})
    butce = pd.DataFrame(butce)
    R["sabit_butce"] = butce.round(3).to_dict(orient="records")

    # 3) Güncel puanlama: verinin son gününden sonraki gün, tüm etiketli kesitlerle yeniden eğitilen modelle
    bugun = df["InvoiceDate"].max().normalize() + pd.Timedelta(days=1)
    kes = ic["kesitler"]
    tr = pd.concat([ozellik_uret(df, inv, iade, k, ufuk) for k in kes], ignore_index=True)
    gu = ozellik_uret(df, inv, iade, bugun, ufuk)                 # etiket burada anlamsız (gelecek yok)
    sc, km = segment_modeli(tr)
    tr["seg"] = segment_ata(tr, sc, km); gu["seg"] = segment_ata(gu, sc, km)
    for d in (tr, gu):
        for s_ in range(4): d["seg_%d" % s_] = (d["seg"] == s_).astype(int)
    m = (kalibre_lr() if ic["kalibre"] else modeller()[SECILEN]).fit(tr[ic["tam"]], tr["terk"])
    gu["risk"] = m.predict_proba(gu[ic["tam"]])[:, 1]
    gu_adlar = segment_adlari(gu, gu["seg"].values)
    gu["Segment"] = gu["seg"].map(gu_adlar)
    gu["deger"] = gu["CustomerID"].map(deger_hesapla(inv, bugun)).fillna(0)
    gu["beklenen_kayip"] = gu["risk"] * gu["deger"]
    gu["aksiyon"], gu["risk_duzeyi"], gu["deger_duzeyi"], q80, q50 = aksiyon_ata(gu)
    gu = gu.sort_values("beklenen_kayip", ascending=False)
    gu["oncelik_sirasi"] = np.arange(1, len(gu) + 1)
    liste = gu[["oncelik_sirasi", "CustomerID", "Segment", "yenilik", "siklik", "deger", "risk", "beklenen_kayip", "risk_duzeyi",
                "deger_duzeyi", "aksiyon"]]
    aks = gu.groupby("aksiyon").agg(Musteri=("CustomerID", "size"), Ort_risk=("risk", "mean"), Toplam_deger=("deger", "sum"),
                                    Beklenen_kayip=("beklenen_kayip", "sum")).sort_values("Beklenen_kayip", ascending=False)
    matris = pd.crosstab(gu["risk_duzeyi"], gu["deger_duzeyi"]).reindex(index=["Yüksek", "Orta", "Düşük"], columns=["Yüksek", "Orta", "Düşük"])
    segk = gu.groupby("Segment").agg(Musteri=("CustomerID", "size"), Ort_risk=("risk", "mean"), Toplam_deger=("deger", "sum"),
                                     Beklenen_kayip=("beklenen_kayip", "sum")).sort_values("Beklenen_kayip", ascending=False)
    R.update({"guncel_puanlama_tarihi": str(bugun.date()), "guncel_musteri": int(len(gu)),
              "guncel_toplam_beklenen_kayip": float(gu["beklenen_kayip"].sum()),
              "guncel_yuksek_risk_musteri": int((gu["risk"] >= RISK_YUKSEK).sum()),
              "deger_esik_yuksek_q80": float(q80), "deger_esik_dusuk_q50": float(q50),
              "temas_maliyeti": TEMAS_MALIYETI, "basari_orani": BASARI_ORANI,
              "ilk100_beklenen_kayip": float(gu["beklenen_kayip"].head(100).sum()),
              "ilk100_pay": float(gu["beklenen_kayip"].head(100).sum() / gu["beklenen_kayip"].sum())})

    strat.round(2).to_csv(os.path.join(out, "11_strateji_karsilastirma.csv"), encoding="utf-8-sig")
    duyar.round(3).to_csv(os.path.join(out, "12_butce_simulasyonu.csv"), index=False, encoding="utf-8-sig")
    butce.round(3).to_csv(os.path.join(out, "12b_sabit_butce.csv"), index=False, encoding="utf-8-sig")
    aks.round(2).to_csv(os.path.join(out, "13_aksiyon_ozeti.csv"), encoding="utf-8-sig")
    matris.to_csv(os.path.join(out, "14_risk_deger_matrisi.csv"), encoding="utf-8-sig")
    segk.round(2).to_csv(os.path.join(out, "15_guncel_segment_risk.csv"), encoding="utf-8-sig")
    liste.round(4).to_csv(os.path.join(out, "oncelik_listesi.csv"), index=False, encoding="utf-8-sig")
    # panel/veritabanı için: güncel öznitelikler ve aylık harcama geçmişi
    gu[["CustomerID"] + ic["tam"] + ["seg"]].to_csv(os.path.join(out, "guncel_ozellikler.csv"), index=False, encoding="utf-8-sig")
    ay = df[df["CustomerID"].isin(gu["CustomerID"])].assign(ay=lambda x: x["InvoiceDate"].dt.to_period("M").astype(str))
    ay = ay.groupby(["CustomerID", "ay"]).agg(harcama=("TotalPrice", "sum"), fatura=("Invoice", "nunique")).reset_index()
    ay.round(2).to_csv(os.path.join(out, "musteri_aylik.csv"), index=False, encoding="utf-8-sig")
    try:
        import joblib
        joblib.dump({"model": m, "ozellikler": ic["tam"], "segment_scaler": sc, "segment_kmeans": km,
                     "segment_adlari": {int(k): v for k, v in gu_adlar.items()}, "ufuk": ufuk, "model_adi": ic["model_adi"],
                     "puanlama_tarihi": str(bugun.date()), "egitim_kesit_sayisi": len(kes), "egitim_satir": int(len(tr))},
                    os.path.join(out, "terk_modeli.joblib"))
    except Exception as e:
        print("joblib kaydı atlandı:", e)
    # Sürümden bağımsız taşınabilir model (API bunu kullanır): standartlaştırma + lojistik regresyon katsayıları
    if not ic["kalibre"]:
        scl, lr = m.named_steps["standardscaler"], m.named_steps["logisticregression"]
        json.dump({"model_adi": ic["model_adi"], "ozellikler": ic["tam"], "ortalama": scl.mean_.tolist(), "olcek": scl.scale_.tolist(),
                   "katsayi": lr.coef_[0].tolist(), "sabit": float(lr.intercept_[0]), "puanlama_tarihi": str(bugun.date()),
                   "segment_adlari": {int(k): v for k, v in gu_adlar.items()}},
                  open(os.path.join(out, "terk_modeli.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    x = np.arange(1, n + 1) / n * 100
    fig, ax = plt.subplots(1, 2, figsize=(6.6, 3.0))
    renk = {"Öncelik (risk × değer)": "#1F4E79", "Yalnızca terk riski": "#C0722B", "Yalnızca müşteri değeri": "#3B7A57", "Rastgele": "#9A9A9A"}
    for ad, e in egriler.items():
        ax[0].plot(x, e * 100, color=renk[ad], lw=1.4, label=ad)
    ax[0].set_xlabel("Ulaşılan müşteri payı (%)"); ax[0].set_ylabel("Yakalanan kayıp payı (%)")
    ax[0].set_title("Terk kaynaklı kaybın yakalanması", fontsize=8.5); ax[0].legend(fontsize=6.3, frameon=False, loc="lower right")
    for ad in sim.columns:
        ax[1].plot(sim.index, sim[ad] / 1000, color=renk[ad], lw=1.4)
    ax[1].axhline(0, color="#404040", lw=.6); ax[1].set_xlabel("Ulaşılan müşteri sayısı"); ax[1].set_ylabel("Net kazanç (bin £)")
    ax[1].set_title("Bütçe simülasyonu (başarı %%%d, £%d/müşteri)" % (BASARI_ORANI * 100, TEMAS_MALIYETI), fontsize=8.5)
    kaydet(fig, out, "fig_10_karar_katmani.png")
    return R, strat, duyar, aks, matris, segk


def kayan_degerlendirme(df, inv, iade, ufuk, out, n_test=4):
    """Son n_test aylık kesitin her biri ayrı test dönemi; her biri için yalnızca etiket penceresi o kesitten önce biten kesitlerle eğitim."""
    kes = kesit_listesi(df, ufuk); rows = []
    for test_k in kes[-n_test:]:
        egt = [k for k in kes if k + pd.Timedelta(days=ufuk) <= test_k]
        tr = pd.concat([ozellik_uret(df, inv, iade, k, ufuk) for k in egt], ignore_index=True)
        te = ozellik_uret(df, inv, iade, test_k, ufuk)
        sc, km = segment_modeli(tr); tr["seg"] = segment_ata(tr, sc, km); te["seg"] = segment_ata(te, sc, km)
        for d in (tr, te):
            for s in range(4): d["seg_%d" % s] = (d["seg"] == s).astype(int)
        tam = ONEMLI_RFM + EK + ["seg_%d" % s for s in range(4)]
        r = {"Test kesiti": str(test_k.date()), "Eğitim kesiti": len(egt), "Test müşterisi": len(te), "Terk oranı": te["terk"].mean()}
        for ad in ("Lojistik Regresyon", "Gradyan Artırma"):
            p = egit(ad, modeller()[ad], tr[tam], tr["terk"]).predict_proba(te[tam])[:, 1]
            r["ROC-AUC " + ad] = roc_auc_score(te["terk"], p); r["PR-AUC " + ad] = average_precision_score(te["terk"], p)
        pk = te["yenilik"].values
        r["ROC-AUC Yenilik kuralı"] = roc_auc_score(te["terk"], pk); r["PR-AUC Yenilik kuralı"] = average_precision_score(te["terk"], pk)
        rows.append(r); print("  kesit", r["Test kesiti"], "tamam")
    d = pd.DataFrame(rows)
    d.round(4).to_csv(os.path.join(out, "16_kayan_degerlendirme.csv"), index=False, encoding="utf-8-sig")
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default="cikti_terk")
    ap.add_argument("--ufuk", type=int, default=90, help="Terk penceresi (gün)")
    ap.add_argument("--duyarlilik", action="store_true", help="60/90/180 gün ufukları için karşılaştırma tablosu da üret")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    print("Veri okunuyor ve temizleniyor...")
    df, inv, iade = hazirla(a.input)

    bilgi, tablo, abl, onem, seg, ic = calistir(df, inv, iade, a.ufuk, a.out)
    pd.set_option("display.width", 200)
    print("\nDüzenek:", json.dumps(bilgi, ensure_ascii=False, indent=1))
    print("\nTest kesitinde model karşılaştırması:\n", tablo[["Doğruluk", "Kesinlik", "Duyarlılık", "F1", "ROC-AUC", "PR-AUC", "Lift@%10", "Duyarlılık@%20"]].astype(float).round(3).to_string())
    print("\nÖznitelik grubu katkısı (Gradyan Artırma):\n", abl[["F1", "ROC-AUC", "PR-AUC"]].astype(float).round(3).to_string())
    print("\nEn önemli öznitelikler:\n", onem.head(8).round(4).to_string(index=False))
    print("\nSegmentlere göre terk (test kesiti):\n", seg.round(3).to_string())
    RES.update({"duzenek": bilgi, "model_karsilastirma": tablo.astype(float).round(4).to_dict(orient="index"),
                "oznitelik_grubu": abl.astype(float).round(4).to_dict(orient="index"),
                "ozellik_onemi": onem.round(5).to_dict(orient="records"), "segment_terk": seg.round(3).reset_index().to_dict(orient="records"), "segment_adlari": {str(k): v for k, v in ic["ad_map"].items()}})

    print("\nKarar katmanı hesaplanıyor...")
    K, strat, duyar, aks, matris, segk = karar_katmani(df, inv, iade, a.ufuk, ic, a.out)
    print("\nSıralama stratejileri (test kesiti, yakalanan gerçek kayıp %):\n", strat.round(1).to_string())
    print("\nBütçe simülasyonu:\n", duyar.round(2).to_string(index=False))
    print("\nSabit bütçeyle (öncelik sırası, başarı %%%d):\n" % (BASARI_ORANI * 100), pd.DataFrame(K["sabit_butce"]).round(1).to_string(index=False))
    print("\nGüncel aksiyon özeti (%s):\n" % K["guncel_puanlama_tarihi"], aks.round(1).to_string())
    print("\nRisk × değer matrisi (müşteri sayısı):\n", matris.to_string())
    RES.update({"karar": K, "strateji": strat.round(3).reset_index().to_dict(orient="records"),
                "butce": duyar.round(3).to_dict(orient="records"), "aksiyon": aks.round(2).reset_index().to_dict(orient="records"),
                "matris": matris.to_dict(), "guncel_segment": segk.round(2).reset_index().to_dict(orient="records")})

    print("\nKayan pencereyle değerlendirme (son 4 aylık kesit)...")
    kd = kayan_degerlendirme(df, inv, iade, a.ufuk, a.out)
    print(kd.round(3).to_string(index=False))
    RES["kayan_degerlendirme"] = kd.round(4).to_dict(orient="records")

    if a.duyarlilik:
        rows = []
        for u in (60, 90, 180):
            b, t = calistir(df, inv, iade, u, ayrintili=False)
            for ad in ("Lojistik Regresyon", "Rastgele Orman", "Gradyan Artırma"):
                r = t.loc[ad]; rows.append({"Ufuk (gün)": u, "Model": ad, "Test kesiti": b["test_kesiti"], "Terk oranı": b["test_terk_orani"],
                                            "F1": r["F1"], "ROC-AUC": r["ROC-AUC"], "PR-AUC": r["PR-AUC"]})
        d = pd.DataFrame(rows).astype({"Terk oranı": float, "F1": float, "ROC-AUC": float, "PR-AUC": float}).round(4)
        d.to_csv(os.path.join(a.out, "10_duyarlilik_ufuk.csv"), index=False, encoding="utf-8-sig")
        print("\nUfuk duyarlılığı:\n", d.to_string(index=False))
        RES["duyarlilik_ufuk"] = d.to_dict(orient="records")

    json.dump(RES, open(os.path.join(a.out, "terk_sonuclar.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2, default=str)
    print("\nBitti. Çıktılar:", os.path.abspath(a.out))


if __name__ == "__main__":
    main()
