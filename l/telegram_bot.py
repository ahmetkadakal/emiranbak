"""
telegram_bot.py — Telegram bildirimi
Her sinyal/işlemde KASA DURUMU da eklenir.
"""

import requests
import logging
from config import TELEGRAM_TOKEN, TELEGRAM_CHAT_ID

log = logging.getLogger()


def _gonder(mesaj: str, parse_mode: str = "HTML") -> bool:
    if not TELEGRAM_TOKEN or TELEGRAM_TOKEN == "YOUR_BOT_TOKEN":
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": mesaj,
                "parse_mode": parse_mode
            },
            timeout=10
        )
        r.raise_for_status()
        return True
    except Exception as e:
        log.error(f"Telegram hata: {e}")
        return False


def _kasa_ozeti() -> str:
    """Mesajların altına eklenecek anlık kasa durumu."""
    try:
        from simulasyon import (sim_istatistikler, sim_acik_pozisyonlar,
                                  BASLANGIC_SERMAYE, MAX_ACIK_SIM)
        from binance_client import anlık_fiyat

        stats, _ = sim_istatistikler()
        toplam = stats["toplam"] or 0
        kazanilan = stats["kazanilan"] or 0
        kaybedilen = stats["kaybedilen"] or 0
        toplam_usdt = stats["toplam_kar_usdt"] or 0

        # Açık pozisyonların gerçek zamanlı K/Z'si
        aciklar = sim_acik_pozisyonlar()
        acik_kz = 0.0
        for p in aciklar:
            try:
                fiyat = anlık_fiyat(p["sembol"])
                kz_pct = ((fiyat - p["giris_fiyati"]) / p["giris_fiyati"]) * 100
                acik_kz += p["miktar_usdt"] * kz_pct / 100
            except Exception:
                pass

        sermaye = BASLANGIC_SERMAYE + toplam_usdt
        getiri_pct = ((sermaye - BASLANGIC_SERMAYE) / BASLANGIC_SERMAYE) * 100
        basari = (kazanilan / toplam * 100) if toplam else 0

        kapali_ikon = "📈" if toplam_usdt >= 0 else "📉"
        acik_ikon = "🟢" if acik_kz >= 0 else "🔴"

        return (
            f"\n━━━━━━━━━━━━━━━━\n"
            f"💼 <b>KASA DURUMU</b>\n"
            f"💰 Sermaye: <code>{sermaye:.2f}</code> USDT ({getiri_pct:+.2f}%)\n"
            f"{kapali_ikon} Kapalı K/Z: <code>{toplam_usdt:+.2f}</code> USDT\n"
            f"{acik_ikon} Açık K/Z: <code>{acik_kz:+.2f}</code> USDT\n"
            f"📊 İşlemler: {toplam} (🟢{kazanilan} 🔴{kaybedilen}) {basari:.0f}% başarı\n"
            f"📂 Açık Pozisyon: {len(aciklar)}/{MAX_ACIK_SIM}"
        )
    except Exception as e:
        return ""


def al_sinyali(sembol, fiyat, ema, pct, barlar_gecti, iftstoch_deger,
               macd_hist, backtest_kar, backtest_basari):
    """Eski uyumluluk için."""
    pass  # Avcı v4 doğrudan tg_sinyal kullanıyor


def sat_sinyali(sembol, fiyat, sebep, giris_fiyati=None):
    """SAT bildirimi + kasa durumu."""
    if giris_fiyati:
        kz = ((fiyat - giris_fiyati) / giris_fiyati) * 100
        kz_str = f"K/Z: <code>{kz:+.2f}%</code>\n"
        ikon = "🟢" if kz > 0 else "🔴"
    else:
        kz_str = ""
        ikon = "🟡"

    mesaj = (
        f"{ikon} <b>SAT</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"📌 <b>{sembol}</b>\n"
        f"💰 Fiyat: <code>{fiyat:,.6f}</code>\n"
        f"📋 {sebep}\n"
        f"{kz_str}"
        f"{_kasa_ozeti()}"
    )
    _gonder(mesaj)


def sistem_mesaji(mesaj: str):
    _gonder(f"ℹ️ <b>BOT</b>\n{mesaj}{_kasa_ozeti()}")