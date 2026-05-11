"""
robot2_avci.py — Avcı v6 (Yapay Zeka + Risk + MTF)

Sıralama:
  1. Cooldown / Drawdown / Ardışık zarar kontrolü
  2. Rehber tablodan başarılı stratejiler
  3. Üçlü indikatör onayı (MOST + IFTSTOCH + MACD)
  4. MTF onayı (15dk + 1H + 4H)
  5. Korelasyon kontrolü
  6. ✨ YAPAY ZEKA puanı (>= 60 olmalı)
  7. Sinyal + Telegram + Simülasyon
"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import time, logging
from datetime import datetime, timedelta
from config import (MIN_KAR_PCT, MIN_ISLEM_SAYISI, MIN_BASARI_ORANI,
                    MIN_BARS, MAX_AL_BAR_GECMIS, IFTSTOCH_STOCH_LEN,
                    IFTSTOCH_WMA_LEN, IFTSTOCH_ALT_ESIK,
                    MACD_FAST, MACD_SLOW, MACD_SIGNAL, LOG_PATH)
from binance_client import mum_verisi_al, anlık_fiyat
from indikatörler import giris_karari_ver
from coklu_zaman import mtf_analiz
from veritabani import (tablolari_olustur, basarili_stratejiler,
                         al_sinyali_kaydet, son_al_sinyali_zamani)
from simulasyon import (tablolari_olustur as sim_tablolar,
                         sim_pozisyon_ac, MAX_ACIK_SIM)
from risk_yonetimi import (tablolari_olustur as risk_tablolar,
                            cooldown_aktif_mi, cooldown_baslat,
                            ardisik_zarar_kontrol, gunluk_drawdown_kontrol,
                            koreli_pozisyon_sayisi)
from telegram_bot import _gonder, _kasa_ozeti

# Yapay Zeka opsiyonel
try:
    from yapay_zeka import YapayZekaKarar
    YZ_KULLAN = True
except ImportError:
    YZ_KULLAN = False

os.makedirs(LOG_PATH, exist_ok=True)
logging.basicConfig(filename=os.path.join(LOG_PATH, "avci.log"), level=logging.INFO,
                    format="%(asctime)s [AVCI] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
logging.getLogger().addHandler(logging.StreamHandler())
log = logging.getLogger()

TEKRAR_BEKLEME_SAAT = 4
KOREL_LIMIT         = 3
YZ_MIN_SKOR         = 60.0  # Bu skorun altındaki sinyaller atlanır


def tg_sinyal(sembol, fiyat, guc, ema, pct, mtf, indikator_karar, yz_skor):
    guc_ikon = "🔥" if guc == "GÜÇLÜ" else "✅"
    tf_str = (
        f"  • 15dk: {'🟢' if mtf.tf_15m else '🔴'}\n"
        f"  • 1H:   {'🟢' if mtf.tf_1h  else '🔴'}\n"
        f"  • 4H:   {'🟢' if mtf.tf_4h  else '🔴'}"
    )

    yz_str = ""
    if yz_skor:
        modeller = yz_skor.get('modeller_aktif', {})
        aktif_mi = modeller.get('xgb') or modeller.get('lstm')
        if aktif_mi:
            yz_str = (
                f"\n🤖 <b>YAPAY ZEKA: {yz_skor['tavsiye']}</b>\n"
                f"   Skor: <code>{yz_skor['nihai_skor']}/100</code>\n"
                f"   • XGBoost: {yz_skor['xgb_skor']}/100\n"
                f"   • LSTM Yön: {yz_skor['lstm_yon']} "
                f"({yz_skor['lstm_degisim']:+.2f}%)\n"
            )

    mesaj = (
        f"{guc_ikon} <b>{guc} AL SİNYALİ</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"📌 <b>{sembol}</b>\n"
        f"💰 Fiyat: <code>{fiyat:,.6f}</code>\n\n"
        f"⏱ <b>MTF Uyum:</b>\n{tf_str}\n\n"
        f"📊 MOST: EMA={int(ema)} PCT={pct:.0%}\n"
        f"   IFTSTOCH: <code>{indikator_karar.iftstoch_son:+.3f}</code>\n"
        f"   MACD: <code>{indikator_karar.macd_histogram:+.5f}</code>"
        f"{yz_str}"
        f"{_kasa_ozeti()}"
    )
    _gonder(mesaj)


def calistir():
    log.info("="*60 + "\nAvcı v6 başladı.")
    tablolari_olustur()
    sim_tablolar()
    risk_tablolar()

    cooldown, _ = cooldown_aktif_mi()
    if cooldown:
        log.warning("⏸ Cooldown aktif")
        return

    ard, sayi = ardisik_zarar_kontrol()
    if ard:
        cooldown_baslat(60, f"{sayi} ardışık zarar")
        _gonder(f"⚠️ <b>BOT DURAKLATILDI</b>\n{sayi} ardışık zarar{_kasa_ozeti()}")
        return

    dd, gunluk = gunluk_drawdown_kontrol()
    if dd:
        cooldown_baslat(120, "Drawdown")
        _gonder(f"⚠️ Günlük drawdown {gunluk:.2f}%{_kasa_ozeti()}")
        return

    # YZ motorunu yükle
    yz = YapayZekaKarar() if YZ_KULLAN else None
    yz_aktif = yz and (yz.xgb_aktif or yz.lstm_aktif) if yz else False
    if yz_aktif:
        log.info("🤖 Yapay zeka aktif")

    stratejiler = basarili_stratejiler(MIN_KAR_PCT, MIN_ISLEM_SAYISI, MIN_BASARI_ORANI)
    log.info(f"{len(stratejiler)} strateji kontrol ediliyor.")

    bulunan = islenen_sayi = 0
    yz_eli = 0
    islenen = set()

    for s in stratejiler:
        sembol, ema, pct = s["sembol"], s["ema_uzunluk"], s["most_pct"]
        if sembol in islenen:
            continue

        son_sinyal = son_al_sinyali_zamani(sembol)
        if son_sinyal:
            if datetime.now() - datetime.fromisoformat(son_sinyal) < timedelta(hours=TEKRAR_BEKLEME_SAAT):
                continue

        kategori, korel = koreli_pozisyon_sayisi(sembol)
        if kategori and korel >= KOREL_LIMIT:
            continue

        try:
            df = mum_verisi_al(sembol, limit=200)
            if df.empty or len(df) < MIN_BARS:
                continue

            karar = giris_karari_ver(
                df, int(ema), float(pct),
                min_bars=MIN_BARS, max_al_bar=MAX_AL_BAR_GECMIS,
                stoch_len=IFTSTOCH_STOCH_LEN, wma_len=IFTSTOCH_WMA_LEN,
                macd_hizli=MACD_FAST, macd_yavas=MACD_SLOW,
                macd_sinyal=MACD_SIGNAL, alt_esik=IFTSTOCH_ALT_ESIK
            )
            if not karar.gir:
                continue

            mtf = mtf_analiz(sembol, int(ema), float(pct))
            if not mtf.gir:
                continue

            islenen_sayi += 1

            # ── YAPAY ZEKA SKORU ──
            yz_skor = None
            if yz_aktif:
                # Teknik skor: backtest + MTF gücüne göre
                teknik = (s["basari_orani"] + (mtf.uyum_sayisi * 25))
                teknik = min(100, teknik)
                yz_skor = yz.degerlendir(df, teknik_skor=teknik)

                if yz_skor['nihai_skor'] < YZ_MIN_SKOR:
                    log.info(f"  🤖 ELENDİ: {sembol} (YZ skoru: {yz_skor['nihai_skor']:.1f})")
                    yz_eli += 1
                    continue

                log.info(f"  🤖 {sembol}: YZ skor {yz_skor['nihai_skor']:.1f} "
                         f"(XGB:{yz_skor['xgb_skor']:.1f}, LSTM:{yz_skor['lstm_yon']})")

            fiyat = anlık_fiyat(sembol)
            log.info(f"{('🔥' if mtf.guc == 'GÜÇLÜ' else '✅')} {sembol} @ {fiyat:.6f}")

            al_sinyali_kaydet(sembol, ema, pct, fiyat, s["ortalama_kar"], s["basari_orani"])
            sim_pozisyon_ac(sembol, ema, pct, fiyat)

            tg_sinyal(sembol, fiyat, mtf.guc, ema, pct, mtf, karar, yz_skor)

            islenen.add(sembol)
            bulunan += 1
            time.sleep(0.5)

        except Exception as e:
            log.warning(f"[{sembol}] {e}")
            time.sleep(0.3)

    log.info(f"Avcı tamamlandı. {bulunan} sinyal "
             f"(işlendi:{islenen_sayi}, YZ elendi:{yz_eli}).")


if __name__ == "__main__":
    calistir()
