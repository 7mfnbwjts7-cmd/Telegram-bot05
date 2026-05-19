import os
import json
import asyncio
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)

# ─── CONFIG ──────────────────────────────────────────────────────────────────
TOKEN   = os.environ.get("BOT_TOKEN", "8940042608:AAHY8zeYLkPq3u40b224cw1F4eFbA2z6mL8")
CHAT_ID = int(os.environ.get("CHAT_ID", "535655527"))
DATA_FILE = "tasks.json"

# ─── STATES ──────────────────────────────────────────────────────────────────
ASK_NAME, ASK_DESC, ASK_DATE, ASK_TIME, ASK_REMIND, ASK_RECUR = range(6)

# ─── DATA ────────────────────────────────────────────────────────────────────
def load_tasks():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_tasks(tasks):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(tasks, f, ensure_ascii=False, indent=2)

def next_id(tasks):
    return max((t["id"] for t in tasks), default=0) + 1

# ─── HELPERS ─────────────────────────────────────────────────────────────────
RECUR_DAYS = {"daily": 1, "weekly": 7, "monthly": 30, "none": None}
RECUR_LABEL = {"daily": "Каждый день", "weekly": "Каждую неделю",
                "monthly": "Каждый месяц", "none": "Без повтора"}

def fmt_dt(dt_str):
    try:
        dt = datetime.fromisoformat(dt_str)
        return dt.strftime("%d.%m.%Y %H:%M")
    except:
        return dt_str

def time_left(dt_str):
    try:
        dt = datetime.fromisoformat(dt_str)
        diff = dt - datetime.now()
        if diff.total_seconds() < 0:
            secs = abs(diff.total_seconds())
            h = int(secs // 3600)
            m = int((secs % 3600) // 60)
            return f"🚨 Просрочено на {h}ч {m}мин"
        h = int(diff.total_seconds() // 3600)
        m = int((diff.total_seconds() % 3600) // 60)
        if h > 24:
            return f"⏳ Через {h//24}дн {h%24}ч"
        return f"⏳ Через {h}ч {m}мин"
    except:
        return ""

def task_text(t, idx=None):
    status = "✅ Выполнено" if t.get("done") else time_left(t["datetime"])
    recur = RECUR_LABEL.get(t.get("recur","none"), "")
    num = f"#{idx} " if idx else ""
    lines = [
        f"{num}📋 *{t['name']}*",
        f"🕐 {fmt_dt(t['datetime'])}",
        f"{status}",
    ]
    if t.get("desc"):
        lines.insert(1, f"📝 {t['desc']}")
    if recur and recur != "Без повтора":
        lines.append(f"♻ {recur}")
    if t.get("remind_min"):
        lines.append(f"🔔 Напомнить за {t['remind_min']} мин")
    return "\n".join(lines)

# ─── COMMANDS ────────────────────────────────────────────────────────────────
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    kb = [
        [InlineKeyboardButton("📋 Все задачи", callback_data="list_all")],
        [InlineKeyboardButton("➕ Добавить работу", callback_data="add_task")],
        [InlineKeyboardButton("🚨 Просроченные", callback_data="list_over"),
         InlineKeyboardButton("✅ Выполненные", callback_data="list_done")],
    ]
    await update.message.reply_text(
        "👷 *График Работ*\n\nВыберите действие:",
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode="Markdown"
    )

async def cmd_list(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await show_list(update, ctx, "all")

# ─── LIST ────────────────────────────────────────────────────────────────────
async def show_list(update, ctx, mode="all"):
    tasks = load_tasks()
    now = datetime.now()

    if mode == "all":
        visible = [t for t in tasks if not t.get("done")]
    elif mode == "done":
        visible = [t for t in tasks if t.get("done")]
    elif mode == "over":
        visible = [t for t in tasks if not t.get("done") and
                   datetime.fromisoformat(t["datetime"]) < now]
    else:
        visible = tasks

    if not visible:
        text = "📭 Нет задач в этом разделе"
    else:
        visible_sorted = sorted(visible, key=lambda t: t["datetime"])
        text = f"📋 *Задачи ({len(visible_sorted)})*\n\n"
        text += "\n\n".join(task_text(t, i+1) for i, t in enumerate(visible_sorted))

    # nav buttons
    kb = [
        [InlineKeyboardButton("📋 Все", callback_data="list_all"),
         InlineKeyboardButton("🚨 Просроч.", callback_data="list_over"),
         InlineKeyboardButton("✅ Выполнен.", callback_data="list_done")],
        [InlineKeyboardButton("➕ Добавить работу", callback_data="add_task")],
    ]

    # action buttons per task
    if visible and mode != "done":
        visible_sorted = sorted(visible, key=lambda t: t["datetime"])
        for i, t in enumerate(visible_sorted):
            row = [
                InlineKeyboardButton(f"✅ #{i+1} Выполнено", callback_data=f"done_{t['id']}"),
                InlineKeyboardButton(f"🗑 #{i+1}", callback_data=f"del_{t['id']}"),
            ]
            kb.insert(-1, row)

    msg = update.message or update.callback_query.message
    if update.callback_query:
        try:
            await update.callback_query.edit_message_text(
                text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"
            )
        except:
            await msg.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    else:
        await msg.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

# ─── ADD TASK CONVERSATION ───────────────────────────────────────────────────
async def start_add(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    q = update.callback_query
    if q:
        await q.answer()
        await q.message.reply_text("✏️ *Новая работа*\n\nВведите название работы:", parse_mode="Markdown")
    else:
        await update.message.reply_text("✏️ *Новая работа*\n\nВведите название работы:", parse_mode="Markdown")
    return ASK_NAME

async def got_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data["name"] = update.message.text.strip()
    await update.message.reply_text("📝 Описание (или напишите *пропустить*):", parse_mode="Markdown")
    return ASK_DESC

async def got_desc(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.strip()
    ctx.user_data["desc"] = "" if txt.lower() in ("пропустить", "skip", "-") else txt
    await update.message.reply_text(
        "📅 Введите дату в формате *ДД.ММ.ГГГГ*\nНапример: `25.05.2026`",
        parse_mode="Markdown"
    )
    return ASK_DATE

async def got_date(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.strip()
    try:
        d = datetime.strptime(txt, "%d.%m.%Y")
        ctx.user_data["date"] = d
        await update.message.reply_text(
            "🕐 Введите время в формате *ЧЧ:ММ*\nНапример: `09:00`",
            parse_mode="Markdown"
        )
        return ASK_TIME
    except:
        await update.message.reply_text("❌ Неверный формат. Введите дату как *ДД.ММ.ГГГГ*:", parse_mode="Markdown")
        return ASK_DATE

async def got_time(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.strip()
    try:
        t = datetime.strptime(txt, "%H:%M")
        d = ctx.user_data["date"]
        ctx.user_data["datetime"] = datetime(d.year, d.month, d.day, t.hour, t.minute)
        await update.message.reply_text(
            "🔔 За сколько минут напомнить? (например: *30*)\nИли напишите *0* чтобы не напоминать:",
            parse_mode="Markdown"
        )
        return ASK_REMIND
    except:
        await update.message.reply_text("❌ Неверный формат. Введите время как *ЧЧ:ММ*:", parse_mode="Markdown")
        return ASK_TIME

async def got_remind(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    try:
        ctx.user_data["remind_min"] = int(update.message.text.strip())
    except:
        ctx.user_data["remind_min"] = 30
    kb = [
        [InlineKeyboardButton("Без повтора", callback_data="recur_none")],
        [InlineKeyboardButton("Каждый день", callback_data="recur_daily"),
         InlineKeyboardButton("Каждую неделю", callback_data="recur_weekly")],
        [InlineKeyboardButton("Каждый месяц", callback_data="recur_monthly")],
    ]
    await update.message.reply_text(
        "♻️ Повторение:", reply_markup=InlineKeyboardMarkup(kb)
    )
    return ASK_RECUR

async def got_recur(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    recur = q.data.replace("recur_", "")
    ctx.user_data["recur"] = recur

    tasks = load_tasks()
    dt = ctx.user_data["datetime"]
    task = {
        "id": next_id(tasks),
        "name": ctx.user_data["name"],
        "desc": ctx.user_data.get("desc", ""),
        "datetime": dt.isoformat(),
        "remind_min": ctx.user_data.get("remind_min", 30),
        "recur": recur,
        "done": False,
        "done_at": None,
        "remind_fired": False,
        "due_fired": False,
    }
    tasks.append(task)
    save_tasks(tasks)

    await q.message.reply_text(
        f"✅ *Работа добавлена!*\n\n{task_text(task)}",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❌ Отменено.")
    return ConversationHandler.END

# ─── CALLBACKS ───────────────────────────────────────────────────────────────
async def button_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data

    if data.startswith("list_"):
        await show_list(update, ctx, data.replace("list_",""))

    elif data.startswith("done_"):
        task_id = int(data.replace("done_",""))
        tasks = load_tasks()
        for t in tasks:
            if t["id"] == task_id:
                t["done"] = True
                t["done_at"] = datetime.now().isoformat()
                # schedule next if recurring
                if t["recur"] != "none":
                    days = RECUR_DAYS.get(t["recur"], 7)
                    next_dt = datetime.fromisoformat(t["datetime"]) + timedelta(days=days)
                    new_task = {**t, "id": next_id(tasks), "done": False,
                                "done_at": None, "datetime": next_dt.isoformat(),
                                "remind_fired": False, "due_fired": False}
                    tasks.append(new_task)
                    await q.message.reply_text(
                        f"✅ Выполнено!\n♻ Следующая: *{t['name']}*\n📅 {fmt_dt(next_dt.isoformat())}",
                        parse_mode="Markdown"
                    )
                else:
                    await q.message.reply_text(f"✅ *{t['name']}* — отмечено выполненным!", parse_mode="Markdown")
                break
        save_tasks(tasks)
        await show_list(update, ctx, "all")

    elif data.startswith("del_"):
        task_id = int(data.replace("del_",""))
        tasks = load_tasks()
        tasks = [t for t in tasks if t["id"] != task_id]
        save_tasks(tasks)
        await q.message.reply_text("🗑 Задача удалена.")
        await show_list(update, ctx, "all")

# ─── SCHEDULER ───────────────────────────────────────────────────────────────
async def check_reminders(ctx: ContextTypes.DEFAULT_TYPE):
    tasks = load_tasks()
    now = datetime.now()
    changed = False

    for t in tasks:
        if t.get("done"):
            continue
        try:
            dt = datetime.fromisoformat(t["datetime"])
        except:
            continue

        remind_min = t.get("remind_min", 30)

        # Remind before
        if not t.get("remind_fired") and remind_min > 0:
            remind_at = dt - timedelta(minutes=remind_min)
            if remind_at <= now < dt:
                t["remind_fired"] = True
                changed = True
                await ctx.bot.send_message(
                    CHAT_ID,
                    f"⏰ *Напоминание!*\n\n📋 {t['name']}\n🕐 {fmt_dt(t['datetime'])}\n\nОсталось {remind_min} минут!",
                    parse_mode="Markdown"
                )

        # Due time
        if not t.get("due_fired") and dt <= now < dt + timedelta(minutes=2):
            t["due_fired"] = True
            changed = True
            kb = [[InlineKeyboardButton("✅ Отметить выполненным", callback_data=f"done_{t['id']}")]]
            await ctx.bot.send_message(
                CHAT_ID,
                f"🚨 *Время работы!*\n\n📋 {t['name']}\n{t.get('desc','')}",
                reply_markup=InlineKeyboardMarkup(kb),
                parse_mode="Markdown"
            )

    if changed:
        save_tasks(tasks)

# ─── MAIN ────────────────────────────────────────────────────────────────────
def main():
    app = Application.builder().token(TOKEN).build()

    # Conversation for adding tasks
    conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_add, pattern="^add_task$"),
                      CommandHandler("add", start_add)],
        states={
            ASK_NAME:   [MessageHandler(filters.TEXT & ~filters.COMMAND, got_name)],
            ASK_DESC:   [MessageHandler(filters.TEXT & ~filters.COMMAND, got_desc)],
            ASK_DATE:   [MessageHandler(filters.TEXT & ~filters.COMMAND, got_date)],
            ASK_TIME:   [MessageHandler(filters.TEXT & ~filters.COMMAND, got_time)],
            ASK_REMIND: [MessageHandler(filters.TEXT & ~filters.COMMAND, got_remind)],
            ASK_RECUR:  [CallbackQueryHandler(got_recur, pattern="^recur_")],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(conv)
    app.add_handler(CallbackQueryHandler(button_handler))

    # Check reminders every minute
    app.job_queue.run_repeating(check_reminders, interval=60, first=10)

    print("✅ Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()
