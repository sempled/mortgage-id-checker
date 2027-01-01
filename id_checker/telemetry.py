"""One log line per AI call: what it cost, how long it took and how it ended.

A record holds no names, dates, document numbers or image data. Keep it that way: these lines are
meant to be safe to send to a shared logging system.
"""

import json
import logging
from dataclasses import asdict, dataclass

logger = logging.getLogger(__name__)

# US dollars per million tokens (input, output), from Anthropic's price list in December 2026.
PRICES = {
    "claude-opus-5-6": (4.00, 20.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


@dataclass(frozen=True)
class CallRecord:
    model: str
    """The model that answered, which can differ from the one requested after a fallback."""
    prompt_version: str
    outcome: str
    """The API's stop reason, or the name of the error."""
    seconds: float
    input_tokens: int = 0
    output_tokens: int = 0
    request_id: str | None = None

    @property
    def estimated_cost_usd(self) -> float | None:
        """None when the price is unknown. Ignores caching, and attempts before a fallback."""
        if self.model not in PRICES:
            return None
        input_price, output_price = PRICES[self.model]
        return (self.input_tokens * input_price + self.output_tokens * output_price) / 1_000_000


def log_call(record: CallRecord) -> None:
    cost = record.estimated_cost_usd
    line = {"event": "ai_call", **asdict(record)} | {
        "estimated_cost_usd": None if cost is None else round(cost, 6)
    }
    logger.info(json.dumps(line))
