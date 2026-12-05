"""Optional explanation layer.

The local evaluator always returns structured JSON. An external model is used
only when a provider is configured, and its text cannot change orders, risk
limits, or the kill switch. If the provider fails, the local note is returned.
"""

from __future__ import annotations

import json
import logging

import httpx

from app.strategy.library import StrategySignal

logger = logging.getLogger(__name__)


def local_review(signals: list[StrategySignal], regime: dict) -> dict:
    actionable = [item for item in signals if item.action == "BUY"]
    conflicts = []
    actions = {item.strategy: item.action for item in signals}
    if "BUY" in actions.values() and "HOLD" in actions.values():
        conflicts.append("Some strategies are flat while others propose a long.")
    if regime.get("trend") in {"strong_bearish", "uncertain"} and actionable:
        conflicts.append("A long proposal conflicts with the higher-level regime.")
    ranked = sorted(actionable, key=lambda item: item.confidence, reverse=True)
    return {
        "source": "local",
        "regime": regime.get("trend"),
        "summary": _summary(regime, actionable, conflicts),
        "conflicts": conflicts,
        "ranked": [item.as_dict() for item in ranked],
        "risk_note": "This note cannot change position size, bypass approval, or send an order.",
        "provider_error": None,
    }


def _summary(regime: dict, actionable: list[StrategySignal], conflicts: list[str]) -> str:
    trend = regime.get("trend", "uncertain")
    if not actionable:
        return f"The regime is {trend}. No enabled strategy has a long proposal on the latest closed candle."
    names = ", ".join(item.strategy for item in actionable)
    text = f"The regime is {trend}. Long proposals: {names}."
    if conflicts:
        text += " Conflicts: " + " ".join(conflicts)
    return text


def review(
    signals: list[StrategySignal],
    regime: dict,
    *,
    provider: str = "",
    model: str = "",
    api_key: str = "",
    base_url: str = "",
    timeout: float = 8.0,
) -> dict:
    local = local_review(signals, regime)
    if not provider or not api_key:
        return local
    payload = {
        "model": model or "gpt-4o-mini",
        "messages": [
            {
                "role": "system",
                "content": (
                    "Explain the supplied market JSON. Do not invent prices or performance. "
                    "Do not instruct the system to trade. Reply with a short paragraph."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({"regime": regime, "signals": [item.as_dict() for item in signals]}),
            },
        ],
    }
    url = (base_url or _default_url(provider)).rstrip("/") + "/chat/completions"
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=timeout,
        )
        response.raise_for_status()
        body = response.json()
        text = body["choices"][0]["message"]["content"]
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        logger.warning("AI provider unavailable: %s", type(exc).__name__)
        local["provider_error"] = "The configured AI provider did not return a usable response."
        return local
    local["source"] = provider
    local["summary"] = str(text)[:2000]
    return local


def _default_url(provider: str) -> str:
    if provider.lower() == "anthropic":
        return "https://api.anthropic.com/v1"
    return "https://api.openai.com/v1"
