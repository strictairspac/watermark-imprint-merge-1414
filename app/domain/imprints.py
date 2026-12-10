from collections import defaultdict
from dataclasses import dataclass
import re
import unicodedata


def key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z0-9-]{2,45}", value):
        raise ValueError("需要馆藏号或勘验编号")
    return value


def normalized(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 80:
        raise ValueError("字符转录无效")
    return "".join(ch for ch in unicodedata.normalize("NFKC", value).casefold() if ch.isalnum())


def millimeters(value):
    if type(value) is not int or not 1 <= value <= 500:
        raise ValueError("线距须为毫米整数")
    return value


@dataclass(frozen=True)
class Imprint:
    id: str
    relief: str
    marks: str
    spacing_mm: int
    motifs: frozenset
    source: str

    @classmethod
    def parse(cls, row):
        motifs = row["motifs"]
        if not isinstance(motifs, list) or not 1 <= len(motifs) <= 12:
            raise ValueError("纹样应为非空词表")
        marks = normalized(row["marks"])
        if not marks or row["relief"] not in ("felt", "wire"):
            raise ValueError("须记录透印面与文本")
        return cls(key(row["id"]), row["relief"], marks, millimeters(row["spacing_mm"]),
                   frozenset(normalized(value) for value in motifs), key(row["source"]))

    @property
    def canonical_marks(self):
        return self.marks[::-1] if self.relief == "felt" else self.marks


def pair_fences(records):
    by_sheet = defaultdict(dict)
    for row in records:
        if row.get("kind") == "decision" and row.get("verdict") in ("same", "distinct"):
            if isinstance(row.get("left"), str) and isinstance(row.get("right"), str):
                by_sheet[row["left"]][row["right"]] = row
                by_sheet[row["right"]][row["left"]] = row
    return by_sheet
