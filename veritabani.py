# -*- coding: utf-8 -*-
"""Veritabanı bağlantısı ve tablo şeması.

Varsayılan: proje klasöründe SQLite dosyası (kurulum gerektirmez).
PostgreSQL için DATABASE_URL ortam değişkeni verilir, örn.:
    set DATABASE_URL=postgresql+psycopg2://kullanici:sifre@localhost:5432/musteri_analitigi
"""
import os
from sqlalchemy import (create_engine, MetaData, Table, Column, Integer, Float, String, Text, Index)

KOK = os.path.dirname(os.path.abspath(__file__))
DB_URL = os.environ.get("DATABASE_URL", "sqlite:///" + os.path.join(KOK, "musteri_analitigi.db"))
engine = create_engine(DB_URL, future=True, pool_pre_ping=True)
meta = MetaData()

OZELLIKLER = ["yenilik", "siklik", "parasal", "ort_siparis", "musteri_yasi", "ort_aralik", "tek_alisveris", "urun_cesidi",
              "iade_orani", "siklik_son90", "siklik_onceki90", "parasal_son90", "trend_siklik",
              "seg_0", "seg_1", "seg_2", "seg_3"]

musteri = Table(
    "musteri", meta,
    Column("customer_id", Integer, primary_key=True),
    Column("oncelik_sirasi", Integer, index=True),
    Column("segment", String(40), index=True),
    Column("yenilik", Integer), Column("siklik", Integer),
    Column("deger", Float), Column("risk", Float), Column("beklenen_kayip", Float),
    Column("risk_duzeyi", String(10), index=True), Column("deger_duzeyi", String(10)),
    Column("aksiyon", String(60), index=True),
)

musteri_ozellik = Table(
    "musteri_ozellik", meta,
    Column("customer_id", Integer, primary_key=True),
    *[Column(c, Float) for c in OZELLIKLER],
    Column("seg", Integer),
)

musteri_aylik = Table(
    "musteri_aylik", meta,
    Column("customer_id", Integer, primary_key=True),
    Column("ay", String(7), primary_key=True),
    Column("harcama", Float), Column("fatura", Integer),
)

rfm_segment = Table(
    "rfm_segment", meta,
    Column("customer_id", Integer, primary_key=True),
    Column("recency", Integer), Column("frequency", Integer), Column("monetary", Float),
    Column("kume", Integer), Column("segment", String(40), index=True),
)

model_metrik = Table(
    "model_metrik", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tablo", String(40), index=True),     # karsilastirma | kayan | kalibrasyon | ufuk
    Column("satir", String(80)),
    Column("veri", Text),                         # JSON
)

ayar = Table(
    "ayar", meta,
    Column("anahtar", String(60), primary_key=True),
    Column("deger", Text),
)
