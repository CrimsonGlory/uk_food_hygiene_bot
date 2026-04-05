"""Application entrypoint for the Telegram bot."""

from __future__ import annotations

import logging
import sys

from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from bot.config import DATABASE_PATH, TELEGRAM_BOT_TOKEN
from bot.handlers.commands import cmd_help, cmd_start
from bot.handlers.messages import on_callback, on_text_message

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)


async def _post_init_check(application: Application) -> None:
    if not DATABASE_PATH.exists():
        log.warning(
            "Database not found at %s. Run: python -m scripts.update_fhrs_data",
            DATABASE_PATH,
        )


def build_application() -> Application:
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")

    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(_post_init_check)
        .build()
    )
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CallbackQueryHandler(on_callback, pattern=r"^pick:\d+$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text_message))
    return app


def main() -> None:
    try:
        application = build_application()
    except RuntimeError as e:
        log.error("%s", e)
        sys.exit(1)

    application.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
