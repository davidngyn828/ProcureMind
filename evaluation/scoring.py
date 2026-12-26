"""Compare extracted values with the known answers."""

import re
from dataclasses import dataclass

from app.domain.verification import FieldStatus, FieldValue

_REQUIRED = re.compile(
    r"vendor_name|currency|delivery|line_items\[\d+\]\.(unit_price|ram|storage|warranty)"
    r"|line_items\[\d+\]\.price_tiers\[\d+\]\.(min_qty|unit_price)"
)


@dataclass
class FieldScore:
    total: int = 0
    correct: int = 0
    false_verified: int = 0

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0

    def add(self, other: "FieldScore") -> None:
        self.total += other.total
        self.correct += other.correct
        self.false_verified += other.false_verified


def score_fields(expected: dict[str, str | None], actual: list[FieldValue]) -> FieldScore:
    values = {f.path: f for f in actual}
    score = FieldScore(total=len(expected))
    for path, want in expected.items():
        found = values.get(path)
        if found is not None and found.value == want:
            score.correct += 1
    for path, found in values.items():
        wrong = found.value != expected.get(path)
        if wrong and found.status == FieldStatus.verified and _REQUIRED.fullmatch(path):
            score.false_verified += 1
    return score
