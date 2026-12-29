@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Musteri Analitigi Sistemi ===
echo [1/4] Python paketleri kontrol ediliyor...
python -m pip install -r requirements.txt --quiet --disable-pip-version-check
if errorlevel 1 (echo Python bulunamadi ya da paketler kurulamadi. Python 3.10+ kurulu olmali. & pause & exit /b 1)
if not exist "cikti_terk\oncelik_listesi.csv" (
  if not exist "online_retail_II.xlsx" (echo online_retail_II.xlsx bulunamadi. BENIOKU.txt dosyasina bakin. & pause & exit /b 1)
  echo [2/4] Analiz calistiriliyor - birkac dakika surebilir...
  python rfm_analiz.py --input online_retail_II.xlsx --out cikti --k 4
  python terk_modeli.py --input online_retail_II.xlsx --out cikti_terk --duyarlilik
) else (echo [2/4] Analiz ciktilari hazir, atlandi.)
echo [3/4] Veritabani yukleniyor...
python veri_yukle.py
if errorlevel 1 (pause & exit /b 1)
echo [4/4] Sunucu baslatiliyor: http://127.0.0.1:8000   (kapatmak icin bu pencerede Ctrl+C)
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
python -m uvicorn api:app --host 127.0.0.1 --port 8000
pause
