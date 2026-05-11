"""
binance_client.py — KuCoin Public API
TR'den sorunsuz, KYC yok, ücretsiz.
Limit > 200 destekli.
"""

import requests
import pandas as pd
import time

# config'den okunamazsa varsayılan
try:
    from config import QUOTE_CURRENCY, TIMEFRAME
except ImportError:
    QUOTE_CURRENCY = "USDT"
    TIMEFRAME = "1h"

BASE_URL = "https://api.kucoin.com"

TIMEFRAME_MAP = {
    "1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min",
    "1h": "1hour", "2h": "2hour", "4h": "4hour",
    "1d": "1day", "1w": "1week"
}

# Timeframe → saniye
TIMEFRAME_SEC = {
    "1m": 60, "5m": 300, "15m": 900, "30m": 1800,
    "1h": 3600, "2h": 7200, "4h": 14400,
    "1d": 86400, "1w": 604800
}


def tum_usdt_sembolleri() -> list:
    """KuCoin'deki tüm aktif SPOT USDT paritelerini döndürür."""
    r = requests.get(f"{BASE_URL}/api/v2/symbols", timeout=15)
    r.raise_for_status()
    semboller = []
    for s in r.json().get("data", []):
        if (s["quoteCurrency"] == QUOTE_CURRENCY
                and s["enableTrading"]):
            semboller.append(s["symbol"])
    return sorted(semboller)


def mum_verisi_al(sembol: str, limit: int = 200) -> pd.DataFrame:
    """
    KuCoin OHLCV mum verisi.
    
    Önemli düzeltme: KuCoin tek istekte max 1500 bar veriyor ama
    'limit' parametresi yok, 'startAt' / 'endAt' kullanılması gerekiyor.
    Bu fonksiyon istenen 'limit' kadar bar gerisinden veri çeker.
    """
    interval = TIMEFRAME_MAP.get(TIMEFRAME, "1hour")
    sec = TIMEFRAME_SEC.get(TIMEFRAME, 3600)

    end_time = int(time.time())
    start_time = end_time - (limit * sec)

    try:
        r = requests.get(
            f"{BASE_URL}/api/v1/market/candles",
            params={
                "symbol": sembol,
                "type": interval,
                "startAt": str(start_time),
                "endAt": str(end_time)
            },
            timeout=10
        )
        r.raise_for_status()
        rows = r.json().get("data", [])
    except Exception:
        return pd.DataFrame()

    if not rows:
        return pd.DataFrame()

    # KuCoin format: [timestamp, open, close, high, low, volume, turnover]
    df = pd.DataFrame(rows, columns=[
        "ts", "open", "close", "high", "low", "vol", "turnover"
    ])
    df["ts"] = pd.to_datetime(df["ts"].astype(int), unit="s")
    for col in ["open", "high", "low", "close", "vol"]:
        df[col] = df[col].astype(float)

    # KuCoin en yeni önce gönderir, sıralayalım
    df = df.sort_values("ts").reset_index(drop=True)
    
    # Son bar açık olabilir, at
    df = df.iloc[:-1]

    return df[["ts","open","high","low","close","vol"]].tail(limit).reset_index(drop=True)


def anlık_fiyat(sembol: str) -> float:
    """Sembolün anlık fiyatını döndürür."""
    r = requests.get(
        f"{BASE_URL}/api/v1/market/orderbook/level1",
        params={"symbol": sembol},
        timeout=10
    )
    r.raise_for_status()
    return float(r.json()["data"]["price"])

# ─────────────────────────────────────────────────────────────
#  UYUMLULUK ALIASI (calistirici.py için)
# ─────────────────────────────────────────────────────────────
def sembol_listesi_al(quote="USDT"):
    """KuCoin'den aktif USDT paritelerini döndürür (tum_usdt_sembolleri alias)."""
    # quote parametresi şimdilik ignore ediliyor, KuCoin'de varsayılan USDT
    return tum_usdt_sembolleri()