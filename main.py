"""
Главный файл запуска всех ботов.

Каждый модуль работает в своём потоке со своим циклом событий:
если один бот подвис на медленном запросе (Gemini, Мосбиржа, YouTube),
остальные продолжают отвечать. Если модуль не нашёлся или упал при запуске,
остальные всё равно работают.
"""
import asyncio
import importlib
import logging
import threading
import time

from telegram import Update

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("main")

# Чтобы добавить нового бота: допиши сюда (название, имя файла без .py)
MODULES = [
    ("core", "bot"),                # рефлексия, курсы, кино, виза, Todoist, накопления, книги
    ("podcast", "podcast_bot"),     # подкасты
    ("wishlist", "wishlist_bot"),   # вишлист
    ("portfolio", "portfolio_bot"), # портфель ИИС
]


async def run_module(name: str, module_name: str):
    module = importlib.import_module(module_name)
    apps = await module.main()
    started = 0
    for app in apps:
        try:
            await app.initialize()
            await app.start()
            await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
            started += 1
        except Exception as e:
            logger.error(f"[{name}] бот не запустился: {e}")
    logger.info(f"[{name}] запущено ботов: {started} из {len(apps)}")
    if started:
        await asyncio.Event().wait()   # работаем, пока жив процесс


def module_thread(name: str, module_name: str):
    try:
        asyncio.run(run_module(name, module_name))
    except Exception as e:
        logger.exception(f"Модуль '{name}' остановился: {e}")


def main():
    threads = []
    for name, module_name in MODULES:
        t = threading.Thread(target=module_thread, args=(name, module_name), name=name, daemon=True)
        t.start()
        threads.append(t)
    # главный поток просто ждёт; если упали все модули, выходим, и Railway перезапустит сервис
    while any(t.is_alive() for t in threads):
        time.sleep(30)
    logger.error("Все модули остановились. Выход.")


if __name__ == "__main__":
    main()
