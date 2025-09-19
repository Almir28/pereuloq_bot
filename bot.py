# bot.py
import json
import logging
from pathlib import Path
from typing import Dict, Any

from telegram import (
    Update, InlineKeyboardMarkup, InlineKeyboardButton,
    InputFile
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

# ========= НАСТРОЙКИ =========
BOT_TOKEN = "7597939630:AAEK_sIInD_gFXPJ9mmeZmqMwJtJLpdjaBs"
ADMIN_ID = 123456789  # твой Telegram ID
CARD_DETAILS = (
    "💳 Реквизиты для оплаты:\n"
    "Банк: Т-Банк\n"
    "Карта: 5536 •••• •••• 1234\n"
    "Получатель: Иван Иванов\n\n"
    "Сумма: 299 ₽ (месяц)\n\n"
    "После перевода пришли сюда СКРИН платежа."
)
ACCESS_PASSWORD = "PEREULOQ-2025"  # пароль для закрытого раздела
DB_PATH = Path("db.json")
# =============================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("paywall-bot")


# --- простейшая "база" на json ---
def load_db() -> Dict[str, Any]:
    if DB_PATH.exists():
        try:
            return json.loads(DB_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"approved": [], "pending": []}


def save_db(db: Dict[str, Any]) -> None:
    DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


# --- утилиты ---
def mark_pending(user_id: int):
    db = load_db()
    if user_id not in db["pending"]:
        db["pending"].append(user_id)
    save_db(db)


def unmark_pending(user_id: int):
    db = load_db()
    if user_id in db["pending"]:
        db["pending"].remove(user_id)
    save_db(db)


def approve_user(user_id: int):
    db = load_db()
    if user_id not in db["approved"]:
        db["approved"].append(user_id)
    if user_id in db["pending"]:
        db["pending"].remove(user_id)
    save_db(db)


def is_approved(user_id: int) -> bool:
    db = load_db()
    return user_id in db.get("approved", [])


# --- handlers ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = (
        "Привет, {name}! 👋\n\n"
        "Это бот доступа к закрытым материалам Pereuloq.\n"
        "1) Нажми «Оплатить» — увидишь реквизиты.\n"
        "2) Переведи и пришли сюда скрин.\n"
        "3) Админ подтвердит и бот пришлёт пароль. 🔐"
    ).format(name=user.first_name or "друг")

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("Оплатить", callback_data="show_pay")],
        [InlineKeyboardButton("Мой доступ", callback_data="my_access")]
    ])
    await update.effective_message.reply_text(text, reply_markup=kb)


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data

    if data == "show_pay":
        mark_pending(query.from_user.id)
        await query.message.reply_text(CARD_DETAILS)
        await query.message.reply_text(
            "📸 Как оплатишь — пришли сюда **скриншот** перевода.\n"
            "Я отправлю его админу на проверку.",
            parse_mode="Markdown"
        )
        return

    if data == "my_access":
        if is_approved(query.from_user.id):
            await query.message.reply_text(
                f"✅ Доступ одобрен!\nТвой пароль: **{ACCESS_PASSWORD}**",
                parse_mode="Markdown"
            )
        else:
            await query.message.reply_text(
                "⏳ Пока доступ не одобрен. Если ты уже оплатил — пришли пожалуйста скрин перевода."
            )
        return

    # админские кнопки approve/reject:<user_id>
    if data.startswith("approve:"):
        if query.from_user.id != ADMIN_ID:
            await query.message.reply_text("Только админ может это делать.")
            return
        uid = int(data.split(":")[1])
        approve_user(uid)
        await context.bot.send_message(
            chat_id=uid,
            text=f"✅ Платёж подтверждён!\nТвой пароль: **{ACCESS_PASSWORD}**",
            parse_mode="Markdown"
        )
        await query.edit_message_caption(caption="✅ Одобрено. Пользователю отправлен пароль.")
        return

    if data.startswith("reject:"):
        if query.from_user.id != ADMIN_ID:
            await query.message.reply_text("Только админ может это делать.")
            return
        uid = int(data.split(":")[1])
        unmark_pending(uid)
        await context.bot.send_message(
            chat_id=uid,
            text="❌ К сожалению, платёж не подтверждён. Проверь данные/скрин и пришли ещё раз."
        )
        await query.edit_message_caption(caption="❌ Отклонено админом.")
        return


async def pay_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mark_pending(update.effective_user.id)
    await update.message.reply_text(CARD_DETAILS)
    await update.message.reply_text(
        "📸 Пришли сюда **скриншот** перевода — я отправлю его админу.",
        parse_mode="Markdown"
    )


async def my_access_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if is_approved(update.effective_user.id):
        await update.message.reply_text(
            f"✅ Доступ одобрен!\nТвой пароль: **{ACCESS_PASSWORD}**",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text("⏳ Пока доступ не одобрен. Если уже платил — пришли скрин.")


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пользователь прислал скрин: отправляем администратору c кнопками."""
    user = update.effective_user
    photo = update.message.photo[-1]  # самое большое
    file = await photo.get_file()

    # Текст для админа
    caption = (
        f"🧾 Скрин оплаты от пользователя:\n"
        f"{user.mention_html()} (id: <code>{user.id}</code>)\n\n"
        f"Одобрить доступ и отправить пароль?",
    )
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Одобрить", callback_data=f"approve:{user.id}"),
        InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{user.id}")
    ]])

    # Пересылаем фото админу
    await context.bot.send_photo(
        chat_id=ADMIN_ID,
        photo=file.file_id,
        caption="\n".join(caption),
        reply_markup=kb,
        parse_mode="HTML"
    )

    mark_pending(user.id)
    await update.message.reply_text(
        "Спасибо! 📨 Скрин отправлен админу. Обычно проверяем быстро."
    )


async def handle_doc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Если пользователь отправил скрин как документ — обработаем аналогично."""
    user = update.effective_user
    doc = update.message.document
    if not doc:
        return
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Одобрить", callback_data=f"approve:{user.id}"),
        InlineKeyboardButton("❌ Отклонить", callback_data=f"reject:{user.id}")
    ]])
    caption = (
        f"🧾 Документ от {user.mention_html()} (id: <code>{user.id}</code>)",
    )
    await context.bot.send_document(
        chat_id=ADMIN_ID,
        document=doc.file_id,
        caption="\n".join(caption),
        reply_markup=kb,
        parse_mode="HTML"
    )
    mark_pending(user.id)
    await update.message.reply_text(
        "Спасибо! 📨 Документ отправлен админу на проверку."
    )


async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
      "Я жду скрин оплаты. Или используй команды: /pay, /myaccess, /start."
    )


def main():
    app = Application.builder().token(BOT_TOKEN).build()

    # команды
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("pay", pay_cmd))
    app.add_handler(CommandHandler("myaccess", my_access_cmd))

    # кнопки (approve/reject, показать реквизиты)
    app.add_handler(CallbackQueryHandler(on_button))

    # входящие файлы от пользователей
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_doc))

    # прочие сообщения
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, unknown))

    log.info("Bot started…")
    app.run_polling(close_loop=False)


if __name__ == "__main__":
    main()