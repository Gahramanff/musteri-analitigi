# Veri Odaklı Müşteri Analitiği Tasarımı

**BSM 401 Bilgisayar Mühendisliği Tasarımı · Sakarya Üniversitesi · 2026-2027 Güz**  
Öğrenci: Elmir GAHRAMANOV (B231210553) · Danışman: Doç. Dr. Serap ÇAKAR KAMAN

Online Retail II verisinden (UCI, 2009–2011) başlayarak müşterileri segmentlere ayıran, önümüzdeki 90 günde
alışverişi bırakma (terk) olasılığını tahmin eden ve sınırlı bir elde tutma bütçesinin hangi müşterilere
harcanması gerektiğini öneren bir karar destek sistemi.

| Katman | Dosya | Görev |
|---|---|---|
| Segmentasyon | `rfm_analiz.py` | Temizleme, iptal eşleştirmesi, RFM, K-Means (k = 4) |
| Terk modeli ve karar katmanı | `terk_modeli.py` | Zaman bazlı lojistik regresyon, kayan değerlendirme, beklenen kayıp, bütçe simülasyonu |
| Veritabanı | `veritabani.py`, `veri_yukle.py` | SQLAlchemy şeması; SQLite (varsayılan) veya PostgreSQL |
| API | `api.py` | FastAPI REST servisi (`/docs` adresinde belge) |
| Panel | `panel/` | React + Recharts karar destek paneli |
| Testler | `testler/` | pytest ile 37 birim ve bütünleşik test |

## Çalıştırma

```
pip install -r requirements.txt
python rfm_analiz.py --input online_retail_II.xlsx --out cikti --k 4
python terk_modeli.py --input online_retail_II.xlsx --out cikti_terk
python veri_yukle.py
uvicorn api:app --port 8000
```

Panel kaynak kodu `panel/src` altındadır; `cd panel && npm install && npm run build` ile derlenir ve API tarafından
`http://127.0.0.1:8000` adresinde sunulur. Testler: `pip install pytest httpx` ardından `python -m pytest testler -q`.

Ham veri dosyası ve veritabanı dosyası depoya eklenmemiştir. Veri seti: Chen, D. (2019). *Online Retail II*.
UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D

Sürüm notu: Geliştirme sırasında sürümler ara rapor aşamalarına göre ayrı dosyalar olarak saklanmış, proje
sonunda bu depoya aşama aşama aktarılmıştır.
