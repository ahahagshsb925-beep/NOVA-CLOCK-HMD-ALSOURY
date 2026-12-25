import asyncio
import logging
import os
import sqlite3
import shutil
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
from aiogram.exceptions import TelegramBadRequest

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN", "").strip()
LEGACY_DB_PATH = os.getenv("DATABASE_PATH", "nova_clock.db")
DB_PATH = os.getenv("PERSISTENT_DB_PATH", "/data/nova_clock.db")
if not TOKEN:
    raise RuntimeError("يرجى إضافة BOT_TOKEN ضمن متغيرات Railway")

os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
# Migrate the previous SQLite file once when the persistent database is first created.
if not os.path.exists(DB_PATH):
    legacy_abs = os.path.abspath(LEGACY_DB_PATH)
    persistent_abs = os.path.abspath(DB_PATH)
    if legacy_abs != persistent_abs and os.path.isfile(LEGACY_DB_PATH):
        shutil.copy2(LEGACY_DB_PATH, DB_PATH)
        logging.info("Migrated existing SQLite database to persistent storage")
db = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
db.row_factory = sqlite3.Row
db.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    connection_id TEXT UNIQUE,
    first_name TEXT NOT NULL DEFAULT '',
    original_last_name TEXT NOT NULL DEFAULT '',
    timezone TEXT NOT NULL DEFAULT 'Europe/Berlin',
    style TEXT NOT NULL DEFAULT 'bold',
    enabled INTEGER NOT NULL DEFAULT 0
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
STYLE_LABELS = {
    "bold": "𝟎𝟎:𝟎𝟎",
    "plain": "00:00",
    "double": "𝟘𝟘:𝟘𝟘",
    "sans": "𝟬𝟬:𝟬𝟬",
    "mono": "𝟶𝟶:𝟶𝟶",
    "circled": "⓪⓪:⓪⓪",
    "fullwidth": "００:００",
}
DECORATIONS = {
    "bold": "{time}",
    "plain": "{time}",
    "double": "{time}",
    "sans": "{time}",
    "mono": "{time}",
    "circled": "『{time}』",
    "fullwidth": "✦ {time} ✦",
}

def clean_clock_artifacts(value: str) -> str:
    """Remove clock values previously appended by older bot runs."""
    import re
    text = value or ""
    digit_map = {}
    digit_sets = [
        "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗", "𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡",
        "𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵", "𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿",
        "⓪①②③④⑤⑥⑦⑧⑨", "０１２３４５６７８９",
    ]
    for digits in digit_sets:
        digit_map.update({char: str(i) for i, char in enumerate(digits)})
    text = text.translate(str.maketrans(digit_map))
    text = re.sub(r"[『✦]?\s*(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)\s*[』✦]?", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .|·—-")
    return text
def get_user(user_id):
    return db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()

def save_connection(connection: BusinessConnection):
    user = connection.user
    db.execute("""
        INSERT INTO users(user_id, connection_id, first_name, original_last_name)
        VALUES(?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
            connection_id=excluded.connection_id,
            first_name=excluded.first_name
    """, (user.id, connection.id, user.first_name or "", clean_clock_artifacts(user.last_name or "")))
    db.commit()

def set_setting(user_id: int, field: str, value):
    if field not in {"enabled", "timezone", "style"}:
        raise ValueError("Invalid setting")
    db.execute(f"UPDATE users SET {field}=? WHERE user_id=?", (value, user_id))
    db.commit()

def clock_text(zone: str, style: str) -> str:
    raw = datetime.now(ZoneInfo(zone)).strftime("%H:%M")
    digits = DIGITS.get(style, DIGITS["bold"])
    return raw.translate(str.maketrans("0123456789", digits))

def panel_text(user_id: int) -> str:
    row = get_user(user_id)
    if not row or not row["connection_id"]:
        return (
            "🕒 <b>NOVA CLOCK</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "أهلاً بك! البوت متاح للجميع مجاناً.\n\n"
            "1️⃣ افتح إعدادات تيليجرام Business في حسابك.\n"
            "2️⃣ اربط البوت بحسابك وامنحه صلاحية تغيير الاسم.\n"
            "3️⃣ ارجع واضغط /start.\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "كل مستخدم لديه إعداداته الخاصة."
        )
    state = "🟢 تعمل" if row["enabled"] else "🔴 متوقفة"
    zone = TIMEZONES.get(row["timezone"], "🇩🇪 ألمانيا")
    style = STYLE_LABELS.get(row["style"], STYLE_LABELS["bold"])
    current = clock_text(row["timezone"], row["style"])
    return (
        "🕒 <b>NOVA CLOCK</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"⚙️ الحالة: <b>{state}</b>\n"
        f"🌍 التوقيت: <b>{zone}</b>\n"
        f"✨ الزخرفة: <b>{style}</b>\n"
        f"🕰 الوقت الآن: <b>{current}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "إعداداتك خاصة فيك:"
    )

def panel_keyboard(user_id: int) -> InlineKeyboardMarkup:
    row = get_user(user_id)
    enabled = bool(row and row["enabled"])
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🟢 تشغيل الساعة", callback_data="clock:on", style="success"),
            InlineKeyboardButton(text="🔴 إيقاف الساعة", callback_data="clock:off", style="danger"),
        ],
        [
            InlineKeyboardButton(text="🇸🇾 توقيت سوريا", callback_data="zone:Asia/Damascus", style="primary"),
            InlineKeyboardButton(text="🇩🇪 توقيت ألمانيا", callback_data="zone:Europe/Berlin", style="primary"),
        ],
        [InlineKeyboardButton(text="✨ زخرفة الساعة", callback_data="style:menu", style="primary")],
        [InlineKeyboardButton(text="🔄 تحديث اللوحة", callback_data="panel:refresh", style="primary")],
        [InlineKeyboardButton(text="👨‍💻 المطوّر", url="https://t.me/L_F_H", style="primary")],
    ])

def style_keyboard():
    rows = []
    for key, label in STYLE_LABELS.items():
        rows.append([InlineKeyboardButton(text=f"✨ {label}", callback_data=f"style:{key}", style="primary")])
    rows.append([InlineKeyboardButton(text="⬅️ رجوع", callback_data="panel:back", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

async def safe_edit_message(message, text, reply_markup):
    try:
        await message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        # Telegram returns this when the panel already contains exactly the same content.
        if "message is not modified" not in str(exc).lower():
            raise

async def edit_panel(call: CallbackQuery, notice: str = ""):
    row = get_user(call.from_user.id)
    if not row or not row["connection_id"]:
        await call.answer("اربط حساب Business أولاً.", show_alert=True)
        return
    await call.answer(notice)
    if call.message:
        await safe_edit_message(
            call.message,
            panel_text(call.from_user.id),
            panel_keyboard(call.from_user.id),
        )

@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        panel_text(message.from_user.id),
        reply_markup=panel_keyboard(message.from_user.id),
    )

@dp.business_connection()
async def on_business_connection(connection: BusinessConnection):
    if not connection.is_enabled:
        db.execute(
            "UPDATE users SET enabled=0, connection_id=NULL WHERE connection_id=?",
            (connection.id,),
        )
        db.commit()
        return
    rights = connection.rights
    if not rights or not getattr(rights, "can_edit_name", False):
        logging.warning("Business connection %s has no can_change_name permission", connection.id)
        return
    save_connection(connection)
    logging.info("Business connection saved for Telegram user %s", connection.user.id)

@dp.callback_query(F.data == "clock:on")
async def clock_on(call: CallbackQuery):
    row = get_user(call.from_user.id)
    if not row or not row["connection_id"]:
        await call.answer("اربط حساب Business أولاً.", show_alert=True)
        return
    set_setting(call.from_user.id, "enabled", 1)
    await edit_panel(call, "تم تشغيل الساعة 🟢")

@dp.callback_query(F.data == "clock:off")
async def clock_off(call: CallbackQuery):
    row = get_user(call.from_user.id)
    if not row or not row["connection_id"]:
        await call.answer("اربط حساب Business أولاً.", show_alert=True)
        return
    set_setting(call.from_user.id, "enabled", 0)
    try:
        await bot.set_business_account_name(
            business_connection_id=row["connection_id"],
            first_name=(row["first_name"] or " ")[:64],
            last_name=clean_clock_artifacts(row["original_last_name"] or "")[:64],
        )
    except Exception:
        logging.exception("Could not restore the original account name")
    await edit_panel(call, "تم إيقاف الساعة 🔴")

@dp.callback_query(F.data.startswith("zone:"))
async def choose_zone(call: CallbackQuery):
    row = get_user(call.from_user.id)
    if not row or not row["connection_id"]:
        await call.answer("اربط حساب Business أولاً.", show_alert=True)
        return
    zone = call.data.split(":", 1)[1]
    if zone not in TIMEZONES:
        await call.answer("توقيت غير معروف", show_alert=True)
        return
    set_setting(call.from_user.id, "timezone", zone)
    await edit_panel(call, "تم تغيير التوقيت 🌍")

@dp.callback_query(F.data == "style:menu")
async def style_menu(call: CallbackQuery):
    row = get_user(call.from_user.id)
    if not row or not row["connection_id"]:
        await call.answer("اربط حساب Business أولاً.", show_alert=True)
        return
    await call.answer()
    if call.message:
        await safe_edit_message(
            call.message,
            "✨ <b>اختر زخرفة الساعة</b>",
            style_keyboard(),
        )

@dp.callback_query(F.data.startswith("style:"))
async def choose_style(call: CallbackQuery):
    row = get_user(call.from_user.id)
    if not row or not row["connection_id"]:
        await call.answer("اربط حساب Business أولاً.", show_alert=True)
        return
    style = call.data.split(":", 1)[1]
    if style not in STYLE_LABELS:
        await call.answer("زخرفة غير معروفة", show_alert=True)
        return
    set_setting(call.from_user.id, "style", style)
    await edit_panel(call, "تم حفظ الزخرفة ✨")

@dp.callback_query(F.data.in_({"panel:refresh", "panel:back"}))
async def refresh_panel(call: CallbackQuery):
    await edit_panel(call, "تم تحديث اللوحة 🔄")

async def name_clock_worker():
    last_values = {}
    last_attempts = {}
    while True:
        try:
            rows = db.execute(
                "SELECT * FROM users WHERE enabled=1 AND connection_id IS NOT NULL"
            ).fetchall()
            for row in rows:
                try:
                    now = datetime.now(ZoneInfo(row["timezone"]))
                    minute = now.strftime("%Y-%m-%d %H:%M")
                    key = (row["user_id"], minute, row["timezone"], row["style"])
                    user_id = row["user_id"]
                    if last_values.get(user_id) == key:
                        continue
                    # Avoid hammering Telegram when a temporary network/API error occurs.
                    if asyncio.get_running_loop().time() - last_attempts.get(user_id, 0) < 60:
                        continue
                    last_attempts[user_id] = asyncio.get_running_loop().time()
                    time_value = clock_text(row["timezone"], row["style"])
                    template = DECORATIONS.get(row["style"], "{time}")
                    clock = template.format(time=time_value)
                    # Clean old clock values from saved data, then append exactly one current clock.
                    original_last_name = clean_clock_artifacts(row["original_last_name"] or "")
                    if original_last_name != (row["original_last_name"] or ""):
                        db.execute(
                            "UPDATE users SET original_last_name=? WHERE user_id=?",
                            (original_last_name, user_id),
                        )
                        db.commit()
                    last_name = " ".join(part for part in [original_last_name, clock] if part)[:64]
                    await bot.set_business_account_name(
                        business_connection_id=row["connection_id"],
                        first_name=(row["first_name"] or " ")[:64],
                        last_name=last_name,
                    )
                    last_values[row["user_id"]] = key
                except Exception as exc:
                    logging.warning("Name clock update deferred for user %s: %s", row["user_id"], exc)
        except Exception:
            logging.exception("Clock worker failed")
        await asyncio.sleep(10)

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
