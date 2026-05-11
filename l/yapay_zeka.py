"""
yapay_zeka.py — 3 Katmanlı Yapay Zeka Motoru + Öz Öğrenme
"""

import os, time, pickle, json, shutil
import numpy as np
import pandas as pd
from datetime import datetime

try:
    from indikatörler import (hesapla_ema, hesapla_most, hesapla_iftstoch,
                                hesapla_macd, hesapla_atr, hesapla_stoch)
except ImportError:
    pass
import os as _os
MODEL_DIZINI = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "data", "ai_models")
os.makedirs(MODEL_DIZINI, exist_ok=True)
XGB_MODEL_PATH  = f"{MODEL_DIZINI}/xgboost_signal_scorer.pkl"
LSTM_MODEL_PATH = f"{MODEL_DIZINI}/lstm_price_predictor.pkl"
OGRENME_LOG     = f"{MODEL_DIZINI}/ogrenme_durumu.json"
FEEDBACK_CSV    = f"{MODEL_DIZINI}/trade_feedback.csv"


def _temizle(df):
    return df.replace([np.inf, -np.inf], np.nan).fillna(0).clip(-1e10, 1e10)


def ozellikleri_cikar(df: pd.DataFrame) -> pd.DataFrame:
    if len(df) < 50:
        return pd.DataFrame()
    f = pd.DataFrame(index=df.index)
    f['return_1']  = df['close'].pct_change(1)
    f['return_3']  = df['close'].pct_change(3)
    f['return_6']  = df['close'].pct_change(6)
    f['return_12'] = df['close'].pct_change(12)
    f['return_24'] = df['close'].pct_change(24)
    vol_mean = df['vol'].rolling(20).mean()
    f['vol_ma_ratio']   = df['vol'] / (vol_mean + 1e-10)
    f['vol_change']     = df['vol'].pct_change()
    f['price_vol_corr'] = df['close'].rolling(10).corr(df['vol'])
    f['atr']     = hesapla_atr(df, 14)
    f['atr_pct'] = (f['atr'] / (df['close'] + 1e-10)) * 100
    f['volatility'] = df['close'].pct_change().rolling(20).std() * 100
    f['ema_8']  = hesapla_ema(df['close'], 8)
    f['ema_21'] = hesapla_ema(df['close'], 21)
    f['ema_50'] = hesapla_ema(df['close'], 50)
    f['ema_8_dist']  = (df['close'] - f['ema_8'])  / (df['close'] + 1e-10) * 100
    f['ema_21_dist'] = (df['close'] - f['ema_21']) / (df['close'] + 1e-10) * 100
    f['ema_50_dist'] = (df['close'] - f['ema_50']) / (df['close'] + 1e-10) * 100
    f['ema_cross']   = (f['ema_8'] - f['ema_21'])  / (df['close'] + 1e-10) * 100
    macd = hesapla_macd(df, 12, 26, 9)
    f['macd_hist']   = macd.histogram
    f['macd_line']   = macd.macd
    f['macd_signal'] = macd.signal
    f['iftstoch'] = hesapla_iftstoch(df, 5, 9).inv
    f['stoch']    = hesapla_stoch(df, 14)
    f['high_low_range'] = (df['high'] - df['low']) / (df['close'] + 1e-10) * 100
    f['close_position'] = (df['close'] - df['low']) / (df['high'] - df['low'] + 1e-10)
    bb_mean = df['close'].rolling(20).mean()
    bb_std  = df['close'].rolling(20).std()
    f['bb_position'] = (df['close'] - bb_mean) / (bb_std * 2 + 1e-10)
    f['bb_width']    = (bb_std * 4) / (bb_mean + 1e-10) * 100
    if 'ts' in df.columns:
        f['hour']        = pd.to_datetime(df['ts']).dt.hour
        f['day_of_week'] = pd.to_datetime(df['ts']).dt.dayofweek
    return _temizle(f)


class XGBoostPuanlayici:
    def __init__(self):
        self.model = None
        self.feature_cols = None

    def egit(self, X: pd.DataFrame, y: np.ndarray) -> bool:
        try:
            from xgboost import XGBClassifier
        except ImportError:
            return False
        X = _temizle(X)
        mask = np.isfinite(X.values).all(axis=1)
        X, y = X[mask], y[mask]
        if len(X) < 50:
            return False
        n_pos = (y == 1).sum()
        n_neg = (y == 0).sum()
        if n_pos == 0 or n_neg == 0:
            return False
        self.feature_cols = X.columns.tolist()
        self.model = XGBClassifier(
            n_estimators=200, max_depth=6, learning_rate=0.05,
            subsample=0.8, colsample_bytree=0.8,
            scale_pos_weight=n_neg/n_pos,
            eval_metric='auc', tree_method='hist'
        )
        self.model.fit(X.values.astype(np.float32), y.astype(np.int32))
        return True

    def puan_ver(self, df: pd.DataFrame) -> float:
        if self.model is None:
            return 50.0
        oz = ozellikleri_cikar(df)
        if oz.empty:
            return 50.0
        son = _temizle(oz.iloc[[-1]][self.feature_cols]).values.astype(np.float32)
        try:
            return float(self.model.predict_proba(son)[0][1] * 100)
        except Exception:
            return 50.0

    def skor(self, df_listesi: list, ema=8, pct=0.02) -> float:
        X, y = egitim_verisi_hazirla(df_listesi, ema, pct)
        if X is None or len(X) < 20:
            return 0.0
        try:
            preds = self.model.predict(X.values.astype(np.float32))
            return float((preds == y).mean())
        except Exception:
            return 0.0

    def kaydet(self, path=XGB_MODEL_PATH):
        with open(path, 'wb') as f:
            pickle.dump({'model': self.model, 'cols': self.feature_cols}, f)

    def yukle(self, path=XGB_MODEL_PATH) -> bool:
        if not os.path.exists(path):
            return False
        try:
            with open(path, 'rb') as f:
                d = pickle.load(f)
            self.model = d['model']
            self.feature_cols = d['cols']
            return True
        except Exception:
            return False


class LSTMTahmin:
    def __init__(self, lookback=24, forecast=3):
        self.lookback = lookback
        self.forecast = forecast
        self.model = None
        self.scaler_min = None
        self.scaler_max = None
        try:
            import torch
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        except ImportError:
            self.device = None

    def _model_olustur(self):
        try:
            import torch.nn as nn
            class CryptoLSTM(nn.Module):
                def __init__(self):
                    super().__init__()
                    self.lstm = nn.LSTM(5, 64, num_layers=2, batch_first=True, dropout=0.2)
                    self.fc = nn.Linear(64, 3)
                def forward(self, x):
                    out, _ = self.lstm(x)
                    return self.fc(out[:, -1, :])
            return CryptoLSTM()
        except ImportError:
            return None

    def egit(self, df_listesi: list, epochs=30, batch_size=64) -> bool:  # ✅ DEĞİŞİKLİK 3: epoch 20→30
        try:
            import torch, torch.nn as nn
            from torch.utils.data import TensorDataset, DataLoader
        except ImportError:
            return False

        X, y = [], []
        for df in df_listesi:
            if len(df) < self.lookback + self.forecast:
                continue
            vals = df[['open','high','low','close','vol']].values.astype(np.float64)
            vals = np.nan_to_num(vals, nan=0, posinf=0, neginf=0)
            for i in range(len(vals) - self.lookback - self.forecast):
                seq = vals[i:i+self.lookback]
                ref = vals[i+self.lookback-1, 3]
                if ref <= 0:
                    continue
                fut = vals[i+self.lookback:i+self.lookback+self.forecast, 3]
                chg = np.clip((fut - ref) / ref, -1, 1)
                chg = np.nan_to_num(chg, nan=0)
                X.append(seq)
                y.append(chg)

        if len(X) < 50:
            return False

        X = np.array(X[:len(y)], dtype=np.float32)
        y = np.array(y, dtype=np.float32)
        self.scaler_min = X.min(axis=(0,1))
        self.scaler_max = X.max(axis=(0,1))
        rng = self.scaler_max - self.scaler_min
        rng[rng == 0] = 1
        X = (X - self.scaler_min) / rng

        self.model = self._model_olustur()
        if self.model is None:
            return False
        self.model.to(self.device)

        ds = TensorDataset(torch.tensor(X), torch.tensor(y))
        dl = DataLoader(ds, batch_size=batch_size, shuffle=True)
        opt = torch.optim.Adam(self.model.parameters(), lr=0.001)
        loss_fn = nn.MSELoss()

        print(f"  💻 Cihaz: {self.device} | {len(X)} örnek | {epochs} epoch")
        for ep in range(epochs):
            self.model.train()
            total = 0
            for bX, by in dl:
                bX, by = bX.to(self.device), by.to(self.device)
                opt.zero_grad()
                loss = loss_fn(self.model(bX), by)
                loss.backward()
                opt.step()
                total += loss.item()
            print(f"  Epoch {ep+1}/{epochs} — Kayıp: {total/len(dl):.6f}")
        return True

    def tahmin_et(self, df: pd.DataFrame) -> dict:
        bos = {"yon": "?", "tahmini_degisim": 0.0, "guven": 0.0}
        if self.model is None or self.device is None or len(df) < self.lookback:
            return bos
        try:
            import torch
            vals = df[['open','high','low','close','vol']].iloc[-self.lookback:].values.astype(np.float32)
            vals = np.nan_to_num(vals, nan=0, posinf=0, neginf=0)
            rng = self.scaler_max - self.scaler_min
            rng[rng == 0] = 1
            vals = (vals - self.scaler_min) / rng
            X = torch.tensor(vals).unsqueeze(0).to(self.device)
            self.model.eval()
            with torch.no_grad():
                pred = self.model(X).cpu().numpy()[0]
            ort = float(pred.mean()) * 100
            # ✅ DEĞİŞİKLİK 1: Eşik 0.5 → 0.15 (daha az YATAY)
            yon = "YUKARI" if ort > 0.15 else ("ASAGI" if ort < -0.15 else "YATAY")
            return {"yon": yon, "tahmini_degisim": round(ort, 3),
                    "guven": round(min(abs(ort)*20, 100), 1),
                    "1h": round(float(pred[0])*100, 3),
                    "2h": round(float(pred[1])*100, 3),
                    "3h": round(float(pred[2])*100, 3)}
        except Exception:
            return bos

    def kaydet(self, path=LSTM_MODEL_PATH):
        try:
            import torch
            torch.save({'state_dict': self.model.state_dict() if self.model else None,
                        'scaler_min': self.scaler_min, 'scaler_max': self.scaler_max,
                        'lookback': self.lookback, 'forecast': self.forecast}, path)
        except Exception:
            pass

    def yukle(self, path=LSTM_MODEL_PATH) -> bool:
        if not os.path.exists(path):
            return False
        try:
            import torch
            d = torch.load(path, map_location=self.device, weights_only=False)
            self.lookback  = d['lookback']
            self.forecast  = d['forecast']
            self.scaler_min = d['scaler_min']
            self.scaler_max = d['scaler_max']
            self.model = self._model_olustur()
            if d['state_dict']:
                self.model.load_state_dict(d['state_dict'])
                self.model.to(self.device)
            return True
        except Exception:
            return False


class YapayZekaKarar:
    def __init__(self):
        self.xgb  = XGBoostPuanlayici()
        self.lstm = LSTMTahmin()
        self.xgb_aktif  = self.xgb.yukle()
        self.lstm_aktif = self.lstm.yukle()

    def degerlendir(self, df: pd.DataFrame, teknik_skor: float = 50.0) -> dict:
        xgb_skor = self.xgb.puan_ver(df) if self.xgb_aktif else 50.0
        lt = self.lstm.tahmin_et(df) if self.lstm_aktif else {"yon":"?","tahmini_degisim":0,"guven":0}

        # ✅ GÜNCELLENMİŞ LSTM SKOR HESAPLAMA (193 örnek sonrası agresifleştirme)
        # Çarpan: 0.5 → 1.2 (Güven etkisini 2.4x artırdık)
        # YATAY cezası: 47 → 50 (Nötr, kararsızlık artık cezalandırılmıyor)
        
        if lt["yon"] == "YUKARI":
            lstm_skor = 50 + (lt["guven"] * 1.2)
        elif lt["yon"] == "ASAGI":
            lstm_skor = 50 - (lt["guven"] * 1.2)
        else:
            lstm_skor = 50  # YATAY → nötr
            # degerlendir() içindeki else bloğundan hemen sonra ekle:
            lstm_skor = max(0, min(100, lstm_skor))  # ✅ 0-100 arasına kilitle

        # ✅ İsteğe bağlı: LSTM ağırlığını da hafif artır (0.3 → 0.35)
        nihai = max(0, min(100, 0.4*xgb_skor + 0.35*lstm_skor + 0.25*teknik_skor))
        
        return {
            "nihai_skor": round(nihai, 1),
            "xgb_skor": round(xgb_skor, 1),
            "lstm_skor": round(lstm_skor, 1),  # Artık daha yüksek/etkili değerler gelecek
            "teknik_skor": round(teknik_skor, 1),
            "lstm_yon": lt["yon"],
            "lstm_degisim": lt["tahmini_degisim"],
            "lstm_guven": lt["guven"],
            "tavsiye": self._tavsiye(nihai),
            "modeller_aktif": {"xgb": self.xgb_aktif, "lstm": self.lstm_aktif}
        }

    def _tavsiye(self, s):
        if s >= 75: return "🚀 GÜÇLÜ AL"
        if s >= 60: return "✅ AL"
        if s >= 45: return "⚪ NÖTR"
        if s >= 30: return "⚠️ ZAYIF"
        return "❌ AL ALMA"


def egitim_verisi_hazirla(df_listesi, ema=8, pct=0.02):
    X_list, y_list = [], []
    son_cols = None
    for df in df_listesi:
        if len(df) < 100:
            continue
        most = hesapla_most(df, ema, pct)
        oz = ozellikleri_cikar(df)
        if oz.empty:
            continue
        son_cols = oz.columns
        for i in range(50, len(df) - 20):
            if not most.al_sinyali.iloc[i]:
                continue
            giris = df['close'].iloc[i]
            if giris <= 0:
                continue
            gelecek_max = df['high'].iloc[i+1:i+20].max()
            kar = ((gelecek_max - giris) / giris) * 100
            if not np.isfinite(kar):
                continue
            X_list.append(oz.iloc[i].values)
            y_list.append(1 if kar >= 2.0 else 0)
    if not X_list:
        return None, None
    X = _temizle(pd.DataFrame(X_list, columns=son_cols))
    return X, np.array(y_list)


def _model_skor_al(xgb_path, lstm_path, df_listesi,
                   xgb_obj=None, lstm_obj=None) -> float:
    x = xgb_obj or XGBoostPuanlayici()
    if xgb_obj is None and xgb_path and os.path.exists(xgb_path):
        x.yukle(xgb_path)
    if x.model is None:
        return 0.0
    return x.skor(df_listesi)


def egit_butun_modelleri(symbols, mum_verisi_fn, ema=8, pct=0.02):
    df_listesi = []
    print(f"📥 {len(symbols)} sembol için veri toplanıyor...")
    hatalar = {}
    for i, sym in enumerate(symbols, 1):
        try:
            df = mum_verisi_fn(sym, limit=300)
            if not df.empty and len(df) > 100:
                df_listesi.append(df)
        except Exception as e:
            k = type(e).__name__
            hatalar[k] = hatalar.get(k, 0) + 1
        if i % 20 == 0:
            print(f"  [{i}/{len(symbols)}] — {len(df_listesi)} kullanılabilir | Hatalar: {hatalar}")
        time.sleep(0.1)

    print(f"\n📊 {len(df_listesi)} sembolden veri toplandı.")

    print("\n🌲 XGBoost eğitiliyor...")
    X, y = egitim_verisi_hazirla(df_listesi, ema, pct)
    if X is not None and len(X) > 100:
        xgb = XGBoostPuanlayici()
        if xgb.egit(X, y):
            xgb.kaydet()
            print(f"  ✅ {len(X)} örnek | %{y.sum()/len(y)*100:.1f} pozitif")
        else:
            print("  ❌ XGBoost eğitilemedi")
    else:
        print("  ❌ Yetersiz veri")

    print("\n🧠 LSTM eğitiliyor...")
    lstm = LSTMTahmin()
    if lstm.egit(df_listesi, epochs=30):  # ✅ DEĞİŞİKLİK 3
        lstm.kaydet()
        print("  ✅ LSTM kaydedildi.")
    else:
        print("  ❌ LSTM eğitilemedi")

    print("\n🎯 Eğitim tamamlandı!")


def geri_bildirim_kaydet(sembol, giris_zamani, cikis_fiyat, giris_fiyat, sebep):
    os.makedirs(MODEL_DIZINI, exist_ok=True)
    kz = ((cikis_fiyat - giris_fiyat) / giris_fiyat) * 100 if giris_fiyat > 0 else 0
    satir = f"{datetime.now().isoformat()},{sembol},{giris_zamani},{giris_fiyat},{cikis_fiyat},{round(kz,4)},{sebep}\n"
    with open(FEEDBACK_CSV, "a", encoding="utf-8") as f:
        f.write(satir)


def ogren_ve_guncelle(mum_verisi_fn, semboller, epochs=30, batch_size=64):  # ✅ DEĞİŞİKLİK 3
    print("📚 Öz öğrenme başladı...")

    if not os.path.exists(FEEDBACK_CSV) or os.path.getsize(FEEDBACK_CSV) < 200:
        print("⏸ Yeterli geri bildirim yok, atlanıyor.")
        return False

    df_listesi = []
    for sym in semboller[:200]:
        try:
            df = mum_verisi_fn(sym, limit=300)
            if not df.empty and len(df) > 100:
                df_listesi.append(df)
        except Exception:
            continue

    if len(df_listesi) < 10:
        print("⏸ Veri yetersiz, atlanıyor.")
        return False

    eski_xgb = XGBoostPuanlayici()
    eski_skor = 0.0
    if eski_xgb.yukle():
        eski_skor = eski_xgb.skor(df_listesi)
    print(f"  Eski model skoru: {eski_skor:.3f}")

    X, y = egitim_verisi_hazirla(df_listesi)
    if X is None or len(X) < 100:
        print("⏸ Eğitim verisi yetersiz.")
        return False

    yeni_xgb = XGBoostPuanlayici()
    yeni_lstm = LSTMTahmin()

    if not yeni_xgb.egit(X, y):
        print("⚠️ XGBoost eğitimi başarısız.")
        return False

    yeni_skor = yeni_xgb.skor(df_listesi)
    print(f"  Yeni model skoru: {yeni_skor:.3f}")

    if yeni_skor < eski_skor * 0.95:
        print(f"⚠️ Yeni model daha kötü, güncelleme iptal.")
        return False

    for p in [XGB_MODEL_PATH, LSTM_MODEL_PATH]:
        if os.path.exists(p):
            shutil.copy2(p, p + ".bak")

    yeni_xgb.kaydet()

    if yeni_lstm.egit(df_listesi, epochs=epochs, batch_size=batch_size):
        yeni_lstm.kaydet()

    with open(OGRENME_LOG, "w") as f:
        json.dump({
            "son_guncelleme": datetime.now().isoformat(),
            "eski_skor": round(eski_skor, 4),
            "yeni_skor": round(yeni_skor, 4),
            "egitim_ornekleri": len(X)
        }, f, indent=2)

    print(f"✅ Model güncellendi! {eski_skor:.3f} → {yeni_skor:.3f}")
    return True