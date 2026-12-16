"""Small, offline grammar for common highlight briefs. No tools or network access."""

import re
from datetime import date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .schemas import EditSpec, PromptInput


class Interpreter(Protocol):
    def parse(self, request: PromptInput, sources: list[str], now: datetime) -> EditSpec: ...


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())


def _tidy(value: str) -> str:
    return value.strip(" \t\n-:,.!?\"'“”")


ALIASES = {
    "library": "local",
    "local library": "local",
    "media library": "local",
    "uploads": "local",
    "uploaded clips": "local",
    "clips": "local",
    "local files": "local",
    "wikimedia": "commons",
    "wikimedia commons": "commons",
    "internet": "online",
    "web": "online",
}


def _source(name: str, available: list[str]) -> str:
    name = _tidy(name).casefold().removeprefix("the ").removeprefix("my ")
    name = ALIASES.get(name, name)
    if name not in {"auto", "online", "local", *available}:
        raise ValueError(
            "That footage source isn't configured. Choose an available source or upload authorized clips."
        )
    return name


def _date(text: str, today: date) -> tuple[str, date | None]:
    found = re.findall(r"\b(?:last night|yesterday|today|tonight|\d{4}-\d{2}-\d{2})\b", text, re.I)
    if not found:
        return text, None
    if len(found) > 1:
        raise ValueError("Please use one game date.")
    phrase = found[0]
    if phrase[0].isdigit():
        selected = date.fromisoformat(phrase)
    else:
        selected = today - timedelta(days=int(phrase.lower() in {"last night", "yesterday"}))
    return re.sub(rf"\b(?:(?:from|on|of) )?{phrase}(?:['’]s)?\b", " ", text, flags=re.I), selected


def _subject(text: str) -> str:
    text = re.split(
        r"[,;]|\b(?:focus(?:ing)? on|with emphasis on|featuring|please|make sure)\b",
        text,
        maxsplit=1,
        flags=re.I,
    )[0]
    text = re.sub(
        r"^(?:(?:please|can you|make|give|build|create|cut|put together|show|me|an?|the|of|for|about|with|featuring|using|use|edit|highlights?|mix|montage|clips?|footage|reel|video|sports|basketball|nba|vertical|short|best|high[- ]quality|hype|punchy|cinematic|dramatic|fast[- ]paced|clean|simple|no effects)\b[\s:,-]*)+",
        "",
        _tidy(text),
        flags=re.I,
    )
    text = re.sub(
        r"\b(?:highlights?|edit|montage|mix|reel|video|footage|clips?|game)\b.*$",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(r"['’]s$", "", _tidy(text), flags=re.I)
    if not words(text) or len(text) > 120:
        raise ValueError("Name a subject, for example ‘Make an edit of Payton Pritchard’.")
    return text


class LocalInterpreter:
    def parse(self, request: PromptInput, sources: list[str], now: datetime) -> EditSpec:
        try:
            today = now.astimezone(ZoneInfo(request.timezone)).date()
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Choose a valid time zone.") from exc
        text = " ".join(request.prompt.split())
        if re.search(r"://|www\.", text, re.I):
            raise ValueError("Use a configured source name instead of a URL.")
        text, event_date = _date(text, today)
        duration = 30
        if length := re.search(r"\b(\d+)[ -]*(s|sec(?:ond)?s?|min(?:ute)?s?)\b", text, re.I):
            duration = int(length[1]) * (60 if length[2].lower().startswith("m") else 1)
            if not 1 <= duration <= 120:
                raise ValueError("Request a length between 1 and 120 seconds.")
            text = text[: length.start()] + text[length.end() :]
        # Extract the source before music, so "use Virginia Beach from my library"
        # and "clips from team with Virginia Beach" both retain the restriction.
        explicit = _source(request.source or "auto", sources)
        source_match, requested = None, explicit
        for found in re.finditer(
            r"\b(?:from|source\s*[:=]|(?:clips?|footage)\s+on)\s+(.*?)(?=[,;.!?]|\s+(?:with|set to|using|against|vs\.?|to the|and|use|only|for|of)\s+|$)",
            text,
            re.I,
        ):
            try:
                requested = _source(re.sub(r"\s+only$", "", found[1], flags=re.I), sources)
            except ValueError:
                # "from the Celtics game" is ordinary prose; only "source:" must name a source.
                if found[0].casefold().startswith("from"):
                    continue
                raise
            source_match = found
            break
        if source_match:
            if explicit != "auto" and requested != explicit:
                raise ValueError("The source in the prompt conflicts with your source selection.")
            explicit = requested
            text = text[: source_match.start()] + text[source_match.end() :]
        if request.asset_ids:
            if explicit not in {"auto", "local"}:
                raise ValueError("Choose either an online source or the supplied library clips.")
            explicit = "local"
        song = None
        # A song may be quoted or follow common edit phrases such as "set to".
        sound = re.search(
            r"\b(?:soundtrack\s*[:=]|song\s*[:=]|set to|synced? to|to the (?:song|track)|"
            r"(?:using|with|use)\s+(?!(?:high[- ]quality|the clips?|my clips?|clips?|footage|effects?|no effects?|cinematic|punchy|a (?:clean|cinematic|punchy))\b)(?:(?:the |a )?(?:song|music|track|soundtrack)\s+)?)(.+?)"
            r"(?=[,;!?]|\.\s|\s+(?:as (?:the |my )?(?:soundtrack|song|music)|and (?:add|use|make)|with (?:effects?|cinematic)|for (?:music|the soundtrack))\b|$)",
            text,
            re.I,
        )
        if sound:
            song = _tidy(sound[1])
            if song.lower() in {
                "a song",
                "a soundtrack",
                "music",
                "a track",
                "the soundtrack",
                "my song",
                "a song attached",
                "my music",
                "my soundtrack",
            }:
                song = None
            text = text[: sound.start()] + text[sound.end() :]
        style = "punchy"
        if re.search(r"\b(?:clean|simple|no effects|without effects)\b", text, re.I):
            style = "clean"
        elif re.search(r"\b(?:cinematic|dramatic|film(?:ic)?)\b", text, re.I):
            style = "cinematic"
        opponent = None
        if match := re.search(
            r"\b(?:against|vs\.?|versus)\s+(?:the\s+)?(.+?)(?=[,;!?]|\s+(?:make|use|and|in|with|using|for|add)\b|$)",
            text,
            re.I,
        ):
            opponent = _tidy(match[1])
            text = text[: match.start()] + text[match.end() :]
        # Common dictation drops the apostrophe in "Tatum's game".
        text = re.sub(r"(?<=[^aeiosu'’])s\s+game\b", " game", text, flags=re.I)
        try:
            subject = _subject(text)
        except ValueError:
            # Chosen clips already say what the edit is about.
            if not request.asset_ids:
                raise
            subject = "Highlights"
        return EditSpec(
            subject=subject,
            opponent=opponent,
            event_date=event_date,
            song=song,
            source=explicit,
            style=style,
            duration=duration,
        )


interpreter: Interpreter = LocalInterpreter()
