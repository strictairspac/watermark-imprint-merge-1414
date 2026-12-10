from .imprints import Imprint, key, millimeters, pair_fences


def apply(command, payload, records, policy, context):
    indexed = {row["id"]: row for row in records}
    if command == "correct_spacing":
        row = indexed.get(key(payload.get("sheet")))
        if row is None or row.get("kind") != "imprint":
            raise ValueError("未知透光纸样")
        previous = millimeters(payload.get("previous"))
        if row.get("spacing_mm") != previous:
            raise ValueError("原测值已改变")
        updated = {**row, "spacing_mm": millimeters(payload.get("millimeters")),
                   "worksheet": key(payload.get("worksheet"))}
        return {"changes": [updated], "response": {"sheet": row["id"], "spacing_mm": updated["spacing_mm"]}}
    if command != "record_comparison":
        raise ValueError("未知纸样操作")
    left, right = sorted((key(payload.get("first")), key(payload.get("second"))))
    if left == right:
        raise ValueError("至少需要两个独立纸样")
    comparisons = []
    for subject in (left, right):
        original = indexed.get(subject)
        if original is None or original.get("kind") != "imprint":
            raise ValueError("缺少透光勘验数据")
        comparisons.append(Imprint.parse(original))
    if comparisons[0].source == comparisons[1].source:
        raise ValueError("两个纸样不能使用同一图像出处")
    if right in pair_fences(records)[left]:
        raise ValueError("纸样关系已登记")
    verdict = payload.get("verdict")
    evidence = key(payload.get("worksheet"))
    if verdict not in ("same", "distinct") or evidence in indexed:
        raise ValueError("对照片号或结论无效")
    row = {"id": evidence, "kind": "decision", "left": left, "right": right, "verdict": verdict}
    return {"changes": [row], "response": {"pair": [left, right], "worksheet": evidence, "verdict": verdict}}
