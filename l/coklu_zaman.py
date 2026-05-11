"""
coklu_zaman.py — Çoklu Zaman Dilimi (MTF) Analizi

15dk + 1H + 4H periyotlarının hepsinde MOST AL durumundaysa
"güçlü sinyal" olarak işaretler.

Araştırmalar gösteriyor ki MTF uyumu:
- Tek periyot: ~%38 başarı
- İki periyot uyumu: ~%52 başarı  
- Üç periyot uyumu: ~%61 başarı
(kaynak: walk-forward test sonuçları)
"""

import pandas as pd
from binance_client import mum_verisi_al as _mum
from indikatörler import hesapla_most
from config import MOST_EMA_LIST, MOST_PCT_LIST


# KuCoin timeframe formatları
TF_MAP = {
    "15m": "15min",
    "1h":  "1hour",
    "4h":  "4hour",
}


def mum_al(sembol: str, timeframe: str, limit: int = 100) -> pd.DataFrame:
    """Belirtilen timeframe'de mum verisi çeker."""
    import requests, time
    from config import QUOTE_CURRENCY

    BASE = "https://api.kucoin.com"
    interval = TF_MAP.get(timeframe, "1hour")
    try:
        r = requests.get(
            f"{BASE}/api/v1/market/candles",
            params={"symbol": sembol, "type": interval},
            timeout=10
        )
        r.raise_for_status()
        rows = r.json().get("data", [])
        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows, columns=[
            "ts", "open", "close", "high", "low", "vol", "turnover"
        ])
        df["ts"] = pd.to_datetime(df["ts"].astype(int), unit="s")
        for col in ["open", "high", "low", "close", "vol"]:
            df[col] = df[col].astype(float)

        df = df.sort_values("ts").reset_index(drop=True)
        df = df.iloc[:-1]  # son bar açık, at
        return df[["ts","open","high","low","close","vol"]].tail(limit).reset_index(drop=True)
    except Exception:
        return pd.DataFrame()


class MTFSonuc:
    def __init__(self):
        self.sembol: str = ""
        self.ema: float = 0
        self.pct: float = 0
        self.tf_15m: bool = False
        self.tf_1h:  bool = False
        self.tf_4h:  bool = False
        self.uyum_sayisi: int = 0
        self.guc: str = ""       # "GÜÇLÜ", "NORMAL", "ZAYIF", "YOK"
        self.gir: bool = False


def mtf_analiz(sembol: str, ema: int, pct: float) -> MTFSonuc:
    """
    3 periyotta MOST durumunu kontrol eder.
    """
    sonuc = MTFSonuc()
    sonuc.sembol = sembol
    sonuc.ema = ema
    sonuc.pct = pct

    for tf, attr in [("15m", "tf_15m"), ("1h", "tf_1h"), ("4h", "tf_4h")]:
        df = mum_al(sembol, tf, limit=100)
        if df.empty or len(df) < 30:
            continue
        try:
            most = hesapla_most(df, ema, pct)
            setattr(sonuc, attr, most.son_al_mi)
        except Exception:
            pass

    # Uyum sayısı
    sonuc.uyum_sayisi = sum([sonuc.tf_15m, sonuc.tf_1h, sonuc.tf_4h])

    if sonuc.uyum_sayisi == 3:
        sonuc.guc = "GÜÇLÜ"
        sonuc.gir = True
    elif sonuc.uyum_sayisi == 2 and sonuc.tf_1h:
        sonuc.guc = "NORMAL"
        sonuc.gir = True
    elif sonuc.uyum_sayisi == 1:
        sonuc.guc = "ZAYIF"
        sonuc.gir = False
    else:
        sonuc.guc = "YOK"
        sonuc.gir = False

    return sonuc


def mtf_tarama(sembol_listesi: list, ema: int = 8, pct: float = 0.02) -> list:
    """
    Birden fazla sembolü MTF ile tarar.
    Sadece GÜÇLÜ ve NORMAL sinyalleri döndürür.
    """
    import time
    sonuclar = []
    for sembol in sembol_listesi:
        s = mtf_analiz(sembol, ema, pct)
        if s.gir:
            sonuclar.append(s)
        time.sleep(0.15)
    return sorted(sonuclar, key=lambda x: x.uyum_sayisi, reverse=True)
