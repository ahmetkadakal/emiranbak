"""
yz_egit.py — Yapay Zeka Eğitim Scripti

Kurulum:
  pip install xgboost torch scikit-learn

Çalıştırma:
  python yz_egit.py

Bu script şunu yapar:
  1. Tüm USDT sembollerinin son 300 saatlik verisini toplar (~5dk)
  2. Geçmişteki tüm AL crossover'ları bulur
  3. Her crossover için "kâr yaptı mı?" etiketi koyar
  4. XGBoost'u bu verilerle eğitir
  5. LSTM'i son fiyatlarla eğitir
  6. Modelleri data/ai_models/ klasörüne kaydeder

Sonra robot otomatik olarak bu modelleri kullanır.
"""
import sys
sys.path.insert(0, '.')
from binance_client import tum_usdt_sembolleri, mum_verisi_al
from yapay_zeka import egit_butun_modelleri

if __name__ == "__main__":
    print("="*60)
    print("  🤖 YAPAY ZEKA EĞİTİMİ BAŞLIYOR")
    print("="*60)
    print()

    # Önce paket kontrolü
    eksik = []
    try:
        import xgboost
    except ImportError:
        eksik.append("xgboost")
    try:
        import torch
    except ImportError:
        eksik.append("torch")

    if eksik:
        print(f"❌ Eksik paketler: {', '.join(eksik)}")
        print(f"   Kurulum: pip install {' '.join(eksik)}")
        sys.exit(1)

    # Sembolleri al
    semboller = tum_usdt_sembolleri()
    print(f"📋 {len(semboller)} sembol bulundu.")
    print()

    # Eğit
    egit_butun_modelleri(semboller, mum_verisi_al)

    print()
    print("="*60)
    print("  ✅ EĞİTİM TAMAMLANDI!")
    print()
    print("  Modeller: data/ai_models/")
    print("  Avcı robot artık YZ kullanacak.")
    print("="*60)
