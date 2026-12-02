"""Curated animated Telegram Custom (Premium) Emoji catalog from user packs."""

from __future__ import annotations

import html
import re

# Source packs:
# - PAT_YOUMEHONG_by_fStikBot
# - BirthdayCollection
# - lkifn
PREMIUM_EMOJIS: dict[str, tuple[str, str]] = {
    "wave": ("5258288547361732952", "👏"),
    "party": ("5193018401810822951", "🎉"),
    "party_face": ("5330523175656632877", "🥳"),
    "sparkle": ("5451636889717062286", "✨"),
    "diamond": ("6107301563422740787", "💎"),
    "fire": ("6106937569239372743", "🔥"),
    "bolt": ("6107022708376082350", "⚡"),
    "new": ("6109143515982205008", "🆕"),
    "gift": ("5449800250032143374", "🎁"),
    "bag": ("6109249339681411220", "🛍"),
    "help": ("6107363054469517073", "❓"),
    "lang": ("6107376940098786484", "🌐"),
    "check": ("6107360297100513007", "✅"),
    "tick": ("6107205781357073097", "✔️"),
    "cancel": ("6107406970510119356", "🔴"),
    "warn": ("6107028974733365836", "⚠️"),
    "alert": ("6107297002167472131", "🚨"),
    "bang": ("6106881932233019543", "❗️"),
    "edit": ("6107267620296200830", "✏️"),
    "tip": ("5224596414415256150", "💡"),
    "eyes": ("6107012404749537899", "👀"),
    "download": ("6107256199978165665", "⬇️"),
    "play": ("6107188051732075731", "▶️"),
    "plus": ("5345804987123378599", "➕"),
    "soon": ("6109523654947639667", "🔜"),
    "top": ("6107148735601447405", "🔝"),
    "hundred": ("6107247068877689084", "💯"),
    "crown": ("5433758796289685818", "👑"),
    "stars": ("5469744063815102906", "💫"),
    "smile": ("5064398729889448491", "😀"),
    "sweat": ("5064340451478209369", "😅"),
    "angel": ("5064443187095930304", "😇"),
    "one": ("5305763715692377402", "1️⃣"),
    "two": ("5307907239380528763", "2️⃣"),
    "three": ("5305783000095537258", "3️⃣"),
    "flag": ("5305570244595561790", "🚩"),
    "chat": ("6106980145250177382", "💬"),
}

DEFAULT_BUTTON_ICONS: dict[str, str] = {
    "btn_newpack": PREMIUM_EMOJIS["new"][0],
    "btn_mypacks": PREMIUM_EMOJIS["bag"][0],
    "btn_help": PREMIUM_EMOJIS["help"][0],
    "btn_lang": PREMIUM_EMOJIS["lang"][0],
    "btn_done": PREMIUM_EMOJIS["check"][0],
    "btn_cancel": PREMIUM_EMOJIS["cancel"][0],
}

_TG_EMOJI_TAG_RE = re.compile(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", re.DOTALL)


def pe(key: str) -> str:
    """Return HTML <tg-emoji> tag for a named premium emoji."""
    eid, fallback = PREMIUM_EMOJIS[key]
    return f'<tg-emoji emoji-id="{eid}">{html.escape(fallback)}</tg-emoji>'


def pe_id(key: str) -> str:
    """Return custom_emoji_id string for button icon_custom_emoji_id."""
    return PREMIUM_EMOJIS[key][0]


def pe_fallback(key: str) -> str:
    """Return standard fallback emoji character for a named premium emoji."""
    return PREMIUM_EMOJIS[key][1]


def strip_tg_emoji_tags(text: str) -> str:
    """Convert <tg-emoji> tags back to their fallback characters for non-premium fallback."""
    return _TG_EMOJI_TAG_RE.sub(r"\1", text)
