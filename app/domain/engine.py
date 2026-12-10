from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock

from .imprints import Imprint, key, millimeters, pair_fences


@dataclass(frozen=True)
class Compiled:
    """Parsed snapshot that can be reused for every query against the same release."""

    sheets: dict
    fences: dict
    unusable: int


_CACHE = OrderedDict()
_CACHE_LOCK = Lock()
_CACHE_SIZE = 16


def compiled_for(snapshot_key, records):
    """Parse each verified snapshot once; the key binds database, generation and checksum.

    Compiling happens inside the lock so concurrent first readers of one release
    share a single parse instead of all rebuilding it at the same time.
    """
    with _CACHE_LOCK:
        cached = _CACHE.get(snapshot_key)
        if cached is not None:
            _CACHE.move_to_end(snapshot_key)
            return cached
        compiled = compile_records(records)
        _CACHE[snapshot_key] = compiled
        _CACHE.move_to_end(snapshot_key)
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)
        return compiled


def compile_records(records):
    sheets = {}
    decisions = []
    unusable = 0
    for row in records:
        if row.get("kind") == "decision":
            decisions.append(row)
            continue
        if row.get("kind") != "imprint":
            continue
        try:
            evidence = Imprint.parse(row)
        except (KeyError, TypeError, ValueError):
            unusable += 1
            continue
        sheets[evidence.id] = evidence
    return Compiled(sheets, pair_fences(decisions), unusable)


def evaluate(query, records, policy, context):
    return evaluate_compiled(query, compile_records(records), policy)


def evaluate_compiled(query, compiled, policy):
    subject = key(query.get("sheet"))
    fences = compiled.fences.get(subject, {})
    sheets = compiled.sheets
    primary = sheets.get(subject)
    if primary is None:
        return {"items": [], "status": "needs_transcription", "unusable_rows": compiled.unusable}
    margin = millimeters(policy["spacing_margin"])
    candidates = []
    for other in sheets.values():
        if other.id == subject or other.source == primary.source:
            continue
        decision = fences.get(other.id, {})
        if decision.get("verdict") == "distinct":
            continue
        shared = sorted(primary.motifs & other.motifs)
        distance = abs(primary.spacing_mm - other.spacing_mm)
        canonical_match = primary.canonical_marks == other.canonical_marks
        confirmed = decision.get("verdict") == "same"
        if not confirmed and (not canonical_match or distance > margin or not shared):
            continue
        candidates.append((other.source, {
            "id": other.id, "reference": subject, "marks": other.canonical_marks,
            "spacing_delta_mm": distance, "shared_motifs": shared,
            "matched_orientation": primary.relief != other.relief,
            "decision": "confirmed" if confirmed else "review",
            "evidence_id": decision.get("id")}))
    # Each usable negative yields at most one catalog card. The card that is put on the
    # light table keeps its own measured delta and verdict; it never borrows the signature
    # recorded for another card of the same negative.
    chosen = {}
    for source, item in candidates:
        saved = chosen.get(source)
        if saved is None or _selection(item) < _selection(saved):
            chosen[source] = item
    matches = sorted(chosen.values(), key=_rank)
    return {"items": matches, "status": "pair_candidates" if matches else "no_compatible_imprint",
            "unusable_rows": compiled.unusable}


def _rank(item):
    return (item["decision"] != "confirmed", item["spacing_delta_mm"],
            -len(item["shared_motifs"]), item["id"])


def _selection(item):
    # Only one card per negative reaches the list. The closest measured spacing is the
    # card brought to the light table; a signature recorded for a different card of the
    # same negative never overrides that choice.
    return (item["spacing_delta_mm"], item["decision"] != "confirmed",
            -len(item["shared_motifs"]), item["id"])
