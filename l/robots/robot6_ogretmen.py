"""
robot6_ogretmen.py — Öğretmen Robot v3
Direkt CSV okur, dışa bağımlılık yok.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logging, json, shutil
import numpy as np
import pandas as pd
from config import LOG_PATH
from binance_client import tum_usdt_sembolleri, mum_verisi_al
from yapay_zeka import (XGBoostPuanlayici, LSTMTahmin, ozellikleri_cikar,
                         XGB_MODEL_PATH, LSTM_MODEL_PATH, OGRENME_LOG)
from telegram_bot import _gonder

os.makedirs(LOG_PATH, exist_ok=True)
logging.basicConfig(filename=os.path.join(LOG_PATH, "ogretmen.log"), level=logging.INFO,
                    format="%(asctime)s [OGRETMEN] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
logging.getLogger().addHandler(logging.StreamHandler())
log = logging.getLogger()

# CSV yolu — mutlak
KOKU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEEDBACK_CSV = os.path.join(KOKU, "data", "ai_models", "trade_feedback.csv")


def feedback_oku():
    if not os.path.exists(FEEDBACK_CSV):
        log.info(f"CSV bulunamadı: {FEEDBACK_CSV}")
        return []
    islemler = []
    with open(FEEDBACK_CSV, 'r', encoding='utf-8') as f:
        for satir in f:
            satir = satir.strip()
            if not satir:
                continue
            p = satir.split(',', 6)
            if len(p) < 6:
                continue
            try:
                islemler.append({
                    'tarih': p[0], 'sembol': p[1],
                    'giris_zamani': p[2],
                    'giris_fiyat': float(p[3]),
                    'cikis_fiyat': float(p[4]),
                    'kz_pct': float(p[5]),
                    'sebep': p[6] if len(p) > 6 else ''
                })
            except Exception:
                continue
    return islemler


def egitim_verisi_hazirla(islemler, mum_verisi_fn):
    """Gerçek işlemlerden XGBoost eğitim verisi üretir."""
    import time
    sembol_cache = {}
    X_list, y_list = [], []

    # Unique semboller için veri çek
    for islem in islemler:
        sem = islem['sembol']
        if sem not in sembol_cache:
            try:
                df = mum_verisi_fn(sem, limit=500)
                if not df.empty and len(df) > 50:
                    sembol_cache[sem] = df
                time.sleep(0.05)
            except Exception:
                pass

    log.info(f"  {len(sembol_cache)} sembol verisi çekildi.")

    for islem in islemler:
        sem = islem['sembol']
        if sem not in sembol_cache:
            continue

        df = sembol_cache[sem]

        # Giriş zamanına en yakın barı bul
        try:
            hedef = pd.to_datetime(islem['giris_zamani'])
            farklar = (pd.to_datetime(df['ts']) - hedef).abs()
            idx = farklar.idxmin()
            if idx < 50:
                continue
            df_sub = df.iloc[:idx+1].copy()
            oz = ozellikleri_cikar(df_sub)
            if oz.empty:
                continue
            X_list.append(oz.iloc[-1].values)
            y_list.append(1 if islem['kz_pct'] > 0 else 0)
        except Exception:
            continue

    if not X_list:
        return None, None

    cols = oz.columns.tolist()
    X = pd.DataFrame(X_list, columns=cols)
    X = X.replace([np.inf, -np.inf], np.nan).fillna(0).clip(-1e10, 1e10)
    return X, np.array(y_list)

def calistir():
    log.info("="*60 + "\nOgretmen v3 basladi.")
    log.info(f"CSV yolu: {FEEDBACK_CSV}")

    islemler = feedback_oku()
    log.info(f"Gercek islem sayisi: {len(islemler)}")

    if len(islemler) < 20:
        log.info(f"Min 20 islem gerekli (su an {len(islemler)}), atlaniyor.")
        return

    kazanan = sum(1 for i in islemler if i['kz_pct'] > 0)
    kaybeden = len(islemler) - kazanan
    log.info(f"Kazanan: {kazanan}, Kaybeden: {kaybeden}")

    try:
        semboller = tum_usdt_sembolleri()
    except Exception as e:
        log.error(f"Sembol listesi hatasi: {e}")
        return

    log.info("Egitim verisi hazirlaniyor...")
    X, y = egitim_verisi_hazirla(islemler, mum_verisi_al)

    if X is None or len(X) < 20:
        log.info("Yetersiz egitim verisi.")
        return

    log.info(f"Egitim verisi: {len(X)} ornek")
    
    # ✅ KRİTİK DÜZELTME: Veriyi Eğitim ve Test olarak ayır (Overfitting Koruması)
    from sklearn.model_selection import train_test_split
    
    if len(np.unique(y)) > 1:
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, stratify=y, random_state=42
        )
    else:
        # Nadir durum: Sadece tek sınıf varsa (hepsi kazanan/kaybeden)
        X_train, X_test, y_train, y_test = X, X, y, y

    log.info(f"📦 Eğitim: {len(X_train)} | Test: {len(X_test)} örnek")

    # ── ESKİ MODELİ TEST ET (Görmediği veri üzerinde) ──
    eski_xgb = XGBoostPuanlayici()
    eski_skor = 0.0
    if eski_xgb.yukle():
        try:
            preds = eski_xgb.model.predict(X_test.values.astype(np.float32))
            eski_skor = float((preds == y_test).mean())
        except Exception as e:
            log.warning(f"Eski model test hatasi: {e}")
            eski_skor = 0.0
    log.info(f"📉 Eski model (TEST) skoru: {eski_skor:.3f}")

    # ── YENİ MODELİ EĞİT (Sadece eğitim seti ile) ──
    log.info("\n🌲 XGBoost gerçek işlemlerle eğitiliyor...")
    yeni_xgb = XGBoostPuanlayici()
    if not yeni_xgb.egit(X_train, y_train):
        log.error("XGBoost egitimi basarisiz.")
        return

    # ── YENİ MODELİ TEST ET (Görmediği veri üzerinde) ──
    yeni_skor = float((yeni_xgb.model.predict(X_test.values.astype(np.float32)) == y_test).mean())
    log.info(f"📈 Yeni model (TEST) skoru: {yeni_skor:.3f}")

    # ── KARŞILAŞTIRMA VE GÜNCELLEME ──
    if yeni_skor < eski_skor * 0.92:
        log.info(f"⚠️ Yeni model daha kötü ({yeni_skor:.3f} < {eski_skor:.3f}×0.92). İptal.")
        return

    # Güvenli yedekleme ve kaydetme
    for p in [XGB_MODEL_PATH, LSTM_MODEL_PATH]:
        if os.path.exists(p):
            shutil.copy2(p, p + ".bak")

    yeni_xgb.kaydet()
    log.info("✅ Yeni XGBoost modeli kaydedildi.")

    # LSTM güncelleme (Piyasa verisi ile)
    log.info("\n🧠 LSTM piyasa verisiyle güncelleniyor...")
    df_listesi = []
    for sym in semboller[:100]:
        try:
            df = mum_verisi_al(sym, limit=200)
            if not df.empty and len(df) > 100:
                df_listesi.append(df)
        except Exception:
            continue

    yeni_lstm = LSTMTahmin()
    if df_listesi and yeni_lstm.egit(df_listesi, epochs=20):
        yeni_lstm.kaydet()
        log.info("✅ LSTM güncellendi.")

    # Log kaydı (TEST skorlarını kaydet)
    with open(OGRENME_LOG, "w") as f:
        json.dump({
            "son_guncelleme": __import__('datetime').datetime.now().isoformat(),
            "ogrenme_turu": "GERCEK_ISLEMLER",
            "islem_sayisi": len(X),
            "egitim_ornekleri": len(X_train),
            "test_ornekleri": len(X_test),
            "kazanan": int(y.sum()),
            "kaybeden": int(len(y) - y.sum()),
            "eski_skor_test": round(eski_skor, 4),  # Artık test skoru
            "yeni_skor_test": round(yeni_skor, 4),  # Artık test skoru
            "kazanc_orani_pct": round(y.sum()/len(y)*100, 1)
        }, f, indent=2)

    log.info(f"Model guncellendi! TEST Skoru: {eski_skor:.3f} -> {yeni_skor:.3f}")

    # Telegram bildirimi
    ikon = "📈" if yeni_skor > eski_skor else "➡️"
    _gonder(
        f"🧠 <b>GERÇEK ÖZ ÖĞRENME TAMAMLANDI</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"📊 {len(X)} işlem (Eğitim: {len(X_train)} | Test: {len(X_test)})\n"
        f"🟢 Kazanan: {int(y.sum())} | 🔴 Kaybeden: {int(len(y)-y.sum())}\n"
        f"💯 Gerçek başarı: %{y.sum()/len(y)*100:.1f}\n"
        f"📉 Eski (TEST): {eski_skor:.3f} → {ikon} Yeni (TEST): {yeni_skor:.3f}\n"
        f"✅ Bot kendi hatalarından öğrendi!"
    )
    
if __name__ == "__main__":
    print("🔍 DEBUG: Script başladı, fonksiyon çağrılıyor...")  # ✅ Eklendi
    try:
        calistir()
        print("✅ DEBUG: Script başarıyla bitti.")              # ✅ Eklendi
    except Exception as e:
        print(f"❌ DEBUG: HATA OLUŞTU! {type(e).__name__}: {e}") # ✅ Eklendi
        import traceback
        traceback.print_exc()                                   # ✅ Eklendi
    input("🛑 Çıkmak için ENTER'a bas...")                      # ✅ Eklendi (Pencereyi açık tutar)