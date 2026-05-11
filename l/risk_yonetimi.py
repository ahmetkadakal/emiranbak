"""
risk_yonetimi.py — Profesyonel Risk Yönetim Motoru

Araştırma sonucu eklenen özellikler:
  1. TRAILING STOP — Kâr arttıkça stop yukarı kayar (en kritik!)
  2. BREAKEVEN STOP — %2 kârda stop'u giriş fiyatına çek (kayıpsız garanti)
  3. PARTIAL TAKE PROFIT — %5 kârda yarıyı sat, kalan trail etsin
  4. CORRELATION GUARD — Aynı anda max X benzer pozisyon
  5. CONSECUTIVE LOSS CIRCUIT BREAKER — Üst üste 3 zarar → bot duraklat
  6. DAILY DRAWDOWN LIMIT — Günlük max %X kayıp → bot duraklat
  7. POSITION SIZING — Volatiliteye göre miktar ayarla

Kaynak: 3Commas, Cripton AI, Bitsgap, HyroTrader 2024-2026 araştırmaları
"""

import sqlite3
from datetime import datetime, timedelta
from config import DB_PATH

# ─── PARAMETRELER (config'e çekilebilir) ───
TRAILING_TETIK_PCT      = 3.0    # Kâr %3'ü geçince trailing devreye girer
TRAILING_MESAFE_PCT     = 1.5    # Max kârdan %1.5 düşünce sat
BREAKEVEN_TETIK_PCT     = 2.0    # Kâr %2'ye ulaşınca stop'u 0'a çek
PARTIAL_TP_TETIK_PCT    = 10    # Kâr %5'te yarıyı sat
PARTIAL_TP_ORAN         = 0.30    # Pozisyonun yüzde kaçını sat (%50)
MAX_TUTMA_SAATI         = 72     # 72 saat sonra zorla kapat
ARDISIK_ZARAR_LIMITI    = 5      # 5 zarar üst üste → bot duraklat
GUNLUK_DRAWDOWN_LIMIT   = -5.0   # Günde %-5 kayıp → bot duraklat
COOLDOWN_DAKIKA         = 60     # Bot duraklat süresi


def baglanti():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def tablolari_olustur():
    """Risk yönetim tablolarını ekler."""
    conn = baglanti()
    c = conn.cursor()

    # Pozisyon bazlı risk takip (max kâr, breakeven, partial)
    c.execute("""
        CREATE TABLE IF NOT EXISTS pozisyon_risk (
            sembol TEXT PRIMARY KEY,
            max_kar_pct REAL DEFAULT 0,
            breakeven_aktif INTEGER DEFAULT 0,
            partial_alindi INTEGER DEFAULT 0,
            kalan_oran REAL DEFAULT 1.0,
            son_guncelleme TEXT
        )
    """)

    # Bot durumu (cooldown, drawdown takibi)
    c.execute("""
        CREATE TABLE IF NOT EXISTS bot_durum (
            anahtar TEXT PRIMARY KEY,
            deger TEXT
        )
    """)

    conn.commit()
    conn.close()


# ─────────────────────────────────────────────────────────────
#  TRAILING STOP + BREAKEVEN
# ─────────────────────────────────────────────────────────────

def cikis_kontrol(
    sembol: str,
    giris_fiyati: float,
    simdi_fiyati: float,
    sabit_stop_pct: float = -2.0
) -> dict:
    """
    Pozisyon için profesyonel çıkış kontrolü.

    Mantık (öncelik sırasıyla):
      1. PARTIAL TP: %5 kârda → yarıyı sat
      2. BREAKEVEN: %2 kârda → stop'u 0'a çek (kayıpsız)
      3. TRAILING: %3+ kârda → max kârdan %1.5 düşünce sat
      4. SABİT STOP: -2% düşerse stop
      5. ZAMAN STOP: 72 saat sonra zorla kapat

    Dönüş: dict with keys:
      cikis_yap (bool), sebep (str), kismi_mi (bool), oran (float),
      yeni_max_kar (float), breakeven_aktif (bool)
    """
    sonuc = {
        "cikis_yap": False,
        "sebep": "",
        "kismi_mi": False,
        "oran": 0.0,
        "yeni_max_kar": 0.0,
        "breakeven_aktif": False
    }

    kar_pct = ((simdi_fiyati - giris_fiyati) / giris_fiyati) * 100

    # Mevcut risk kaydını al
    conn = baglanti()
    c = conn.cursor()
    c.execute("SELECT * FROM pozisyon_risk WHERE sembol=?", (sembol,))
    risk = c.fetchone()

    if risk is None:
        c.execute("""
            INSERT INTO pozisyon_risk
                (sembol, max_kar_pct, breakeven_aktif, partial_alindi,
                 kalan_oran, son_guncelleme)
            VALUES (?, 0, 0, 0, 1.0, ?)
        """, (sembol, datetime.now().isoformat()))
        conn.commit()
        risk = {"max_kar_pct": 0, "breakeven_aktif": 0,
                "partial_alindi": 0, "kalan_oran": 1.0}
    else:
        risk = dict(risk)

    max_kar = max(risk["max_kar_pct"], kar_pct)
    breakeven = bool(risk["breakeven_aktif"])
    partial = bool(risk["partial_alindi"])

    # ── 1. PARTIAL TAKE PROFIT ──
    if not partial and kar_pct >= PARTIAL_TP_TETIK_PCT:
        sonuc["cikis_yap"] = True
        sonuc["kismi_mi"] = True
        sonuc["oran"] = PARTIAL_TP_ORAN
        sonuc["sebep"] = f"PARTIAL_TP_%{PARTIAL_TP_TETIK_PCT}"
        c.execute("""
            UPDATE pozisyon_risk SET
                partial_alindi=1,
                kalan_oran=?,
                breakeven_aktif=1,
                max_kar_pct=?,
                son_guncelleme=?
            WHERE sembol=?
        """, (1.0 - PARTIAL_TP_ORAN, max_kar, datetime.now().isoformat(), sembol))
        conn.commit()
        conn.close()
        sonuc["yeni_max_kar"] = max_kar
        sonuc["breakeven_aktif"] = True
        return sonuc

    # ── 2. BREAKEVEN AKTİVASYON (%2 kâr) ──
    if not breakeven and kar_pct >= BREAKEVEN_TETIK_PCT:
        breakeven = True
        c.execute("""
            UPDATE pozisyon_risk SET breakeven_aktif=1, max_kar_pct=?, son_guncelleme=?
            WHERE sembol=?
        """, (max_kar, datetime.now().isoformat(), sembol))
        conn.commit()

    # ── 3. TRAILING STOP (%3+ kâr) ──
    if max_kar >= TRAILING_TETIK_PCT:
        trailing_seviye = max_kar - TRAILING_MESAFE_PCT
        if kar_pct <= trailing_seviye:
            sonuc["cikis_yap"] = True
            sonuc["sebep"] = f"TRAILING_STOP (max:{max_kar:.2f}% → şimdi:{kar_pct:.2f}%)"
            sonuc["oran"] = 1.0
            sonuc["yeni_max_kar"] = max_kar
            conn.close()
            return sonuc

    # ── 4. BREAKEVEN STOP (kâr 0'a düşerse) ──
    if breakeven and kar_pct <= 0.1:  # %0.1 marjla
        sonuc["cikis_yap"] = True
        sonuc["sebep"] = "BREAKEVEN_STOP (kayıpsız çıkış)"
        sonuc["oran"] = 1.0
        sonuc["yeni_max_kar"] = max_kar
        conn.close()
        return sonuc

    # ── 5. SABİT STOP-LOSS ──
    if kar_pct <= sabit_stop_pct:
        sonuc["cikis_yap"] = True
        sonuc["sebep"] = f"STOP_LOSS ({sabit_stop_pct}%)"
        sonuc["oran"] = 1.0
        sonuc["yeni_max_kar"] = max_kar
        conn.close()
        return sonuc

    # ── max kâr güncelle ──
    if max_kar > risk["max_kar_pct"]:
        c.execute("""
            UPDATE pozisyon_risk SET max_kar_pct=?, son_guncelleme=?
            WHERE sembol=?
        """, (max_kar, datetime.now().isoformat(), sembol))
        conn.commit()

    conn.close()
    sonuc["yeni_max_kar"] = max_kar
    sonuc["breakeven_aktif"] = breakeven
    return sonuc


# ─────────────────────────────────────────────────────────────
#  ZAMAN STOP — 72 saatten uzun süre tutma
# ─────────────────────────────────────────────────────────────

def zaman_stop_kontrol(giris_zamani_str: str) -> bool:
    try:
        giris = datetime.fromisoformat(giris_zamani_str)
        return (datetime.now() - giris) > timedelta(hours=MAX_TUTMA_SAATI)
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────
#  CIRCUIT BREAKER — Ardışık zarar koruması
# ─────────────────────────────────────────────────────────────

def ardisik_zarar_kontrol() -> tuple:
    """
    Son N işleme bakar, hepsi zararsa circuit breaker tetikler.
    Dönüş: (durakla_mı, ardışık_zarar_sayısı)
    """
    conn = baglanti()
    c = conn.cursor()
    c.execute("""
        SELECT kar_zarar_pct FROM sim_pozisyonlar
        WHERE durum='KAPALI'
        ORDER BY cikis_zamani DESC
        LIMIT ?
    """, (ARDISIK_ZARAR_LIMITI,))
    son_islemler = [r["kar_zarar_pct"] for r in c.fetchall()]
    conn.close()

    if len(son_islemler) < ARDISIK_ZARAR_LIMITI:
        return False, 0

    if all(k < 0 for k in son_islemler):
        return True, len(son_islemler)
    return False, 0


# ─────────────────────────────────────────────────────────────
#  DAILY DRAWDOWN LIMIT — Günlük max kayıp
# ─────────────────────────────────────────────────────────────

def gunluk_drawdown_kontrol() -> tuple:
    """
    Bugünkü toplam kayıp limiti aştı mı?
    Dönüş: (limit_asıldı_mı, gunluk_kar_pct)
    """
    conn = baglanti()
    c = conn.cursor()
    bugun = datetime.now().date().isoformat()
    c.execute("""
        SELECT SUM(kar_zarar_usdt) as toplam, COUNT(*) as adet
        FROM sim_pozisyonlar
        WHERE durum='KAPALI' AND DATE(cikis_zamani)=?
    """, (bugun,))
    row = c.fetchone()
    conn.close()

    toplam = row["toplam"] or 0
    if toplam == 0:
        return False, 0.0

    # Yüzde olarak hesapla (1000 USDT bazlı)
    gunluk_pct = (toplam / 1000.0) * 100
    return gunluk_pct <= GUNLUK_DRAWDOWN_LIMIT, gunluk_pct


# ─────────────────────────────────────────────────────────────
#  COOLDOWN — Bot duraklat / devam ettir
# ─────────────────────────────────────────────────────────────

def cooldown_aktif_mi() -> tuple:
    """Bot şu an cooldown'da mı?"""
    conn = baglanti()
    c = conn.cursor()
    c.execute("SELECT deger FROM bot_durum WHERE anahtar='cooldown_bitis'")
    row = c.fetchone()
    conn.close()

    if not row:
        return False, None

    try:
        bitis = datetime.fromisoformat(row["deger"])
        if datetime.now() < bitis:
            return True, bitis
    except Exception:
        pass
    return False, None


def cooldown_baslat(dakika: int = COOLDOWN_DAKIKA, sebep: str = ""):
    """Botu N dakika duraklat."""
    bitis = datetime.now() + timedelta(minutes=dakika)
    conn = baglanti()
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO bot_durum (anahtar, deger) VALUES (?, ?)
    """, ("cooldown_bitis", bitis.isoformat()))
    c.execute("""
        INSERT OR REPLACE INTO bot_durum (anahtar, deger) VALUES (?, ?)
    """, ("cooldown_sebep", sebep))
    conn.commit()
    conn.close()


# ─────────────────────────────────────────────────────────────
#  CORRELATION GUARD — Benzer coin sayısı
# ─────────────────────────────────────────────────────────────

# Yüksek korelasyonlu coin kategorileri
KOREL_KATEGORILER = {
    "memecoin": ["DOGE", "SHIB", "PEPE", "FLOKI", "BONK", "WIF", "MEMEFI",
                  "HMSTR", "DOGS", "NEIRO", "POPCAT", "MOG", "WEN", "CAT"],
    "ai":       ["FET", "AGIX", "OCEAN", "NEAR", "RNDR", "TAO", "ARKM",
                  "WLD", "GRT", "VIRTUAL", "AI", "GPT"],
    "layer1":   ["ETH", "SOL", "AVAX", "ADA", "DOT", "ATOM", "NEAR",
                  "APT", "SUI", "TON", "ICP", "ALGO", "LINK"],
    "gaming":   ["IMX", "GALA", "AXS", "SAND", "MANA", "ENJ", "PIXEL",
                  "GODS", "BEAM", "RON", "GMT", "GHST"],
    "defi":     ["UNI", "AAVE", "MKR", "COMP", "SUSHI", "CRV", "1INCH",
                  "DYDX", "JUP", "RAY", "GMX", "PENDLE"],
}


def koreli_pozisyon_sayisi(yeni_sembol: str) -> tuple:
    """
    Yeni sembolün ait olduğu kategoride şu an kaç açık pozisyon var?
    Dönüş: (kategori, açık_sayı)
    """
    coin = yeni_sembol.split("-")[0].upper()

    kategori = None
    for kat, coinler in KOREL_KATEGORILER.items():
        if any(coin.startswith(c) or c in coin for c in coinler):
            kategori = kat
            break

    if not kategori:
        return None, 0

    conn = baglanti()
    c = conn.cursor()
    c.execute("SELECT sembol FROM sim_pozisyonlar WHERE durum='ACIK'")
    acik_semboller = [r["sembol"].split("-")[0].upper() for r in c.fetchall()]
    conn.close()

    sayi = sum(
        1 for s in acik_semboller
        if any(s.startswith(c) or c in s for c in KOREL_KATEGORILER[kategori])
    )
    return kategori, sayi


# ─────────────────────────────────────────────────────────────
#  POSITION SIZING — Volatiliteye göre miktar
# ─────────────────────────────────────────────────────────────

def pozisyon_miktari_hesapla(atr_pct: float,
                              hedef_risk_usdt: float = 1.0,
                              base_miktar: float = 50.0) -> float:
    """
    Volatiliteye göre pozisyon miktarı:
      - Düşük volatilite (ATR <%1): büyük pozisyon
      - Yüksek volatilite (ATR >%5): küçük pozisyon

    hedef_risk_usdt = Bu işlemde kabul edilen max kayıp ($)
    Çünkü stop = ATR×2 olduğu için, miktar = hedef_risk / (ATR%×2/100)
    """
    if atr_pct <= 0:
        return base_miktar

    # Stop mesafesi = ATR × 2 (yüzde olarak)
    stop_mesafe_pct = atr_pct * 2

    # Hedef risk için miktar = hedef_risk / stop_mesafe
    miktar = (hedef_risk_usdt * 100) / stop_mesafe_pct

    # Sınırla: 10-100 USDT
    return max(10.0, min(100.0, miktar))


# ─────────────────────────────────────────────────────────────
#  RİSK ÖZETİ — Dashboard için
# ─────────────────────────────────────────────────────────────

def risk_ozeti() -> dict:
    """Anlık risk durumunu döndürür."""
    cooldown, bitis = cooldown_aktif_mi()
    ardisik, sayi = ardisik_zarar_kontrol()
    drawdown, gunluk_pct = gunluk_drawdown_kontrol()

    return {
        "cooldown_aktif": cooldown,
        "cooldown_bitis": bitis.isoformat() if bitis else None,
        "ardisik_zarar": sayi,
        "gunluk_kar_pct": round(gunluk_pct, 2),
        "drawdown_limiti_asildi": drawdown
    }


def pozisyon_risk_temizle(sembol: str):
    """Pozisyon kapanınca risk kaydını sil."""
    conn = baglanti()
    c = conn.cursor()
    c.execute("DELETE FROM pozisyon_risk WHERE sembol=?", (sembol,))
    conn.commit()
    conn.close()
