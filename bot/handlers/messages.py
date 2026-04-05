"""Text messages and disambiguation callbacks."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Iterable

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from bot.maps.parse import merge_free_text, parse_maps_url
from bot.maps.resolve import resolve_maps_url_async
from bot.match.service import Confidence, Establishment, MatchResult, MatchService, ScoredEstablishment

log = logging.getLogger(__name__)

URL_RE = re.compile(r"(https?://[^\s<>\")]+)", re.IGNORECASE)


def _match_service(context: ContextTypes.DEFAULT_TYPE) -> MatchService:
    if "match_service" not in context.bot_data:
        context.bot_data["match_service"] = MatchService()
    return context.bot_data["match_service"]


def _extract_maps_url(text: str) -> str | None:
    for m in URL_RE.finditer(text):
        u = m.group(1).rstrip(").,]}\"'")
        low = u.lower()
        if any(
            part in low
            for part in (
                "google.com/maps",
                "maps.google.",
                "goo.gl",
                "maps.app.goo.gl",
                "g.co/",
            )
        ):
            return u
    return None


def _strip_url(text: str, url: str) -> str:
    return text.replace(url, " ").strip()


def _format_establishment_html(est: Establishment) -> str:
    addr = est.full_address()
    scheme = est.scheme_type or "Unknown scheme"
    rating = est.rating_value or "Unknown"
    pending = ""
    if (est.new_rating_pending or "").lower() == "true":
        pending = "\n<i>Note: new rating pending publication.</i>"
    lines = [
        f"<b>{_escape_html(est.business_name)}</b>",
        f"{_escape_html(addr)}",
        "",
        f"Hygiene rating: <b>{_escape_html(str(rating))}</b> ({_escape_html(scheme)})",
    ]
    if est.rating_date:
        lines.append(f"Inspection: {_escape_html(est.rating_date)}")
    if est.local_authority_name:
        lines.append(f"Local authority: {_escape_html(est.local_authority_name)}")
    lines.append(f"FHRS ID: <code>{est.fhrs_id}</code>")
    if pending:
        lines.append(pending)
    return "\n".join(lines).strip()


def _escape_html(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _format_scored_header(conf: Confidence, scored: ScoredEstablishment, source: str) -> str:
    conf_label = {
        Confidence.HIGH: "High confidence match",
        Confidence.MEDIUM: "Possible match (please confirm)",
        Confidence.LOW: "Low confidence — please pick the right place",
    }[conf]
    return (
        f"<i>{_escape_html(conf_label)}</i>\n"
        f"<i>Score: {scored.score:.1f} · source: {_escape_html(source)}</i>\n\n"
    )


def _options_keyboard(items: Iterable[Establishment]) -> InlineKeyboardMarkup:
    rows = []
    for est in items:
        label = est.business_name[:60]
        if len(est.business_name) > 60:
            label += "…"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"pick:{est.fhrs_id}")])
    return InlineKeyboardMarkup(rows)


async def on_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if not msg or not msg.text:
        return

    url = _extract_maps_url(msg.text)
    if not url:
        await msg.reply_text(
            "Please send a Google Maps link (google.com/maps, maps.app.goo.gl, etc.)."
        )
        return

    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(20.0),
            headers={"User-Agent": "uk-hygiene-bot/1.0"},
        ) as client:
            final_url = await resolve_maps_url_async(client, url)
    except httpx.HTTPError as e:
        log.warning("URL resolve failed: %s", e)
        await msg.reply_text("Could not open that link. Try a full Google Maps URL.")
        return

    place = parse_maps_url(final_url)
    extra = _strip_url(msg.text, url)
    if extra:
        place = merge_free_text(place, extra)

    service = _match_service(context)
    result: MatchResult = await asyncio.to_thread(service.find_matches, place)

    if result.debug_source == "no_database":
        await msg.reply_text(
            "Local database not found. On the server, run:\n"
            "<code>python scripts/update_fhrs_data.py</code>",
            parse_mode="HTML",
        )
        return

    if not result.best:
        await msg.reply_text(
            "I couldn’t find a likely hygiene record offline for that place.\n"
            "Try a link that includes the postcode or a more specific place name."
        )
        return

    header = _format_scored_header(result.confidence, result.best, result.debug_source)
    body = _format_establishment_html(result.best.establishment)
    text = header + body

    markup = None
    if result.confidence != Confidence.HIGH:
        opts: list[Establishment] = [result.best.establishment]
        for alt in result.alternatives:
            if alt.establishment.fhrs_id not in {o.fhrs_id for o in opts}:
                opts.append(alt.establishment)
        opts = opts[:3]
        if len(opts) > 1 or result.confidence == Confidence.LOW:
            markup = _options_keyboard(opts)

    await msg.reply_html(text, reply_markup=markup)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    if not q or not q.data:
        return
    await q.answer()
    try:
        _, sid = q.data.split(":", 1)
        fhrs_id = int(sid)
    except (ValueError, IndexError):
        await q.message.reply_text("Invalid selection.")
        return

    service = _match_service(context)
    est = service.get_establishment(fhrs_id)
    if not est:
        await q.message.reply_text("Record not found in the local database.")
        return

    await q.message.reply_html(_format_establishment_html(est))
