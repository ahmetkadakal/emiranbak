"""
calistirici.py — Ana Çalıştırıcı
Tüm 6 robotu otomatik zamanlayarak çalıştırır.
"""
import time, threading, logging, os
from datetime import datetime

os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    filename="logs/calistirici.log", level=logging.INFO,
    format="%(asctime)s [SCHEDULER] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
)
logging.getLogger().addHandler(logging.StreamHandler())
log = logging.getLogger()


def robot_calistir(isim, modul_yolu):
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location(isim, modul_yolu)
        mod  = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.calistir()
    except Exception as e:
        log.error(f"[{isim}] HATA: {e}")


def zamanlayici(isim, modul, interval_sn, gecikme=0):
    def _dongu():
        if gecikme:
            time.sleep(gecikme)
        robot_calistir(isim, modul)
        while True:
            time.sleep(interval_sn)
            log.info(f"[{isim}] Çalışıyor...")
            robot_calistir(isim, modul)
    threading.Thread(target=_dongu, daemon=True, name=isim).start()


if __name__ == "__main__":
    log.info("╔══════════════════════════════════════╗")
    log.info("║   TRADE BOT EKOSİSTEMİ v6 BAŞLADI   ║")
    log.info("╚══════════════════════════════════════╝")

    # Katip: günde 1 kez
    zamanlayici("KATİP",     "robots/robot4_katip.py",    86400, gecikme=0)
    time.sleep(3)
    # Tarayıcı: 30 dakikada 1
    zamanlayici("TARAYICI",  "robots/robot1_tarayici.py", 1800,  gecikme=5)
    # Avcı: 5 dakikada 1
    zamanlayici("AVCI",      "robots/robot2_avci.py",     300,   gecikme=30)
    # Tüccar: 1 dakikada 1
    zamanlayici("TÜCCAR",    "robots/robot3_tuccar.py",   60,    gecikme=15)
    # Öğretmen: günde 1 kez (gece 02:00'de değil, her 24 saatte 1)
    zamanlayici("ÖĞRETMEN",  "robots/robot6_ogretmen.py", 86400, gecikme=3600)

    log.info("Dashboard: python robots/robot5_gozcu.py")
    log.info("CTRL+C ile durdur.")

    try:
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        log.info("Durduruldu.")
