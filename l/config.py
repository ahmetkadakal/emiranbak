# ============================================================
#  TRADE BOT — AYARLAR
#  Binance public API (KYC yok) + Telegram bildirim
# ============================================================

# --- TELEGRAM ---
# @BotFather'dan bot oluştur → token al
# Botuna bir mesaj at → @userinfobot'tan chat_id al
TELEGRAM_TOKEN   = "8617272350:AAGzJ1C0k7PakpnlrwMciBaaGZejnqg4Xfc"   # örn: 7123456789:AAF...
TELEGRAM_CHAT_ID = "7206163984"     # örn: 123456789

# --- STRATEJİ PARAMETRELERİ ---
QUOTE_CURRENCY        = "USDT"
TIMEFRAME             = "1h"      # Binance formatı: 1m 5m 15m 1h 4h 1d
MIN_BARS              = 60
MAX_AL_BAR_GECMIS     = 20
STOP_LOSS_PCT         = -3.5

# MOST parametreleri
MOST_EMA_LIST   = [1, 2, 3, 5, 8, 13, 21, 34]
MOST_PCT_LIST   = [0.01, 0.02, 0.03, 0.05, 0.08, 0.13]

# IFTSTOCH
IFTSTOCH_STOCH_LEN  = 5
IFTSTOCH_WMA_LEN    = 9
IFTSTOCH_ALT_ESIK   = -0.5

# MACD
MACD_FAST   = 12
MACD_SLOW   = 26
MACD_SIGNAL = 9

# --- REHBER TABLO FİLTRELERİ ---
MIN_KAR_PCT       = 2.0
MIN_ISLEM_SAYISI  = 1
MIN_BASARI_ORANI  = 30.0

# --- DOSYA YOLLARI ---
DB_PATH  = "data/trade_bot.db"
LOG_PATH = "logs/"

# --- KARA LİSTE ---
KARA_LISTE = []

# --- ATR STOP-LOSS (dinamik) ---
ATR_CARPAN = 2.0   # Stop-loss = giriş - ATR × bu değer. Test: 2.0 en iyi
