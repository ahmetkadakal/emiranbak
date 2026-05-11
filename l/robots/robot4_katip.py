"""
robot4_katip.py — Katip (Binance versiyonu)
Stale/delist sembolleri kara listeye alır.
"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import time, logging
from datetime import datetime, timedelta, timezone
from config import LOG_PATH, TIMEFRAME
from binance_client import tum_usdt_sembolleri, mum_verisi_al
from veritabani import tablolari_olustur, kara_listeye_ekle, kara_listede_mi

os.makedirs(LOG_PATH, exist_ok=True)
logging.basicConfig(filename=os.path.join(LOG_PATH, "katip.log"), level=logging.INFO,
                    format="%(asctime)s [KATİP] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
logging.getLogger().addHandler(logging.StreamHandler())
log = logging.getLogger()

STALE_SAAT = {"1m":2,"5m":2,"15m":4,"1h":6,"4h":12,"1d":48}

def calistir():
    log.info("="*60 + "\nKatip başladı.")
    tablolari_olustur()
    semboller = tum_usdt_sembolleri()
    log.info(f"{len(semboller)} sembol kontrol edilecek.")

    stale = STALE_SAAT.get(TIMEFRAME, 6)
    simdi = datetime.now(timezone.utc)
    eklenen = 0

    for i, sembol in enumerate(semboller, 1):
        if kara_listede_mi(sembol):
            continue
        try:
            df = mum_verisi_al(sembol, limit=3)
            if df.empty:
                kara_listeye_ekle(sembol, "Veri yok")
                eklenen += 1
                continue
            son_bar = df["ts"].iloc[-1]
            if son_bar.tzinfo is None:
                son_bar = son_bar.replace(tzinfo=timezone.utc)
            if (simdi - son_bar) > timedelta(hours=stale):
                kara_listeye_ekle(sembol, f"Stale")
                eklenen += 1
            if i % 100 == 0:
                log.info(f"[{i}/{len(semboller)}] {eklenen} kara listeye alındı")
            time.sleep(0.05)
        except Exception as e:
            log.warning(f"[{sembol}] {e}")

    log.info(f"Katip tamamlandı. {eklenen} kara listeye alındı.")

if __name__ == "__main__":
    calistir()
