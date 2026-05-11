"""
simulasyon.py — Sanal Portföy Simülasyonu (v2 - Profesyonel + YZ Öğrenme Entegrasyonu)

Yeni özellikler:
  - Partial sell (yarı sat, kalan trail etsin)
  - Çıkış sebepleri detaylı (TRAILING_STOP, BREAKEVEN, PARTIAL_TP, vb.)
  - Risk yönetimi entegrasyonu
  - 🧠 YAPAY ZEKA ÖĞRENME: Kapanan her işlem otomatik olarak eğitim havuzuna yazılır
"""

import sqlite3
import os
import csv
from datetime import datetime
from config import DB_PATH

BASLANGIC_SERMAYE = 1000.0
ISLEM_MIKTARI    = 50.0
MAX_ACIK_SIM     = 50

# 🧠 YZ ÖĞRENME HAVUZU YOLU
OGRENME_CSV = "data/ai_models/ogrenme_havuzu.csv"
os.makedirs(os.path.dirname(OGRENME_CSV), exist_ok=True)


def _geri_bildirim_yaz(sembol, giris_fiyati, giris_zamani, cikis_fiyati, cikis_zamani, kz_pct, kz_usdt, sebep):
    """Kapanan her pozisyonu YZ öğrenme havuzuna yazar."""
    dosya_yeni = not os.path.exists(OGRENME_CSV)
    with open(OGRENME_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if dosya_yeni:
            writer.writerow(["timestamp", "sembol", "giris_zamani", "giris_fiyati", 
                             "cikis_fiyati", "kz_pct", "kz_usdt", "cikis_sebebi"])
        writer.writerow([datetime.now().isoformat(), sembol, giris_zamani, giris_fiyati, 
                         cikis_fiyati, round(kz_pct, 4), round(kz_usdt, 4), sebep])


def baglanti():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def tablolari_olustur():
    conn = baglanti()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS sim_pozisyonlar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sembol TEXT NOT NULL,
            ema_uzunluk REAL,
            most_pct REAL,
            giris_fiyati REAL,
            giris_zamani TEXT,
            cikis_fiyati REAL,
            cikis_zamani TEXT,
            miktar_usdt REAL,
            kar_zarar_usdt REAL,
            kar_zarar_pct REAL,
            cikis_sebebi TEXT,
            durum TEXT DEFAULT 'ACIK'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS sim_ayarlar (
            anahtar TEXT PRIMARY KEY,
            deger TEXT
        )
    """)
    c.execute("INSERT OR IGNORE INTO sim_ayarlar VALUES ('baslangic_sermaye', ?)",
              (str(BASLANGIC_SERMAYE),))
    conn.commit()
    conn.close()


def sim_pozisyon_ac(sembol, ema, pct, fiyat, miktar=None):
    """Sinyal gelince sanal pozisyon açar (limit kontrolü ile)."""
    if miktar is None:
        miktar = ISLEM_MIKTARI

    conn = baglanti()
    c = conn.cursor()
    c.execute("SELECT 1 FROM sim_pozisyonlar WHERE sembol=? AND durum='ACIK'", (sembol,))
    if c.fetchone():
        conn.close()
        return False

    c.execute("SELECT COUNT(*) FROM sim_pozisyonlar WHERE durum='ACIK'")
    if c.fetchone()[0] >= MAX_ACIK_SIM:
        conn.close()
        return False

    c.execute("""
        INSERT INTO sim_pozisyonlar
            (sembol, ema_uzunluk, most_pct, giris_fiyati, giris_zamani, miktar_usdt, durum)
        VALUES (?, ?, ?, ?, ?, ?, 'ACIK')
    """, (sembol, ema, pct, fiyat, datetime.now().isoformat(), miktar))
    conn.commit()
    conn.close()
    return True


def sim_pozisyon_kapat(sembol, cikis_fiyati, sebep, oran=1.0):
    """
    Pozisyonu (oran) kadar kapatır.
    oran=1.0 → tamamen kapat
    oran=0.5 → yarısını kapat (partial TP)
    """
    conn = baglanti()
    c = conn.cursor()
    c.execute("SELECT * FROM sim_pozisyonlar WHERE sembol=? AND durum='ACIK'", (sembol,))
    row = c.fetchone()
    if not row:
        conn.close()
        return None

    row = dict(row)
    kapatilan_miktar = row['miktar_usdt'] * oran
    kalan_miktar = row['miktar_usdt'] - kapatilan_miktar
    cikis_zamani = datetime.now().isoformat()

    kz_pct  = ((cikis_fiyati - row['giris_fiyati']) / row['giris_fiyati']) * 100
    kz_usdt = kapatilan_miktar * (kz_pct / 100)

    if oran >= 0.99:
        # Tamamen kapat
        c.execute("""
            UPDATE sim_pozisyonlar SET
                cikis_fiyati=?, cikis_zamani=?,
                kar_zarar_usdt=?, kar_zarar_pct=?,
                cikis_sebebi=?, durum='KAPALI'
            WHERE sembol=? AND durum='ACIK'
        """, (cikis_fiyati, cikis_zamani,
              round(kz_usdt, 4), round(kz_pct, 4),
              sebep, sembol))
    else:
        # Kısmi kapat: önce kapanan kısmı KAPALI olarak yaz, sonra orijinali güncelle
        c.execute("""
            INSERT INTO sim_pozisyonlar
                (sembol, ema_uzunluk, most_pct, giris_fiyati, giris_zamani,
                 cikis_fiyati, cikis_zamani, miktar_usdt,
                 kar_zarar_usdt, kar_zarar_pct, cikis_sebebi, durum)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'KAPALI')
        """, (row['sembol'], row['ema_uzunluk'], row['most_pct'],
              row['giris_fiyati'], row['giris_zamani'],
              cikis_fiyati, cikis_zamani,
              round(kapatilan_miktar, 4),
              round(kz_usdt, 4), round(kz_pct, 4), sebep))

        # Kalan miktarla pozisyonu güncelle (hala ACIK)
        c.execute("""
            UPDATE sim_pozisyonlar SET miktar_usdt=?
            WHERE sembol=? AND durum='ACIK'
        """, (round(kalan_miktar, 4), sembol))

    conn.commit()
    conn.close()

    # 🧠 ÖĞRENME: Sonucu CSV havuzuna yaz
    _geri_bildirim_yaz(sembol, row['giris_fiyati'], row['giris_zamani'], 
                       cikis_fiyati, cikis_zamani, kz_pct, kz_usdt, sebep)
    
    return round(kz_pct, 2), round(kz_usdt, 2)


def sim_acik_pozisyonlar():
    conn = baglanti()
    c = conn.cursor()
    c.execute("SELECT * FROM sim_pozisyonlar WHERE durum='ACIK' ORDER BY giris_zamani DESC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def sim_istatistikler():
    conn = baglanti()
    c = conn.cursor()
    c.execute("""
        SELECT
            COUNT(*) as toplam,
            SUM(CASE WHEN kar_zarar_pct > 0 THEN 1 ELSE 0 END) as kazanilan,
            SUM(CASE WHEN kar_zarar_pct <= 0 THEN 1 ELSE 0 END) as kaybedilen,
            ROUND(SUM(kar_zarar_usdt), 2) as toplam_kar_usdt,
            ROUND(AVG(kar_zarar_pct), 2) as ort_kar_pct,
            ROUND(MAX(kar_zarar_pct), 2) as en_iyi,
            ROUND(MIN(kar_zarar_pct), 2) as en_kotu
        FROM sim_pozisyonlar WHERE durum='KAPALI'
    """)
    stats = dict(c.fetchone())

    c.execute("""
        SELECT * FROM sim_pozisyonlar WHERE durum='KAPALI'
        ORDER BY cikis_zamani DESC LIMIT 15
    """)
    son_islemler = [dict(r) for r in c.fetchall()]
    conn.close()
    return stats, son_islemler