"""
gercek_ogrenme.py — Gerçek Öz Öğrenme Motoru

trade_feedback.csv'deki GERÇEK işlem sonuçlarından öğrenir.
Artık "piyasada ne olmuş" değil, "BİZİM BOT ne kazandı/kaybetti" öğretilir.

Akış:
1. trade_feedback.csv oku → gerçek kazanan/kaybeden işlemler
2. Her işlemin GİRİŞ ANINDA hangi indikatör değerleri vardı? → KuCoin'den çek
3. Kazanan işlem = etiket 1, Kaybeden = etiket 0
4. XGBoost'u BU VERİYLE eğit
5. Eski modelden iyiyse değiştir
"""

import os
import csv
import time
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

try:
    from indikatörler import (hesapla_ema, hesapla_most, hesapla_iftstoch,
                                hesapla_macd, hesapla_atr, hesapla_stoch)
except ImportError:
    pass

_KOKU = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) if '__file__' in dir() else os.getcwd()
MODEL_DIZINI = os.path.join(_KOKU, "data", "ai_models")
FEEDBACK_CSV = os.path.join(MODEL_DIZINI, "trade_feedback.csv")


def feedback_oku() -> list:
    """
    trade_feedback.csv'yi okur.
    Döner: [{'sembol', 'giris_zamani', 'giris_fiyat', 'cikis_fiyat', 'kz_pct', 'sebep'}, ...]
    """
    if not os.path.exists(FEEDBACK_CSV):
        return []

    islemler = []
    with open(FEEDBACK_CSV, 'r', encoding='utf-8') as f:
        for satir in f:
            satir = satir.strip()
            if not satir:
                continue
            # İlk 6 virgülden böl, geri kalan sebep
            parcalar = satir.split(',', 6)
            if len(parcalar) < 6:
                continue
            try:
                islemler.append({
                    'tarih':        parcalar[0],
                    'sembol':       parcalar[1],
                    'giris_zamani': parcalar[2],
                    'giris_fiyat':  float(parcalar[3]),
                    'cikis_fiyat':  float(parcalar[4]),
                    'kz_pct':       float(parcalar[5]),
                    'sebep':        parcalar[6] if len(parcalar) > 6 else ''
                })
            except (ValueError, IndexError):
                continue

    return islemler


def ozellikleri_cikar_geri(df: pd.DataFrame, hedef_zaman: str) -> pd.Series:
    """
    Belirli bir zamana en yakın bardaki indikatör değerlerini döndürür.
    Yani "giriş anında indikatörler nasıldı?" sorusunu cevaplar.
    """
    try:
        hedef = pd.to_datetime(hedef_zaman)
        # En yakın barı bul
        farklar = (df['ts'] - hedef).abs()
        en_yakin_idx = farklar.idxmin()

        if en_yakin_idx < 50:
            return None

        df_sub = df.iloc[:en_yakin_idx + 1].copy()

        f = {}
        f['return_1']  = df_sub['close'].pct_change(1).iloc[-1]
        f['return_3']  = df_sub['close'].pct_change(3).iloc[-1]
        f['return_6']  = df_sub['close'].pct_change(6).iloc[-1]
        f['return_12'] = df_sub['close'].pct_change(12).iloc[-1]
        f['return_24'] = df_sub['close'].pct_change(24).iloc[-1]

        vol_mean = df_sub['vol'].rolling(20).mean().iloc[-1]
        f['vol_ma_ratio'] = df_sub['vol'].iloc[-1] / (vol_mean + 1e-10)
        f['vol_change']   = df_sub['vol'].pct_change().iloc[-1]

        f['atr']     = float(hesapla_atr(df_sub, 14).iloc[-1])
        f['atr_pct'] = f['atr'] / (df_sub['close'].iloc[-1] + 1e-10) * 100
        f['volatility'] = df_sub['close'].pct_change().rolling(20).std().iloc[-1] * 100

        ema8  = hesapla_ema(df_sub['close'], 8).iloc[-1]
        ema21 = hesapla_ema(df_sub['close'], 21).iloc[-1]
        ema50 = hesapla_ema(df_sub['close'], 50).iloc[-1]
        close = df_sub['close'].iloc[-1]
        f['ema_8_dist']  = (close - ema8)  / (close + 1e-10) * 100
        f['ema_21_dist'] = (close - ema21) / (close + 1e-10) * 100
        f['ema_50_dist'] = (close - ema50) / (close + 1e-10) * 100
        f['ema_cross']   = (ema8 - ema21)  / (close + 1e-10) * 100

        macd = hesapla_macd(df_sub, 12, 26, 9)
        f['macd_hist']   = float(macd.histogram.iloc[-1])
        f['macd_line']   = float(macd.macd.iloc[-1])
        f['macd_signal'] = float(macd.signal.iloc[-1])

        f['iftstoch'] = float(hesapla_iftstoch(df_sub, 5, 9).inv.iloc[-1])
        f['stoch']    = float(hesapla_stoch(df_sub, 14).iloc[-1])

        bb_mean = df_sub['close'].rolling(20).mean().iloc[-1]
        bb_std  = df_sub['close'].rolling(20).std().iloc[-1]
        f['bb_position'] = (close - bb_mean) / (bb_std * 2 + 1e-10)
        f['bb_width']    = (bb_std * 4) / (bb_mean + 1e-10) * 100

        f['high_low_range'] = (df_sub['high'].iloc[-1] - df_sub['low'].iloc[-1]) / (close + 1e-10) * 100
        f['close_position'] = (close - df_sub['low'].iloc[-1]) / (df_sub['high'].iloc[-1] - df_sub['low'].iloc[-1] + 1e-10)

        # NaN/Inf temizle
        for k, v in f.items():
            if not np.isfinite(v):
                f[k] = 0.0

        return pd.Series(f)

    except Exception:
        return None


def gercek_egitim_verisi_hazirla(mum_verisi_fn) -> tuple:
    """
    trade_feedback.csv'deki GERÇEK işlemlerden eğitim verisi üretir.
    
    Etiketleme:
    - kz_pct > 0 → kazanan → etiket 1
    - kz_pct <= 0 → kaybeden → etiket 0
    
    Bu gerçek öğrenme! Bot kendi hatalarından öğreniyor.
    """
    islemler = feedback_oku()
    if len(islemler) < 20:
        print(f"  Yetersiz işlem: {len(islemler)} (min 20)")
        return None, None

    print(f"  {len(islemler)} gerçek işlem okundu.")
    kazanan = sum(1 for i in islemler if i['kz_pct'] > 0)
    kaybeden = sum(1 for i in islemler if i['kz_pct'] <= 0)
    print(f"  Kazanan: {kazanan}, Kaybeden: {kaybeden}")

    X_list, y_list = [], []
    basarili = 0
    basarisiz = 0

    # Unique semboller için veri çek
    sembol_cache = {}
    for islem in islemler:
        sembol = islem['sembol']
        if sembol not in sembol_cache:
            try:
                df = mum_verisi_fn(sembol, limit=500)
                if not df.empty and len(df) > 100:
                    sembol_cache[sembol] = df
                time.sleep(0.1)
            except Exception:
                pass

    print(f"  {len(sembol_cache)} sembol için veri çekildi.")

    for islem in islemler:
        sembol = islem['sembol']
        if sembol not in sembol_cache:
            basarisiz += 1
            continue

        df = sembol_cache[sembol]
        ozellikler = ozellikleri_cikar_geri(df, islem['giris_zamani'])

        if ozellikler is None:
            basarisiz += 1
            continue

        # GERÇEK ETİKET: kazandı mı kaybetti mi?
        etiket = 1 if islem['kz_pct'] > 0 else 0

        X_list.append(ozellikler.values)
        y_list.append(etiket)
        basarili += 1

    print(f"  Eğitim verisi: {basarili} başarılı, {basarisiz} başarısız")

    if len(X_list) < 20:
        return None, None

    cols = ozellikler.index.tolist() if ozellikler is not None else []
    X = pd.DataFrame(X_list, columns=cols)
    X = X.replace([np.inf, -np.inf], np.nan).fillna(0).clip(-1e10, 1e10)
    y = np.array(y_list)

    return X, y

def gercek_ogrenme_calistir(mum_verisi_fn, semboller):
    """
    Ana fonksiyon — robot6_ogretmen.py bunu çağırır.
    Gerçek işlem verisiyle modeli eğitir. (Overfitting Korumalı)
    """
    from yapay_zeka import (XGBoostPuanlayici, LSTMTahmin,
                              XGB_MODEL_PATH, LSTM_MODEL_PATH,
                              OGRENME_LOG, egit_butun_modelleri)
    from sklearn.model_selection import train_test_split
    import shutil
    import json

    print("🎯 GERÇEK ÖZ ÖĞRENME başladı...")
    print("   (Botun kendi kazanan/kaybeden işlemlerinden öğreniyor)")

    # Gerçek eğitim verisi hazırla
    print("\n📊 Gerçek işlem verisi hazırlanıyor...")
    X, y = gercek_egitim_verisi_hazirla(mum_verisi_fn)

    if X is None or len(X) < 20:
        print("⏸ Yetersiz gerçek işlem verisi. Standart eğitime geçiliyor...")
        egit_butun_modelleri(semboller[:100], mum_verisi_fn)
        return False

    # ✅ KRİTİK DÜZELTME: Veriyi Eğitim ve Test olarak ayır
    # %80 eğitim, %20 test. Sınıf dengesini koru (stratify)
    if len(np.unique(y)) > 1:
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, stratify=y, random_state=42
        )
    else:
        X_train, X_test, y_train, y_test = X, X, y, y # Fallback (nadir durum)

    print(f"  📦 Eğitim seti: {len(X_train)} örnek | Test seti: {len(X_test)} örnek")

    # Eski model skoru (GÖRMEDİĞİ test verisi üzerinde ölç)
    eski_xgb = XGBoostPuanlayici()
    eski_skor = 0.0
    if eski_xgb.yukle():
        try:
            preds = eski_xgb.model.predict(X_test.values.astype(np.float32))
            eski_skor = float((preds == y_test).mean())
        except Exception:
            eski_skor = 0.0
    print(f"  📉 Eski model (TEST) skoru: {eski_skor:.3f}")

    # Yeni modeli SADECE eğitim setiyle eğit
    print("\n🌲 XGBoost gerçek işlemlerle eğitiliyor...")
    yeni_xgb = XGBoostPuanlayici()
    if not yeni_xgb.egit(X_train, y_train):
        print("⚠️ XGBoost eğitimi başarısız.")
        return False

    # Yeni modeli GÖRMEDİĞİ test setiyle ölç
    yeni_skor = float((yeni_xgb.model.predict(X_test.values.astype(np.float32)) == y_test).mean())
    print(f"  📈 Yeni model (TEST) skoru: {yeni_skor:.3f}")

    kazanc_orani = y.sum() / len(y) * 100
    print(f"  Gerçek kazanç oranı: %{kazanc_orani:.1f}")

    # Karşılaştır (Artık gerçekçi test skorlarına göre karar ver)
    if yeni_skor < eski_skor * 0.92:
        print(f"⚠️ Yeni model daha kötü ({yeni_skor:.3f} < {eski_skor:.3f}×0.92). İptal.")
        return False

    # Güvenli değiştir
    for p in [XGB_MODEL_PATH, LSTM_MODEL_PATH]:
        if os.path.exists(p):
            shutil.copy2(p, p + ".bak")

    yeni_xgb.kaydet()

    # LSTM de eğit (piyasa verisiyle)
    print("\n🧠 LSTM piyasa verisiyle güncelleniyor...")
    df_listesi = []
    for sym in semboller[:100]:
        try:
            df = mum_verisi_fn(sym, limit=200)
            if not df.empty and len(df) > 100:
                df_listesi.append(df)
        except Exception:
            continue

    yeni_lstm = LSTMTahmin()
    if df_listesi and yeni_lstm.egit(df_listesi, epochs=20):
        yeni_lstm.kaydet()
        print("  ✅ LSTM güncellendi.")

    # Log
    with open(OGRENME_LOG, "w") as f:
        json.dump({
            "son_guncelleme": datetime.now().isoformat(),
            "ogrenme_turu": "GERCEK_ISLEMLER",
            "islem_sayisi": len(X),
            "kazanan": int(y.sum()),
            "kaybeden": int(len(y) - y.sum()),
            "eski_skor": round(eski_skor, 4),
            "yeni_skor": round(yeni_skor, 4),
            "kazanc_orani_pct": round(kazanc_orani, 1)
        }, f, indent=2)

    print(f"\n✅ GERÇEK ÖĞRENME TAMAMLANDI!")
    print(f"   {len(X)} işlem | Kazanan: {int(y.sum())} | Kaybeden: {int(len(y)-y.sum())}")
    print(f"   TEST Skoru: {eski_skor:.3f} → {yeni_skor:.3f}")
    return True