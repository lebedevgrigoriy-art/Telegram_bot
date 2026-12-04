import os
import json
import re
import logging
import requests
import random
from datetime import datetime, timedelta, time as dtime
import pytz
import asyncio
# Supabase через REST API

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
    ConversationHandler,
)

TIMEZONE = pytz.timezone("Asia/Bangkok")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# Токены ботов
BOT_TOKEN = os.environ.get("BOT_TOKEN")
MY_CHAT_ID = int(os.environ.get("MY_CHAT_ID"))
BYBIT_BOT_TOKEN = os.environ.get("BYBIT_BOT_TOKEN")
BYBIT_CHAT_ID = int(os.environ.get("BYBIT_CHAT_ID"))
CINEMA_BOT_TOKEN = os.environ.get("CINEMA_BOT_TOKEN")
VISA_BOT_TOKEN = os.environ.get("VISA_BOT_TOKEN")
TODOIST_BOT_TOKEN = os.environ.get("TODOIST_BOT_TOKEN")
TODOIST_TOKEN = os.environ.get("TODOIST_TOKEN")
SAVINGS_BOT_TOKEN = os.environ.get("SAVINGS_BOT_TOKEN")
BOOKS_BOT_TOKEN = os.environ.get("BOOKS_BOT_TOKEN")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GOOGLE_BOOKS_API_KEY = os.environ.get("GOOGLE_BOOKS_API_KEY", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG = "https://image.tmdb.org/t/p/w500"
TMDB_API_KEY = os.environ.get("TMDB_API_KEY")
OMDB_API_KEY = os.environ.get("OMDB_API_KEY")
KP_API_KEY = os.environ.get("KP_API_KEY")

SAVINGS_GOAL = 10000
TODOIST_API = "https://api.todoist.com/api/v1"

Q1, Q_MOOD, Q2, Q_SELF, Q_JOY, Q3, Q4, Q5 = range(8)
ENTER_DATE, ENTER_EXPIRY = range(2)
WQ1, WQ2, WQ3, WQ4, WQ5, WQ6, WQ7 = range(10, 17)

QUESTIONS = [
    "🌙 Как прошёл сегодняшний день? Что запомнилось больше всего?",
    "💭 Как ты себя чувствуешь? Какие эмоции и состояние сегодня?",
    "🙏 Кому или чему ты сегодня благодарен?",
    "🏆 Чем ты сегодня можешь гордиться? Какие были успехи, даже маленькие?",
    "🎁 Чем ты сегодня себя порадовал?",
    "📖 Какой урок или вывод можно вынести из сегодняшнего дня?",
    "🗓 Какой у тебя план на завтра? Три главных дела.",
]

WEEKLY_QUESTIONS = [
    "📅 *Итоги недели*\n\nКак в целом прошла неделя? Чем запомнилась?",
    "😟 Что больше всего беспокоило тебя на этой неделе?",
    "😊 Чему больше всего радовался на этой неделе?",
    "🙏 Кому и чему ты был благодарен на прошедшей неделе?",
    "😔 О чём жалеешь за прошедшую неделю?",
]

MOTIVATIONS = [
    "Каждый доллар приближает тебя к цели. Так держать! 💪",
    "Дисциплина сегодня — свобода завтра. Ты молодец! 🔥",
    "Маленькие шаги ведут к большим результатам. Продолжай! 🚀",
    "Ты уже ближе к цели, чем вчера. Не останавливайся! ⚡",
    "Богатство строится по кирпичику. Ты кладёшь свой! 🏆",
]




# =====================
# БАЗА ДАННЫХ (Supabase REST API)
# =====================

def sb_headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def sb_get(table, params=None):
    resp = requests.get(f"{SUPABASE_URL}/rest/v1/{table}", headers=sb_headers(), params=params, timeout=10)
    return resp.json() if resp.ok else []


def sb_upsert(table, data, on_conflict="id"):
    headers = sb_headers()
    headers["Prefer"] = f"resolution=merge-duplicates,return=representation"
    last_err = None
    for attempt in range(3):  # до 3 попыток при сетевом сбое
        try:
            resp = requests.post(
                f"{SUPABASE_URL}/rest/v1/{table}?on_conflict={on_conflict}",
                headers=headers,
                json=data,
                timeout=10,
            )
            if resp.ok:
                return True
            logger.error(f"sb_upsert {table} error (attempt {attempt+1}): {resp.status_code} {resp.text}")
            last_err = f"{resp.status_code}"
        except Exception as e:
            logger.error(f"sb_upsert {table} network error (attempt {attempt+1}): {e}")
            last_err = str(e)
    logger.error(f"sb_upsert {table} FAILED after 3 attempts: {last_err}")
    return False


def init_db():
    """Проверяем подключение к Supabase."""
    try:
        resp = requests.get(f"{SUPABASE_URL}/rest/v1/journal", headers=sb_headers(), params={"limit": 1}, timeout=10)
        if resp.status_code == 404:
            logger.warning("Таблицы не найдены — создай их в Supabase SQL Editor")
        else:
            logger.info("Supabase подключён успешно.")
    except Exception as e:
        logger.error(f"Supabase connection error: {e}")


# =====================
# ЖУРНАЛ РЕФЛЕКСИИ
# =====================

def save_entry(date_str, answers):
    logger.info(f"save_entry вызван для {date_str}, полей: {len([k for k,v in answers.items() if v])}")
    ok = sb_upsert("journal", {
        "date": date_str,
        "saved_at": datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M"),
        "day_text": answers.get("day", ""),
        "mood": answers.get("mood", ""),
        "gratitude": answers.get("gratitude", ""),
        "self_gratitude": answers.get("self_gratitude", ""),
        "joy": answers.get("joy", ""),
        "lesson": answers.get("lesson", ""),
        "plan": answers.get("plan", ""),
        "plan_review": answers.get("plan_review", ""),
    }, on_conflict="date")
    if not ok and answers.get("joy"):
        # страховка: если колонки joy ещё нет в Supabase, сохраняем запись без неё
        logger.warning("save_entry: не сохранилось с полем joy, пробую без него (нужен ALTER TABLE journal ADD COLUMN joy)")
        ok = sb_upsert("journal", {
            "date": date_str,
            "saved_at": datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M"),
            "day_text": answers.get("day", ""),
            "mood": answers.get("mood", ""),
            "gratitude": answers.get("gratitude", ""),
            "self_gratitude": answers.get("self_gratitude", ""),
            "lesson": answers.get("lesson", ""),
            "plan": answers.get("plan", ""),
            "plan_review": answers.get("plan_review", ""),
        }, on_conflict="date")
    if ok:
        logger.info(f"save_entry OK для {date_str}")
    else:
        logger.error(f"save_entry FAILED для {date_str}")
    return ok


def get_yesterday_plan():
    today = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    # Берём последние записи до сегодня и находим первую с непустым планом
    rows = sb_get("journal", {"date": f"lt.{today}", "order": "date.desc", "limit": "10"})
    for row in rows:
        plan = (row.get("plan") or "").strip()
        if plan:
            return row["date"], plan
    return None, None


JOY_EMPTY = {"ничем", "нечем", "ничего", "нет", "не знаю", "-", "—", "."}
WEEKDAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def _is_empty_joy(text) -> bool:
    return (text or "").strip().lower().strip(" .!") in JOY_EMPTY


def joy_items(rows) -> list:
    """[(дата, радость)] только за дни, где радость реально записана."""
    return [(r["date"], (r.get("joy") or "").strip())
            for r in rows if (r.get("joy") or "").strip() and not _is_empty_joy(r.get("joy"))]


def make_joy_block(rows, total_days: int, title: str) -> str:
    """Простой список радостей без AI: сразу видно, за сколько дней записано."""
    items = joy_items(rows)
    head = f"🎁 {title}: {len(items)} из {total_days} дней"
    if not items:
        return head + "\n\nПока ни одной радости не записано. Начни с маленькой, завтра."
    lines = []
    for d, text in items:
        dt = datetime.strptime(d, "%Y-%m-%d")
        lines.append(f"• {WEEKDAYS_SHORT[dt.weekday()]} {dt.strftime('%d.%m')}: {text}")
    return head + "\n\n" + "\n".join(lines)


def make_joy_comment(rows, period: str) -> str | None:
    """Короткий тёплый комментарий ИИ про радости: что даёт энергию и что повторять."""
    items = joy_items(rows)
    if not items:
        return None
    listing = "\n".join(f"{d}: {t}" for d, t in items)
    prompt = (
        f"Вот радости мужчины за {period}. Он записывал их каждый вечер, "
        "его цель: радовать себя и менять майндсет.\n\n"
        f"{listing}\n\n"
        "Напиши короткий комментарий, 3-5 предложений. Обращайся к нему на ты, в мужском роде. "
        "Без приветствия, без похвалы за то, что он ведёт дневник, и ни слова о себе "
        "(никаких уверена, рада, мне кажется). Сразу по делу: какие радости повторяются "
        "и дают больше всего энергии, что стоит делать чаще, и одна конкретная маленькая радость "
        "на следующий период. Опирайся только на его записи, ничего не додумывай. "
        "Просто и тепло, без пафоса и канцелярита, без markdown, без кавычек-ёлочек и длинных тире."
    )
    return _ask_claude(prompt, max_tokens=800) or None


def get_week_journal():
    week_ago = (datetime.now(TIMEZONE) - timedelta(days=7)).strftime("%Y-%m-%d")
    return sb_get("journal", {"date": f"gte.{week_ago}", "order": "date.asc"})


def _gratitude_target_month():
    """Определяет за какой месяц показывать сводку.
    Первые 5 дней нового месяца — показываем ПРОШЛЫЙ (завершившийся) месяц."""
    now = datetime.now(TIMEZONE)
    if now.day <= 5:
        # первый день прошлого месяца
        first_this = now.replace(day=1)
        last_month = first_this - timedelta(days=1)
        return last_month.strftime("%Y-%m"), last_month.strftime("%B %Y")
    return now.strftime("%Y-%m"), now.strftime("%B %Y")


def get_monthly_gratitude():
    month, _ = _gratitude_target_month()
    rows = sb_get("journal", {"date": f"like.{month}%", "order": "date.asc"})
    return [(r["date"], r["gratitude"]) for r in rows if (r.get("gratitude") or "").strip()]


def get_journal_history():
    return sb_get("journal", {"order": "date.desc", "limit": "7"})


def get_month_entries(month_str=None):
    """Все записи журнала за месяц (по умолчанию текущий). month_str формата YYYY-MM."""
    if month_str is None:
        month_str = datetime.now(TIMEZONE).strftime("%Y-%m")
    return sb_get("journal", {"date": f"like.{month_str}%", "order": "date.asc"})


def make_month_portrait(month_str=None):
    """Глубокий AI-разбор месяца: ежедневные + еженедельные записи, теневые паттерны."""
    if month_str is None:
        month_str = datetime.now(TIMEZONE).strftime("%Y-%m")
    rows = get_month_entries(month_str)

    # Ежедневные записи
    journal_text = ""
    for r in rows:
        parts = []
        if r.get("day_text"):
            parts.append(f"день: {r['day_text']}")
        if r.get("mood"):
            parts.append(f"самочувствие/эмоции: {r['mood']}")
        if r.get("self_gratitude"):
            parts.append(f"гордость/успехи: {r['self_gratitude']}")
        if r.get("gratitude"):
            parts.append(f"благодарность: {r['gratitude']}")
        if r.get("joy") and not _is_empty_joy(r.get("joy")):
            parts.append(f"радость: {r['joy']}")
        if r.get("lesson"):
            parts.append(f"урок: {r['lesson']}")
        if r.get("plan"):
            parts.append(f"планы: {r['plan']}")
        if r.get("plan_review"):
            parts.append(f"выполнение плана: {r['plan_review']}")
        if parts:
            journal_text += f"\n{r['date']}: " + "; ".join(parts)

    # Еженедельные итоги за этот же месяц
    weekly_rows = sb_get("weekly_journal", {"saved_at": f"like.{month_str}%", "order": "saved_at.asc"})
    weekly_text = ""
    for w in weekly_rows:
        parts = []
        if w.get("summary"):
            parts.append(f"итоги недели: {w['summary']}")
        if w.get("worries"):
            parts.append(f"беспокоило: {w['worries']}")
        if w.get("joys"):
            parts.append(f"радовало: {w['joys']}")
        if w.get("gratitude"):
            parts.append(f"благодарность: {w['gratitude']}")
        if w.get("regrets"):
            parts.append(f"сожаления: {w['regrets']}")
        if parts:
            weekly_text += f"\nНеделя ({w.get('week', '')}): " + "; ".join(parts)

    if not journal_text.strip() and not weekly_text.strip():
        return None

    prompt = (
        "Ты — мудрый, проницательный и поддерживающий психолог-аналитик. "
        "Перед тобой ДВА слоя саморефлексии человека за месяц: "
        "ежедневные записи (что он замечал каждый день) и еженедельные итоги "
        "(как он подводил черту крупными мазками раз в неделю).\n\n"
        f"=== ЕЖЕДНЕВНЫЕ ЗАПИСИ ===\n{journal_text or '(нет)'}\n\n"
        f"=== ЕЖЕНЕДЕЛЬНЫЕ ИТОГИ ===\n{weekly_text or '(нет)'}\n\n"
        "Напиши «Портрет месяца» — глубокий, тёплый, но честный разбор. "
        "Учитывай ОБА слоя и обязательно сравнивай их между собой. Структура:\n\n"
        "🌅 *Каким был этот месяц* — 3-4 предложения: чем запомнился, на что ушла энергия, общее настроение.\n\n"
        "🏆 *Чем гордиться* — 3-4 конкретных достижения и роста из записей.\n\n"
        "🔁 *Паттерны* — 2-3 повторяющиеся темы, связи, закономерности (хорошие и тревожные): "
        "что поднимает настроение, от чего зависит продуктивность, что повторяется в тревогах.\n\n"
        "🌑 *Теневые паттерны* — самое важное. Сравни ежедневные записи с еженедельными итогами и найди РАСХОЖДЕНИЯ: "
        "о чём человек умалчивает в моменте, но прорывается в недельных итогах (или наоборот). "
        "Что он, возможно, не осознаёт про себя. Что копится незаметно. Темы, которые он обходит стороной. "
        "Будь деликатным, но честным — это ценнее всего.\n\n"
        "🌱 *Над чем подумать* — одно мягкое, но важное наблюдение или вопрос на следующий месяц.\n\n"
        "Пиши на «ты», живым человеческим языком, без канцелярита. "
        "Используй *жирный* для подзаголовков как показано. Будь конкретным, ссылайся на записи, а не говори общими словами."
    )
    return _ask_claude(prompt, max_tokens=3000) or None


# =====================
# ЕЖЕНЕДЕЛЬНЫЙ ЖУРНАЛ
# =====================

def get_current_week():
    """Номер недели. Воскресенье относим к НАСТУПАЮЩЕЙ неделе (как понедельник),
    чтобы план из /week в вс совпал с чтением в пн (%W считает недели с понедельника)."""
    now = datetime.now(TIMEZONE)
    # weekday(): пн=0 ... вс=6. Если воскресенье — берём следующий день (понедельник),
    # чтобы попасть в ту же неделю что и рабочая
    if now.weekday() == 6:  # воскресенье
        now = now + timedelta(days=1)
    return now.strftime("%Y-W%W")

def get_last_week():
    """Возвращает строку прошлой недели."""
    now = datetime.now(TIMEZONE)
    if now.weekday() == 6:
        now = now + timedelta(days=1)
    last = now - timedelta(days=7)
    return last.strftime("%Y-W%W")

def save_weekly_entry(week, answers):
    sb_upsert("weekly_journal", {
        "week": week,
        "saved_at": datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M"),
        "summary": answers.get("summary", ""),
        "worries": answers.get("worries", ""),
        "joys": answers.get("joys", ""),
        "gratitude": answers.get("gratitude", ""),
        "regrets": answers.get("regrets", ""),
        "plan": answers.get("plan", ""),
        "plan_review": answers.get("plan_review", ""),
    }, on_conflict="week")

def get_weekly_plan(week):
    rows = sb_get("weekly_journal", {"week": f"eq.{week}"})
    if rows:
        return rows[0].get("plan", "")
    return None


def make_weekly_ai_summary(weekly_answers):
    """AI-сводка недели: дневные записи за 7 дней + ответы /week → сводка с паттернами."""
    today = datetime.now(TIMEZONE)
    week_ago = (today - timedelta(days=7)).strftime("%Y-%m-%d")
    rows = sb_get("journal", {"date": f"gte.{week_ago}", "order": "date.asc"})

    daily_text = ""
    for r in rows:
        parts = []
        if r.get("day_text"):
            parts.append(f"день: {r['day_text']}")
        if r.get("mood"):
            parts.append(f"самочувствие/эмоции: {r['mood']}")
        if r.get("self_gratitude"):
            parts.append(f"гордость/успехи: {r['self_gratitude']}")
        if r.get("gratitude"):
            parts.append(f"благодарность: {r['gratitude']}")
        if r.get("joy") and not _is_empty_joy(r.get("joy")):
            parts.append(f"радость: {r['joy']}")
        if r.get("lesson"):
            parts.append(f"урок: {r['lesson']}")
        if parts:
            daily_text += f"\n{r['date']}: " + "; ".join(parts)

    weekly_text = (
        f"Итоги: {weekly_answers.get('summary', '')}\n"
        f"Беспокоило: {weekly_answers.get('worries', '')}\n"
        f"Радовало: {weekly_answers.get('joys', '')}\n"
        f"Благодарность: {weekly_answers.get('gratitude', '')}\n"
        f"Сожаления: {weekly_answers.get('regrets', '')}"
    )

    if not daily_text and not weekly_text.strip():
        return None

    prompt = (
        "Ты — внимательный и поддерживающий помощник по саморефлексии. "
        "Вот записи человека за прошедшую неделю.\n\n"
        f"Ежедневные записи:{daily_text or ' (нет)'}\n\n"
        f"Недельные итоги:\n{weekly_text}\n\n"
        "Сделай тёплую, но честную сводку недели (без воды, по делу):\n"
        "1. Чем человек может гордиться за неделю — 2-3 конкретных пункта из его записей.\n"
        "2. Какие повторяющиеся темы, настроения или паттерны заметны (и хорошие, и тревожные).\n"
        "3. Радости: что он себе подарил на этой неделе, что давало энергию и что стоит повторять чаще.\n"
        "4. Одно мягкое наблюдение или вопрос для размышления на следующую неделю.\n\n"
        "Пиши на «ты», живым языком, 6-10 предложений. Без markdown-заголовков."
    )
    summary = _ask_claude(prompt, max_tokens=1500)
    return summary or None

def get_last_week_plan():
    last_week = get_last_week()
    rows = sb_get("weekly_journal", {"week": f"eq.{last_week}"})
    if rows:
        return rows[0].get("plan", "")
    return None


# =====================
# ВИЗА
# =====================

def save_visa(entry_date, expiry_date):
    entry = datetime.strptime(entry_date, "%d.%m.%Y")
    expiry = datetime.strptime(expiry_date, "%d.%m.%Y")
    days = (expiry - entry).days
    sb_upsert("visa", {"id": 1, "entry_date": entry_date, "expiry_date": expiry_date, "days": days})
    return {"entry_date": entry_date, "expiry_date": expiry_date, "days": days}


def load_visa():
    rows = sb_get("visa", {"id": "eq.1"})
    return rows[0] if rows else None


def days_left(expiry_date_str):
    expiry = datetime.strptime(expiry_date_str, "%d.%m.%Y").date()
    today = datetime.now(TIMEZONE).date()
    return (expiry - today).days


# =====================
# НАКОПЛЕНИЯ
# =====================

def load_savings():
    rows = sb_get("savings", {"id": "eq.1"})
    return rows[0]["balance"] if rows else 0


def save_savings_balance(balance):
    sb_upsert("savings", {"id": 1, "balance": balance})


def format_progress(balance, goal=SAVINGS_GOAL):
    pct = min(100, int(balance / goal * 100))
    filled = int(pct / 5)
    bar = "█" * filled + "░" * (20 - filled)
    remaining = max(0, goal - balance)
    return "\n".join([
        "💰 *Накопления*",
        "",
        f"`[{bar}]`",
        f"📊 {pct}% выполнено",
        f"💵 Накоплено: `{balance:.2f} USDT`",
        f"🎯 Цель: `{goal} USDT`",
        f"⏳ Осталось: `{remaining:.2f} USDT`",
    ])


# =====================
# КНИГИ
# =====================

def load_monthly_topic():
    month = datetime.now(TIMEZONE).strftime("%Y-%m")
    rows = sb_get("books_topic", {"month": f"eq.{month}"})
    return rows[0]["topic"] if rows else None


def save_monthly_topic(topic):
    month = datetime.now(TIMEZONE).strftime("%Y-%m")
    sb_upsert("books_topic", {"month": month, "topic": topic}, on_conflict="month")


def _ask_claude(prompt: str, max_tokens: int = 2000) -> str:
    """Запрос к Gemini (имя оставлено прежним для совместимости). Повтор при пустом ответе."""
    if not GEMINI_API_KEY:
        return ""
    for attempt in range(2):
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}",
                headers={"Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "maxOutputTokens": max_tokens,
                        "temperature": 0.7,
                        "thinkingConfig": {"thinkingBudget": 0},
                    },
                },
                timeout=30,
            )
            data = resp.json()
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    text = parts[0].get("text", "")
                    if text:
                        return text
            logger.error(f"Gemini empty (attempt {attempt + 1}): {str(data)[:300]}")
        except Exception as e:
            logger.error(f"Gemini error (attempt {attempt + 1}): {e}")
    return ""


def _ask_gemini_grounded(prompt: str, max_tokens: int = 12000) -> str:
    """Gemini с поиском Google: видит свежие данные из интернета (то, чего нет в его памяти)."""
    if not GEMINI_API_KEY:
        return ""
    for attempt in range(2):
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}",
                headers={"Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "tools": [{"google_search": {}}],
                    # размышления Gemini тратят тот же лимит, что и ответ: ограничиваем их,
                    # иначе список книг обрезается на середине
                    "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.3,
                                         "thinkingConfig": {"thinkingBudget": 2048}},
                },
                timeout=90,
            )
            data = resp.json()
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts)
                if candidates[0].get("finishReason") == "MAX_TOKENS":
                    logger.warning("Gemini grounded: ответ обрезан по лимиту токенов")
                if text.strip():
                    return text
            logger.error(f"Gemini grounded empty (attempt {attempt + 1}): {str(data)[:300]}")
        except Exception as e:
            logger.error(f"Gemini grounded error (attempt {attempt + 1}): {e}")
    return ""


def _fetch_google_books(query, max_results=10, order="newest", lang="ru"):
    """Книги из Google Books API. Реальные данные: название, автор, год, рейтинг, обложка."""
    try:
        params = {
            "q": query,
            "orderBy": order,
            "printType": "books",
            "maxResults": max_results,
        }
        if lang:
            params["langRestrict"] = lang
        if GOOGLE_BOOKS_API_KEY:
            params["key"] = GOOGLE_BOOKS_API_KEY
        resp = requests.get("https://www.googleapis.com/books/v1/volumes", params=params, timeout=12)
        items = resp.json().get("items", [])
        books = []
        for it in items:
            info = it.get("volumeInfo", {})
            title = info.get("title", "").strip()
            if not title:
                continue
            year = (info.get("publishedDate", "") or "")[:4]
            # Обложка — поднимаем качество
            cover = ""
            links = info.get("imageLinks", {})
            if links:
                raw_cover = (links.get("thumbnail") or links.get("smallThumbnail") or "")
                cover = (raw_cover
                         .replace("http://", "https://")
                         .replace("&edge=curl", "")      # убираем дешёвый загнутый уголок
                         .replace("zoom=1", "zoom=2")     # крупнее
                         .replace("zoom=5", "zoom=2"))
            books.append({
                "title": title,
                "author": ", ".join(info.get("authors", [])) or "—",
                "year": year,
                "published": info.get("publishedDate", "") or "",
                "publisher": info.get("publisher", ""),
                "description": (info.get("description", "") or "")[:400],
                "google_rating": info.get("averageRating"),
                "google_ratings_count": info.get("ratingsCount", 0),
                "categories": ", ".join(info.get("categories", [])),
                "cover": cover,
            })
        return books
    except Exception as e:
        logger.error(f"Google Books error: {e}")
        return []


def _enrich_with_gemini(books):
    """Просим Gemini добавить к реальным книгам живое описание и причину прочитать.
    Факты (название/автор/год/рейтинг) остаются из Google Books, Gemini только дописывает текст."""
    if not books or not GEMINI_API_KEY:
        return books
    titles = "\n".join(f"{i+1}. {b['title']} — {b['author']} ({b.get('year','')})" for i, b in enumerate(books))
    prompt = (
        "Вот список реальных книг. Для каждой напиши на русском: "
        "краткое живое описание (2 предложения) и одну причину прочитать сейчас. "
        "НЕ выдумывай факты об авторе или содержании, если не уверен — пиши обобщённо по теме.\n\n"
        f"{titles}\n\n"
        "Ответь СТРОГО JSON-массивом по числу книг, в том же порядке:\n"
        '[{"description":"...","why_read":"..."}]'
    )
    raw = _ask_claude(prompt, max_tokens=4000)
    if not raw:
        return books
    try:
        clean = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        start, end = clean.find("["), clean.rfind("]")
        enrich = json.loads(clean[start:end+1]) if start != -1 else []
        for i, b in enumerate(books):
            if i < len(enrich):
                if enrich[i].get("description"):
                    b["description"] = enrich[i]["description"]
                if enrich[i].get("why_read"):
                    b["why_read"] = enrich[i]["why_read"]
    except Exception as e:
        logger.error(f"Gemini enrich parse error: {e}")
    return books


BOOKS_QUERIES = [
    "бизнес предпринимательство",
    "психология саморазвитие",
    "финансы инвестиции",
    "нон-фикшн биографии",
]

BOOKS_THEMES = "бизнес и предпринимательство, психология и саморазвитие, финансы и инвестиции, нон-фикшн, наука, биографии"


def _norm_title(title: str) -> str:
    """Нормализуем название для сравнения: регистр, кавычки, знаки препинания."""
    t = (title or "").lower().replace("ё", "е")
    t = re.sub(r"[«»\"'“”„.,:;!?()\[\]—–-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _get_sent_book_titles() -> list:
    """Все уже присланные названия книг (нормализованные), от последних к ранним."""
    try:
        resp = requests.get(
            f"{SUPABASE_URL}/rest/v1/sent_books",
            headers=sb_headers(),
            params={"select": "title,sent_at", "order": "sent_at.desc.nullslast"},
            timeout=10,
        )
        if resp.ok:
            titles = list(dict.fromkeys(_norm_title(row["title"]) for row in resp.json() if row.get("title")))
            logger.info(f"sent_books: в памяти {len(titles)} книг")
            return titles
        logger.error(f"sent_books недоступна ({resp.status_code}): {resp.text[:200]}. "
                     f"Защита от повторов НЕ работает, создай таблицу sent_books")
    except Exception as e:
        logger.error(f"_get_sent_book_titles error: {e}")
    return []


def _mark_book_sent(title: str, author: str):
    try:
        sb_upsert("sent_books", {
            "title": title,
            "author": author,
            "sent_at": datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M"),
        }, on_conflict="title")
    except Exception as e:
        logger.error(f"_mark_book_sent error: {e}")


def _parse_books_json(raw: str) -> list:
    """Разбирает JSON-массив книг. Поля по именам, поэтому пропущенный автор ничего не сдвигает."""
    start, end = raw.find("["), raw.rfind("]")
    if start == -1 or end <= start:
        return []
    try:
        items = json.loads(raw[start:end + 1])
    except Exception as e:
        logger.error(f"Книги: JSON не разобрался: {e}")
        return []
    books = []
    for it in items:
        if not isinstance(it, dict):
            continue
        section = str(it.get("section", "")).upper().strip()
        title = str(it.get("title", "")).strip().strip("«»\"")
        if section not in ("RU", "WORLD") or not title:
            continue
        books.append({
            "section": section,
            "title": title,
            "author": str(it.get("author") or "").strip() or "—",
            "publisher": str(it.get("publisher") or "").strip(),
            "year": str(it.get("date") or "").strip(),
            "description": str(it.get("about") or "").strip(),
            "why_read": str(it.get("why") or "").strip(),
            "link": str(it.get("link") or "").strip(),
        })
    return books


def _parse_book_lines(raw: str) -> list:
    """Разбирает строки вида: RU | Название | Автор | Издательство | Дата | О чём | Почему сейчас"""
    books = []
    for line in raw.splitlines():
        line = line.strip().strip("*").strip()
        if line.count("|") < 4:
            continue
        line = re.sub(r"^\s*(\d+[.)]|[-•])\s*", "", line)  # убираем только нумерацию списка
        parts = [p.strip() for p in line.split("|", 6)]
        while len(parts) < 7:
            parts.append("")
        section, title, author, publisher, date, about, why = parts
        section = section.upper()
        if section not in ("RU", "WORLD") or not title:
            continue
        books.append({
            "section": section,
            "title": title.strip("«»\""),
            "author": author or "—",
            "publisher": publisher,
            "year": date,
            "description": about,
            "why_read": why,
        })
    return books


def _find_fresh_books(exclude: list, ru_count: int = 4, world_count: int = 4, days: int = 30) -> list:
    """Gemini ищет в интернете реальные книжные новинки последних days дней."""
    today = datetime.now(TIMEZONE)
    since = (today - timedelta(days=days)).strftime("%d.%m.%Y")
    exclude_text = ""
    if exclude:
        # последние присланные книги (а не по алфавиту), чтобы Gemini не предлагал их снова
        exclude_text = ("\nНЕ ПРЕДЛАГАЙ эти книги, они уже были: "
                        + "; ".join(exclude[:100]) + "\n")
    prompt = (
        f"Сегодня {today.strftime('%d.%m.%Y')}. Найди в интернете САМЫЕ СВЕЖИЕ книжные новинки, "
        f"которые вышли с {since} по сегодня. Темы: {BOOKS_THEMES}.\n\n"
        f"Нужно {ru_count} книги, вышедшие на русском языке (смотри новинки издательств "
        "Альпина Паблишер, Альпина нон-фикшн, МИФ, Individuum, Corpus, Бомбора, Эксмо, АСТ), "
        f"и {world_count} книги, вышедшие в мире на английском (свежие релизы нон-фикшн, "
        "новинки из списков бестселлеров, о которых сейчас говорят).\n"
        "Выбирай то, что обсуждают и ждут, а не проходное. Только реальные книги с подтверждённой "
        f"датой выхода в этом окне. Классику и книги старше {days} дней не бери.\n"
        f"{exclude_text}\n"
        "Ответь ТОЛЬКО JSON-массивом, без пояснений до и после. Каждая книга:\n"
        '{"section": "RU или WORLD", "title": "название", "author": "автор (обязательно, имя человека)", '
        '"publisher": "издательство", "date": "месяц и год выхода", '
        '"about": "о чём книга, 2 предложения", "why": "почему стоит прочитать, 1 предложение", '
        '"link": "ссылка на страницу книги на сайте издательства или магазина, где ты её нашёл"}\n'
        "Для мировых книг название на языке оригинала, остальные поля на русском. "
        "Если автора не нашёл, такую книгу не включай."
    )
    raw = _ask_gemini_grounded(prompt)
    if not raw:
        logger.warning(f"Книги: Gemini ничего не вернул (окно {days} дн)")
        return []
    books = _parse_books_json(raw) or _parse_book_lines(raw)
    if not books:
        logger.warning(f"Книги: ответ Gemini не разобрался (окно {days} дн): {raw[:500]}")
    logger.info(f"Свежие книги из поиска: {len(books)} (RU {sum(b['section']=='RU' for b in books)}, "
                f"WORLD {sum(b['section']=='WORLD' for b in books)})")
    return books


def _fallback_google_newest(exclude: set, count: int = 8) -> list:
    """Запасной вариант: свежие издания из Google Books за последние 90 дней."""
    cutoff = (datetime.now(TIMEZONE) - timedelta(days=90)).strftime("%Y-%m-%d")
    result, seen = [], set()
    for q in BOOKS_QUERIES:
        for b in _fetch_google_books(q, max_results=20, order="newest"):
            key = _norm_title(b["title"])
            pub = b.get("published", "")
            if len(pub) < 7 or pub < cutoff[:len(pub)] or key in exclude or key in seen:
                continue
            seen.add(key)
            b["section"] = "RU"
            result.append(b)
            if len(result) >= count:
                return result
    return result


def _cover_from_page(url: str) -> str:
    """Берёт обложку со страницы книги (тег og:image). У новинок она есть почти всегда."""
    if not url.startswith("http"):
        return ""
    try:
        resp = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        if not resp.ok:
            return ""
        m = (re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', resp.text)
             or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', resp.text))
        return m.group(1) if m and m.group(1).startswith("http") else ""
    except Exception as e:
        logger.info(f"og:image не получен ({url[:60]}): {e}")
        return ""


def _attach_cover(book: dict) -> dict:
    """Обложка и рейтинг: страница книги, затем Google Books по названию (с автором и без)."""
    page_cover = _cover_from_page(book.get("link", ""))
    if page_cover:
        book["cover"] = page_cover
    else:
        book["link"] = ""  # ссылка не открылась: в карточку её не ставим

    want = _norm_title(book["title"])[:20]
    author = book.get("author", "") if book.get("author") != "—" else ""
    for query in (f'{book["title"]} {author}'.strip(), book["title"]):
        for f in _fetch_google_books(query, max_results=5, order="relevance", lang=None):
            if want and want in _norm_title(f["title"]):
                if not book.get("cover"):
                    book["cover"] = f.get("cover", "")
                book["google_rating"] = f.get("google_rating")
                book["google_ratings_count"] = f.get("google_ratings_count", 0)
                book["categories"] = f.get("categories", "")
                return book
    return book


def get_weekly_books() -> list:
    """Свежие новинки недели: 4 на русском + 4 мировые. Без повторов из прошлых подборок."""
    sent_list = _get_sent_book_titles()
    sent = set(sent_list)
    books, seen = [], set()
    # сначала новинки за 30 дней; если после отсева повторов мало, расширяем окно до 60 дней
    for days in (30, 60):
        found = _find_fresh_books(sent_list, days=days)
        repeats = 0
        for b in found:
            key = _norm_title(b["title"])
            if key in sent or key in seen:
                repeats += 1
                continue
            seen.add(key)
            books.append(b)
        logger.info(f"Книги: окно {days} дн, найдено {len(found)}, повторов {repeats}, итого новых {len(books)}")
        if len(books) >= 4:
            break

    if not books:
        logger.warning("Поиск новинок пустой, беру свежие издания из Google Books")
        books = _enrich_with_gemini(_fallback_google_newest(sent))

    # русские сначала, потом мировые; максимум по 4 в каждом блоке
    ru = [b for b in books if b.get("section") == "RU"][:4]
    world = [b for b in books if b.get("section") == "WORLD"][:4]
    books = [_attach_cover(b) for b in ru + world]

    for b in books:
        _mark_book_sent(b.get("title", ""), b.get("author", ""))
    return books


def _gemini_suggest_books(theme_prompt: str, count: int, exclude: set = None) -> list:
    """Gemini предлагает реальные известные книги по теме (для /recommend). Список {title, author}."""
    if not GEMINI_API_KEY:
        return []
    prompt = (
        f"{theme_prompt}\n\n"
        f"Предложи {count} КОНКРЕТНЫХ, реально существующих и известных книг. "
        "Только подлинные книги, не выдумывай.\n\n"
        "Ответь СТРОГО построчно, каждая книга на новой строке в формате:\n"
        "Название | Автор\n"
        "Без нумерации и лишнего текста."
    )
    raw = _ask_claude(prompt, max_tokens=1200)
    if not raw:
        return []
    books = []
    for line in raw.splitlines():
        line = re.sub(r"^\s*(\d+[.)]|[-•])\s*", "", line.strip())
        if "|" in line:
            title, _, author = line.partition("|")
            title, author = title.strip().strip("«»\""), author.strip()
            if title:
                books.append({"title": title, "author": author})
    return books


def _google_lookup(title: str, author: str) -> dict:
    """Ищет карточку книги в Google Books. Среди нескольких изданий берёт то, где есть рейтинг."""
    q = f'{title} {author}'.strip()
    found = _fetch_google_books(q, max_results=5, order="relevance")
    if found:
        best = found[0]
        for b in found:
            if b.get("google_rating"):
                best = b
                break
        else:
            for b in found:
                if b.get("cover"):
                    best = b
                    break
        best["title"] = title
        if author:
            best["author"] = author
        return best
    return {"title": title, "author": author, "year": "", "publisher": "",
            "description": "", "google_rating": None, "google_ratings_count": 0,
            "categories": "", "cover": ""}


def get_books_by_topic(topic: str) -> list:
    """Известные книги по теме (Gemini) + карточки из Google Books."""
    suggestions = _gemini_suggest_books(f'Тема: "{topic}".', count=5)
    if not suggestions:
        return []
    books = [_google_lookup(s["title"], s["author"]) for s in suggestions]
    return _enrich_with_gemini(books[:5])


def get_cover_url(title: str, author: str) -> str | None:
    """Резервная обложка через Open Library, если у Google Books её не было."""
    queries = []
    if title and author:
        queries.append(f"{title} {author}")
    if title:
        queries.append(title)
    for q in queries:
        try:
            resp = requests.get(
                "https://openlibrary.org/search.json",
                params={"q": q, "limit": 5, "fields": "cover_i"},
                timeout=8,
            )
            for doc in resp.json().get("docs", []):
                if doc.get("cover_i"):
                    return f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg"
        except Exception as e:
            logger.error(f"Open Library error: {e}")
    return None


def format_book(book: dict, num: int) -> str:
    cat = (book.get("categories", "") or "").lower()
    emoji_map = {"business": "💼", "econom": "💰", "psycholog": "🧠",
                 "self": "⚡", "biograph": "👤", "money": "💰", "finance": "📈"}
    icon = next((v for k, v in emoji_map.items() if k in cat), "📚")

    lines = [f"{icon} *{num}. {book.get('title', '—')}*", f"✍️ {book.get('author', '—')}"]
    meta = []
    if book.get("year"):
        meta.append(book["year"])
    if book.get("publisher"):
        meta.append(book["publisher"])
    if meta:
        lines.append("📅 " + "  •  ".join(meta))
    # Реальный рейтинг Google Books
    if book.get("google_rating"):
        cnt = book.get("google_ratings_count", 0)
        cnt_str = f" ({cnt} оценок)" if cnt else ""
        lines.append(f"⭐ Google Books: {book['google_rating']}/5{cnt_str}")
    if book.get("description"):
        lines.append(f"\n📝 {book['description']}")
    if book.get("why_read"):
        lines.append(f"\n💡 _{book['why_read']}_")
    if book.get("link"):
        lines.append(f"\n🔗 [Подробнее]({book['link']})")
    return "\n".join(lines)


async def _send_book_card(bot, chat_id, book, num):
    """Карточка книги: с обложкой если есть; при сбое разметки шлём простым текстом."""
    caption = format_book(book, num)
    cover = book.get("cover") or (await asyncio.to_thread(get_cover_url, book.get("title", ""), book.get("author", "")))
    if len(caption) > 1000:
        cover = None  # подпись к фото ограничена 1024 символами
    try:
        if cover:
            await bot.send_photo(chat_id=chat_id, photo=cover, caption=caption, parse_mode="Markdown")
        else:
            await bot.send_message(chat_id=chat_id, text=caption, parse_mode="Markdown")
    except Exception:
        plain = re.sub(r"\n🔗 \[Подробнее\]\(.+?\)", "", caption).replace("*", "").replace("_", "")
        try:
            if cover:
                await bot.send_photo(chat_id=chat_id, photo=cover, caption=plain)
            else:
                await bot.send_message(chat_id=chat_id, text=plain)
        except Exception:
            await bot.send_message(chat_id=chat_id, text=plain)
    await asyncio.sleep(0.7)


async def send_weekly_books(bot, chat_id):
    books = (await asyncio.to_thread(get_weekly_books))
    if not books:
        await bot.send_message(chat_id=chat_id, text="📚 Не удалось найти свежие новинки. Попробуй позже.")
        return
    now = datetime.now(TIMEZONE).strftime("%d.%m.%Y")
    await bot.send_message(chat_id=chat_id,
        text=f"📚 *Свежие книжные новинки — {now}*\nВышли за последний месяц",
        parse_mode="Markdown")
    num = 0
    for section, title in (("RU", "🇷🇺 *Вышло на русском*"), ("WORLD", "🌍 *Вышло в мире*")):
        part = [b for b in books if b.get("section") == section]
        if not part:
            continue
        await bot.send_message(chat_id=chat_id, text=title, parse_mode="Markdown")
        for book in part:
            num += 1
            await _send_book_card(bot, chat_id, book, num)


async def send_recommendations(bot, chat_id, topic):
    books = (await asyncio.to_thread(get_books_by_topic, topic))
    if not books:
        await bot.send_message(chat_id=chat_id, text=f"📚 Не удалось найти книги по теме *{topic}*. Попробуй другую формулировку.", parse_mode="Markdown")
        return
    await bot.send_message(chat_id=chat_id, text=f"📚 *Книги по теме: {topic}*", parse_mode="Markdown")
    for i, book in enumerate(books, 1):
        await _send_book_card(bot, chat_id, book, i)


def make_gratitude_summary(entries, month_name):
    if not entries:
        return "За этот месяц записей ещё нет."
    all_text = "\n".join(f"- {g}" for _, g in entries)
    if GEMINI_API_KEY:
        summary = _ask_claude(
            f"Записи благодарности за {month_name}:\n{all_text}\n\nТезисная сводка: кому благодарил чаще, за что, общий тон. 5-8 предложений.",
            max_tokens=500,
        )
        if summary:
            return f"🙏 *Благодарности за {month_name}*\n\n{summary}"
    text = f"🙏 *Благодарности за {month_name}*\n\nВсего записей: {len(entries)}\n\n"
    for date_str, g in entries[-5:]:
        text += f"_{date_str}_: {g[:120]}\n\n"
    return text


# =====================
# КУРСЫ ВАЛЮТ
# =====================

def _moex_index() -> float | None:
    """Индекс Мосбиржи (IMOEX) через официальный API."""
    try:
        resp = requests.get(
            "https://iss.moex.com/iss/engines/stock/markets/index/boards/SNDX/securities/IMOEX.json",
            params={"iss.meta": "off", "iss.only": "marketdata"},
            timeout=10,
        )
        data = resp.json()["marketdata"]
        columns = data["columns"]
        rows = data["data"]
        if rows:
            idx = columns.index("CURRENTVALUE")
            return rows[0][idx]
    except Exception as e:
        logger.error(f"MOEX error: {e}")
    return None


def get_rates():
    result = {}

    # Биткоин — CoinGecko
    try:
        btc_resp = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "bitcoin", "vs_currencies": "usd"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        result["btc_usd"] = btc_resp.json()["bitcoin"]["usd"]
    except Exception as e:
        logger.error(f"Rates: CoinGecko BTC failed: {e}")

    # Валюты: официальный курс ЦБ. ЦБ сам отдаёт и вчерашний курс, поэтому % за сутки честный
    try:
        cbr = _get("https://www.cbr-xml-daily.ru/daily_json.js", timeout=10).json()["Valute"]
        prev_fx = {}
        for key, code in (("rub_per_usd", "USD"), ("rub_per_eur", "EUR"), ("rub_per_thb", "THB")):
            v = cbr[code]
            result[key] = v["Value"] / v["Nominal"]
            prev_fx[key] = v["Previous"] / v["Nominal"]
        result["fx_prev"] = prev_fx
    except Exception as e:
        logger.error(f"Rates: курсы ЦБ не получены ({e}), беру er-api")
        try:
            fx = requests.get("https://open.er-api.com/v6/latest/USD", timeout=10).json()["rates"]
            result["rub_per_usd"] = fx["RUB"]
            result["rub_per_thb"] = fx["RUB"] / fx["THB"]
            result["rub_per_eur"] = fx["RUB"] / fx["EUR"]
        except Exception as e2:
            logger.error(f"Rates: er-api FX failed: {e2}")

    # Мосбиржа (уже защищена — возвращает None при сбое)
    result["moex"] = _moex_index()

    logger.info(f"Rates собрано: {list(result.keys())}")
    # Возвращаем результат если есть хоть что-то (обычно биткоин или валюты)
    return result if result else None


_key_rate_cache = {}


def _get(url, **kw):
    """GET с запасным вариантом для сайтов на сертификате российского УЦ (берём набор из портфельного бота)."""
    try:
        return requests.get(url, **kw)
    except requests.exceptions.SSLError:
        import portfolio_bot
        return requests.get(url, verify=portfolio_bot.CA_BUNDLE, **kw)


def get_key_rate() -> float | None:
    """Ключевая ставка ЦБ: сайт ЦБ, запасной вариант поиск через Gemini. Кэш на день."""
    today = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    if today in _key_rate_cache:
        return _key_rate_cache[today]
    rate = None
    try:
        now = datetime.now(TIMEZONE)
        resp = _get("https://www.cbr.ru/hd_base/KeyRate/", timeout=15, headers={"User-Agent": "Mozilla/5.0"},
                    params={"UniDbQuery.Posted": "True",
                            "UniDbQuery.From": (now - timedelta(days=60)).strftime("%d.%m.%Y"),
                            "UniDbQuery.To": now.strftime("%d.%m.%Y")})
        rows = re.findall(r"<td>(\d{2}\.\d{2}\.\d{4})</td>\s*<td>([\d,]+)</td>", resp.text)
        if rows:
            latest = max(rows, key=lambda r: datetime.strptime(r[0], "%d.%m.%Y"))
            rate = float(latest[1].replace(",", "."))
    except Exception as e:
        logger.warning(f"Ключевая ставка с cbr.ru не получена: {e}")
    if rate is None:
        raw = _ask_gemini_grounded("Какая сегодня ключевая ставка Банка России? "
                                   "Ответь только числом в процентах, например 16.5", max_tokens=3000)
        m = re.search(r"\d{1,2}(?:[.,]\d{1,2})?", raw or "")
        rate = float(m.group(0).replace(",", ".")) if m else None
    if rate is not None and not 3 <= rate <= 30:
        rate = None
    if rate is not None:
        _key_rate_cache.clear()
        _key_rate_cache[today] = rate
    return rate


def get_portfolio_yield() -> float | None:
    """Доходность портфеля ИИС в % годовых на сегодня: факт по всем пополнениям и текущей стоимости.
    Та же цифра, что в сверке портфельного бота."""
    try:
        import portfolio_bot as pb
        if not pb.TINVEST_TOKEN:
            return None
        positions, cash = pb.get_positions()
        value_now = sum(p["qty"] * (p["cur"] + p["nkd"]) for p in positions) + cash
        fr = pb.fact_result(value_now)
        return fr[2] if fr else None
    except Exception as e:
        logger.error(f"Доходность портфеля не получена: {e}")
        return None


def extra_rates_lines(key_rate, portfolio) -> str:
    text = ""
    if key_rate is not None:
        text += f"\n🏦 *Ключевая ставка:* `{key_rate:g}%`".replace(".", ",")
    if portfolio is not None:
        text += f"\n\n💼 *Портфель:* {portfolio:.1f}% годовых".replace(".", ",")
    return text


# --- конвертация: «5000 бат», «100 долларов», «50 евро», «2500 рублей» ---
CURRENCY_WORDS = [
    ("THB", r"бат|thb|฿"),
    ("USD", r"доллар|бакс|usd|\$"),
    ("EUR", r"евро|eur|€"),
    ("RUB", r"руб|rub|₽|р\b"),
]
CURRENCY_SIGN = {"RUB": "₽", "USD": "$", "EUR": "€", "THB": "฿"}


def parse_amount(text: str):
    """Возвращает (сумма, валюта) или None. Понимает «5000 бат», «5 000,5 рублей», «5к долларов», «евро 100»."""
    t = text.lower().replace("\u00a0", " ").strip()
    m = re.search(r"(\d[\d\s]*(?:[.,]\d+)?)\s*(к|k|тыс\.?)?", t)
    if not m:
        return None
    amount = float(re.sub(r"\s", "", m.group(1)).replace(",", "."))
    if m.group(2):
        amount *= 1000
    for code, pattern in CURRENCY_WORDS:
        if re.search(pattern, t):
            return amount, code
    return None


def _fmt_money(value: float, code: str) -> str:
    decimals = 0 if abs(value) >= 1000 else (1 if abs(value) >= 10 else 2)
    s = f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")
    return f"{s} {CURRENCY_SIGN[code]}"


def convert_text(amount: float, code: str) -> str | None:
    """Конвертация по текущему курсу в остальные три валюты."""
    try:
        fx = requests.get("https://open.er-api.com/v6/latest/USD", timeout=10).json()["rates"]
    except Exception as e:
        logger.error(f"convert: курсы недоступны: {e}")
        return None
    per_usd = {"USD": 1.0, "RUB": fx["RUB"], "EUR": fx["EUR"], "THB": fx["THB"]}
    usd = amount / per_usd[code]
    head = (f"{amount:,.0f}".replace(",", " ") + f" {CURRENCY_SIGN[code]}") if amount == int(amount) else _fmt_money(amount, code)
    lines = [f"💱 *{head}*"]
    for other in ("RUB", "USD", "EUR", "THB"):
        if other != code:
            lines.append(f"= {_fmt_money(usd * per_usd[other], other)}")
    return "\n".join(lines)


async def convert_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != BYBIT_CHAT_ID:
        return
    parsed = parse_amount(update.message.text or "")
    if not parsed:
        await update.message.reply_text("Напиши сумму и валюту, например: 5000 бат, 100 долларов, 50 евро, 2500 рублей")
        return
    text = await asyncio.to_thread(convert_text, *parsed)
    await update.message.reply_text(text or "❌ Курсы сейчас недоступны, попробуй позже.", parse_mode="Markdown")


def format_rates(rates, prev=None):
    """Форматирует курсы единообразно: эмодзи, название, значение, опционально % за сутки."""
    if not rates:
        return "❌ Не удалось получить курсы."
    now = datetime.now(TIMEZONE).strftime("%d.%m.%Y %H:%M")

    fx_prev = rates.get("fx_prev") or {}

    def fmt_line(emoji, name, key, value, unit, as_int=False, decimals=2):
        val_str = f"{value:,.0f}".replace(",", " ") if as_int else f"{value:.{decimals}f}".replace(".", ",")
        line = f"{emoji} *{name}:* `{val_str} {unit}`".rstrip() if unit else f"{emoji} *{name}:* `{val_str}`"
        base = fx_prev.get(key) or (prev.get(key) if prev else None)   # валюты: вчерашний курс ЦБ
        p = _pct(base, value) if base else None
        if p is not None:
            line += f" {p:+.1f}%".replace(".", ",") if round(p, 1) else " 0,0%"
        return line

    lines = [f"📊 *Курсы на {now}*\n"]
    if rates.get("btc_usd"):
        lines.append(fmt_line("₿", "Bitcoin", "btc_usd", rates["btc_usd"], "$", as_int=True))
    if rates.get("rub_per_usd"):
        lines.append(fmt_line("💵", "Доллар", "rub_per_usd", rates["rub_per_usd"], "₽"))
    if rates.get("rub_per_eur"):
        lines.append(fmt_line("🇪🇺", "Евро", "rub_per_eur", rates["rub_per_eur"], "₽"))
    if rates.get("rub_per_thb"):
        lines.append(fmt_line("🇹🇭", "Бат", "rub_per_thb", rates["rub_per_thb"], "₽"))
    if rates.get("moex"):
        lines.append(fmt_line("🇷🇺", "Мосбиржа", "moex", rates["moex"], "пт", as_int=True))

    if len(lines) == 1:  # только заголовок, данных нет
        return "❌ Источники курсов временно недоступны. Попробуй позже."
    return "\n".join(lines)


def _pct(old, new):
    """Изменение в % с защитой от деления на ноль."""
    try:
        if old and new:
            return (new - old) / old * 100
    except Exception:
        pass
    return None


def _save_snapshot(rates):
    """Сохраняет снимок рынка за сегодня. Ключи совпадают с теми что использует format_rates."""
    today = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    snapshot = {
        "date": today,
        "btc_usd": rates.get("btc_usd"),
        "rub_per_usd": rates.get("rub_per_usd"),
        "rub_per_eur": rates.get("rub_per_eur"),
        "rub_per_thb": rates.get("rub_per_thb"),
        "moex": rates.get("moex"),
    }
    result = sb_upsert("market_snapshots", snapshot, on_conflict="date")
    if result:
        logger.info(f"Snapshot saved for {today}")
    else:
        logger.error(f"Snapshot FAILED for {today}")


def _find_snapshot_near(target_date, tolerance_days=4):
    """Ищет снимок ближайший к target_date (в пределах ±tolerance_days)."""
    # Приводим к чистой дате (без времени и таймзоны) чтобы не было конфликта naive/aware
    target_d = target_date.date() if hasattr(target_date, "date") else target_date
    lo = (target_d - timedelta(days=tolerance_days)).strftime("%Y-%m-%d")
    hi = (target_d + timedelta(days=tolerance_days)).strftime("%Y-%m-%d")
    rows = sb_get("market_snapshots", {
        "date": f"gte.{lo}",
        "order": "date.asc",
    })
    best, best_diff = None, 999
    for r in rows:
        d = r.get("date", "")
        if not d or d > hi:
            continue
        try:
            snap_d = datetime.strptime(d, "%Y-%m-%d").date()
            diff = abs((snap_d - target_d).days)
            if diff < best_diff:
                best, best_diff = r, diff
        except Exception as e:
            logger.error(f"_find_snapshot_near parse error for '{d}': {e}")
            continue
    if best:
        logger.info(f"Snapshot near {target_d}: found {best.get('date')} (diff {best_diff}d)")
    else:
        logger.warning(f"Snapshot near {target_d}: NONE found among {len(rows)} rows")
    return best


async def daily_snapshot_job(context):
    """Ежедневно сохраняет снимок рынка для истории сравнений."""
    rates = (await asyncio.to_thread(get_rates))
    if rates:
        (await asyncio.to_thread(_save_snapshot, rates))


def make_market_review(period_label, days_back):
    """Универсальный обзор: сравнивает сегодня с тем, что было days_back назад.
    period_label — 'неделю'/'месяц'/'полгода'/'год' для текста."""
    rates = get_rates()
    if not rates:
        return "❌ Не удалось получить данные для обзора."

    # снимок нужной давности
    target = datetime.now(TIMEZONE) - timedelta(days=days_back)
    prev = _find_snapshot_near(target, tolerance_days=max(3, days_back // 10))

    changes = []
    def line(emoji, name, key, cur, unit="", as_int=False):
        val = f"{cur:,.0f}".replace(",", " ") if as_int else f"{cur:.2f}".replace(".", ",")
        txt = f"{emoji} *{name}:* `{val}{unit}`"
        if prev and prev.get(key):
            p = _pct(prev[key], cur)
            if p is not None:
                arrow = "📈" if p >= 0 else "📉"
                p_str = f"{p:+.1f}%".replace(".", ",")
                txt += f"  {arrow} {p_str}"
                changes.append(f"{name}: {val}{unit} ({p_str} за {period_label})")
        else:
            changes.append(f"{name}: {val}{unit}")
        return txt

    lines = [f"📅 *Обзор рынков за {period_label}*\n"]
    if rates.get("btc_usd"):
        lines.append(line("₿", "Bitcoin", "btc_usd", rates["btc_usd"], " $", as_int=True))
    if rates.get("rub_per_usd"):
        lines.append(line("💵", "Доллар", "rub_per_usd", rates["rub_per_usd"], " ₽"))
    if rates.get("rub_per_eur"):
        lines.append(line("🇪🇺", "Евро", "rub_per_eur", rates["rub_per_eur"], " ₽"))
    if rates.get("rub_per_thb"):
        lines.append(line("🇹🇭", "Бат", "rub_per_thb", rates["rub_per_thb"], " ₽"))
    if rates.get("moex"):
        lines.append(line("🇷🇺", "Мосбиржа", "moex", rates["moex"], "", as_int=True))
    key_rate = get_key_rate()
    if key_rate is not None:
        lines.append(f"🏦 *Ключевая ставка:* `{key_rate:g}%`".replace(".", ","))
        changes.append(f"Ключевая ставка ЦБ: {key_rate:g}%")
    portfolio = get_portfolio_yield()
    if portfolio is not None:
        lines.append(f"\n💼 *Портфель:* {portfolio:.1f}% годовых".replace(".", ","))

    table = "\n".join(lines)
    has_dynamics = prev is not None

    if GEMINI_API_KEY:
        if has_dynamics:
            prompt = (
                "Ты — остроумный финансовый обозреватель в духе телеграм-каналов про рынки. "
                f"Вот РЕАЛЬНЫЕ данные с изменением за {period_label}:\n\n"
                + "\n".join(changes) +
                f"\n\nНапиши живой ироничный комментарий (5-7 предложений) про движения за {period_label}. "
                "Обыграй кто вырос, кто упал, что просело сильнее, что держится. "
                "Свяжи активы где уместно (рубль, биткоин, российские акции, ключевая ставка). "
                "ВАЖНО: опирайся ТОЛЬКО на эти цифры и проценты. "
                "НЕ выдумывай новости, события, имена, компании, причины — знаешь только цифры. "
                "Без markdown-заголовков, без длинных тире и кавычек-ёлочек, живой разговорный тон."
            )
        else:
            prompt = (
                "Ты — остроумный финансовый обозреватель. Текущие данные рынков:\n\n"
                + "\n".join(changes) +
                f"\n\nНапиши живой комментарий (4-5 предложений): что дорого, что дёшево, на что смотреть. "
                f"Данных за {period_label} назад пока нет — динамика появится позже. "
                "Опирайся ТОЛЬКО на эти цифры, не выдумывай новости. Без markdown-заголовков."
            )
        comment = _ask_claude(prompt, max_tokens=900)
        if comment:
            comment = (comment.replace(" — ", ": ").replace("—", "-")
                       .replace("«", '"').replace("»", '"'))
            footer = "" if has_dynamics else f"\n\n_📸 Нет данных за {period_label} назад — динамика появится когда накопится история._"
            return f"{table}\n\n💬 {comment}{footer}"

    if not has_dynamics:
        table += f"\n\n_📸 Нет данных за {period_label} назад — динамика появится когда накопится история._"
    return table



# =====================
# КИНО
# =====================

def get_new_movies(limit=8):
    try:
        movies = []
        for page in (1, 2):
            resp = requests.get(f"{TMDB_BASE}/movie/now_playing", params={"api_key": TMDB_API_KEY, "language": "ru-RU", "region": "US", "page": page}, timeout=10)
            movies.extend(resp.json().get("results", []))
        return movies[:limit]
    except Exception as e:
        logger.error(f"TMDB error: {e}")
        return []


def get_movie_details(tmdb_id):
    try:
        detail = requests.get(f"{TMDB_BASE}/movie/{tmdb_id}", params={"api_key": TMDB_API_KEY, "language": "ru-RU"}, timeout=10).json()
        credits = requests.get(f"{TMDB_BASE}/movie/{tmdb_id}/credits", params={"api_key": TMDB_API_KEY, "language": "ru-RU"}, timeout=10).json()
        cast = credits.get("cast", [])[:3]
        actors = ", ".join(a["name"] for a in cast) if cast else "—"
        genres = ", ".join(g["name"] for g in detail.get("genres", [])[:3]) or "—"
        overview = detail.get("overview", "")
        if len(overview) > 150:
            overview = overview[:150] + "..."
        return {"genres": genres, "actors": actors, "overview": overview, "imdb_id": detail.get("imdb_id", "")}
    except Exception as e:
        logger.error(f"TMDB details error: {e}")
        return {"genres": "—", "actors": "—", "overview": "—", "imdb_id": ""}


def get_omdb_ratings(imdb_id, title):
    try:
        params = {"apikey": OMDB_API_KEY}
        if imdb_id:
            params["i"] = imdb_id
        else:
            params["t"] = title
        data = requests.get("https://www.omdbapi.com/", params=params, timeout=10).json()
        result = {}
        if data.get("imdbRating") and data["imdbRating"] != "N/A":
            result["imdb"] = data["imdbRating"]
        for r in data.get("Ratings", []):
            if "Rotten Tomatoes" in r["Source"]:
                result["rt"] = r["Value"]
        return result
    except Exception as e:
        logger.error(f"OMDB error: {e}")
        return {}


def get_kp_rating(title, year=None):
    try:
        params = {"query": title, "limit": 1}
        if year:
            params["year"] = year
        resp = requests.get("https://api.kinopoisk.dev/v1.4/movie/search", headers={"X-API-KEY": KP_API_KEY}, params=params, timeout=10)
        docs = resp.json().get("docs", [])
        if docs:
            kp = docs[0].get("rating", {}).get("kp")
            if kp and kp > 0:
                return f"{kp:.1f}"
    except Exception as e:
        logger.error(f"KP error: {e}")
    return None


def format_movie_caption(movie, details, omdb, kp_rating):
    title = movie.get("title", "—")
    original = movie.get("original_title", "")
    year = movie.get("release_date", "")[:4] if movie.get("release_date") else ""
    tmdb_rating = movie.get("vote_average", 0)
    caption = f"🎬 *{title}*"
    if original and original != title:
        caption += f" / _{original}_"
    if year:
        caption += f" ({year})"
    caption += "\n\n"
    if details.get("genres"):
        caption += f"🎭 {details['genres']}\n"
    if details.get("overview"):
        caption += f"📝 {details['overview']}\n"
    if details.get("actors"):
        caption += f"👥 {details['actors']}\n"
    caption += "\n*Рейтинги:*\n"
    if tmdb_rating > 0:
        caption += f"🎥 TMDB: `{tmdb_rating:.1f}/10`\n"
    if omdb.get("imdb"):
        caption += f"⭐ IMDb: `{omdb['imdb']}/10`\n"
    if omdb.get("rt"):
        caption += f"🍅 Rotten Tomatoes: `{omdb['rt']}`\n"
    if kp_rating:
        caption += f"🇷🇺 Кинопоиск: `{kp_rating}/10`\n"
    return caption


def _get_sent_movie_ids() -> set:
    """ID фильмов, которые уже отправляли."""
    rows = sb_get("sent_movies", {"select": "movie_id"})
    return {str(r["movie_id"]) for r in rows if r.get("movie_id")}


def _mark_movie_sent(movie_id, title):
    sb_upsert("sent_movies", {
        "movie_id": str(movie_id),
        "title": title,
        "sent_at": datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M"),
    }, on_conflict="movie_id")


async def send_movies(bot, chat_id, period_label="недели"):
    await bot.send_message(chat_id=chat_id, text=f"🎬 *Новинки кино {period_label}*\n\nСобираю данные...", parse_mode="Markdown")
    movies = (await asyncio.to_thread(get_new_movies, limit=20))  # берём с запасом, т.к. часть отсеется
    if not movies:
        await bot.send_message(chat_id=chat_id, text="❌ Не удалось получить список фильмов.")
        return

    sent_ids = (await asyncio.to_thread(_get_sent_movie_ids))
    fresh = [m for m in movies if str(m.get("id")) not in sent_ids]

    if not fresh:
        await bot.send_message(chat_id=chat_id, text="🎬 Новых фильмов с прошлой подборки пока нет. Загляну в следующий раз!")
        return

    shown = 0
    for movie in fresh:
        if shown >= 8:
            break
        try:
            tmdb_id = movie["id"]
            title = movie.get("title", "")
            year = movie.get("release_date", "")[:4]
            poster_path = movie.get("poster_path")
            details = (await asyncio.to_thread(get_movie_details, tmdb_id))
            omdb = (await asyncio.to_thread(get_omdb_ratings, details.get("imdb_id", ""), title))
            kp = (await asyncio.to_thread(get_kp_rating, title, year))
            caption = format_movie_caption(movie, details, omdb, kp)
            if poster_path:
                await bot.send_photo(chat_id=chat_id, photo=f"{TMDB_IMG}{poster_path}", caption=caption, parse_mode="Markdown")
            else:
                await bot.send_message(chat_id=chat_id, text=caption, parse_mode="Markdown")
            (await asyncio.to_thread(_mark_movie_sent, tmdb_id, title))
            shown += 1
            await asyncio.sleep(1)
        except Exception as e:
            logger.error(f"Error sending movie: {e}")
            continue


# =====================
# TODOIST
# =====================

def _todoist_get_all_tasks() -> list:
    """Получаем ВСЕ активные задачи из Todoist (с пагинацией по cursor)."""
    all_tasks = []
    cursor = None
    for _ in range(20):  # до 20 страниц (защита от бесконечного цикла)
        params = {"limit": 200}
        if cursor:
            params["cursor"] = cursor
        resp = requests.get(
            f"{TODOIST_API}/tasks",
            headers={"Authorization": f"Bearer {TODOIST_TOKEN}"},
            params=params,
            timeout=10,
        )
        if resp.status_code != 200:
            logger.error(f"Todoist tasks error: {resp.status_code} {resp.text}")
            break
        data = resp.json()
        if isinstance(data, dict):
            page = [t for t in data.get("results", []) if isinstance(t, dict)]
            cursor = data.get("next_cursor")
        else:
            page = [t for t in data if isinstance(t, dict)] if isinstance(data, list) else []
            cursor = None
        all_tasks.extend(page)
        if not cursor:
            break
    logger.info(f"Todoist tasks loaded (all pages): {len(all_tasks)}")
    return all_tasks


def _parse_due_date(due: dict) -> str:
    """Возвращает строку даты YYYY-MM-DD из поля due."""
    return str(due.get("date", ""))[:10]


def _parse_due_time(due: dict):
    """Возвращает локальный datetime если в due есть время, иначе None."""
    date_str = due.get("date", "")
    if not date_str or len(date_str) <= 10:
        return None  # только дата, без времени
    try:
        # Todoist v1: время хранится в поле date как "2026-05-28T10:00:00"
        # может быть без timezone — считаем UTC
        if "+" not in date_str and date_str.endswith("Z"):
            date_str = date_str.replace("Z", "+00:00")
        elif "+" not in date_str and len(date_str) > 10:
            date_str = date_str + "+00:00"
        return datetime.fromisoformat(date_str).astimezone(TIMEZONE)
    except Exception as e:
        logger.error(f"Due time parse error: {e}, value: {date_str}")
        return None


def get_today_tasks() -> list:
    """Задачи как в разделе 'Сегодня' Todoist — через filter эндпоинт."""
    resp = requests.get(
        f"{TODOIST_API}/tasks/filter",
        headers={"Authorization": f"Bearer {TODOIST_TOKEN}"},
        params={"query": "today | overdue"},
        timeout=10,
    )
    if resp.status_code != 200:
        logger.error(f"Todoist filter error: {resp.status_code} {resp.text}")
        return []
    data = resp.json()
    if isinstance(data, dict):
        tasks = [t for t in data.get("results", []) if isinstance(t, dict)]
    else:
        tasks = [t for t in data if isinstance(t, dict)] if isinstance(data, list) else []
    # Убираем дубли по id (filter может вернуть задачу дважды: и today, и overdue)
    seen = set()
    unique = []
    for t in tasks:
        tid = t.get("id")
        if tid and tid not in seen:
            seen.add(tid)
            unique.append(t)
    logger.info(f"Todoist filter 'today | overdue': {len(tasks)} → {len(unique)} уникальных")
    def sort_key(t):
        due = t.get("due") or {}
        return due.get("date") or "0"
    return sorted(unique, key=sort_key)


def get_tasks_due_in_one_hour() -> list:
    """Задачи с точным временем дедлайна через ~1 час (±5 минут)."""
    now = datetime.now(TIMEZONE)
    target_start = now + timedelta(minutes=55)
    target_end = now + timedelta(minutes=65)
    result = []
    for task in _todoist_get_all_tasks():
        due = task.get("due")
        if not due:
            continue
        due_local = _parse_due_time(due)
        if due_local and target_start <= due_local <= target_end:
            result.append(task)
    return result


def _get_completed_recurring_today() -> list:
    """Выполненные сегодня ПОВТОРЯЮЩИЕСЯ задачи через Activity Log.
    Todoist не кладёт их в completed/by_completion_date — они только в журнале событий."""
    now_local = datetime.now(TIMEZONE)
    today_local = now_local.strftime("%Y-%m-%d")
    try:
        resp = requests.get(
            "https://api.todoist.com/sync/v9/activity/get",
            headers={"Authorization": f"Bearer {TODOIST_TOKEN}"},
            params={"event_type": "completed", "limit": 100},
            timeout=10,
        )
        if resp.status_code != 200:
            logger.info(f"Activity log: HTTP {resp.status_code} {resp.text[:150]}")
            return []
        events = resp.json().get("events", [])
        result = []
        seen = set()
        for ev in events:
            ev_date = ev.get("event_date", "")
            if not ev_date:
                continue
            try:
                dt_local = datetime.fromisoformat(ev_date.replace("Z", "+00:00")).astimezone(TIMEZONE)
            except Exception:
                continue
            if dt_local.strftime("%Y-%m-%d") != today_local:
                continue
            name = (ev.get("extra_data") or {}).get("content", "")
            if name and name not in seen:
                seen.add(name)
                result.append({"content": name})
        logger.info(f"Activity log completed recurring today: {len(result)}")
        return result
    except Exception as e:
        logger.error(f"_get_completed_recurring_today error: {e}")
        return []


def get_completed_today() -> list:
    """Задачи, завершённые сегодня. Обычные (completed API) + повторяющиеся (Activity Log)."""
    now_local = datetime.now(TIMEZONE)
    today_local = now_local.strftime("%Y-%m-%d")
    since_utc = (now_local - timedelta(days=1)).astimezone(pytz.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    until_utc = (now_local + timedelta(days=1)).astimezone(pytz.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = []
    seen_names = set()
    # 1. Обычные выполненные задачи
    try:
        resp = requests.get(
            f"{TODOIST_API}/tasks/completed/by_completion_date",
            headers={"Authorization": f"Bearer {TODOIST_TOKEN}"},
            params={"since": since_utc, "until": until_utc, "limit": 200},
            timeout=10,
        )
        logger.info(f"Completed tasks: HTTP {resp.status_code}, {resp.text[:200]}")
        if resp.status_code == 200:
            data = resp.json()
            items = data.get("items", []) if isinstance(data, dict) else data
            for it in items:
                if not isinstance(it, dict):
                    continue
                ca = it.get("completed_at", "")
                ok = True
                if ca:
                    try:
                        dt_local = datetime.fromisoformat(ca.replace("Z", "+00:00")).astimezone(TIMEZONE)
                        ok = dt_local.strftime("%Y-%m-%d") == today_local
                    except Exception:
                        ok = True
                if ok:
                    name = it.get("content", "")
                    if name and name not in seen_names:
                        seen_names.add(name)
                        result.append(it)
    except Exception as e:
        logger.error(f"get_completed_today error: {e}")

    # 2. Повторяющиеся выполненные (из Activity Log)
    for rec in _get_completed_recurring_today():
        if rec["content"] not in seen_names:
            seen_names.add(rec["content"])
            result.append(rec)

    logger.info(f"Completed today TOTAL (local {today_local}): {len(result)}")
    return result


def get_tomorrow_tasks() -> list:
    """Задачи с дедлайном завтра."""
    tomorrow = (datetime.now(TIMEZONE) + timedelta(days=1)).strftime("%Y-%m-%d")
    all_tasks = _todoist_get_all_tasks()
    result = []
    for task in all_tasks:
        due = task.get("due") or {}
        if _parse_due_date(due) == tomorrow:
            result.append(task)
    logger.info(f"Tomorrow ({tomorrow}) tasks: {len(result)} из {len(all_tasks)}")
    return result


def format_tasks(tasks: list, header: str = "Задачи на сегодня") -> str:
    if not tasks:
        return "✅ На сегодня задач нет!"
    today = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    text = f"📋 *{header} ({len(tasks)}):*\n\n"
    for i, task in enumerate(tasks, 1):
        priority_emoji = {1: "", 2: "🔵", 3: "🟡", 4: "🔴"}.get(task.get("priority", 1), "")
        due = task.get("due") or {}
        due_date = _parse_due_date(due)
        due_local = _parse_due_time(due)
        due_time = f" `{due_local.strftime('%H:%M')}`" if due_local else ""
        overdue = " ⚠️" if due_date and due_date < today else ""
        text += f"{i}.{priority_emoji}{due_time}{overdue} {task.get('content', '—')}\n"
    return text


def _get_projects_map() -> dict:
    """Карта id проекта -> название. Повтор при сбое, чтобы задачи не падали в 'Прочее'."""
    for attempt in range(3):
        try:
            resp = requests.get(
                f"{TODOIST_API}/projects",
                headers={"Authorization": f"Bearer {TODOIST_TOKEN}"},
                timeout=15,
            )
            if resp.status_code != 200:
                logger.error(f"Todoist projects error (attempt {attempt+1}): {resp.status_code}")
                continue
            data = resp.json()
            projects = data.get("results", []) if isinstance(data, dict) else data
            result = {}
            for p in projects:
                if isinstance(p, dict) and p.get("id"):
                    result[str(p["id"])] = {
                        "name": p.get("name", "Без проекта"),
                        "is_inbox": bool(p.get("is_inbox_project") or p.get("inbox_project")),
                    }
            if result:
                return result
        except Exception as e:
            logger.error(f"Projects map error (attempt {attempt+1}): {e}")
    logger.error("Projects map: не удалось загрузить проекты после 3 попыток")
    return {}


def _task_sort_key(task):
    """Сортировка: сначала высокий приоритет (p1=4 в API), потом по времени дедлайна."""
    priority = task.get("priority", 1)  # 4 = самый высокий в Todoist API
    due = task.get("due") or {}
    due_date = due.get("date") or "9999-12-31"
    return (-priority, due_date)


def build_tasks_with_motivation(tasks: list, projects_map: dict, header: str) -> str:
    """Группирует задачи по блокам, сортирует, и Gemini пишет обоснование к КАЖДОМУ блоку."""
    if not tasks:
        return f"✅ *{header}*\n\nНа сегодня задач нет — отдыхай с чистой совестью! 🌿"

    # Группируем по проекту
    blocks = {}
    projects_failed = not projects_map  # карта пустая = Todoist API не отдал проекты
    for t in tasks:
        pid = str(t.get("project_id", ""))
        pinfo = projects_map.get(pid, {"name": "Прочее", "is_inbox": False})
        blocks.setdefault(pinfo["name"], []).append(t)

    today = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    block_emoji = {
        "работа": "💼", "личное": "🌱", "здоровье": "💪", "отношения": "❤️",
        "дом": "🏠", "дни рождения": "🎂", "финансы": "💰", "учёба": "📚",
    }

    # Просим Gemini обоснование по каждому блоку одним запросом (JSON)
    motivations = {}
    if GEMINI_API_KEY:
        blocks_for_ai = ""
        for bn, bt in blocks.items():
            task_list = "; ".join(t.get("content", "") for t in bt)
            blocks_for_ai += f"\n[{bn}]: {task_list}"
        prompt = (
            "Вот задачи человека на сегодня по сферам жизни:\n"
            f"{blocks_for_ai}\n\n"
            "Для КАЖДОЙ сферы напиши ОДНО короткое предложение (максимум 15 слов): "
            "в чём суть-смысл взяться за эти задачи именно сегодня. "
            "Конкретно по задачам блока, с лёгким нажимом, но без воды и банальностей. "
            "Не перечисляй задачи заново — схвати суть.\n\n"
            "Формат ответа — каждая сфера с новой строки, СТРОГО так:\n"
            "Название сферы | текст мотивации\n"
            "Например:\n"
            "Работа | Сегодня заложишь и качество продукта, и стабильность команды.\n"
            "Личное | Забота о теле и финансах сейчас — это спокойствие завтра."
        )
        raw = _ask_claude(prompt, max_tokens=800)
        if raw:
            for line in raw.splitlines():
                line = line.strip()
                if "|" in line:
                    name, _, note = line.partition("|")
                    name, note = name.strip(), note.strip()
                    if name and note:
                        motivations[name.lower()] = note
            if not motivations:
                logger.error(f"Motivation: не распарсилось | raw: {raw[:200]}")

    text = f"📋 *{header}*\n\n"
    if projects_failed:
        text += "_⚠️ Todoist не отдал проекты — задачи без группировки. Попробуй /tasks позже._\n\n"
    for block_name, block_tasks in blocks.items():
        emoji = next((v for k, v in block_emoji.items() if k in block_name.lower()), "📌")
        text += f"{emoji} *{block_name}*\n"
        for t in sorted(block_tasks, key=_task_sort_key):
            pr = {1: "", 2: "🔵", 3: "🟡", 4: "🔴"}.get(t.get("priority", 1), "")
            due = t.get("due") or {}
            due_local = _parse_due_time(due)
            due_time = f" `{due_local.strftime('%H:%M')}`" if due_local else ""
            overdue = " ⚠️" if _parse_due_date(due) and _parse_due_date(due) < today else ""
            text += f"  •{pr}{due_time}{overdue} {t.get('content', '—')}\n"
        # обоснование блока — ищем по названию (регистронезависимо, плюс частичное совпадение)
        bn_low = block_name.lower()
        note = motivations.get(bn_low) or next(
            (v for k, v in motivations.items() if k in bn_low or bn_low in k), None
        )
        if note:
            text += f"\n   💫 _{note}_\n"
        text += "\n"
    return text.strip()


def get_inbox_count() -> int:
    """Сколько задач висит во Входящих (Inbox)."""
    projects_map = _get_projects_map()
    inbox_ids = {pid for pid, info in projects_map.items() if info["is_inbox"]}
    if not inbox_ids:
        return 0
    count = 0
    for t in _todoist_get_all_tasks():
        if str(t.get("project_id", "")) in inbox_ids:
            count += 1
    return count


# =====================
# ХЕНДЛЕРЫ — РЕФЛЕКСИЯ
# =====================

async def start_reflection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text(
        "Привет! Я твой бот для рефлексии 🌙\n\n"
        "/ask — начать рефлексию\n"
        "/plan — план на сегодня\n"
        "/history — последние 7 записей\n"
        "/gratitude — сводка благодарностей\n"
        "/portrait — портрет месяца 🖼"
    )


async def ask(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    context.user_data["answers"] = {}
    context.user_data["date"] = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    context.user_data["mode"] = "day"
    await update.message.reply_text("Время для вечерней рефлексии ✍️\n\n" + QUESTIONS[0])
    return Q1


async def answer_q1(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["answers"]["day"] = update.message.text
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))  # автосохранение прогресса
    await update.message.reply_text(QUESTIONS[1])
    return Q_MOOD


async def answer_mood(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["answers"]["mood"] = update.message.text
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))
    await update.message.reply_text(QUESTIONS[2])
    return Q2


async def answer_q2(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["answers"]["gratitude"] = update.message.text
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))
    await update.message.reply_text(QUESTIONS[3])
    return Q_SELF


async def answer_self(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["answers"]["self_gratitude"] = update.message.text
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))
    await update.message.reply_text(QUESTIONS[4])
    return Q_JOY


async def answer_joy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    # ответ сохраняем как есть, даже "ничем": так шаг считается пройденным,
    # а в сводки такие ответы не попадают (их отсекает _is_empty_joy)
    context.user_data["answers"]["joy"] = text
    if _is_empty_joy(text):
        # не блокируем: просто мягкая подсказка, и переходим к уроку
        await update.message.reply_text(
            "Ничего страшного. Завтра попробуй заранее выбрать одну маленькую радость: "
            "кофе в любимом месте, прогулка, 15 минут на игру."
        )
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))
    await update.message.reply_text(QUESTIONS[5])
    return Q3


async def answer_q3(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["answers"]["lesson"] = update.message.text
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))
    await update.message.reply_text(QUESTIONS[6])
    return Q4


async def answer_q4(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["answers"]["plan"] = update.message.text
    # date мог потеряться при перезапуске бота — подстрахуемся сегодняшней датой
    if "date" not in context.user_data:
        context.user_data["date"] = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    if "answers" not in context.user_data:
        context.user_data["answers"] = {"plan": update.message.text}
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))
    date_str, yesterday_plan = (await asyncio.to_thread(get_yesterday_plan))
    if yesterday_plan:
        context.user_data["yesterday_plan"] = yesterday_plan
        await update.message.reply_text(
            f"📋 *Твой план со вчера ({date_str}):*\n\n{yesterday_plan}\n\n✅ Удалось выполнить что-то из списка?",
            parse_mode="Markdown"
        )
        return Q5
    date_str = context.user_data["date"]
    ok = (await asyncio.to_thread(save_entry, date_str, context.user_data["answers"]))
    if ok:
        await update.message.reply_text(f"✅ Всё записано. Хорошего вечера!\n\nЗапись за {date_str} сохранена.")
    else:
        await update.message.reply_text(
            "⚠️ Не удалось сохранить запись — проблема со связью. "
            "Попробуй пройти /ask ещё раз через минуту, чтобы запись не потерялась."
        )
    return ConversationHandler.END


async def answer_plan_review(update: Update, context: ContextTypes.DEFAULT_TYPE):
    review_text = update.message.text
    context.user_data["answers"]["plan_review"] = review_text
    date_str = context.user_data["date"]
    ok = (await asyncio.to_thread(save_entry, date_str, context.user_data["answers"]))

    # Gemini реагирует по контексту: хвалит за сделанное или мягко поддерживает
    yesterday_plan = context.user_data.get("yesterday_plan", "")
    reaction = ""
    if yesterday_plan and GEMINI_API_KEY:
        reaction = (await asyncio.to_thread(_ask_claude, "Вчера человек ставил такой план:\n"
            f"{yesterday_plan}\n\n"
            "Вот что он сейчас написал о выполнении:\n"
            f"{review_text}\n\n"
            "Отреагируй по-человечески (2-3 предложения) на основе того, что он реально сделал. "
            "Если выполнил — искренне порадуйся за конкретные дела. "
            "Если не всё или ничего — поддержи без осуждения, помоги увидеть, что мешало, мягко настрой на завтра. "
            "Тёплый живой тон, на «ты», без шаблонов и нравоучений. Без markdown-заголовков.",
            max_tokens=400,))

    if reaction:
        await update.message.reply_text(f"💬 {reaction}")
    if ok:
        await update.message.reply_text(f"✅ Всё записано. Хорошего вечера!\n\nЗапись за {date_str} сохранена.")
    else:
        await update.message.reply_text(
            "⚠️ Не удалось сохранить запись — проблема со связью. "
            "Попробуй пройти /ask ещё раз через минуту, чтобы запись не потерялась."
        )
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Отменено.")
    return ConversationHandler.END


# Шаги вечерней рефлексии по порядку: поле в базе, ключ ответа, название шага для сообщения
REFLECTION_STEPS = [
    ("day_text", "day", "день"),
    ("mood", "mood", "самочувствие"),
    ("gratitude", "gratitude", "благодарность"),
    ("self_gratitude", "self_gratitude", "гордость"),
    ("joy", "joy", "радость"),
    ("lesson", "lesson", "урок"),
    ("plan", "plan", "план на завтра"),
]


def _today_entry(date_str):
    rows = sb_get("journal", {"date": f"eq.{date_str}"})
    return rows[0] if rows else {}


async def resume_reflection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Текст пришёл, а опрос не идёт: скорее всего бот перезапускался и забыл, на каком мы вопросе.
    Ответы сохраняются в базу после каждого шага, поэтому продолжаем с первого пустого поля."""
    if update.effective_chat.id != MY_CHAT_ID:
        return ConversationHandler.END
    if context.user_data.get("mode") == "week":
        return ConversationHandler.END   # идёт недельный опрос: это его ответ, не трогаем

    date_str = datetime.now(TIMEZONE).strftime("%Y-%m-%d")
    row = await asyncio.to_thread(_today_entry, date_str)
    answers = {key: (row.get(field) or "") for field, key, _ in REFLECTION_STEPS}
    answers["plan_review"] = row.get("plan_review") or ""
    context.user_data.update(mode="day", date=date_str, answers=answers)

    handlers = {"day": answer_q1, "mood": answer_mood, "gratitude": answer_q2,
                "self_gratitude": answer_self, "joy": answer_joy, "lesson": answer_q3, "plan": answer_q4}
    for _, key, label in REFLECTION_STEPS:
        if not answers[key].strip():
            await update.message.reply_text(f"↩️ Продолжаю с места, где остановились. Записал это в шаг: {label}.")
            return await handlers[key](update, context)

    if not answers["plan_review"].strip():
        _, yesterday_plan = await asyncio.to_thread(get_yesterday_plan)
        if yesterday_plan:
            context.user_data["yesterday_plan"] = yesterday_plan
            await update.message.reply_text("↩️ Продолжаю с места, где остановились. Записал это в шаг: вчерашний план.")
            return await answer_plan_review(update, context)

    await update.message.reply_text("✅ Запись за сегодня уже готова. Чтобы пройти заново: /ask")
    return ConversationHandler.END


async def history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    rows = (await asyncio.to_thread(get_journal_history))
    if not rows:
        await update.message.reply_text("Дневник пока пустой.")
        return
    text = "📔 *Последние записи:*\n\n"
    for row in rows:
        text += f"*{row['date']}*\n"
        if row.get("plan_review"):
            text += f"✅ {row['plan_review']}\n"
        text += f"🌙 {row.get('day_text') or '—'}\n"
        text += f"💭 {row.get('mood') or '—'}\n"
        text += f"🙏 {row.get('gratitude') or '—'}\n"
        text += f"🏆 {row.get('self_gratitude') or '—'}\n"
        text += f"📖 {row.get('lesson') or '—'}\n"
        text += f"🗓 {row.get('plan') or '—'}\n"
        text += "─────────────\n"
    await _send_long(update.message.reply_text, text)


async def plan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    date_str, plan = (await asyncio.to_thread(get_yesterday_plan))
    if plan:
        await update.message.reply_text(f"📋 *План на сегодня:*\n\n{plan}", parse_mode="Markdown")
    else:
        await update.message.reply_text("Плана нет — вчера не было записи.")


async def gratitude_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    entries = (await asyncio.to_thread(get_monthly_gratitude))
    _, month_name = _gratitude_target_month()
    await update.message.reply_text((await asyncio.to_thread(make_gratitude_summary, entries, month_name)), parse_mode="Markdown")


async def morning_reminder(context: ContextTypes.DEFAULT_TYPE):
    date_str, plan = (await asyncio.to_thread(get_yesterday_plan))
    if plan:
        await context.bot.send_message(chat_id=MY_CHAT_ID, text=f"☀️ Доброе утро!\n\n*План на сегодня:*\n\n{plan}", parse_mode="Markdown")
    else:
        await context.bot.send_message(chat_id=MY_CHAT_ID, text="☀️ Доброе утро! Плана на сегодня нет.")


async def evening_questions(context: ContextTypes.DEFAULT_TYPE):
    await context.bot.send_message(chat_id=MY_CHAT_ID, text="Добрый вечер! Время для рефлексии 🌙\n\nНапиши /ask чтобы начать.")


async def monthly_gratitude_report(context: ContextTypes.DEFAULT_TYPE):
    entries = (await asyncio.to_thread(get_monthly_gratitude))
    _, month_name = _gratitude_target_month()
    await context.bot.send_message(chat_id=MY_CHAT_ID, text=(await asyncio.to_thread(make_gratitude_summary, entries, month_name)), parse_mode="Markdown")


async def _send_long(send_func, text, parse_mode="Markdown"):
    """Отправляет длинный текст частями (лимит Telegram 4096). При ошибке Markdown — без разметки."""
    chunks = []
    while text:
        chunk = text[:4000]
        # стараемся резать по переносу строки
        if len(text) > 4000:
            cut = chunk.rfind("\n")
            if cut > 2000:
                chunk = text[:cut]
        chunks.append(chunk)
        text = text[len(chunk):]
    for chunk in chunks:
        try:
            await send_func(chunk, parse_mode=parse_mode)
        except Exception:
            # Markdown сломался — шлём как обычный текст
            await send_func(chunk)


async def portrait_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text("🖼 Собираю портрет месяца... Это займёт несколько секунд. 🧠")
    portrait = (await asyncio.to_thread(make_month_portrait))
    if portrait:
        month_name = datetime.now(TIMEZONE).strftime("%B %Y")
        await _send_long(update.message.reply_text, f"🖼 *Портрет месяца — {month_name}*\n\n{portrait}")
    else:
        await update.message.reply_text("За этот месяц пока мало записей для портрета. Веди дневник — и в конце месяца получишь разбор.")


async def monthly_portrait_report(context: ContextTypes.DEFAULT_TYPE):
    """1-го числа — портрет ПРОШЕДШЕГО месяца."""
    last_month = (datetime.now(TIMEZONE).replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    portrait = (await asyncio.to_thread(make_month_portrait, last_month))
    if portrait:
        month_name = (datetime.now(TIMEZONE).replace(day=1) - timedelta(days=1)).strftime("%B %Y")
        async def _send(text, parse_mode=None):
            await context.bot.send_message(chat_id=MY_CHAT_ID, text=text, parse_mode=parse_mode)
        await _send_long(_send, f"🖼 *Портрет месяца — {month_name}*\n\n{portrait}")

    # отдельное сообщение про радости месяца: список и тёплый комментарий
    month_rows = (await asyncio.to_thread(get_month_entries, last_month))
    first = datetime.strptime(last_month + "-01", "%Y-%m-%d")
    days_in_month = ((first + timedelta(days=32)).replace(day=1) - first).days
    if month_rows:
        joy_msg = make_joy_block(month_rows, days_in_month, "Радости месяца")
        comment = (await asyncio.to_thread(make_joy_comment, month_rows, "прошедший месяц"))
        if comment:
            joy_msg += "\n\n💛 " + comment
        async def _send_joy(text, parse_mode=None):
            await context.bot.send_message(chat_id=MY_CHAT_ID, text=text, parse_mode=parse_mode)
        await _send_long(_send_joy, joy_msg)


# =====================
# ХЕНДЛЕРЫ — КУРСЫ
# =====================

def _get_yesterday_snapshot():
    """Снимок рынка за вчера (для % изменения за сутки)."""
    yesterday = datetime.now(TIMEZONE) - timedelta(days=1)
    return _find_snapshot_near(yesterday, tolerance_days=2)


async def rates_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != BYBIT_CHAT_ID:
        logger.info(f"/rates проигнорирован: chat {update.effective_chat.id} != BYBIT_CHAT_ID {BYBIT_CHAT_ID}")
        return
    try:
        await update.message.reply_text("📊 Собираю курсы...")
        rates = (await asyncio.to_thread(get_rates))
        if not rates:
            await update.message.reply_text("❌ Не удалось получить курсы — источники данных недоступны. Попробуй позже.")
            return
        prev = (await asyncio.to_thread(_get_yesterday_snapshot))
        key_rate = await asyncio.to_thread(get_key_rate)
        portfolio = await asyncio.to_thread(get_portfolio_yield)
        await update.message.reply_text(format_rates(rates, prev) + extra_rates_lines(key_rate, portfolio),
                                        parse_mode="Markdown")
    except Exception as e:
        logger.error(f"rates_command error: {e}")
        await update.message.reply_text(f"❌ Ошибка при получении курсов: {e}")


async def bybit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != BYBIT_CHAT_ID:
        return
    await update.message.reply_text("Привет! Я слежу за курсами 📊\n\nКаждое утро в 08:00: курсы.\nОбзоры: неделя (вс 18:00), месяц, полгода, год.\n\n/rates: курсы сейчас\nКонвертация: напиши сумму и валюту, например 5000 бат\n/review: обзор за неделю\n/month: за месяц\n/halfyear: за полгода\n/year: за год")


async def morning_rates(context: ContextTypes.DEFAULT_TYPE):
    prev = (await asyncio.to_thread(_get_yesterday_snapshot))
    key_rate = await asyncio.to_thread(get_key_rate)
    portfolio = await asyncio.to_thread(get_portfolio_yield)
    await context.bot.send_message(chat_id=BYBIT_CHAT_ID,
                                   text="☀️ *Доброе утро!*\n\n" + format_rates((await asyncio.to_thread(get_rates)), prev)
                                   + extra_rates_lines(key_rate, portfolio),
                                   parse_mode="Markdown")


async def review_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != BYBIT_CHAT_ID:
        return
    await update.message.reply_text("📊 Готовлю обзор за неделю... 🧠")
    await _send_long(update.message.reply_text, (await asyncio.to_thread(make_market_review, "неделю", 7)))


async def month_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != BYBIT_CHAT_ID:
        return
    await update.message.reply_text("📊 Готовлю обзор за месяц... 🧠")
    await _send_long(update.message.reply_text, (await asyncio.to_thread(make_market_review, "месяц", 30)))


async def halfyear_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != BYBIT_CHAT_ID:
        return
    await update.message.reply_text("📊 Готовлю обзор за полгода... 🧠")
    await _send_long(update.message.reply_text, (await asyncio.to_thread(make_market_review, "полгода", 182)))


async def year_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != BYBIT_CHAT_ID:
        return
    await update.message.reply_text("📊 Готовлю обзор за год... 🧠")
    await _send_long(update.message.reply_text, (await asyncio.to_thread(make_market_review, "год", 365)))


async def weekly_market_report(context: ContextTypes.DEFAULT_TYPE):
    async def _send(text, parse_mode=None):
        await context.bot.send_message(chat_id=BYBIT_CHAT_ID, text=text, parse_mode=parse_mode)
    await _send_long(_send, (await asyncio.to_thread(make_market_review, "неделю", 7)))


async def monthly_market_report(context: ContextTypes.DEFAULT_TYPE):
    # шлём только 30-го числа (run_monthly на 30 пропустит короткие месяцы — подстрахуемся днём)
    async def _send(text, parse_mode=None):
        await context.bot.send_message(chat_id=BYBIT_CHAT_ID, text=text, parse_mode=parse_mode)
    await _send_long(_send, (await asyncio.to_thread(make_market_review, "месяц", 30)))


async def halfyear_market_report(context: ContextTypes.DEFAULT_TYPE):
    today = datetime.now(TIMEZONE)
    if today.month == 7 and today.day == 15:
        async def _send(text, parse_mode=None):
            await context.bot.send_message(chat_id=BYBIT_CHAT_ID, text=text, parse_mode=parse_mode)
        await _send_long(_send, (await asyncio.to_thread(make_market_review, "полгода", 182)))


async def yearly_market_report(context: ContextTypes.DEFAULT_TYPE):
    today = datetime.now(TIMEZONE)
    if today.month == 12 and today.day == 31:
        async def _send(text, parse_mode=None):
            await context.bot.send_message(chat_id=BYBIT_CHAT_ID, text=text, parse_mode=parse_mode)
        await _send_long(_send, (await asyncio.to_thread(make_market_review, "год", 365)))


# =====================
# ХЕНДЛЕРЫ — КИНО
# =====================

async def cinema_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text("Привет! Я слежу за новинками кино 🎬\n\n/movies — получить подборку прямо сейчас")


async def movies_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    try:
        await update.message.reply_text("🎬 Запрашиваю новинки... ⏳")
        await send_movies(context.bot, MY_CHAT_ID, "этой недели")
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка: {e}")


async def weekly_movies(context: ContextTypes.DEFAULT_TYPE):
    await send_movies(context.bot, MY_CHAT_ID, "этой недели")


async def monthly_movies(context: ContextTypes.DEFAULT_TYPE):
    await send_movies(context.bot, MY_CHAT_ID, "этого месяца")


# =====================
# ХЕНДЛЕРЫ — ВИЗА
# =====================

async def visa_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    visa = (await asyncio.to_thread(load_visa))
    text = "🇹🇭 *Визовый будильник*\n\n/set — задать визу\n/vstatus — статус визы\n"
    if visa:
        left = days_left(visa["expiry_date"])
        text += f"\n📅 Виза истекает: *{visa['expiry_date']}*\nОсталось: *{left} дн.*"
    await update.message.reply_text(text, parse_mode="Markdown")


async def set_visa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text("📅 Введи дату въезда в формате ДД.ММ.ГГГГ\nНапример: `15.05.2026`", parse_mode="Markdown")
    return ENTER_DATE


async def enter_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    try:
        datetime.strptime(text, "%d.%m.%Y")
        context.user_data["entry_date"] = text
        await update.message.reply_text("✅ Дата въезда принята.\n\nТеперь введи дату окончания штампа в формате ДД.ММ.ГГГГ\nНапример: `14.06.2026`", parse_mode="Markdown")
        return ENTER_EXPIRY
    except ValueError:
        await update.message.reply_text("❌ Неверный формат. Введи дату в формате ДД.ММ.ГГГГ")
        return ENTER_DATE


async def enter_expiry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    try:
        expiry = datetime.strptime(text, "%d.%m.%Y")
        entry_date = context.user_data["entry_date"]
        entry = datetime.strptime(entry_date, "%d.%m.%Y")
        if expiry <= entry:
            await update.message.reply_text("❌ Дата окончания должна быть позже даты въезда.")
            return ENTER_EXPIRY
        visa = (await asyncio.to_thread(save_visa, entry_date, text))
        left = days_left(visa["expiry_date"])
        await update.message.reply_text(
            f"✅ *Виза сохранена!*\n\n📅 Въезд: {entry_date}\n🔴 Истекает: *{text}*\n⏳ Срок: {visa['days']} дней\n📊 Осталось: *{left} дн.*\n\nБуду напоминать за 14, 7, 3 и 1 день.",
            parse_mode="Markdown"
        )
        return ConversationHandler.END
    except ValueError:
        await update.message.reply_text("❌ Неверный формат. Введи дату в формате ДД.ММ.ГГГГ")
        return ENTER_EXPIRY


async def vstatus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    visa = (await asyncio.to_thread(load_visa))
    if not visa:
        await update.message.reply_text("Виза не задана. Используй /set")
        return
    left = days_left(visa["expiry_date"])
    if left < 0:
        emoji, status_text = "🚨", f"ПРОСРОЧЕНА на {abs(left)} дней!"
    elif left == 0:
        emoji, status_text = "🚨", "истекает СЕГОДНЯ!"
    elif left <= 3:
        emoji, status_text = "🔴", f"осталось *{left} дн.* — срочно!"
    elif left <= 7:
        emoji, status_text = "🟠", f"осталось *{left} дн.*"
    elif left <= 14:
        emoji, status_text = "🟡", f"осталось *{left} дн.*"
    else:
        emoji, status_text = "🟢", f"осталось *{left} дн.*"
    total = visa["days"]
    used = total - max(0, left)
    pct = max(0, min(100, int(used / total * 100)))
    bar = "█" * int(pct / 10) + "░" * (10 - int(pct / 10))
    await update.message.reply_text(
        f"{emoji} *Статус визы*\n\n📅 Въезд: {visa['entry_date']}\n🔴 Истекает: {visa['expiry_date']}\n⏳ {status_text}\n\n`[{bar}]` {pct}% использовано",
        parse_mode="Markdown"
    )


async def check_visa_reminders(context: ContextTypes.DEFAULT_TYPE):
    visa = (await asyncio.to_thread(load_visa))
    if not visa:
        return
    left = days_left(visa["expiry_date"])
    msgs = {
        14: "🟡 *Напоминание о визе*\n\nДо конца визы осталось *14 дней*. Начинай думать о продлении.",
        7: "🟠 *Эй, пора планировать бордер ран!*\n\nДо конца визы осталось *7 дней*.",
        3: "🔴 *Виза истекает через 3 дня!*\n\nПора планировать бордер ран!",
        1: "🚨 *Завтра истекает виза!*\n\nОстался *1 день*. Срочно планируй бордер ран или продление!",
    }
    if left in msgs:
        await context.bot.send_message(chat_id=MY_CHAT_ID, text=msgs[left] + f"\n\n📅 Истекает: {visa['expiry_date']}", parse_mode="Markdown")
    elif left < 0:
        await context.bot.send_message(chat_id=MY_CHAT_ID, text=f"🚨 *ВИЗА ПРОСРОЧЕНА!*\n\nПросрочка: {abs(left)} дней.", parse_mode="Markdown")


# =====================
# ХЕНДЛЕРЫ — TODOIST
# =====================

async def todoist_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text(
        "Привет! Я твой Todoist-напоминалка 📋\n\n"
        "Просто напиши задачу — добавлю в Inbox.\n\n"
        "Напоминаю о задачах с назначенным временем — за час до дедлайна.\n"
        "Плюс слежу за днями рождения (за 7 дней, за 1 день и в день).\n\n"
        "/tasks — задачи на сегодня\n"
        "/inbox — все задачи без даты\n"
        "/birthdays — ближайшие дни рождения"
    )


async def tasks_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    tasks = (await asyncio.to_thread(get_today_tasks))
    projects_map = (await asyncio.to_thread(_get_projects_map))
    full = (await asyncio.to_thread(build_tasks_with_motivation, tasks, projects_map, "Задачи на сегодня"))
    inbox_n = (await asyncio.to_thread(get_inbox_count))
    if inbox_n > 0:
        full += f"\n\n📥 Во *Входящих* {inbox_n} задач — не забудь разнести их по проектам."
    await _send_long(update.message.reply_text, full)


async def evening_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ручной вызов вечернего блока для теста."""
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text("🌙 Собираю итоги дня... 🧠")
    await evening_summary(context)


async def inbox_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    all_tasks = (await asyncio.to_thread(_todoist_get_all_tasks))
    inbox = [t for t in all_tasks if not t.get("due")]
    if not inbox:
        await update.message.reply_text("📥 Inbox пуст!")
        return
    text = f"📥 *Inbox ({len(inbox)}):*\n\n"
    for i, task in enumerate(inbox[:20], 1):
        text += f"{i}. {task.get('content', '—')}\n"
    await update.message.reply_text(text, parse_mode="Markdown")


async def todoist_handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    text = update.message.text.strip()
    if not text:
        return
    resp = await asyncio.to_thread(
        requests.post,
        f"{TODOIST_API}/tasks",
        headers={"Authorization": f"Bearer {TODOIST_TOKEN}"},
        json={"content": text},
        timeout=10,
    )
    if resp.status_code == 200:
        await update.message.reply_text(f"✅ Добавлено в Inbox:\n_{text}_", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Ошибка {resp.status_code}: {resp.text[:200]}")


async def _send_structured_tasks(context, greeting):
    """Собирает задачи по блокам, добавляет мотивацию и напоминание про Входящие.
    В авторассылках показываем только красный (4) и оранжевый/жёлтый (3) приоритет — чтобы не перегружать."""
    tasks = (await asyncio.to_thread(get_today_tasks))
    urgent = [t for t in tasks if t.get("priority", 1) in (3, 4)]
    projects_map = (await asyncio.to_thread(_get_projects_map))

    if not urgent:
        full = f"✅ *{greeting}*\n\nСрочных задач (🔴🟡) на сегодня нет — можно выдохнуть. Остальное смотри в /tasks."
    else:
        full = (await asyncio.to_thread(build_tasks_with_motivation, urgent, projects_map, greeting))

    # Напоминание разнести Входящие
    inbox_n = (await asyncio.to_thread(get_inbox_count))
    if inbox_n > 0:
        full += f"\n\n📥 Во *Входящих* {inbox_n} задач — не забудь разнести их по проектам."

    async def _send(text, parse_mode=None):
        await context.bot.send_message(chat_id=MY_CHAT_ID, text=text, parse_mode=parse_mode)
    await _send_long(_send, full)


async def morning_tasks(context: ContextTypes.DEFAULT_TYPE):
    """Утро 09:00 — задачи по блокам с мотивацией."""
    await _send_structured_tasks(context, "☀️ Доброе утро! Задачи на сегодня")


async def afternoon_tasks(context: ContextTypes.DEFAULT_TYPE):
    """16:00 — что осталось на день, снова по блокам."""
    await _send_structured_tasks(context, "🕓 Чек-ин дня: что осталось")


async def evening_summary(context: ContextTypes.DEFAULT_TYPE):
    """21:00 — похвала за выполненное сегодня + задачи на завтра."""
    completed = (await asyncio.to_thread(get_completed_today))
    tomorrow = (await asyncio.to_thread(get_tomorrow_tasks))

    # Похвала за выполненное (каждый раз разная, через Gemini)
    if completed:
        done_list = "\n".join(f"- {t.get('content', '')}" for t in completed)
        praise = (await asyncio.to_thread(_ask_claude, "Человек сегодня выполнил эти задачи:\n"
            f"{done_list}\n\n"
            "Похвали его искренне и по-человечески за сделанное (3-4 предложения). "
            "Отметь конкретные дела, без шаблонов и пафоса. Тёплый, живой тон, на «ты». "
            "Без markdown-заголовков.",
            max_tokens=500,))
        text = "🌙 *Итоги дня*\n\n"
        text += f"Сегодня сделано ({len(completed)}):\n"
        for t in completed:
            text += f"  ✅ {t.get('content', '')}\n"
        if praise:
            text += f"\n💫 _{praise}_\n"
    else:
        # Нечего хвалить — поддерживаем
        text = "🌙 *Итоги дня*\n\n"
        text += ("Сегодня в Todoist нет отмеченных задач. Бывают такие дни — "
                 "и это нормально. Отдохни, завтра новый старт. 🌿\n")

    # Что на завтра — только срочное (красный/оранжевый), чтобы не перегружать
    tomorrow_urgent = [t for t in tomorrow if t.get("priority", 1) in (3, 4)]
    if tomorrow_urgent:
        text += f"\n📅 *На завтра, срочное ({len(tomorrow_urgent)}):*\n"
        for t in sorted(tomorrow_urgent, key=_task_sort_key):
            pr = {1: "", 2: "🔵", 3: "🟡", 4: "🔴"}.get(t.get("priority", 1), "")
            due = t.get("due") or {}
            due_local = _parse_due_time(due)
            due_time = f" `{due_local.strftime('%H:%M')}`" if due_local else ""
            text += f"  •{pr}{due_time} {t.get('content', '—')}\n"
        text += "\n_Готовься спокойно — ты уже знаешь что впереди._"
    else:
        text += "\n📅 На завтра срочных (🔴🟡) задач нет — чистый лист."

    async def _send(t, parse_mode=None):
        await context.bot.send_message(chat_id=MY_CHAT_ID, text=t, parse_mode=parse_mode)
    await _send_long(_send, text)


async def deadline_reminder(context: ContextTypes.DEFAULT_TYPE):
    """Каждые 30 минут проверяем задачи с дедлайном через ~1 час."""
    tasks = (await asyncio.to_thread(get_tasks_due_in_one_hour))
    if not tasks:
        return
    for task in tasks:
        due = task.get("due", {}) or {}
        due_local = _parse_due_time(due)
        if not due_local:
            continue
        priority_emoji = {1: "", 2: "🔵", 3: "🟡", 4: "🔴"}.get(task.get("priority", 1), "")
        await context.bot.send_message(
            chat_id=MY_CHAT_ID,
            text=(
                f"⏰ *Напоминание — через 1 час:*\n\n"
                f"{priority_emoji} {task.get('content', '—')}\n"
                f"🕐 Дедлайн: `{due_local.strftime('%H:%M')}`"
            ),
            parse_mode="Markdown",
        )


# =====================
# ДНИ РОЖДЕНИЯ
# =====================

def _get_birthday_project_id() -> str | None:
    """Находит ID проекта 'Дни рождения' по названию."""
    try:
        resp = requests.get(
            f"{TODOIST_API}/projects",
            headers={"Authorization": f"Bearer {TODOIST_TOKEN}"},
            timeout=10,
        )
        if resp.status_code != 200:
            logger.error(f"Todoist projects error: {resp.status_code}")
            return None
        data = resp.json()
        projects = data.get("results", []) if isinstance(data, dict) else data
        for p in projects:
            if isinstance(p, dict) and "дни рождения" in p.get("name", "").lower():
                return p.get("id")
    except Exception as e:
        logger.error(f"Birthday project lookup error: {e}")
    return None


def get_birthday_tasks() -> list:
    """Все задачи из проекта 'Дни рождения'."""
    project_id = _get_birthday_project_id()
    if not project_id:
        return []
    try:
        resp = requests.get(
            f"{TODOIST_API}/tasks",
            headers={"Authorization": f"Bearer {TODOIST_TOKEN}"},
            params={"project_id": project_id},
            timeout=10,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        tasks = data.get("results", []) if isinstance(data, dict) else data
        return [t for t in tasks if isinstance(t, dict)]
    except Exception as e:
        logger.error(f"Birthday tasks error: {e}")
        return []


async def check_birthday_reminders(context: ContextTypes.DEFAULT_TYPE):
    """Ежедневно в 09:00 — напоминания за 7, 1 и 0 дней до ДР."""
    today = datetime.now(TIMEZONE).date()
    for task in (await asyncio.to_thread(get_birthday_tasks)):
        due = task.get("due")
        if not due:
            continue
        due_date_str = _parse_due_date(due)
        if not due_date_str:
            continue
        try:
            bday = datetime.strptime(due_date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        days_until = (bday - today).days
        name = task.get("content", "—")

        if days_until == 7:
            await context.bot.send_message(
                chat_id=MY_CHAT_ID,
                text=f"🎂 *Через неделю день рождения!*\n\n{name}\n\n📅 {due_date_str}\n\nЕсть время выбрать подарок 🎁",
                parse_mode="Markdown",
            )
        elif days_until == 1:
            await context.bot.send_message(
                chat_id=MY_CHAT_ID,
                text=f"🎉 *Завтра день рождения!*\n\n{name}\n\nНе забудь поздравить! 🥳",
                parse_mode="Markdown",
            )
        elif days_until == 0:
            await context.bot.send_message(
                chat_id=MY_CHAT_ID,
                text=f"🎈 *Сегодня день рождения!*\n\n{name}\n\nСамое время поздравить! 🎊",
                parse_mode="Markdown",
            )


async def birthdays_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать ближайшие дни рождения."""
    if update.effective_chat.id != MY_CHAT_ID:
        return
    today = datetime.now(TIMEZONE).date()
    upcoming = []
    for task in (await asyncio.to_thread(get_birthday_tasks)):
        due = task.get("due")
        if not due:
            continue
        due_date_str = _parse_due_date(due)
        if not due_date_str:
            continue
        try:
            bday = datetime.strptime(due_date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        days_until = (bday - today).days
        if 0 <= days_until <= 60:
            upcoming.append((days_until, task.get("content", "—"), due_date_str))
    if not upcoming:
        await update.message.reply_text("🎂 В ближайшие 2 месяца дней рождения нет.")
        return
    upcoming.sort()
    text = "🎂 *Ближайшие дни рождения:*\n\n"
    for days, name, date_str in upcoming:
        if days == 0:
            when = "сегодня! 🎉"
        elif days == 1:
            when = "завтра"
        else:
            when = f"через {days} дн."
        text += f"• {name} — {when}\n"
    await update.message.reply_text(text, parse_mode="Markdown")


# =====================
# ХЕНДЛЕРЫ — НАКОПЛЕНИЯ
# =====================

async def savings_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    balance = (await asyncio.to_thread(load_savings))
    text = "💰 *Трекер накоплений*\n\nКоманды:\n/balance — текущий баланс\n\nПополнение: напиши `+100`\nСписание: напиши `-50`\n\n"
    text += format_progress(balance)
    await update.message.reply_text(text, parse_mode="Markdown")


async def balance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    balance = (await asyncio.to_thread(load_savings))
    await update.message.reply_text(format_progress(balance), parse_mode="Markdown")


async def savings_handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    text = update.message.text.strip()
    if not (text.startswith("+") or text.startswith("-")):
        await update.message.reply_text("Напиши `+100` чтобы пополнить или `-50` чтобы списать.", parse_mode="Markdown")
        return
    try:
        amount = float(text)
    except ValueError:
        await update.message.reply_text("❌ Неверный формат. Напиши `+100` или `-50`", parse_mode="Markdown")
        return
    old_balance = (await asyncio.to_thread(load_savings))
    new_balance = old_balance + amount
    if new_balance < 0:
        await update.message.reply_text("❌ Баланс не может быть отрицательным.")
        return
    (await asyncio.to_thread(save_savings_balance, new_balance))
    if old_balance < SAVINGS_GOAL and new_balance >= SAVINGS_GOAL:
        await update.message.reply_text(f"🎉🏆 *ЦЕЛЬ ДОСТИГНУТА!* 🏆🎉\n\nТы накопил `{new_balance:.2f} USDT`!\n\nЭто невероятно! Дисциплина и терпение работают. Ты заслужил это! 🚀💪", parse_mode="Markdown")
        return
    motivation = random.choice(MOTIVATIONS)
    action = "Пополнено" if amount > 0 else "Списано"
    emoji = "✅" if amount > 0 else "📤"
    msg = f"{emoji} {action} `{abs(amount):.2f} USDT`\n\n" + format_progress(new_balance) + f"\n\n_{motivation}_"
    await update.message.reply_text(msg, parse_mode="Markdown")


async def weekly_savings_report(context: ContextTypes.DEFAULT_TYPE):
    balance = (await asyncio.to_thread(load_savings))
    motivation = random.choice(MOTIVATIONS)
    text = "📅 *Еженедельный отчёт по накоплениям*\n\n" + format_progress(balance) + f"\n\n_{motivation}_"
    await context.bot.send_message(chat_id=MY_CHAT_ID, text=text, parse_mode="Markdown")


# =====================
# ХЕНДЛЕРЫ — КНИГИ
# =====================

async def books_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text("📚 *Книжный бот*\n\nКаждый понедельник в 09:00 — свежие новинки за месяц: 4 на русском и 4 мировые.\n1-го числа — спрошу тему месяца.\n\n/books — подборка прямо сейчас\n/recommend [тема] — лучшие книги по теме", parse_mode="Markdown")


async def books_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text("📚 Ищу свежие новинки в интернете, это займёт около минуты... ⏳")
    await send_weekly_books(context.bot, MY_CHAT_ID)


async def recommend_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    topic = " ".join(context.args) if context.args else None
    if not topic:
        await update.message.reply_text("Напиши тему: `/recommend финансы`", parse_mode="Markdown")
        return
    await update.message.reply_text(f"🔍 Ищу лучшие книги по теме: *{topic}*...", parse_mode="Markdown")
    await send_recommendations(context.bot, MY_CHAT_ID, topic)


async def books_handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    if context.user_data.get("waiting_topic"):
        topic = update.message.text.strip()
        (await asyncio.to_thread(save_monthly_topic, topic))
        context.user_data.pop("waiting_topic", None)
        await update.message.reply_text(f"✅ Тема месяца: *{topic}*\n\nИщу лучшие книги...", parse_mode="Markdown")
        await send_recommendations(context.bot, MY_CHAT_ID, topic)
    else:
        await update.message.reply_text("Используй /books для новинок или /recommend [тема] для рекомендаций.")


async def weekly_books_report(context: ContextTypes.DEFAULT_TYPE):
    await send_weekly_books(context.bot, MY_CHAT_ID)


async def monthly_books_question(context: ContextTypes.DEFAULT_TYPE):
    context.user_data["waiting_topic"] = True
    await context.bot.send_message(
        chat_id=MY_CHAT_ID,
        text="📚 *Книжный вопрос месяца*\n\nНа какую тему ты хотел бы почитать книгу в этом месяце?\n\nПросто напиши тему в ответ.",
        parse_mode="Markdown"
    )



# =====================
# ХЕНДЛЕРЫ — ЕЖЕНЕДЕЛЬНАЯ РЕФЛЕКСИЯ
# =====================

async def weekly_ask(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    context.user_data["weekly_answers"] = {}
    context.user_data["week"] = get_current_week()
    context.user_data["mode"] = "week"
    await update.message.reply_text(WEEKLY_QUESTIONS[0], parse_mode="Markdown")
    return WQ1

def _autosave_week(context):
    """Сохраняем недельный опрос после каждого ответа, чтобы прерванный /week не терялся."""
    week = context.user_data.get("week") or get_current_week()
    save_weekly_entry(week, context.user_data.get("weekly_answers", {}))


async def weekly_q1(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["weekly_answers"]["summary"] = update.message.text
    (await asyncio.to_thread(_autosave_week, context))
    await update.message.reply_text(WEEKLY_QUESTIONS[1])
    return WQ2

async def weekly_q2(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["weekly_answers"]["worries"] = update.message.text
    (await asyncio.to_thread(_autosave_week, context))
    await update.message.reply_text(WEEKLY_QUESTIONS[2])
    return WQ3

async def weekly_q3(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["weekly_answers"]["joys"] = update.message.text
    (await asyncio.to_thread(_autosave_week, context))
    await update.message.reply_text(WEEKLY_QUESTIONS[3])
    return WQ4

async def weekly_q4(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["weekly_answers"]["gratitude"] = update.message.text
    (await asyncio.to_thread(_autosave_week, context))
    await update.message.reply_text(WEEKLY_QUESTIONS[4])
    return WQ5

async def weekly_q5(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["weekly_answers"]["regrets"] = update.message.text
    (await asyncio.to_thread(_autosave_week, context))
    
    # Показываем прошлонедельный план если есть
    last_plan = (await asyncio.to_thread(get_last_week_plan))
    if last_plan:
        await update.message.reply_text(
            f"📋 *Твои планы на эту неделю были:*\n\n{last_plan}\n\n✅ Удалось выполнить? Напиши коротко.",
            parse_mode="Markdown"
        )
        return WQ6
    else:
        await update.message.reply_text(
            "🗓 *Какие планы ставишь на следующую неделю?*\n\nНапиши список целей.",
            parse_mode="Markdown"
        )
        return WQ7

async def weekly_q6(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["weekly_answers"]["plan_review"] = update.message.text
    (await asyncio.to_thread(_autosave_week, context))
    await update.message.reply_text(
        "🗓 *Какие планы ставишь на следующую неделю?*\n\nНапиши список целей.",
        parse_mode="Markdown"
    )
    return WQ7

async def weekly_q7(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["weekly_answers"]["plan"] = update.message.text
    week = context.user_data["week"]
    answers = context.user_data["weekly_answers"]
    (await asyncio.to_thread(save_weekly_entry, week, answers))
    await update.message.reply_text(
        f"✅ *Итоги недели сохранены!*\n\nГотовлю сводку за неделю... 🧠",
        parse_mode="Markdown"
    )
    # отдельный блок радостей недели: список по дням, без AI
    await update.message.reply_text(make_joy_block((await asyncio.to_thread(get_week_journal)), 7, "Радости недели"))
    summary = (await asyncio.to_thread(make_weekly_ai_summary, answers))
    if summary:
        await _send_long(update.message.reply_text, f"📊 *Твоя неделя — взгляд со стороны*\n\n{summary}")
    await update.message.reply_text("Хорошей следующей недели! 💪")
    return ConversationHandler.END

async def _end_silently(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Закрывает текущий диалог без сообщения: пользователь переключился на другой опрос."""
    return ConversationHandler.END


async def weekly_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Отменено.")
    return ConversationHandler.END

async def weekly_reminder(context: ContextTypes.DEFAULT_TYPE):
    """Воскресенье 22:00 — напоминание об итогах недели."""
    await context.bot.send_message(
        chat_id=MY_CHAT_ID,
        text="🗓 Время подвести итоги недели!\n\nНапиши /week чтобы начать.",
    )

async def monday_plan_reminder(context: ContextTypes.DEFAULT_TYPE):
    """Понедельник 08:00 — план на неделю."""
    plan = (await asyncio.to_thread(get_weekly_plan, get_current_week()))
    if plan:
        await context.bot.send_message(
            chat_id=MY_CHAT_ID,
            text=f"☀️ *Доброе утро! Планы на эту неделю:*\n\n{plan}",
            parse_mode="Markdown"
        )
    else:
        await context.bot.send_message(
            chat_id=MY_CHAT_ID,
            text="☀️ Доброе утро! Планов на эту неделю нет — заполни /week в воскресенье.",
        )

# =====================
# ЗАПУСК
# =====================

async def main():
    # Инициализируем базу данных
    (await asyncio.to_thread(init_db))

    # Бот саморефлексии
    reflection_app = Application.builder().token(BOT_TOKEN).build()
    conv_handler = ConversationHandler(
        # текст вне опроса продолжает рефлексию с места остановки (если бот перезапускался)
        entry_points=[CommandHandler("ask", ask),
                      MessageHandler(filters.TEXT & ~filters.COMMAND, resume_reflection)],
        states={
            Q1: [MessageHandler(filters.TEXT & ~filters.COMMAND, answer_q1)],
            Q_MOOD: [MessageHandler(filters.TEXT & ~filters.COMMAND, answer_mood)],
            Q2: [MessageHandler(filters.TEXT & ~filters.COMMAND, answer_q2)],
            Q_SELF: [MessageHandler(filters.TEXT & ~filters.COMMAND, answer_self)],
            Q_JOY: [MessageHandler(filters.TEXT & ~filters.COMMAND, answer_joy)],
            Q3: [MessageHandler(filters.TEXT & ~filters.COMMAND, answer_q3)],
            Q4: [MessageHandler(filters.TEXT & ~filters.COMMAND, answer_q4)],
            Q5: [MessageHandler(filters.TEXT & ~filters.COMMAND, answer_plan_review)],
        },
        # повторный /ask посреди опроса начинает заново (через fallbacks: allow_reentry включать нельзя,
        # иначе текстовая точка входа перехватывала бы каждый ответ)
        fallbacks=[CommandHandler("cancel", cancel), CommandHandler("ask", ask),
                   CommandHandler("week", _end_silently)],
        allow_reentry=False,
    )
    weekly_conv = ConversationHandler(
        entry_points=[CommandHandler("week", weekly_ask)],
        states={
            WQ1: [MessageHandler(filters.TEXT & ~filters.COMMAND, weekly_q1)],
            WQ2: [MessageHandler(filters.TEXT & ~filters.COMMAND, weekly_q2)],
            WQ3: [MessageHandler(filters.TEXT & ~filters.COMMAND, weekly_q3)],
            WQ4: [MessageHandler(filters.TEXT & ~filters.COMMAND, weekly_q4)],
            WQ5: [MessageHandler(filters.TEXT & ~filters.COMMAND, weekly_q5)],
            WQ6: [MessageHandler(filters.TEXT & ~filters.COMMAND, weekly_q6)],
            WQ7: [MessageHandler(filters.TEXT & ~filters.COMMAND, weekly_q7)],
        },
        fallbacks=[CommandHandler("cancel", weekly_cancel), CommandHandler("ask", _end_silently)],
        allow_reentry=True,
    )

    reflection_app.add_handler(CommandHandler("start", start_reflection))
    reflection_app.add_handler(conv_handler)
    # Недельный опрос в отдельной группе: /ask и /week видят оба диалога,
    # поэтому начало одного опроса тихо закрывает другой, и бот не зависает
    reflection_app.add_handler(weekly_conv, group=1)
    reflection_app.add_handler(CommandHandler("history", history))
    reflection_app.add_handler(CommandHandler("gratitude", gratitude_summary))
    reflection_app.add_handler(CommandHandler("plan", plan_command))
    reflection_app.add_handler(CommandHandler("portrait", portrait_command))
    reflection_app.job_queue.run_daily(evening_questions, time=dtime(hour=21, minute=0, tzinfo=TIMEZONE))
    reflection_app.job_queue.run_monthly(monthly_gratitude_report, when=dtime(hour=9, tzinfo=TIMEZONE), day=1)
    reflection_app.job_queue.run_monthly(monthly_portrait_report, when=dtime(hour=10, tzinfo=TIMEZONE), day=1)
    reflection_app.job_queue.run_daily(weekly_reminder, time=dtime(hour=22, minute=0, tzinfo=TIMEZONE), days=(0,))
    reflection_app.job_queue.run_daily(monday_plan_reminder, time=dtime(hour=8, minute=0, tzinfo=TIMEZONE), days=(1,))

    # Бот курсов
    rates_app = Application.builder().token(BYBIT_BOT_TOKEN).build()
    rates_app.add_handler(CommandHandler("start", bybit_start))
    rates_app.add_handler(CommandHandler("rates", rates_command))
    rates_app.add_handler(CommandHandler("review", review_command))
    rates_app.add_handler(CommandHandler("month", month_command))
    rates_app.add_handler(CommandHandler("halfyear", halfyear_command))
    rates_app.add_handler(CommandHandler("year", year_command))
    rates_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, convert_message))
    rates_app.job_queue.run_daily(morning_rates, time=dtime(hour=8, minute=0, tzinfo=TIMEZONE))
    # Ежедневный снимок рынка для истории сравнений (08:05)
    rates_app.job_queue.run_daily(daily_snapshot_job, time=dtime(hour=8, minute=5, tzinfo=TIMEZONE))
    # Недельный обзор — воскресенье 18:00
    rates_app.job_queue.run_daily(weekly_market_report, time=dtime(hour=18, minute=0, tzinfo=TIMEZONE), days=(0,))
    # Месячный обзор — 30-го числа 18:00 (run_monthly с day=30)
    rates_app.job_queue.run_monthly(monthly_market_report, when=dtime(hour=18, minute=0, tzinfo=TIMEZONE), day=30)
    # Полгода (15 июля) и год (31 декабря) — проверяем дату внутри, гоняем ежедневно 18:00
    rates_app.job_queue.run_daily(halfyear_market_report, time=dtime(hour=18, minute=30, tzinfo=TIMEZONE))
    rates_app.job_queue.run_daily(yearly_market_report, time=dtime(hour=18, minute=30, tzinfo=TIMEZONE))

    # Бот кино
    cinema_app = Application.builder().token(CINEMA_BOT_TOKEN).build()
    cinema_app.add_handler(CommandHandler("start", cinema_start))
    cinema_app.add_handler(CommandHandler("movies", movies_command))
    cinema_app.job_queue.run_daily(weekly_movies, time=dtime(hour=22, minute=0, tzinfo=TIMEZONE), days=(5,))
    cinema_app.job_queue.run_monthly(monthly_movies, when=dtime(hour=20, tzinfo=TIMEZONE), day=1)

    # Визовый бот
    visa_app = Application.builder().token(VISA_BOT_TOKEN).build()
    visa_conv = ConversationHandler(
        entry_points=[CommandHandler("set", set_visa)],
        states={
            ENTER_DATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, enter_date)],
            ENTER_EXPIRY: [MessageHandler(filters.TEXT & ~filters.COMMAND, enter_expiry)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )
    visa_app.add_handler(CommandHandler("start", visa_start))
    visa_app.add_handler(CommandHandler("vstatus", vstatus))
    visa_app.add_handler(visa_conv)
    visa_app.job_queue.run_daily(check_visa_reminders, time=dtime(hour=10, minute=0, tzinfo=TIMEZONE))

    # Todoist бот
    todoist_app = Application.builder().token(TODOIST_BOT_TOKEN).build()
    todoist_app.add_handler(CommandHandler("start", todoist_start))
    todoist_app.add_handler(CommandHandler("tasks", tasks_command))
    todoist_app.add_handler(CommandHandler("evening", evening_command))
    todoist_app.add_handler(CommandHandler("inbox", inbox_command))
    todoist_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, todoist_handle_message))
    # Бот Todoist теперь только напоминалка по времени — списки задач убраны
    todoist_app.job_queue.run_repeating(deadline_reminder, interval=1800, first=60)  # каждые 30 минут
    todoist_app.job_queue.run_daily(check_birthday_reminders, time=dtime(hour=9, minute=0, tzinfo=TIMEZONE))
    todoist_app.add_handler(CommandHandler("birthdays", birthdays_command))
    todoist_app.job_queue.run_daily(check_birthday_reminders, time=dtime(hour=9, minute=0, tzinfo=TIMEZONE))

    # Бот накоплений
    savings_app = Application.builder().token(SAVINGS_BOT_TOKEN).build()
    savings_app.add_handler(CommandHandler("start", savings_start))
    savings_app.add_handler(CommandHandler("balance", balance_command))
    savings_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, savings_handle_message))
    savings_app.job_queue.run_daily(weekly_savings_report, time=dtime(hour=20, minute=0, tzinfo=TIMEZONE), days=(0,))

    # Книжный бот
    books_app = Application.builder().token(BOOKS_BOT_TOKEN).build()
    books_app.add_handler(CommandHandler("start", books_start))
    books_app.add_handler(CommandHandler("books", books_command))
    books_app.add_handler(CommandHandler("recommend", recommend_command))
    books_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, books_handle_message))
    books_app.job_queue.run_daily(weekly_books_report, time=dtime(hour=9, minute=0, tzinfo=TIMEZONE), days=(1,))
    books_app.job_queue.run_monthly(monthly_books_question, when=dtime(hour=10, tzinfo=TIMEZONE), day=1)

    return [
        reflection_app, rates_app, cinema_app,
        visa_app, todoist_app, savings_app, books_app,
    ]


async def _run_standalone():
    """Автономный запуск bot.py отдельно (если не через main.py)."""
    apps = await main()
    async with apps[0], apps[1], apps[2], apps[3], apps[4], apps[5], apps[6]:
        for app in apps:
            await app.start()
        for app in apps:
            await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
        logger.info("Все боты запущены.")
        await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(_run_standalone())
