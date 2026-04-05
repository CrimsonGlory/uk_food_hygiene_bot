"""Command handlers."""

from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Send me a Google Maps link to a UK restaurant or takeaway.\n\n"
        "I’ll look up the official food hygiene rating from offline data "
        "(Food Standards Agency open data).\n\n"
        "Use /help for tips."
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Tips:\n"
        "• Works best when the link includes the place name or address/postcode.\n"
        "• Short goo.gl / maps.app.goo.gl links are expanded once to read the final URL.\n"
        "• Hygiene data is stored locally; refresh it periodically with the update script.\n\n"
        "If the match is uncertain, I’ll show a few options to pick from."
    )
