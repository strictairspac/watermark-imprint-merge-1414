from .imprints import Imprint, key, millimeters, pair_fences


def evaluate(query, records, policy, context):
    subject = key(query.get("sheet"))
    fences = pair_fences(records)[subject]
    sheets = {}
    unusable = 0
    for row in records:
        if row.get("kind") != "imprint":
            continue
        try:
            evidence = Imprint.parse(row)
        except (KeyError, TypeError, ValueError):
            unusable += 1
            continue
        sheets[evidence.id] = evidence
    primary = sheets.get(subject)
    if primary is None:
        return {"items": [], "status": "needs_transcription", "unusable_rows": unusable}
    margin = millimeters(policy["spacing_margin"])
    matches = []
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
        matches.append({"id": other.id, "reference": subject, "marks": other.canonical_marks,
                        "spacing_delta_mm": distance, "shared_motifs": shared,
                        "matched_orientation": primary.relief != other.relief,
                        "decision": "confirmed" if confirmed else "review",
                        "evidence_id": decision.get("id")})
    matches.sort(key=lambda item: (item["decision"] != "confirmed", item["spacing_delta_mm"],
                                   -len(item["shared_motifs"]), item["id"]))
    return {"items": matches, "status": "pair_candidates" if matches else "no_compatible_imprint",
            "unusable_rows": unusable}
