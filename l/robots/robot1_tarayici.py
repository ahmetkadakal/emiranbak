"""
robot1_tarayici.py — Tarayıcı (Binance public API)
Her 30 dakikada bir tüm USDT sembollerini backtest eder.
"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import time, logging
from config import MOST_EMA_LIST, MOST_PCT_LIST, MIN_BARS, STOP_LOSS_PCT, LOG_PATH, KARA_LISTE
from binance_client import tum_usdt_sembolleri, mum_verisi_al
from indikatörler import backtest_most, backtest_most_gelismis
from veritabani import tablolari_olustur, rehber_tablo_guncelle, kara_listede_mi

os.makedirs(LOG_PATH, exist_ok=True)
logging.basicConfig(filename=os.path.join(LOG_PATH, "tarayici.log"), level=logging.INFO,
                    format="%(asctime)s [TARAYICI] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
logging.getLogger().addHandler(logging.StreamHandler())
log = logging.getLogger()

def calistir():
    t0 = time.time()
    log.info("="*60 + "\nTarayıcı başladı.")
    tablolari_olustur()

    semboller = [s for s in tum_usdt_sembolleri()
                 if s not in KARA_LISTE and not kara_listede_mi(s)]
    log.info(f"{len(semboller)} sembol taranacak.")

    toplam = hata = 0
    for idx, sembol in enumerate(semboller, 1):
        try:
            df = mum_verisi_al(sembol, limit=300)
            if df.empty or len(df) < MIN_BARS:
                continue
            for ema in MOST_EMA_LIST:
                for pct in MOST_PCT_LIST:
                    bt = backtest_most_gelismis(df, int(ema), float(pct), atr_carpan=2.0)
                    rehber_tablo_guncelle(sembol, ema, pct, bt.islem_sayisi,
                                          bt.basarili, bt.basari_orani, bt.ortalama_kar)
                    toplam += 1
            if idx % 20 == 0:
                log.info(f"[{idx}/{len(semboller)}] {toplam} backtest — {round(time.time()-t0)}sn")
            time.sleep(0.1)  # Binance rate limit
        except Exception as e:
            hata += 1
            log.warning(f"[{sembol}] {e}")
            time.sleep(0.5)

    log.info(f"Tamamlandı: {toplam} backtest, {hata} hata, {round(time.time()-t0)}sn.")

if __name__ == "__main__":
    calistir()
