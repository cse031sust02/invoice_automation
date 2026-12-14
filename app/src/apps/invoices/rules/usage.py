"""What reading costs and takes. Pure: numbers in, numbers out."""

from dataclasses import dataclass
from statistics import median


@dataclass(frozen=True)
class Reading:
    name: str
    input_tokens: int
    output_tokens: int
    seconds: float


@dataclass(frozen=True)
class Prices:
    """USD per 1M tokens."""

    input_per_mtok: float
    output_per_mtok: float

    def cost(self, reading: Reading) -> float:
        return (
            reading.input_tokens * self.input_per_mtok
            + reading.output_tokens * self.output_per_mtok
        ) / 1_000_000


@dataclass(frozen=True)
class Usage:
    count: int
    input_tokens_median: float
    output_tokens_median: float
    seconds_median: float
    seconds_max: float
    cost_per_invoice: float  # mean, USD
    cost_max: float
    per_month: int
    cost_per_month: float
    output_share: float  # share of the cost that is output (incl. thinking) tokens


def summarize(readings: list[Reading], prices: Prices, per_month: int = 1000) -> Usage:
    if not readings:
        raise ValueError("No readings to summarize.")
    costs = [prices.cost(r) for r in readings]
    mean_cost = sum(costs) / len(costs)
    output_cost = sum(r.output_tokens * prices.output_per_mtok for r in readings) / 1_000_000
    return Usage(
        count=len(readings),
        input_tokens_median=median(r.input_tokens for r in readings),
        output_tokens_median=median(r.output_tokens for r in readings),
        seconds_median=median(r.seconds for r in readings),
        seconds_max=max(r.seconds for r in readings),
        cost_per_invoice=mean_cost,
        cost_max=max(costs),
        per_month=per_month,
        cost_per_month=mean_cost * per_month,
        output_share=output_cost / sum(costs) if sum(costs) else 0.0,
    )
