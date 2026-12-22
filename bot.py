import io
import os
import json
import zipfile
import re
import logging
import requests
import random
from datetime import datetime, timedelta, time as dtime
import pytz
import asyncio
# Supabase через REST API

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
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
    "Дисциплина сегодня: свобода завтра. Ты молодец! 🔥",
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
    row = {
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
    }
    ok = sb_upsert("journal", row, on_conflict="date")
    # страховка: если новых колонок ещё нет в Supabase (не выполнен ALTER TABLE), сохраняем без них
    for missing in (("joy",),):
        if ok:
            break
        logger.warning(f"save_entry: не сохранилось, пробую без колонок {missing}")
        ok = sb_upsert("journal", {k: v for k, v in row.items() if k not in missing}, on_conflict="date")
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
        return head + "\n\nПока ни одной радости не записано."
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
        "Ты мудрый, проницательный и поддерживающий психолог-аналитик. "
        "Перед тобой ДВА слоя саморефлексии человека за месяц: "
        "ежедневные записи (что он замечал каждый день) и еженедельные итоги "
        "(как он подводил черту крупными мазками раз в неделю).\n\n"
        f"=== ЕЖЕДНЕВНЫЕ ЗАПИСИ ===\n{journal_text or '(нет)'}\n\n"
        f"=== ЕЖЕНЕДЕЛЬНЫЕ ИТОГИ ===\n{weekly_text or '(нет)'}\n\n"
        "Напиши Портрет месяца: глубокий, тёплый, но честный разбор. "
        "Учитывай ОБА слоя и обязательно сравнивай их между собой. Структура:\n\n"
        "🌅 *Каким был этот месяц*: 3-4 предложения: чем запомнился, на что ушла энергия, общее настроение.\n\n"
        "🏆 *Чем гордиться*: 3-4 конкретных достижения и роста из записей.\n\n"
        "🔁 *Паттерны*: 2-3 повторяющиеся темы, связи, закономерности (хорошие и тревожные): "
        "что поднимает настроение, от чего зависит продуктивность, что повторяется в тревогах.\n\n"
        "🌑 *Теневые паттерны*: самое важное. Сравни ежедневные записи с еженедельными итогами и найди РАСХОЖДЕНИЯ: "
        "о чём человек умалчивает в моменте, но прорывается в недельных итогах (или наоборот). "
        "Что он, возможно, не осознаёт про себя. Что копится незаметно. Темы, которые он обходит стороной. "
        "Будь деликатным, но честным: это ценнее всего.\n\n"
        "🌱 *Над чем подумать*: одно мягкое, но важное наблюдение или вопрос на следующий месяц.\n\n"
        "Пиши на ты, живым человеческим языком, без канцелярита. "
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
        "Ты внимательный и поддерживающий помощник по саморефлексии. "
        "Вот записи человека за прошедшую неделю.\n\n"
        f"Ежедневные записи:{daily_text or ' (нет)'}\n\n"
        f"Недельные итоги:\n{weekly_text}\n\n"
        "Сделай тёплую, но честную сводку недели (без воды, по делу):\n"
        "1. Чем человек может гордиться за неделю: 2-3 конкретных пункта из его записей.\n"
        "2. Какие повторяющиеся темы, настроения или паттерны заметны (и хорошие, и тревожные).\n"
        "3. Радости: что он себе подарил на этой неделе, что давало энергию и что стоит повторять чаще.\n"
        "4. Одно мягкое наблюдение или вопрос для размышления на следующую неделю.\n\n"
        "Обращайся к нему на ты, в мужском роде. Без приветствия и ни слова о себе "
        "(никаких уверена, рада, мне кажется). Сразу по делу, живым языком, 6-10 предложений. "
        "Без markdown-заголовков."
    )
    summary = _ask_claude(prompt, max_tokens=3000)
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

# Кошельки наличных: код (он же колонка в таблице savings), значок, название, цель
SAVINGS_WALLETS = [
    ("thb", "฿", "Баты", 20000),
    ("usd", "$", "Доллары", 5000),
    ("eur", "€", "Евро", 5000),
]
WALLET = {code: (sign, name, goal) for code, sign, name, goal in SAVINGS_WALLETS}
WALLET_GOAL_TITLE = {"thb": "ПО БАТАМ", "usd": "ПО ДОЛЛАРАМ", "eur": "ПО ЕВРО"}
# По каким словам и значкам узнаём валюту в сообщении
CURRENCY_ALIASES = [
    ("thb", ("฿", "thb", "baht", "бат")),
    ("usd", ("$", "usd", "долл", "доллар", "бакс", "dollar")),
    ("eur", ("€", "eur", "евро", "euro")),
]
# От сильной валюты к слабой: курс обмена показываем как "1 сильной = X слабой"
CURRENCY_STRENGTH = ["eur", "usd", "thb"]
_MONEY_RE = re.compile(r"(\d[\d\s]*(?:[.,]\d+)?)\s*(тыс\w*|к|k)?(?![a-zа-яё])", re.IGNORECASE)


class SavingsColumnsMissing(Exception):
    """В таблице savings ещё нет колонок thb, usd, eur."""


def detect_currency(text: str):
    t = text.lower()
    for code, words in CURRENCY_ALIASES:
        if any(w in t for w in words):
            return code
    return None


def parse_money(text: str):
    """'+20 000 бат' -> (20000.0, 'thb'). Валюта None, если не указана; сумма None, если числа нет."""
    m = _MONEY_RE.search(text)
    if not m:
        return None, None
    amount = float(re.sub(r"\s", "", m.group(1)).replace(",", "."))
    mult = (m.group(2) or "").lower()
    if mult in ("к", "k") or mult.startswith("тыс"):
        amount *= 1000
    return amount, detect_currency(text)


def fmt_money(x: float) -> str:
    s = f"{x:,.2f}".replace(",", " ").replace(".", ",")
    return s[:-3] if s.endswith(",00") else s


def load_wallets() -> dict:
    """Остатки по кошелькам. Если база не ответила, бросаем ошибку:
    нельзя принять сбой за ноль и потом перезаписать настоящие суммы."""
    resp = requests.get(f"{SUPABASE_URL}/rest/v1/savings", headers=sb_headers(),
                        params={"id": "eq.1"}, timeout=10)
    resp.raise_for_status()
    rows = resp.json()
    row = rows[0] if rows else {}
    if row and any(code not in row for code in WALLET):
        raise SavingsColumnsMissing()
    return {code: float(row.get(code) or 0) for code in WALLET}


def save_wallets(wallets: dict) -> bool:
    # balance (старый USDT) держим нулём: колонка осталась в таблице, но больше не используется
    return sb_upsert("savings", {"id": 1, "balance": 0, **{c: round(v, 2) for c, v in wallets.items()}})


def _bar(pct: float) -> str:
    filled = max(0, min(10, int(pct // 10)))
    return "█" * filled + "░" * (10 - filled)


def format_progress(wallets: dict) -> str:
    lines = ["💰 *Накопления*"]
    for code, sign, name, goal in SAVINGS_WALLETS:
        bal = wallets.get(code, 0)
        pct = bal / goal * 100
        left = max(0, goal - bal)
        lines += [
            "",
            f"{sign} *{name}*",
            f"`[{_bar(pct)}]` {min(100, int(pct))}%",
            f"{fmt_money(bal)} из {fmt_money(goal)} {sign}"
            + (f", осталось {fmt_money(left)}" if left else " ✅"),
        ]
    return "\n".join(lines)


def exchange_rate_text(from_code: str, given: float, to_code: str, got: float) -> str:
    strong, weak = sorted([(from_code, given), (to_code, got)], key=lambda p: CURRENCY_STRENGTH.index(p[0]))
    rate = weak[1] / strong[1]
    digits = 2 if weak[0] == "thb" else 3
    return f"1 {WALLET[strong[0]][0]} = {rate:.{digits}f}".replace(".", ",") + f" {WALLET[weak[0]][0]}"


def goals_crossed(old: dict, new: dict) -> list:
    return [c for c in WALLET if old[c] < WALLET[c][2] <= new[c]]


def goal_message(code: str, wallets: dict) -> str:
    sign = WALLET[code][0]
    return (f"🎉🏆 *ЦЕЛЬ {WALLET_GOAL_TITLE[code]} ДОСТИГНУТА!* 🏆🎉\n\n"
            f"Ты накопил `{fmt_money(wallets[code])} {sign}`!\n\n"
            "Это невероятно! Дисциплина и терпение работают. Ты заслужил это! 🚀💪")


def savings_change(code: str, amount: float):
    """Пополнение (amount > 0) или списание (amount < 0). Возвращает (старые, новые) остатки или текст ошибки."""
    wallets = load_wallets()
    old = dict(wallets)
    new_value = wallets[code] + amount
    if new_value < -0.005:
        sign, name, _ = WALLET[code]
        return f"❌ Столько нет: в кошельке {name} сейчас {fmt_money(wallets[code])} {sign}."
    wallets[code] = max(0.0, new_value)
    if not save_wallets(wallets):
        return "⚠️ Не сохранилось: нет связи с базой. Попробуй через минуту."
    return old, wallets


def savings_exchange(from_code: str, given: float, to_code: str, got: float):
    wallets = load_wallets()
    old = dict(wallets)
    if wallets[from_code] + 0.005 < given:
        sign, name, _ = WALLET[from_code]
        return f"❌ Столько нет: в кошельке {name} сейчас {fmt_money(wallets[from_code])} {sign}."
    wallets[from_code] = max(0.0, wallets[from_code] - given)
    wallets[to_code] += got
    if not save_wallets(wallets):
        return "⚠️ Не сохранилось: нет связи с базой. Попробуй через минуту."
    return old, wallets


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


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"


def _gemini_headers() -> dict:
    # ключ передаём заголовком, а не в адресе: адрес целиком попадает в логи при ошибке связи
    return {"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY}


# Чем может закончиться законченная мысль. Если текст оборван на букве, запятой или двоеточии,
# значит Gemini не дописал ответ
_UNFINISHED_TAIL = set(",:;-—–(«")


def _looks_finished(text: str) -> bool:
    t = (text or "").rstrip()
    if not t:
        return False
    last = t[-1]
    return not (last.isalnum() or last in _UNFINISHED_TAIL)


def _trim_to_sentence(text: str) -> str:
    """Обрезает текст до последнего законченного предложения (или строки, которая кончается точкой/смайлом)."""
    t = (text or "").rstrip()
    best = -1
    for i, ch in enumerate(t):
        nxt = t[i + 1] if i + 1 < len(t) else " "
        if ch in ".!?…" and (nxt.isspace() or nxt in '")»*_'):
            best = i
        elif ch == "\n" and i > 0 and _looks_finished(t[:i]):
            best = i - 1
    if best < 0:
        return ""
    out = t[:best + 1]
    while len(out) < len(t) and t[len(out)] in '")»*_':   # закрывающие кавычки и разметка
        out += t[len(out)]
    return out.rstrip()


def _clean_ai_text(text: str) -> str:
    """Без приветствия в начале, без длинных тире и кавычек-ёлочек."""
    t = (text or "").strip()
    t = re.sub(r"^(Привет|Здравствуй|Добрый (день|вечер))[^.!?\n]{0,40}[!.]\s*", "", t)
    t = t.replace(" — ", ", ").replace(" – ", ", ").replace("—", "-").replace("–", "-")
    t = t.replace("«", '"').replace("»", '"')
    return t[:1].upper() + t[1:] if t else t


def _ask_claude(prompt: str, max_tokens: int = 2000, prose: bool = True) -> str:
    """Запрос к Gemini (имя оставлено прежним для совместимости).
    Бот сам проверяет, что ответ дописан до конца: если оборван, спрашивает ещё раз с запасом.
    Обрывок никогда не отправляется: в крайнем случае текст обрезается до последнего законченного предложения.
    prose=False: ответ в виде списка или JSON, проверяем только сигнал Gemini о конце ответа."""
    if not GEMINI_API_KEY:
        return ""
    if prose:
        prompt += "\n\nНе используй длинные тире и кавычки-ёлочки. Не начинай с приветствия."
    limit = max_tokens
    longest = ""
    for attempt in range(3):
        try:
            resp = requests.post(
                GEMINI_URL,
                headers=_gemini_headers(),
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "maxOutputTokens": limit,
                        "temperature": 0.7,
                        "thinkingConfig": {"thinkingBudget": 0},
                    },
                },
                timeout=40,
            )
            data = resp.json()
            cand = (data.get("candidates") or [{}])[0]
            # ответ может прийти несколькими кусками: склеиваем все, кроме размышлений модели
            parts = cand.get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            reason = cand.get("finishReason", "")
            if text and reason == "STOP" and (not prose or _looks_finished(text)):
                return _clean_ai_text(text) if prose else text
            logger.warning(f"Gemini: ответ не дописан (попытка {attempt + 1}, finishReason={reason or '-'}, "
                           f"символов {len(text)}): {text[-80:]!r}" if text else
                           f"Gemini empty (attempt {attempt + 1}): {str(data)[:300]}")
            if len(text) > len(longest):
                longest = text
            if reason == "MAX_TOKENS":
                limit *= 2     # не хватило места: даём вдвое больше
        except Exception as e:
            logger.error(f"Gemini error (attempt {attempt + 1}): {e}")
    if not longest:
        return ""
    if not prose:
        # список или JSON: отбрасываем последнюю, возможно оборванную строку
        return longest.rsplit("\n", 1)[0] if "\n" in longest else ""
    trimmed = _trim_to_sentence(longest)
    # если от ответа осталось меньше половины, это уже не ответ, а огрызок: лучше промолчать
    if len(trimmed) < len(longest) * 0.5:
        logger.error("Gemini: ответ так и не дописан, отправлять нечего")
        return ""
    logger.warning("Gemini: ответ обрезан до последнего законченного предложения")
    return _clean_ai_text(trimmed)


def _ask_gemini_grounded(prompt: str, max_tokens: int = 12000) -> str:
    """Gemini с поиском Google: видит свежие данные из интернета (то, чего нет в его памяти)."""
    if not GEMINI_API_KEY:
        return ""
    limit = max_tokens
    for attempt in range(2):
        try:
            resp = requests.post(
                GEMINI_URL,
                headers=_gemini_headers(),
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "tools": [{"google_search": {}}],
                    # размышления Gemini тратят тот же лимит, что и ответ: ограничиваем их,
                    # иначе список книг обрезается на середине
                    "generationConfig": {"maxOutputTokens": limit, "temperature": 0.3,
                                         "thinkingConfig": {"thinkingBudget": 2048}},
                },
                timeout=90,
            )
            data = resp.json()
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                if candidates[0].get("finishReason") == "MAX_TOKENS" and attempt == 0:
                    logger.warning("Gemini grounded: ответ обрезан по лимиту, спрашиваю ещё раз с запасом")
                    limit *= 2
                    continue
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
                "author": ", ".join(info.get("authors", [])) or "-",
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
    raw = _ask_claude(prompt, max_tokens=4000, prose=False)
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
            "author": str(it.get("author") or "").strip() or "-",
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
            "author": author or "-",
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
    author = book.get("author", "") if book.get("author") not in ("—", "-") else ""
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
    raw = _ask_claude(prompt, max_tokens=1200, prose=False)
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

    lines = [f"{icon} *{num}. {book.get('title', '-')}*", f"✍️ {book.get('author', '-')}"]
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
        text=f"📚 *Свежие книжные новинки: {now}*\nВышли за последний месяц",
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
                "Ты остроумный финансовый обозреватель в духе телеграм-каналов про рынки. "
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
                "Ты остроумный финансовый обозреватель. Текущие данные рынков:\n\n"
                + "\n".join(changes) +
                f"\n\nНапиши живой комментарий (4-5 предложений): что дорого, что дёшево, на что смотреть. "
                f"Данных за {period_label} назад пока нет, динамика появится позже. "
                "Опирайся ТОЛЬКО на эти цифры, не выдумывай новости. Без markdown-заголовков."
            )
        comment = _ask_claude(prompt, max_tokens=900)
        if comment:
            comment = (comment.replace(" — ", ": ").replace("—", "-")
                       .replace("«", '"').replace("»", '"'))
            footer = "" if has_dynamics else f"\n\n_📸 Нет данных за {period_label} назад: динамика появится, когда накопится история._"
            return f"{table}\n\n💬 {comment}{footer}"

    if not has_dynamics:
        table += f"\n\n_📸 Нет данных за {period_label} назад: динамика появится, когда накопится история._"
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
        actors = ", ".join(a["name"] for a in cast) if cast else "-"
        genres = ", ".join(g["name"] for g in detail.get("genres", [])[:3]) or "-"
        overview = detail.get("overview", "")
        if len(overview) > 150:
            overview = overview[:150] + "..."
        return {"genres": genres, "actors": actors, "overview": overview, "imdb_id": detail.get("imdb_id", "")}
    except Exception as e:
        logger.error(f"TMDB details error: {e}")
        return {"genres": "-", "actors": "-", "overview": "-", "imdb_id": ""}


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
    title = movie.get("title", "-")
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
# ДНЕВНИК В OBSIDIAN
# =====================

OBSIDIAN_ROOT = "03 Личное развитие/Дневник"   # дни по годам и месяцам
OBSIDIAN_WEEKS = "09 Недели и месяцы"          # итоги недель
MONTHS_NOM = ["", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль",
              "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
MONTHS_GEN = ["", "января", "февраля", "марта", "апреля", "мая", "июня", "июля",
              "августа", "сентября", "октября", "ноября", "декабря"]
WEEKDAYS_FULL = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
DAY_SECTIONS = [
    ("day_text", "🌙 День"), ("mood", "💭 Самочувствие"), ("gratitude", "🙏 Благодарность"),
    ("self_gratitude", "🏆 Гордость"), ("joy", "🎁 Радость"), ("lesson", "📖 Урок"),
    ("plan", "🗓 План на завтра"), ("joy_plan", "🎁 Радость на завтра"),
    ("plan_review", "✅ Как прошёл вчерашний план"),
]
WEEK_SECTIONS = [
    ("summary", "📅 Как прошла неделя"), ("worries", "😟 Что беспокоило"), ("joys", "😊 Чему радовался"),
    ("gratitude", "🙏 Благодарность"), ("regrets", "😔 О чём жалею"),
    ("plan_review", "✅ Как прошёл план прошлой недели"), ("plan", "🗓 План на неделю"),
]


def week_key_for(day: datetime) -> str:
    """Тот же номер недели, что у /week: воскресенье относится к наступающей неделе."""
    if day.weekday() == 6:
        day = day + timedelta(days=1)
    return day.strftime("%Y-W%W")


def _obsidian_day_note(row: dict, prev_date: str | None, next_date: str | None) -> str:
    d = datetime.strptime(row["date"], "%Y-%m-%d")
    week = week_key_for(d)
    lines = ["---", f"date: {row['date']}", "type: дневник", f"week: {week}", "tags: [дневник]", "---", "",
             f"# {d.day} {MONTHS_GEN[d.month]} {d.year}, {WEEKDAYS_FULL[d.weekday()]}", ""]
    for field, title in DAY_SECTIONS:
        text = (row.get(field) or "").strip()
        if text:
            lines += [f"## {title}", text, ""]
    nav = ([f"← [[{prev_date}]]"] if prev_date else []) + [f"[[{week}]]"] + ([f"[[{next_date}]] →"] if next_date else [])
    lines += ["---", " · ".join(nav), ""]
    return "\n".join(lines)


def _obsidian_week_note(key: str, row: dict | None, days: list) -> str:
    lines = ["---", f"week: {key}", "type: неделя", "tags: [дневник, неделя]", "---", "", f"# Неделя {key}", ""]
    if row and row.get("saved_at"):
        lines += [f"Ответы на /week записаны {row['saved_at']}", ""]
    for field, title in WEEK_SECTIONS:
        text = ((row or {}).get(field) or "").strip()
        if text:
            lines += [f"## {title}", text, ""]
    if days:
        lines += ["## 📆 Дни недели"]
        for day in days:
            d = datetime.strptime(day, "%Y-%m-%d")
            lines.append(f"- [[{day}]] {WEEKDAYS_FULL[d.weekday()]}")
        lines.append("")
    return "\n".join(lines)


def build_obsidian_zip(month: str | None = None) -> tuple[bytes, int, int]:
    """Архив заметок для Obsidian: вся история или один месяц (YYYY-MM). Возвращает (zip, дней, недель)."""
    rows = [r for r in sb_get("journal", {"order": "date.asc"})
            if any((r.get(f) or "").strip() for f, _ in DAY_SECTIONS)]
    weeks = {r["week"]: r for r in sb_get("weekly_journal", {"order": "week.asc"}) if r.get("week")}
    all_dates = [r["date"] for r in rows]
    chosen = [r for r in rows if month is None or r["date"].startswith(month)]

    days_by_week = {}
    for date in all_dates:
        days_by_week.setdefault(week_key_for(datetime.strptime(date, "%Y-%m-%d")), []).append(date)
    if month is None:
        week_keys = set(days_by_week) | set(weeks)
    else:
        week_keys = {week_key_for(datetime.strptime(r["date"], "%Y-%m-%d")) for r in chosen}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in chosen:
            i = all_dates.index(r["date"])
            prev_d = all_dates[i - 1] if i > 0 else None
            next_d = all_dates[i + 1] if i + 1 < len(all_dates) else None
            d = datetime.strptime(r["date"], "%Y-%m-%d")
            path = f"{OBSIDIAN_ROOT}/{d.year}/{d.strftime('%Y-%m')} {MONTHS_NOM[d.month]}/{r['date']}.md"
            z.writestr(path, _obsidian_day_note(r, prev_d, next_d))
        for key in sorted(week_keys):
            z.writestr(f"{OBSIDIAN_WEEKS}/{key}.md",
                       _obsidian_week_note(key, weeks.get(key), days_by_week.get(key, [])))
    return buf.getvalue(), len(chosen), len(week_keys)


OBSIDIAN_HOWTO = ("Распакуй архив в папку Obsidian Vault и согласись заменить файлы: "
                  "дни лягут в 03 Личное развитие/Дневник, итоги недель в 09 Недели и месяцы.")


async def obsidian_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Весь дневник архивом для Obsidian."""
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text("🗂 Собираю дневник для Obsidian…")
    try:
        data, n_days, n_weeks = await asyncio.to_thread(build_obsidian_zip)
    except Exception as e:
        logger.error(f"obsidian export: {e}")
        await update.message.reply_text("⚠️ Не получилось собрать архив: нет связи с базой. Попробуй через минуту.")
        return
    if not n_days:
        await update.message.reply_text("В дневнике пока нет записей.")
        return
    await update.message.reply_document(
        document=data, filename=f"Дневник {datetime.now(TIMEZONE).strftime('%Y-%m-%d')}.zip",
        caption=f"🗂 Весь дневник: {n_days} дней, {n_weeks} недель.\n\n{OBSIDIAN_HOWTO}")


async def obsidian_monthly_job(context: ContextTypes.DEFAULT_TYPE):
    """1-го числа: дневник за прошлый месяц архивом для Obsidian."""
    last_month = (datetime.now(TIMEZONE).replace(day=1) - timedelta(days=1))
    try:
        data, n_days, n_weeks = await asyncio.to_thread(build_obsidian_zip, last_month.strftime("%Y-%m"))
    except Exception as e:
        logger.error(f"obsidian monthly: {e}")
        return
    if not n_days:
        return
    await context.bot.send_document(
        chat_id=MY_CHAT_ID, document=data,
        filename=f"Дневник {last_month.strftime('%Y-%m')} {MONTHS_NOM[last_month.month]}.zip",
        caption=f"🗂 Дневник за {MONTHS_NOM[last_month.month].lower()}: {n_days} дней.\n\n{OBSIDIAN_HOWTO}")


# =====================
# ХЕНДЛЕРЫ — РЕФЛЕКСИЯ
# =====================

async def start_reflection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text(
        "Привет! Я твой бот для рефлексии 🌙\n\n"
        "/ask: начать рефлексию\n"
        "/plan: план на сегодня\n"
        "/history: последние 7 записей\n"
        "/gratitude: сводка благодарностей\n"
        "/portrait: портрет месяца 🖼\n"
        "/obsidian: весь дневник архивом для Obsidian 🗂"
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
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))
    await update.message.reply_text(QUESTIONS[5])
    return Q3


async def answer_q3(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["answers"]["lesson"] = update.message.text
    (await asyncio.to_thread(save_entry, context.user_data["date"], context.user_data["answers"]))
    await update.message.reply_text(QUESTIONS[6])
    return Q4


async def answer_q4(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # date и answers могли потеряться при перезапуске бота: подстрахуемся
    context.user_data.setdefault("date", datetime.now(TIMEZONE).strftime("%Y-%m-%d"))
    context.user_data.setdefault("answers", {})
    context.user_data["answers"]["plan"] = update.message.text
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
            "⚠️ Не удалось сохранить запись: проблема со связью. "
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
            "Если выполнил, искренне порадуйся за конкретные дела. "
            "Если не всё или ничего, поддержи без осуждения, помоги увидеть, что мешало, мягко настрой на завтра. "
            "Тёплый живой тон, на ты, без шаблонов и нравоучений. Без markdown-заголовков.",
            max_tokens=400,))

    if reaction:
        await update.message.reply_text(f"💬 {reaction}")
    if ok:
        await update.message.reply_text(f"✅ Всё записано. Хорошего вечера!\n\nЗапись за {date_str} сохранена.")
    else:
        await update.message.reply_text(
            "⚠️ Не удалось сохранить запись: проблема со связью. "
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
        text += f"🌙 {row.get('day_text') or '-'}\n"
        text += f"💭 {row.get('mood') or '-'}\n"
        text += f"🙏 {row.get('gratitude') or '-'}\n"
        text += f"🏆 {row.get('self_gratitude') or '-'}\n"
        text += f"📖 {row.get('lesson') or '-'}\n"
        text += f"🗓 {row.get('plan') or '-'}\n"
        text += "─────────────\n"
    await _send_long(update.message.reply_text, text)


async def plan_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    date_str, plan = (await asyncio.to_thread(get_yesterday_plan))
    if plan:
        await update.message.reply_text(f"📋 *План на сегодня:*\n\n{plan}", parse_mode="Markdown")
    else:
        await update.message.reply_text("Плана нет: вчера не было записи.")


async def gratitude_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    entries = (await asyncio.to_thread(get_monthly_gratitude))
    _, month_name = _gratitude_target_month()
    await update.message.reply_text((await asyncio.to_thread(make_gratitude_summary, entries, month_name)), parse_mode="Markdown")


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
        await _send_long(update.message.reply_text, f"🖼 *Портрет месяца: {month_name}*\n\n{portrait}")
    else:
        await update.message.reply_text("За этот месяц пока мало записей для портрета. Веди дневник, и в конце месяца получишь разбор.")


async def monthly_portrait_report(context: ContextTypes.DEFAULT_TYPE):
    """1-го числа — портрет ПРОШЕДШЕГО месяца."""
    last_month = (datetime.now(TIMEZONE).replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    portrait = (await asyncio.to_thread(make_month_portrait, last_month))
    if portrait:
        month_name = (datetime.now(TIMEZONE).replace(day=1) - timedelta(days=1)).strftime("%B %Y")
        async def _send(text, parse_mode=None):
            await context.bot.send_message(chat_id=MY_CHAT_ID, text=text, parse_mode=parse_mode)
        await _send_long(_send, f"🖼 *Портрет месяца: {month_name}*\n\n{portrait}")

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
            await update.message.reply_text("❌ Не удалось получить курсы: источники данных недоступны. Попробуй позже.")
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
    # запускается в последний день каждого месяца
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
    await update.message.reply_text("Привет! Я слежу за новинками кино 🎬\n\n/movies: получить подборку прямо сейчас")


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
    text = "🇹🇭 *Визовый будильник*\n\n/set: задать визу\n/vstatus: статус визы\n"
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
        emoji, status_text = "🔴", f"осталось *{left} дн.*, срочно!"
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
# ХЕНДЛЕРЫ — НАКОПЛЕНИЯ
# =====================

SAVINGS_HELP = (
    "Пополнение: `+100 евро`\n"
    "Списание: `-50 $`\n"
    "Обмен: `обмен 300 $ в 10050 бат`\n"
    "Если валюту не напишешь, спрошу кнопками."
)
SAVINGS_DB_ERROR = "⚠️ Не получилось прочитать накопления из базы. Попробуй через минуту."
SAVINGS_SQL_HINT = ("⚠️ В базе ещё нет кошельков. Выполни в Supabase (SQL Editor) команду:\n\n"
                    "`ALTER TABLE savings ADD COLUMN IF NOT EXISTS thb numeric DEFAULT 0, "
                    "ADD COLUMN IF NOT EXISTS usd numeric DEFAULT 0, ADD COLUMN IF NOT EXISTS eur numeric DEFAULT 0;`")


async def _load_wallets_or_error():
    """(остатки, None) или (None, текст ошибки)."""
    try:
        return await asyncio.to_thread(load_wallets), None
    except SavingsColumnsMissing:
        return None, SAVINGS_SQL_HINT
    except Exception as e:
        logger.error(f"savings load: {e}")
        return None, SAVINGS_DB_ERROR


async def _run_savings_op(func, *args):
    """Пополнение, списание или обмен с понятными ошибками вместо падения."""
    try:
        return await asyncio.to_thread(func, *args)
    except SavingsColumnsMissing:
        return SAVINGS_SQL_HINT
    except Exception as e:
        logger.error(f"savings op: {e}")
        return SAVINGS_DB_ERROR


async def _savings_change_text(amount: float, code: str) -> str:
    result = await _run_savings_op(savings_change, code, amount)
    if isinstance(result, str):
        return result
    old, wallets = result
    crossed = goals_crossed(old, wallets)
    if crossed:
        return "\n\n".join(goal_message(c, wallets) for c in crossed) + "\n\n" + format_progress(wallets)
    sign = WALLET[code][0]
    action, emoji = ("Пополнено", "✅") if amount > 0 else ("Списано", "📤")
    return (f"{emoji} {action} `{fmt_money(abs(amount))} {sign}`\n\n" + format_progress(wallets)
            + f"\n\n_{random.choice(MOTIVATIONS)}_")


def _currency_keyboard(amount: float) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(f"{sign} {name}", callback_data=f"sav|{amount!r}|{code}")
        for code, sign, name, _ in SAVINGS_WALLETS
    ]])


async def savings_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    wallets, err = await _load_wallets_or_error()
    text = "💰 *Трекер накоплений*\n\nКоманды:\n/balance: текущие остатки\n\n" + SAVINGS_HELP + "\n\n"
    text += err or format_progress(wallets)
    await update.message.reply_text(text, parse_mode="Markdown")


async def balance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    wallets, err = await _load_wallets_or_error()
    await update.message.reply_text(err or format_progress(wallets), parse_mode="Markdown")


async def _savings_exchange_message(update: Update, text: str):
    rest = re.sub(r"^\S+\s*", "", text, count=1)          # убираем слово "обмен"
    parts = re.split(r"\s+(?:в|на)\s+|\s*(?:→|->|=>)\s*", rest, flags=re.IGNORECASE)
    parsed = [parse_money(p) for p in parts] if len(parts) == 2 else []
    if (len(parsed) != 2 or any(a is None or a <= 0 or c is None for a, c in parsed)
            or parsed[0][1] == parsed[1][1]):
        await update.message.reply_text(
            "Не понял обмен. Напиши, сколько отдал и сколько получил:\n`обмен 300 $ в 10050 бат`",
            parse_mode="Markdown")
        return
    (given, from_code), (got, to_code) = parsed
    result = await _run_savings_op(savings_exchange, from_code, given, to_code, got)
    if isinstance(result, str):
        await update.message.reply_text(result, parse_mode="Markdown")
        return
    old, wallets = result
    fs, ts = WALLET[from_code][0], WALLET[to_code][0]
    msg = (f"🔄 *Обмен*: отдал `{fmt_money(given)} {fs}`, получил `{fmt_money(got)} {ts}`\n"
           f"Курс: {exchange_rate_text(from_code, given, to_code, got)}\n\n" + format_progress(wallets))
    crossed = goals_crossed(old, wallets)
    if crossed:
        msg = "\n\n".join(goal_message(c, wallets) for c in crossed) + "\n\n" + msg
    await update.message.reply_text(msg, parse_mode="Markdown")


async def savings_handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    text = update.message.text.strip()
    if text.lower().startswith(("обмен", "поменял", "меняю")):
        await _savings_exchange_message(update, text)
        return
    if not (text.startswith("+") or text.startswith("-")):
        await update.message.reply_text(SAVINGS_HELP, parse_mode="Markdown")
        return
    amount, code = parse_money(text[1:])
    if amount is None or amount <= 0:
        await update.message.reply_text("❌ Неверный формат.\n\n" + SAVINGS_HELP, parse_mode="Markdown")
        return
    if text.startswith("-"):
        amount = -amount
    if code is None:
        await update.message.reply_text(
            f"В какой валюте `{'+' if amount > 0 else '-'}{fmt_money(abs(amount))}`?",
            parse_mode="Markdown", reply_markup=_currency_keyboard(amount))
        return
    await update.message.reply_text(await _savings_change_text(amount, code), parse_mode="Markdown")


async def savings_currency_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Нажата кнопка валюты после "+100" без валюты."""
    query = update.callback_query
    await query.answer()
    if update.effective_chat.id != MY_CHAT_ID:
        return
    try:
        _, amount, code = query.data.split("|")
        amount = float(amount)
        if code not in WALLET:
            raise ValueError(code)
    except ValueError:
        await query.edit_message_text("❌ Кнопка устарела. Напиши сумму ещё раз.")
        return
    # сразу убираем кнопки, чтобы повторное нажатие не записало сумму дважды:
    # у второго нажатия убрать уже нечего, Telegram вернёт ошибку, и мы ничего не записываем
    try:
        await query.edit_message_reply_markup(reply_markup=None)
    except BadRequest:
        return
    await query.edit_message_text(await _savings_change_text(amount, code), parse_mode="Markdown")


async def weekly_savings_report(context: ContextTypes.DEFAULT_TYPE):
    wallets, err = await _load_wallets_or_error()
    if err:
        logger.error("weekly savings report: не удалось прочитать накопления")
        return
    motivation = random.choice(MOTIVATIONS)
    text = "📅 *Еженедельный отчёт по накоплениям*\n\n" + format_progress(wallets) + f"\n\n_{motivation}_"
    await context.bot.send_message(chat_id=MY_CHAT_ID, text=text, parse_mode="Markdown")


# =====================
# ХЕНДЛЕРЫ — КНИГИ
# =====================

async def books_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != MY_CHAT_ID:
        return
    await update.message.reply_text("📚 *Книжный бот*\n\nКаждый понедельник в 09:00: свежие новинки за месяц, 4 на русском и 4 мировые.\n1-го числа спрошу тему месяца.\n\n/books: подборка прямо сейчас\n/recommend [тема]: лучшие книги по теме", parse_mode="Markdown")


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
        await _send_long(update.message.reply_text, f"📊 *Твоя неделя: взгляд со стороны*\n\n{summary}")
    else:
        await update.message.reply_text("🧠 Разбор недели не собрался: ИИ не ответил до конца. Твои ответы сохранены.")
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
            text="☀️ Доброе утро! Планов на эту неделю нет: заполни /week в воскресенье.",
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
    reflection_app.add_handler(CommandHandler("obsidian", obsidian_command))
    reflection_app.job_queue.run_daily(evening_questions, time=dtime(hour=21, minute=0, tzinfo=TIMEZONE))
    reflection_app.job_queue.run_monthly(monthly_gratitude_report, when=dtime(hour=9, tzinfo=TIMEZONE), day=1)
    reflection_app.job_queue.run_monthly(monthly_portrait_report, when=dtime(hour=10, tzinfo=TIMEZONE), day=1)
    reflection_app.job_queue.run_monthly(obsidian_monthly_job, when=dtime(hour=10, minute=30, tzinfo=TIMEZONE), day=1)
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
    # Месячный обзор: последний день месяца в 18:00 (day=-1; с day=30 февраль пропускался)
    rates_app.job_queue.run_monthly(monthly_market_report, when=dtime(hour=18, minute=0, tzinfo=TIMEZONE), day=-1)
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

    # Бот накоплений
    savings_app = Application.builder().token(SAVINGS_BOT_TOKEN).build()
    savings_app.add_handler(CommandHandler("start", savings_start))
    savings_app.add_handler(CommandHandler("balance", balance_command))
    savings_app.add_handler(CallbackQueryHandler(savings_currency_chosen, pattern=r"^sav\|"))
    savings_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, savings_handle_message))
    savings_app.job_queue.run_daily(weekly_savings_report, time=dtime(hour=20, minute=0, tzinfo=TIMEZONE), days=(0,))

    # Книжный бот
    books_app = Application.builder().token(BOOKS_BOT_TOKEN).build()
    books_app.add_handler(CommandHandler("start", books_start))
    books_app.add_handler(CommandHandler("books", books_command))
    books_app.add_handler(CommandHandler("recommend", recommend_command))
    books_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, books_handle_message))
    books_app.job_queue.run_daily(weekly_books_report, time=dtime(hour=9, minute=0, tzinfo=TIMEZONE), days=(1,))
    books_app.job_queue.run_monthly(monthly_books_question, when=dtime(hour=10, tzinfo=TIMEZONE), day=1,
                                     chat_id=MY_CHAT_ID, user_id=MY_CHAT_ID)  # без user_id вопрос падал

    return [
        reflection_app, rates_app, cinema_app,
        visa_app, savings_app, books_app,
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
