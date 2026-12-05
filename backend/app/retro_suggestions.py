"""Per-field retrospective suggestions behind a replaceable provider.

The default provider derives suggestions from the sprint's own tickets. To plug in an
LLM, implement ``SuggestionProvider.suggest`` and call ``register_provider("llm", ...)``,
then set ``RETRO_SUGGESTION_PROVIDER=llm``. The routes and UI stay unchanged. Any
provider failure falls back to the rule-based suggestions.
"""

import logging
import os
import re
from hashlib import sha1
from typing import Protocol

logger = logging.getLogger(__name__)
FINISHED = {"done", "cancelled"}


class SuggestionProvider(Protocol):
    def suggest(self, context: dict) -> dict[str, list[str]]:
        """Return suggestion texts keyed by retrospective field key."""


def _h(minutes):
    return f"{(minutes or 0) / 60:g}"


def _who(ticket):
    return ", ".join(ticket["owners"]) or "Unassigned"


def _ref(ticket):
    number = ticket.get("github_issue_number")
    return f"#{number} " if number else ""


def _is_bug(ticket):
    labels = {v.casefold() for v in ticket.get("github_labels") or []}
    return bool(labels & {"bug", "defect", "platform-bug"}) or bool(
        re.match(r"\s*bug\b", ticket["title"], re.IGNORECASE)
    )


def _purpose(key, label):
    """Map built-in keys, and custom fields by their label, to a suggestion style."""
    text = f"{key} {label}".casefold()
    for purpose, pattern in (
        ("previous_bug", r"previous"),
        ("unclosed", r"unclosed|spill|unfinished|carry"),
        ("bug", r"bug|defect"),
        ("blocker", r"block|challenge|impediment"),
        ("positive", r"positive|went well|success|win"),
        ("action", r"action"),
        ("improvement", r"improve|better|change"),
    ):
        if re.search(pattern, text):
            return purpose
    return None


class RuleBasedProvider:
    def suggest(self, context):
        tickets = context["tickets"]
        done = [t for t in tickets if t["status"] == "done"]
        unfinished = [t for t in tickets if t["status"] not in FINISHED]
        overrun = [
            t
            for t in tickets
            if t["estimated_minutes"] and t["burned_minutes"] > t["estimated_minutes"]
        ]
        stale = [t for t in unfinished if "stale" in t.get("flags", [])]
        ideas = {
            "positive": [
                f"{_ref(t)}{t['title']} was completed within its estimate "
                f"({_h(t['burned_minutes'])}/{_h(t['estimated_minutes'])} h)\n- {_who(t)}"
                for t in done
                if t["estimated_minutes"] and t["burned_minutes"] <= t["estimated_minutes"]
            ][:6],
            "blocker": [
                f"{_ref(t)}{t['title']} was blocked\n- {_who(t)}"
                for t in tickets
                if t.get("blocked")
            ]
            + [
                f"{_ref(t)}{t['title']} took {_h(t['burned_minutes'])} h against "
                f"{_h(t['estimated_minutes'])} h estimated\n- {_who(t)}"
                for t in overrun
            ][:6],
            "unclosed": [f"{_ref(t)}{t['title']}\nReason: \n-{_who(t)}" for t in unfinished],
            "bug": [f"{_ref(t)}{t['title']}\n- {_who(t)}" for t in tickets if _is_bug(t)],
            "previous_bug": [
                f"{_ref(t)}{t['title']} HRS {_h(t['burned_minutes'])}/{_h(t['estimated_minutes'])}\n{_who(t)}"
                for t in context.get("previous_tickets", [])
                if _is_bug(t)
            ],
            "improvement": [],
        }
        if done and len(done) == len([t for t in tickets if t["status"] != "cancelled"]):
            ideas["positive"].insert(
                0, f"All {len(done)} committed tickets were closed this sprint"
            )
        if overrun:
            extra = sum(t["burned_minutes"] - t["estimated_minutes"] for t in overrun)
            ideas["improvement"].append(
                f"Estimate more conservatively: {len(overrun)} tickets ran {_h(extra)} h over"
            )
        if stale:
            ideas["improvement"].append(
                f"Update GitHub HRS daily: {len(stale)} tickets went two or more days without an update"
            )
        if len(unfinished) > max(2, len(tickets) // 4):
            ideas["improvement"].append(
                f"Split large tickets earlier: {len(unfinished)} of {len(tickets)} tickets spilled over"
            )
        ideas["action"] = [f"{text} - Owner: " for text in ideas["improvement"]]
        result = {}
        for key, label in context["fields"].items():
            purpose = key if key in ideas else _purpose(key, label)
            result[key] = list(dict.fromkeys(ideas.get(purpose, [])))
        return result


PROVIDERS: dict[str, SuggestionProvider] = {"rules": RuleBasedProvider()}


def register_provider(name: str, provider: SuggestionProvider) -> None:
    PROVIDERS[name] = provider


def suggest(context: dict) -> dict:
    """Suggestions per field as ``{"id", "text", "source"}``, excluding recorded entries."""
    name = os.getenv("RETRO_SUGGESTION_PROVIDER", "rules")
    provider = PROVIDERS.get(name, PROVIDERS["rules"])
    try:
        raw = provider.suggest(context)
    except Exception:  # A failing AI provider must not break the retrospective.
        logger.warning("Retrospective suggestion provider %s failed", name, exc_info=True)
        name, raw = "rules", PROVIDERS["rules"].suggest(context)
    recorded = {" ".join(v.split()).casefold() for v in context.get("existing", [])}
    result = {}
    for key in context["fields"]:
        result[key] = [
            {"id": sha1(f"{key}:{text}".encode()).hexdigest()[:16], "text": text, "source": name}
            for text in raw.get(key, [])
            if " ".join(text.split()).casefold() not in recorded
        ]
    return result
