"""Match a scraped listing to a canonical product.

Score = 0.40 name + 0.20 brand + 0.25 quantity + 0.10 variant + 0.05 category

Hard gates (score 0): both brands known and different, or quantities more than 2% apart.
    >= 0.88        auto-link to the canonical product
    0.70 - 0.88    match_method "review": canonical_product_id stays NULL, an admin decides
                   (an LLM tie-break for this band is future work)
    < 0.70         create a new canonical product
Candidates come from pg_trgm similarity on canonical_products.name (top 10).
"""

from dataclasses import dataclass
from decimal import Decimal

from rapidfuzz import fuzz
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.comparator.normalise import Normalised, Quantity, canonical_name, normalise_title
from app.models import CanonicalProduct

AUTO_THRESHOLD = 0.88
REVIEW_THRESHOLD = 0.70
QTY_TOLERANCE = 0.02
CANDIDATE_LIMIT = 10


def _quantity_score(a: Quantity | None, b: Quantity | None) -> float | None:
    """1.0 when equal within tolerance, 0.5 when unknown, None when they conflict (gate)."""
    if a is None or b is None:
        return 0.5
    if a.unit != b.unit:
        return None
    hi = max(a.value, b.value)
    if hi == 0:
        return 1.0
    if abs(a.value - b.value) / hi > Decimal(str(QTY_TOLERANCE)):
        return None
    return 1.0


def _variant_score(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b) if (a & b) else (0.5 if not a or not b else 0.0)


def score_pair(a: Normalised, b: Normalised) -> float:
    """0..1 similarity of two normalised products. 0 if a hard gate fails."""
    if a.brand and b.brand and a.brand != b.brand:
        return 0.0
    qty = _quantity_score(a.quantity, b.quantity)
    if qty is None:
        return 0.0
    name = fuzz.token_set_ratio(a.name, b.name) / 100
    brand = 1.0 if (a.brand and b.brand) else 0.5
    variant = _variant_score(a.variants, b.variants)
    if a.category and b.category:
        category = 1.0 if a.category == b.category else 0.0
    else:
        category = 0.5
    return round(0.40 * name + 0.20 * brand + 0.25 * qty + 0.10 * variant + 0.05 * category, 4)


def score_titles(title_a: str, title_b: str, brand_a: str | None = None,
                 brand_b: str | None = None) -> float:
    return score_pair(normalise_title(title_a, brand_a), normalise_title(title_b, brand_b))


@dataclass
class MatchResult:
    method: str  # auto | review | new
    score: float
    canonical: CanonicalProduct | None


def _as_normalised(c: CanonicalProduct) -> Normalised:
    n = normalise_title(c.name, c.brand)
    if c.quantity_value is not None and c.quantity_unit:
        n.quantity = Quantity(Decimal(c.quantity_value), c.quantity_unit)
    if c.category:
        n.category = c.category
    return n


def find_candidates(db: Session, norm: Normalised, limit: int = CANDIDATE_LIMIT
                    ) -> list[CanonicalProduct]:
    """Top canonical products by pg_trgm similarity on name."""
    probe = canonical_name(norm)
    ids = db.execute(
        text("SELECT id FROM canonical_products ORDER BY similarity(name, :q) DESC, id LIMIT :n"),
        {"q": probe, "n": limit},
    ).scalars().all()
    if not ids:
        return []
    rows = db.query(CanonicalProduct).filter(CanonicalProduct.id.in_(ids)).all()
    order = {i: k for k, i in enumerate(ids)}
    return sorted(rows, key=lambda r: order[r.id])


def match_listing(db: Session, norm: Normalised, image_url: str | None = None) -> MatchResult:
    best: CanonicalProduct | None = None
    best_score = 0.0
    for cand in find_candidates(db, norm):
        s = score_pair(norm, _as_normalised(cand))
        if s > best_score:
            best, best_score = cand, s
    if best is not None and best_score >= AUTO_THRESHOLD:
        return MatchResult("auto", best_score, best)
    if best is not None and best_score >= REVIEW_THRESHOLD:
        return MatchResult("review", best_score, None)
    created = CanonicalProduct(
        name=canonical_name(norm),
        brand=norm.brand,
        quantity_value=norm.quantity.value if norm.quantity else None,
        quantity_unit=norm.quantity.unit if norm.quantity else None,
        category=norm.category,
        image_url=image_url,
    )
    db.add(created)
    db.flush()
    return MatchResult("new", best_score, created)
