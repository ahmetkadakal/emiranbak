"""
veritabani.py — SQLite veritabanı
Manuel mod: emir yok, sadece sinyal takibi ve rehber tablo.
"""

import sqlite3
import os
from datetime import datetime
from config import DB_PATH


def baglanti_al():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def tablolari_olustur():
    conn = baglanti_al()
    c = conn.cursor()

    # Backtest sonuçları
    c.execute("""
        CREATE TABLE IF NOT EXISTS rehber_tablo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sembol TEXT NOT NULL,
            ema_uzunluk REAL NOT NULL,
            most_pct REAL NOT NULL,
            islem_sayisi INTEGER DEFAULT 0,
            basarili_sayisi INTEGER DEFAULT 0,
            basari_orani REAL DEFAULT 0,
            ortalama_kar REAL DEFAULT 0,
            son_guncelleme TEXT,
            UNIQUE(sembol, ema_uzunluk, most_pct)
        )
    """)

    # AL sinyalleri (manuel takip için)
    c.execute("""
        CREATE TABLE IF NOT EXISTS al_sinyalleri (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sembol TEXT NOT NULL,
            ema_uzunluk REAL,
            most_pct REAL,
            fiyat REAL,
            sinyal_zamani TEXT,
            backtest_kar REAL,
            backtest_basari REAL,
            durum TEXT DEFAULT 'BEKLIYOR'
        )
    """)

    # Takip listesi (kullanıcının manuel girdiği pozisyonlar)
    c.execute("""
        CREATE TABLE IF NOT EXISTS takip_listesi (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sembol TEXT NOT NULL UNIQUE,
            ema_uzunluk REAL,
            most_pct REAL,
            giris_fiyati REAL,
            giris_zamani TEXT,
            durum TEXT DEFAULT 'ACIK'
        )
    """)

    # Kara liste
    c.execute("""
        CREATE TABLE IF NOT EXISTS kara_liste (
            sembol TEXT PRIMARY KEY,
            sebep TEXT,
            ekleme_tarihi TEXT
        )
    """)

    conn.commit()
    conn.close()
    print("[DB] Tablolar hazır.")


def kara_listede_mi(sembol):
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("SELECT 1 FROM kara_liste WHERE sembol = ?", (sembol,))
    sonuc = c.fetchone() is not None
    conn.close()
    return sonuc


def kara_listeye_ekle(sembol, sebep=""):
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO kara_liste VALUES (?, ?, ?)",
              (sembol, sebep, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def rehber_tablo_guncelle(sembol, ema, pct, islem, basarili, oran, ort_kar):
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("""
        INSERT INTO rehber_tablo
            (sembol, ema_uzunluk, most_pct, islem_sayisi, basarili_sayisi,
             basari_orani, ortalama_kar, son_guncelleme)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(sembol, ema_uzunluk, most_pct) DO UPDATE SET
            islem_sayisi=excluded.islem_sayisi,
            basarili_sayisi=excluded.basarili_sayisi,
            basari_orani=excluded.basari_orani,
            ortalama_kar=excluded.ortalama_kar,
            son_guncelleme=excluded.son_guncelleme
    """, (sembol, ema, pct, islem, basarili, oran, ort_kar,
          datetime.now().isoformat()))
    conn.commit()
    conn.close()


def basarili_stratejiler(min_kar, min_islem, min_oran):
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("""
        SELECT * FROM rehber_tablo
        WHERE ortalama_kar >= ? AND basarili_sayisi >= ? AND basari_orani >= ?
        ORDER BY ortalama_kar DESC
    """, (min_kar, min_islem, min_oran))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def al_sinyali_kaydet(sembol, ema, pct, fiyat, bt_kar, bt_basari):
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("""
        INSERT INTO al_sinyalleri
            (sembol, ema_uzunluk, most_pct, fiyat, sinyal_zamani,
             backtest_kar, backtest_basari)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (sembol, ema, pct, fiyat, datetime.now().isoformat(), bt_kar, bt_basari))
    conn.commit()
    conn.close()


def son_al_sinyali_zamani(sembol):
    """Bu sembol için son AL sinyali ne zaman verildi?"""
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("""
        SELECT sinyal_zamani FROM al_sinyalleri
        WHERE sembol = ? ORDER BY sinyal_zamani DESC LIMIT 1
    """, (sembol,))
    row = c.fetchone()
    conn.close()
    return row["sinyal_zamani"] if row else None


def takip_listesini_al():
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("SELECT * FROM takip_listesi WHERE durum = 'ACIK'")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def takibe_ekle(sembol, ema, pct, giris_fiyati):
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO takip_listesi
            (sembol, ema_uzunluk, most_pct, giris_fiyati, giris_zamani, durum)
        VALUES (?, ?, ?, ?, ?, 'ACIK')
    """, (sembol, ema, pct, giris_fiyati, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def takipten_cikar(sembol):
    conn = baglanti_al()
    c = conn.cursor()
    c.execute("UPDATE takip_listesi SET durum='KAPALI' WHERE sembol=?", (sembol,))
    conn.commit()
    conn.close()
