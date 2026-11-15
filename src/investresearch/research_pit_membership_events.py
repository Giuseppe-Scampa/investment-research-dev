"""Offline historical index membership reconstruction from ORIGINAL dated change notices.

This module never discovers original sources, prices, licence rights, or trading
signals. It tests a user-supplied baseline and independently dated ADD/REMOVE
notices, always labels the result OPERATOR_REPLAY_UNCERTIFIED.
"""
from __future__ import annotations

import csv
from datetime import date
import hashlib
import io
import json
from pathlib import Path

from .research_pit_multi_market import (
    VENUES, FIELDS, RIGHTS, SOURCE_KINDS, _bytes, _iso, _roster,
    _private_file, _source_url, write_private_pit_audit,
)
from .research_historical_validation_v2 import preregistered_anchors
from .research_historical_validation_v3 import v3_protocol

SCHEMA = "R004_PIT_MEMBERSHIP_EVENTS_V1"
RESULT = "R004_PIT_EVENT_CHAIN_REPLAY_AUDIT_V1"
CHANGES = ("action",) + FIELDS
MAX_EVENTS = 240
MAX_ROWS = 20000
MAX_MANIFEST_BYTES = 150_000


def _read_json_strict(raw: bytes):
    def unique(pairs):
        d = {}
        for key, val in pairs:
            if key in d:
                raise ValueError("Duplicate event chain source key")
            d[key] = val
        return d
    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid event-chain JSON") from exc


def _source(spec, *, baseline, market, private_root, after=None):
    fields = {"source_url", "original_published_on", "original_effective_on",
              "usage_rights", "source_kind", "original_path", "original_sha256",
              "transcription_path", "transcription_sha256"}
    if not isinstance(spec, dict) or set(spec) != fields:
        raise ValueError("Incomplete source notice provenance")
    _source_url(spec["source_url"])
    if spec["source_kind"] not in SOURCE_KINDS or spec["usage_rights"] not in RIGHTS:
        raise ValueError("Unsupported documentary source or rights claim")
    published = _iso(spec["original_published_on"])
    effective = _iso(spec["original_effective_on"])
    if (published > effective or (after is not None and effective <= after)
            or published.year < 1990):
        raise ValueError("Future publication / unordered membership effective date")
    original = _bytes(spec["original_path"], spec["original_sha256"], private_root)
    trans = _bytes(spec["transcription_path"], spec["transcription_sha256"], private_root)
    if spec["original_sha256"] == spec["transcription_sha256"]:
        raise ValueError("Original document and membership transcription cannot be identical")
    if baseline:
        roster = _roster(trans, market, effective)
        return effective, published, spec, roster
    try:
        reader = csv.DictReader(io.StringIO(trans.decode("utf-8-sig")))
    except UnicodeError as exc:
        raise ValueError("Change notice must be UTF-8") from exc
    if tuple(reader.fieldnames or ()) != CHANGES:
        raise ValueError("Change notice CSV schema drift")
    rows = []
    for row in reader:
        if (len(rows) >= MAX_ROWS or None in row
                or any(value is None for value in row.values())
                or row["action"] not in ("ADD", "REMOVE")):
            raise ValueError("Malformed index membership event")
        # Validate the full row against the existing equity/ISIN/venue parser.
        one = io.StringIO(newline="")
        writer = csv.DictWriter(one, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerow({key: row[key] for key in FIELDS})
        _roster(one.getvalue().encode(), market, effective)
        rows.append(row)
    if not rows:
        raise ValueError("Original notice has no review changes; use explicit no-change source")
    keys = [r["security_key"] for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate issuer transition in same notice")
    return effective, published, spec, rows


def audit_pit_event_chain(pack_path: Path, *, private_root: Path,
                          first_anchors: int = 12) -> dict:
    if type(first_anchors) is not int or not 1 <= first_anchors <= 37:
        raise ValueError("Only first 1..37 frozen V3 anchors supported")
    p = _private_file(pack_path, private_root)
    raw = p.read_bytes()
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("Event chain source pack too large")
    pack = _read_json_strict(raw)
    if (not isinstance(pack, dict) or set(pack) !=
            {"schema_version", "market", "baseline", "events", "completeness_review"}
            or pack["schema_version"] != SCHEMA or pack["market"] not in VENUES
            or not isinstance(pack["events"], list)
            or not 0 <= len(pack["events"]) <= MAX_EVENTS):
        raise ValueError("Historical original baseline and change chain required")
    market = pack["market"]
    completeness = pack["completeness_review"]
    if (not isinstance(completeness, dict) or set(completeness) !=
            {"all_notices_accounted_for_operator_claim", "coverage_end",
             "reviewer_reference"} or
            completeness["all_notices_accounted_for_operator_claim"] is not True
            or not isinstance(completeness["reviewer_reference"], str)
            or not 8 <= len(completeness["reviewer_reference"]) <= 128):
        raise ValueError("Original membership change coverage needs an explicit operator claim")
    cover_end = _iso(completeness["coverage_end"])
    base_date, pub, baseline, members = _source(
        pack["baseline"], baseline=True, market=market, private_root=private_root)
    members = {r["security_key"]: r for r in members}
    notices = []
    same_effective_keys = set()
    for spec in pack["events"]:
        eff, published, src, changes = _source(
            spec, baseline=False, market=market, private_root=private_root,
            after=base_date)
        if eff > cover_end:
            raise ValueError("Change notice effective beyond operator coverage")
        for row in changes:
            k = (eff, row["security_key"])
            if k in same_effective_keys:
                raise ValueError("Conflicting source notices for same historical identity")
            same_effective_keys.add(k)
        notices.append((eff, published, src, changes))
    notices.sort(key=lambda x: (x[0], x[2]["original_sha256"]))
    protocol, digest = v3_protocol()
    anchors = preregistered_anchors(
        ["XNYS", "XNAS", "XMIL", "XPAR", "XETR"], protocol)[:first_anchors]
    outputs = []
    cursor = 0
    rights_ok = baseline["usage_rights"] == "OPERATOR_REVIEWED_PERSONAL_NONCOMMERCIAL"
    for anchor in anchors:
        t = _iso(anchor)
        if t < base_date or t > cover_end:
            outputs.append({"anchor":anchor, "status":"BLOCKED_BASELINE_OR_COVERAGE",
                            "member_count":0, "roster_sha256":None,
                            "verified_source_rights":False})
            continue
        while cursor < len(notices) and notices[cursor][0] <= t:
            eff, published, source, changes = notices[cursor]
            if published > eff:
                raise ValueError("Future historical notice publication")
            # Apply every original notice atomically to a cloned roster.
            changed = dict(members)
            # Original change notices may list additions before removals.
            # Apply removals first so row ordering cannot manufacture a
            # history failure or produce a different as-of membership.
            for row in (x for x in changes if x["action"] == "REMOVE"):
                key = row["security_key"]
                old = changed.get(key)
                if old is None or any(old[field] != row[field] for field in FIELDS):
                    raise ValueError("Unmatched or conflicting historical index removal")
                del changed[key]
            for row in (x for x in changes if x["action"] == "ADD"):
                key = row["security_key"]
                if key in changed or any(x["isin"] == row["isin"]
                                          for x in changed.values()):
                    raise ValueError("Issuer/ISIN already present in historical baseline")
                changed[key] = {k:row[k] for k in FIELDS}
            members = changed
            rights_ok &= source["usage_rights"] == "OPERATOR_REVIEWED_PERSONAL_NONCOMMERCIAL"
            cursor += 1
        serialized = json.dumps(
            [{k: v[k] for k in FIELDS} for _, v in sorted(members.items())],
            ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
        outputs.append({
            "anchor":anchor,
            "status":"REPLAYED_OPERATOR_ASSERTED_NOT_PIT_CERTIFIED" if rights_ok
                     else "BLOCKED_SOURCE_USAGE_RIGHTS",
            "member_count":len(members),
            "roster_sha256":hashlib.sha256(serialized).hexdigest(),
            "verified_source_rights":False,
        })
    return {
        "schema_version":RESULT, "market":market,
        "scope":"OFFLINE_MEMBERSHIP_EVENT_REPLAY_NO_RETURNS",
        "original_event_pack_sha256":hashlib.sha256(raw).hexdigest(),
        "frozen_v3_protocol_sha256":digest,
        "baseline_original_sha256":baseline["original_sha256"],
        "original_notice_count":len(notices),
        "operator_claimed_coverage_until":cover_end.isoformat(),
        "anchors":outputs,
        "complete_index_change_history_independently_verified":False,
        "original_published_at_time_independently_verified":False,
        "source_licence_independently_verified":False,
        "security_identity_and_terminal_payoffs_verified":False,
        "all_real_prices_available":False,
        "eligible_for_64_name_v4_backtest":False,
        "predictive_edge_certified":False,
        "trade_ready":False,
    }
