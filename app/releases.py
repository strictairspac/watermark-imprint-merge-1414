import hashlib
from collections import OrderedDict
from threading import Lock

from app.errors import Conflict, Missing
from app.inventory import change_number, rows_at_head, snapshot_digest
from app.jsoncodec import dump, integer, load
from app.policies import get
from app.postings import build

# A published snapshot is immutable, so verified rows can be reused across requests.
# Each reuse still fingerprints the stored rows and falls back to the full checksum
# verification whenever the stored bytes changed.
_CACHE = OrderedDict()
_CACHE_LOCK = Lock()
_CACHE_SIZE = 16


def _database_path(db):
    row = db.execute("PRAGMA database_list").fetchone()
    return row[2] if row else ""


def _stored_fingerprint(db, generation):
    """Cheap digest over stored row bytes, detects any storage divergence."""
    digest = hashlib.sha256()
    for row in db.execute(
            "SELECT document_id,sequence,body FROM release_documents "
            "WHERE generation=? ORDER BY document_id", (generation,)):
        digest.update(row[0].encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(row[1]).encode("ascii"))
        digest.update(b"\0")
        digest.update(row[2].encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _cached_rows(db, release):
    path = _database_path(db)
    if not path:
        return None
    cache_key = (path, release["generation"], release["checksum"])
    with _CACHE_LOCK:
        entry = _CACHE.get(cache_key)
    if entry is None:
        return None
    if _stored_fingerprint(db, release["generation"]) != entry[0]:
        return None
    with _CACHE_LOCK:
        _CACHE.move_to_end(cache_key)
    return entry[1]


def _remember(path, release, fingerprint, rows):
    cache_key = (path, release["generation"], release["checksum"])
    with _CACHE_LOCK:
        _CACHE[cache_key] = (fingerprint, rows)
        _CACHE.move_to_end(cache_key)
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)


def active(db):
    row = db.execute("SELECT releases.* FROM releases JOIN live USING(generation)").fetchone()
    return dict(row) if row else None


def require_generation(db, expected):
    integer(expected, "expected_generation")
    current = active(db)
    observed = current["generation"] if current else 0
    if observed != expected:
        raise Conflict("Publication changed", details={"generation": observed})
    return current


def get_release(db, generation):
    integer(generation, "generation", 1)
    row = db.execute("SELECT * FROM releases WHERE generation=?", (generation,)).fetchone()
    if row is None:
        raise Missing("Release does not exist")
    return dict(row)


def all_releases(db):
    return [dict(row) for row in db.execute("SELECT * FROM releases ORDER BY generation DESC LIMIT 100")]


def materialized(db, generation):
    return [(row["document_id"], row["sequence"], load(row["body"])) for row in db.execute(
        "SELECT * FROM release_documents WHERE generation=? ORDER BY document_id", (generation,))]


def checked_snapshot(db, release):
    generation = release["generation"]
    cached = _cached_rows(db, release)
    if cached is not None:
        return cached
    rows = materialized(db, generation)
    if snapshot_digest(rows) != release["checksum"]:
        raise Conflict("Published snapshot does not match its checksum")
    path = _database_path(db)
    if path:
        _remember(path, release, _stored_fingerprint(db, generation), rows)
    return rows


def publish(db, revision, expected, actor, reason="publish", target=None):
    previous = require_generation(db, expected)
    get(db, revision)
    if target is None:
        records = rows_at_head(db)
    else:
        template = checked_snapshot(db, get_release(db, target))
        current_by_id = {key: (seq, body) for key, seq, body in rows_at_head(db)}
        # A new value, ACL or withdrawal supersedes the historical value even during rollback.
        records = [(key, *current_by_id[key]) for key, _, _ in template if key in current_by_id]
    signature = snapshot_digest(records)
    high_water = change_number(db)
    if previous and reason == "publish" and all(
        previous[key] == value for key, value in
        (("checksum", signature), ("revision", revision), ("high_water", high_water))
    ):
        return previous
    generation = db.execute(
        "INSERT INTO releases(revision,parent,high_water,checksum,reason,actor) VALUES (?,?,?,?,?,?)",
        (revision, previous["generation"] if previous else None, high_water, signature, reason, actor)
    ).lastrowid
    db.executemany("INSERT INTO release_documents VALUES (?,?,?,?)",
                   [(generation, key, sequence, dump(body)) for key, sequence, body in records])
    build(db, generation, previous["generation"] if previous else None, records)
    db.execute("INSERT INTO live VALUES (1,?) ON CONFLICT(singleton) DO UPDATE SET generation=excluded.generation",
               (generation,))
    return get_release(db, generation)
