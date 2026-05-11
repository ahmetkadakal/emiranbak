"""
robot5_gozcu.py — Gözcü Dashboard v3 (Risk Bilgili)
"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import time
from datetime import datetime
from binance_client import anlık_fiyat
from simulasyon import (tablolari_olustur, sim_acik_pozisyonlar,
                          sim_istatistikler, BASLANGIC_SERMAYE,
                          ISLEM_MIKTARI, MAX_ACIK_SIM)
from veritabani import tablolari_olustur as db_tablolar
from risk_yonetimi import risk_ozeti, tablolari_olustur as risk_tab

YENILE = 15

def temizle():
    os.system("cls" if os.name == "nt" else "clear")

def baris(n=66):
    return "─" * n

def calistir():
    db_tablolar()
    tablolari_olustur()
    risk_tab()
    print("Dashboard başlıyor... (CTRL+C: çıkış)")

    while True:
        try:
            temizle()
            simdi = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            # ── BAŞLIK ──
            print("╔══════════════════════════════════════════════════════════════════╗")
            print(f"║  📊  TRADE BOT v4  │  {simdi}              ║")
            print(f"║  💰  Sermaye: {BASLANGIC_SERMAYE:.0f} USDT  │  İşlem: {ISLEM_MIKTARI:.0f} USDT  │  Max: {MAX_ACIK_SIM} pozisyon{' '*8}║")
            print("╚══════════════════════════════════════════════════════════════════╝")

            # ── RİSK DURUMU ──
            risk = risk_ozeti()
            risk_durum = "🟢 NORMAL"
            if risk["cooldown_aktif"]:
                risk_durum = f"⏸ COOLDOWN (bitiş: {risk['cooldown_bitis'][11:16]})"
            elif risk["drawdown_limiti_asildi"]:
                risk_durum = f"🛑 DRAWDOWN LİMİTİ AŞILDI"
            elif risk["ardisik_zarar"] >= 3:
                risk_durum = f"⚠️ {risk['ardisik_zarar']} ardışık zarar"

            print(f"\n🛡  RİSK DURUMU: {risk_durum}")
            print(f"   Bugünkü K/Z: {risk['gunluk_kar_pct']:+.2f}%  "
                  f"Ardışık zarar: {risk['ardisik_zarar']}")

            # ── GENEL PERFORMANS ──
            stats, son_islemler = sim_istatistikler()
            toplam = stats["toplam"] or 0
            kazanilan = stats["kazanilan"] or 0
            kaybedilen = stats["kaybedilen"] or 0
            toplam_usdt = stats["toplam_kar_usdt"] or 0
            ort_kar = stats["ort_kar_pct"] or 0
            en_iyi = stats["en_iyi"] or 0
            en_kotu = stats["en_kotu"] or 0

            basari = (kazanilan/toplam*100) if toplam > 0 else 0
            simdi_sermaye = BASLANGIC_SERMAYE + toplam_usdt
            getiri = ((simdi_sermaye - BASLANGIC_SERMAYE) / BASLANGIC_SERMAYE * 100)

            kaz_ikon = "📈" if toplam_usdt >= 0 else "📉"
            print(f"\n{kaz_ikon}  GENEL PERFORMANS")
            print(baris())
            print(f"  Toplam İşlem : {toplam}  "
                  f"(🟢 {kazanilan} | 🔴 {kaybedilen} | "
                  f"{round(basari,1)}% başarı)")
            print(f"  Sermaye      : {BASLANGIC_SERMAYE:.0f} → {simdi_sermaye:.2f} USDT  "
                  f"({getiri:+.2f}%)")
            print(f"  Toplam K/Z   : {toplam_usdt:+.2f} USDT")
            print(f"  Ort. K/Z     : {ort_kar:+.2f}%   "
                  f"En İyi: {en_iyi:+.2f}%   En Kötü: {en_kotu:+.2f}%")

            # ── AÇIK POZİSYONLAR ──
            aciklar = sim_acik_pozisyonlar()
            print(f"\n📂  AÇIK POZİSYONLAR ({len(aciklar)}/{MAX_ACIK_SIM})")
            print(baris())
            if not aciklar:
                print("  (Pozisyon yok)")
            else:
                print(f"  {'SEMBOL':<14} {'GİRİŞ':>10} {'ŞİMDİ':>10} {'K/Z%':>8} {'K/Z$':>9}  TARİH")
                print("  " + baris(60))
                toplam_acik_kz = 0
                for p in aciklar:
                    try:
                        fiyat = anlık_fiyat(p["sembol"])
                        kz_pct = ((fiyat - p["giris_fiyati"]) / p["giris_fiyati"]) * 100
                        kz_usdt = p["miktar_usdt"] * kz_pct / 100
                        toplam_acik_kz += kz_usdt
                        ikon = "🟢" if kz_pct > 0 else "🔴"
                        tarih = p["giris_zamani"][5:16]
                        print(f"  {ikon} {p['sembol']:<13} "
                              f"{p['giris_fiyati']:>10.4f} {fiyat:>10.4f} "
                              f"{kz_pct:>+7.2f}% {kz_usdt:>+8.2f}$  {tarih}")
                    except Exception:
                        print(f"  ⚪ {p['sembol']:<13} (fiyat alınamadı)")
                print(baris(66))
                ikon = "🟢" if toplam_acik_kz > 0 else "🔴"
                print(f"  {ikon} AÇIK POZİSYONLARDA TOPLAM: {toplam_acik_kz:+.2f} USDT")

            # ── SON İŞLEMLER ──
            print(f"\n📋  SON 10 İŞLEM")
            print(baris())
            if not son_islemler:
                print("  (Henüz kapanan işlem yok)")
            else:
                print(f"  {'SEMBOL':<14} {'GİRİŞ':>9} {'ÇIKIŞ':>9} {'K/Z%':>8} {'K/Z$':>8}  SEBEP")
                print("  " + baris(60))
                for t in son_islemler[:10]:
                    ikon = "🟢" if (t["kar_zarar_pct"] or 0) > 0 else "🔴"
                    sebep = (t["cikis_sebebi"] or "")[:18]
                    print(f"  {ikon} {t['sembol']:<13} "
                          f"{t['giris_fiyati']:>9.4f} {t['cikis_fiyati']:>9.4f} "
                          f"{(t['kar_zarar_pct'] or 0):>+7.2f}% "
                          f"{(t['kar_zarar_usdt'] or 0):>+7.2f}$  {sebep}")

            print(f"\n  ⏱  {YENILE}sn'de yenileniyor  │  CTRL+C: çıkış")
            time.sleep(YENILE)

        except KeyboardInterrupt:
            print("\nDashboard kapatıldı.")
            break
        except Exception as e:
            print(f"Hata: {e}")
            time.sleep(5)


if __name__ == "__main__":
    calistir()
