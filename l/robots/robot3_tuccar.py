"""
robot3_tuccar.py — Tüccar v4 (Geri Bildirim + Risk Yönetimi)
Kapanan her işlemi yapay_zeka.py'e bildirir (öz öğrenme için).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import time, logging
from config import STOP_LOSS_PCT, MIN_BARS, LOG_PATH
from binance_client import mum_verisi_al, anlık_fiyat
from indikatörler import hesapla_most
from simulasyon import (tablolari_olustur as sim_tablolar,
                         sim_acik_pozisyonlar, sim_pozisyon_kapat)
from risk_yonetimi import (tablolari_olustur as risk_tablolar,
                            cikis_kontrol, zaman_stop_kontrol,
                            pozisyon_risk_temizle)
from yapay_zeka import geri_bildirim_kaydet
from telegram_bot import sat_sinyali as tg_sat

os.makedirs(LOG_PATH, exist_ok=True)
logging.basicConfig(filename=os.path.join(LOG_PATH, "tuccar.log"), level=logging.INFO,
                    format="%(asctime)s [TUCCAR] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
logging.getLogger().addHandler(logging.StreamHandler())
log = logging.getLogger()


def _kapat(poz, fiyat, sebep, oran=1.0):
    sembol = poz["sembol"]
    giris  = poz["giris_fiyati"]
    sonuc  = sim_pozisyon_kapat(sembol, fiyat, sebep, oran)
    if sonuc:
        kz_pct, kz_usdt = sonuc
        ikon = "🟢" if kz_pct > 0 else "🔴"
        log.info(f"{ikon} {sebep}: {sembol} | {kz_pct:+.2f}% | {kz_usdt:+.2f}$")
        tg_sat(sembol, fiyat, sebep, giris)
        # Yapay zekaya geri bildirim ver
        geri_bildirim_kaydet(sembol, poz.get("giris_zamani",""), fiyat, giris, sebep)
    if oran >= 0.99:
        pozisyon_risk_temizle(sembol)


def calistir():
    sim_tablolar()
    risk_tablolar()
    aciklar = sim_acik_pozisyonlar()

    if not aciklar:
        log.debug("Açık pozisyon yok.")
        return

    log.info(f"{len(aciklar)} pozisyon kontrol ediliyor.")

    for poz in aciklar:
        sembol = poz["sembol"]
        ema    = poz["ema_uzunluk"]
        pct    = poz["most_pct"]
        giris  = poz["giris_fiyati"]

        try:
            fiyat = anlık_fiyat(sembol)

            # 1. Risk yönetimi (trailing, breakeven, stop)
            risk = cikis_kontrol(sembol, giris, fiyat, STOP_LOSS_PCT)
            if risk["cikis_yap"]:
                if risk["kismi_mi"]:
                    _kapat(poz, fiyat, risk["sebep"], risk["oran"])
                    log.info(f"  💰 Partial: {sembol} {risk['oran']*100:.0f}% satıldı")
                else:
                    _kapat(poz, fiyat, risk["sebep"])
                continue

            # 2. Zaman stop
            if zaman_stop_kontrol(poz.get("giris_zamani", "")):
                _kapat(poz, fiyat, "ZAMAN_STOP_72H")
                continue

            # 3. MOST SAT sinyali
            df = mum_verisi_al(sembol, limit=200)
            if df.empty or len(df) < MIN_BARS:
                continue

            most = hesapla_most(df, int(ema), float(pct))
            if not most.son_al_mi:
                _kapat(poz, fiyat, "MOST_SAT")
                continue

            kz = ((fiyat - giris) / giris) * 100
            log.debug(f"  [{sembol}] Tutuluyor | K/Z:{kz:+.2f}%")
            time.sleep(0.1)

        except Exception as e:
            log.error(f"[{sembol}] {e}")
            time.sleep(0.2)


if __name__ == "__main__":
    calistir()
