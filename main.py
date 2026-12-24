import asyncio
import logging
import os
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message, CallbackQuery, BusinessConnection,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
DB_PATH = os.getenv("DATABASE_PATH", "nova_clock.db")

if not TOKEN or not OWNER_ID:
    raise RuntimeError("يرجى ضبط BOT_TOKEN و OWNER_ID في متغيرات Railway")

os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute("""
CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    enabled INTEGER NOT NULL DEFAULT 0,
    timezone TEXT NOT NULL DEFAULT 'Europe/Berlin',
    style TEXT NOT NULL DEFAULT 'bold'
)
""")
db.execute("""
INSERT OR IGNORE INTO settings (id, enabled, timezone, style)
VALUES (1, 0, 'Europe/Berlin', 'bold')
""")
db.execute("""
CREATE TABLE IF NOT EXISTS business_connections (
    connection_id TEXT PRIMARY KEY,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL
)
""")
db.commit()

TIMEZONES = {
    "Europe/Berlin": "🇩🇪 ألمانيا",
    "Asia/Damascus": "🇸🇾 سوريا",
}
DIGITS = {
    "bold": "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗",
    "plain": "0123456789",
    "double": "𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡",
    "sans": "𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵",
    "mono": "𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿",
    "circled": "⓪①②③④⑤⑥⑦⑧⑨",
    "fullwidth": "０１２３４５６７８９",
}

def settings():
    return dict(db.execute("SELECT * FROM settings WHERE id=1").fetchone())

def update_setting(key: str, value):
    if key not in {"enabled", "timezone", "style"}:
        raise ValueError("Invalid setting")
    db.execute(f"UPDATE settings SET {key}=? WHERE id=1", (value,))
    db.commit()

def clock_text(zone: str, style: str) -> str:
    raw = datetime.now(ZoneInfo(zone)).strftime("%H:%M")
    return raw.translate(str.maketrans("0123456789", DIGITS.get(style, DIGITS["bold"])))

def panel_text() -> str:
    s = settings()
    zone = s["timezone"]
    now = clock_text(zone, s["style"])
    state = "🟢 تعمل" if s["enabled"] else "🔴 متوقفة"
    return (
        "⏰ <b>NOVA CLOCK</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"الحالة: <b>{state}</b>\n"
        f"التوقيت المختار: <b>{TIMEZONES[zone]}</b>\n"
        f"الساعة الآن: <b>{now}</b>\n"
        f"شكل الأرقام: <b>{s['style']}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "اختر التوقيت أو تحكّم بساعة الاسم من الأزرار."
    )

def panel_keyboard() -> InlineKeyboardMarkup:
    s = settings()
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=("🟢 إيقاف الساعة" if s["enabled"] else "▶️ تشغيل الساعة"),
            callback_data="clock:toggle",
        )],
        [
            InlineKeyboardButton(
                text=("✅ " if s["timezone"] == "Europe/Berlin" else "") + "🇩🇪 ألمانيا",
                callback_data="clock:zone:Europe/Berlin",
            ),
            InlineKeyboardButton(
                text=("✅ " if s["timezone"] == "Asia/Damascus" else "") + "🇸🇾 سوريا",
                callback_data="clock:zone:Asia/Damascus",
            ),
        ],
        [
            InlineKeyboardButton(text="𝟎𝟎:𝟎𝟎", callback_data="clock:style:bold"),
            InlineKeyboardButton(text="00:00", callback_data="clock:style:plain"),
            InlineKeyboardButton(text="𝟘𝟘:𝟘𝟘", callback_data="clock:style:double"),
        ],
        [
            InlineKeyboardButton(text="𝟬𝟬:𝟬𝟬", callback_data="clock:style:sans"),
            InlineKeyboardButton(text="𝟶𝟶:𝟶𝟶", callback_data="clock:style:mono"),
            InlineKeyboardButton(text="⓪⓪:⓪⓪", callback_data="clock:style:circled"),
        ],
        [InlineKeyboardButton(text="００:００", callback_data="clock:style:fullwidth")],
        [InlineKeyboardButton(text="🔄 تحديث", callback_data="clock:refresh")],
    ])

bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

async def edit_panel(callback: CallbackQuery, notice: str = ""):
    if callback.from_user.id != OWNER_ID:
        await callback.answer("⛔ هذا الزر لصاحب البوت فقط", show_alert=True)
        return
    await callback.answer(notice)
    if callback.message:
        # تعديل نفس رسالة اللوحة، دون إرسال رسالة جديدة.
        await callback.message.edit_text(panel_text(), reply_markup=panel_keyboard())

@dp.message(CommandStart())
async def start(message: Message):
    if message.from_user and message.from_user.id != OWNER_ID:
        await message.answer("⛔ هذا البوت خاص بصاحبه.")
        return
    await message.answer(panel_text(), reply_markup=panel_keyboard())

@dp.callback_query(F.data == "clock:toggle")
async def toggle_clock(callback: CallbackQuery):
    if callback.from_user.id != OWNER_ID:
        await callback.answer("⛔ هذا الزر لصاحب البوت فقط", show_alert=True)
        return
    current = settings()["enabled"]
    update_setting("enabled", 0 if current else 1)
    await edit_panel(callback, "تم تحديث حالة الساعة ✅")

@dp.callback_query(F.data.startswith("clock:zone:"))
async def choose_timezone(callback: CallbackQuery):
    if callback.from_user.id != OWNER_ID:
        await callback.answer("⛔ هذا الزر لصاحب البوت فقط", show_alert=True)
        return
    zone = callback.data.rsplit(":", 1)[1]
    if zone not in TIMEZONES:
        await callback.answer("توقيت غير معروف", show_alert=True)
        return
    update_setting("timezone", zone)
    await edit_panel(callback, "تم تغيير التوقيت ✅")

@dp.callback_query(F.data.startswith("clock:style:"))
async def choose_style(callback: CallbackQuery):
    if callback.from_user.id != OWNER_ID:
        await callback.answer("⛔ هذا الزر لصاحب البوت فقط", show_alert=True)
        return
    style = callback.data.rsplit(":", 1)[1]
    if style not in DIGITS:
        await callback.answer("شكل أرقام غير معروف", show_alert=True)
        return
    update_setting("style", style)
    await edit_panel(callback, "تم تغيير شكل الأرقام ✅")

@dp.callback_query(F.data == "clock:refresh")
async def refresh_panel(callback: CallbackQuery):
    await edit_panel(callback, "تم تحديث اللوحة 🔄")

@dp.business_connection()
async def on_business_connection(connection: BusinessConnection):
    if connection.user.id != OWNER_ID:
        return
    if not connection.is_enabled:
        db.execute(
            "DELETE FROM business_connections WHERE connection_id=?",
            (connection.id,),
        )
        db.commit()
        logging.info("Business connection disabled.")
        return

    rights = connection.rights
    can_change_name = bool(getattr(rights, "can_change_name", False))
    if not can_change_name:
        logging.warning("The connected bot needs the can_change_name Business permission.")
        return

    existing = db.execute(
        "SELECT connection_id FROM business_connections WHERE connection_id=?",
        (connection.id,),
    ).fetchone()
    if not existing:
        db.execute(
            "INSERT INTO business_connections(connection_id, first_name, last_name) VALUES(?, ?, ?)",
            (connection.id, connection.user.first_name or " ", connection.user.last_name or ""),
        )
        db.commit()
    logging.info("Business connection ready for name clock.")

async def name_clock_worker():
    last_minute = None
    while True:
        s = settings()
        if s["enabled"]:
            zone = s["timezone"]
            now = datetime.now(ZoneInfo(zone))
            minute_key = (zone, now.strftime("%Y-%m-%d %H:%M"), s["style"])
            if minute_key != last_minute:
                clock = clock_text(zone, s["style"])
                rows = db.execute("SELECT * FROM business_connections").fetchall()
                for row in rows:
                    first_name = (row["first_name"] or " ")[:64]
                    base_last = row["last_name"] or ""
                    last_name = (f"{base_last} {clock}".strip() if base_last else clock)[:64]
                    try:
                        await bot.set_business_account_name(
                            business_connection_id=row["connection_id"],
                            first_name=first_name,
                            last_name=last_name,
                        )
                    except Exception:
                        logging.exception("Could not update the connected Business account name.")
                last_minute = minute_key
            await asyncio.sleep(max(1, 60 - now.second + 1))
        else:
            await asyncio.sleep(5)

async def main():
    worker = asyncio.create_task(name_clock_worker())
    try:
        await dp.start_polling(
            bot,
            allowed_updates=["message", "callback_query", "business_connection"],
        )
    finally:
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass
        await bot.session.close()
        db.close()

if __name__ == "__main__":
    asyncio.run(main())
