"""Size recommendation from garment measurements.

Instead of storing body measurements, we store *reference garments*:
clothes the user already owns and knows fit well. A new product's size
chart is compared with the reference of the same kind, size by size.

All measurements are flat (half-circumference) in cm, as Korean shops list them.
Sleeve length is measured from the shoulder seam, so where the cuff ends is
roughly  wrist_reach = shoulder / 2 + sleeve.  A smaller number = shorter sleeve.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

TOP_FIELDS = ("length", "shoulder", "chest", "sleeve")
PANTS_FIELDS = ("length", "waist", "hip", "thigh", "rise", "hem")
ALL_FIELDS = TOP_FIELDS + PANTS_FIELDS[1:]

PANTS_KINDS = {"pants", "jeans", "slacks"}


def _num(value: str | None) -> float | None:
    value = (value or "").strip()
    return float(value) if value else None


@dataclass
class Measure:
    name: str
    values: dict[str, float | None]

    def get(self, key: str) -> float | None:
        return self.values.get(key)

    def wrist_reach(self) -> float | None:
        s, sl = self.get("shoulder"), self.get("sleeve")
        if s is None or sl is None:
            return None
        return s / 2 + sl


@dataclass
class Reference(Measure):
    kind: str = ""
    ribbed_cuff: bool = False  # elastic cuffs stay at the wrist, so longer is fine
    wrist_max: float | None = None  # longest wrist_reach still OK (optional)


@dataclass
class SizeResult:
    size: str
    penalty: float
    rows: list[tuple[str, float | None, float | None, str]] = field(default_factory=list)
    # rows: (field, product value, difference vs reference, verdict)


def load_references(path: str | Path) -> dict[str, Reference]:
    refs = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            refs[row["kind"]] = Reference(
                name=row["ref_name"],
                values={k: _num(row.get(k)) for k in ALL_FIELDS},
                kind=row["kind"],
                ribbed_cuff=(row.get("ribbed_cuff") or "").strip().lower() in {"1", "true", "yes", "y"},
                wrist_max=_num(row.get("wrist_max")),
            )
    return refs


def load_size_chart(path: str | Path) -> list[Measure]:
    """CSV with a `size` column and any of the measurement columns."""
    out = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            out.append(Measure(row["size"], {k: _num(row.get(k)) for k in ALL_FIELDS}))
    return out


# (field, tolerance_below, tolerance_above, weight).
# Inside the tolerance band is fine; outside it costs (cm beyond band) * weight.
# Tops: wider shoulders/chest are welcome (oversized fit), narrower are not.
TOP_RULES = [
    ("shoulder", 1.0, 8.0, 2.0),
    ("chest", 1.5, 6.0, 1.0),
    ("length", 4.0, 4.0, 0.2),  # length is mostly a style choice (crop vs long coat)
]
# Pants: waist and rise touch the body, so they must be close.
PANTS_RULES = [
    ("waist", 1.5, 1.5, 3.0),
    ("rise", 2.0, 2.0, 1.5),
    ("thigh", 1.0, 6.0, 1.0),
    ("hip", 2.0, 8.0, 0.5),
    ("length", 3.0, 3.0, 0.7),
    ("hem", 2.0, 4.0, 0.3),
]
WRIST_SLACK = 0.5      # cm longer than the reference that still feels the same
RIBBED_SLACK = 4.0     # extra allowance for elastic cuffs
WRIST_WEIGHT = 2.0


def _band(diff: float, below: float, above: float) -> float:
    if diff < -below:
        return -below - diff
    if diff > above:
        return diff - above
    return 0.0


def compare(product: Measure, ref: Reference) -> SizeResult:
    rules = PANTS_RULES if ref.kind in PANTS_KINDS else TOP_RULES
    result = SizeResult(product.name, 0.0)
    for name, below, above, weight in rules:
        pv, rv = product.get(name), ref.get(name)
        if pv is None or rv is None:
            continue
        diff = pv - rv
        over = _band(diff, below, above)
        result.penalty += over * weight
        if over == 0:
            verdict = "OK"
        else:
            verdict = "작음" if diff < 0 else "큼"
        result.rows.append((name, pv, diff, verdict))

    if ref.kind not in PANTS_KINDS:
        pw, rw = product.wrist_reach(), ref.wrist_reach()
        if pw is not None and rw is not None:
            diff = pw - rw
            limit = ref.wrist_max if ref.wrist_max is not None else rw + WRIST_SLACK
            if ref.ribbed_cuff:
                limit += RIBBED_SLACK
            over = max(0.0, pw - limit)
            result.penalty += over * WRIST_WEIGHT
            result.rows.append(("wrist_reach", pw, diff, "소매 김" if over else "OK"))
    return result


def recommend_size(chart: list[Measure], ref: Reference) -> list[SizeResult]:
    """All sizes, best (lowest penalty) first."""
    return sorted((compare(m, ref) for m in chart), key=lambda r: r.penalty)
