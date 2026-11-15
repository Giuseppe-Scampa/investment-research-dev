"""All rows and original files are FICTIONAL. No real index data or permissions."""
from __future__ import annotations

import csv
from datetime import date
import hashlib
import io
import json

import pytest

from investresearch.quality import valid_isin
from investresearch.research_cli import main
from investresearch.research_pit_membership_events import (
    SCHEMA, RESULT, audit_pit_event_chain,
)


def fake_isin(n):
    base = "DE" + f"{n:09d}"
    return next(base + str(k) for k in range(10) if valid_isin(base + str(k)))


def make_source(root, name, effective, rows, *, base=False, rights="OPERATOR_REVIEWED_PERSONAL_NONCOMMERCIAL",
                published=None):
    doc = root / f"{name}_FICTIONAL_ORIGINAL.txt"
    original = f"FICTIONAL simulated notice {name} effective {effective}".encode()
    doc.write_bytes(original)
    trans = root / f"{name}_FICTIONAL_CSV.csv"
    fields = ["security_key","isin","venue","sector","asset_type",
              "oil_exposure","listing_date"]
    if not base:
        fields = ["action"] + fields
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    trans.write_text(buf.getvalue())
    return {
        "source_url":f"https://example.org/FICTIONAL-{name}",
        "original_published_on": published or effective,
        "original_effective_on":effective,
        "usage_rights":rights,
        "source_kind":"OFFICIAL_HISTORICAL_SNAPSHOT_OPERATOR_TRANSCRIBED",
        "original_path":str(doc),
        "original_sha256":hashlib.sha256(original).hexdigest(),
        "transcription_path":str(trans),
        "transcription_sha256":hashlib.sha256(trans.read_bytes()).hexdigest(),
    }


def row(n):
    return {"security_key":f"FICTIONAL_{n:03d}", "isin":fake_isin(n),
            "venue":"XETR", "sector":f"FICT_SECTOR{n%5}",
            "asset_type":"EQUITY","oil_exposure":"none",
            "listing_date":"2020-01-02"}


def sample(tmp_path, *, rights="OPERATOR_REVIEWED_PERSONAL_NONCOMMERCIAL"):
    private=tmp_path/"data/private"
    private.mkdir(parents=True)
    baseline=[row(n) for n in range(9)]
    remove={"action":"REMOVE",**baseline[0]}
    add={"action":"ADD",**row(9)}
    pack={
        "schema_version":SCHEMA, "market":"GERMANY",
        "baseline":make_source(private,"BASE","2021-06-30",baseline,base=True),
        "events":[make_source(private,"DAX_UPDATE","2021-09-20",
                              [remove,add],rights=rights,
                              published="2021-09-03")],
        "completeness_review":{
            "all_notices_accounted_for_operator_claim":True,
            "coverage_end":"2021-12-31",
            "reviewer_reference":"FICTIONAL_TEST_OPERATOR",
        },
    }
    file=private/"SOURCE_PACK.json"
    file.write_text(json.dumps(pack,sort_keys=True))
    return private,file,pack


def evaluate(private,file):
    return audit_pit_event_chain(file,private_root=private,first_anchors=4)


def test_real_calendar_asof_effective_and_reproducible_membership(tmp_path):
    private,file,_=sample(tmp_path)
    a=evaluate(private,file)
    assert a==evaluate(private,file)
    assert a["schema_version"]==RESULT
    assert a["market"]=="GERMANY"
    assert a["original_notice_count"]==1
    assert len(a["anchors"])==4
    assert a["anchors"][0]["member_count"]==9
    assert a["anchors"][1]["member_count"]==9
    assert a["anchors"][0]["roster_sha256"]==a["anchors"][1]["roster_sha256"]
    assert a["anchors"][2]["roster_sha256"]!=a["anchors"][1]["roster_sha256"]
    assert all(r["verified_source_rights"] is False for r in a["anchors"])
    assert a["complete_index_change_history_independently_verified"] is False
    assert a["eligible_for_64_name_v4_backtest"] is False
    assert a["trade_ready"] is False


def test_event_with_2021_september_effect_never_enters_2021_july(tmp_path):
    private,file,_=sample(tmp_path)
    d=evaluate(private,file)
    assert d["anchors"][0]["anchor"]=="2021-07-01"
    assert d["anchors"][0]["roster_sha256"]==d["anchors"][1]["roster_sha256"]
    assert d["anchors"][2]["roster_sha256"]!=d["anchors"][1]["roster_sha256"]


def test_operator_rights_denied_after_event_blocks_subsequent_anchors(tmp_path):
    private,file,_=sample(tmp_path,rights="RESTRICTED")
    d=evaluate(private,file)
    assert d["anchors"][0]["status"]=="REPLAYED_OPERATOR_ASSERTED_NOT_PIT_CERTIFIED"
    assert d["anchors"][2]["status"]=="BLOCKED_SOURCE_USAGE_RIGHTS"
    assert d["anchors"][3]["status"]=="BLOCKED_SOURCE_USAGE_RIGHTS"
    assert not d["eligible_for_64_name_v4_backtest"]


def test_index_notice_cannot_be_applied_before_publication(tmp_path):
    private,file,pack=sample(tmp_path)
    pack["events"][0]["original_published_on"]="2021-10-01"
    file.write_text(json.dumps(pack))
    with pytest.raises(ValueError,match="publication"):
        evaluate(private,file)


def test_original_sha_tampering_detected(tmp_path):
    private,file,pack=sample(tmp_path)
    doc=private/"DAX_UPDATE_FICTIONAL_ORIGINAL.txt"
    doc.write_text("NOT the original documentary evidence")
    with pytest.raises(ValueError,match="SHA-256"):
        evaluate(private,file)


def test_invalid_removal_blocks_instead_of_silent_replace(tmp_path):
    private,file,pack=sample(tmp_path)
    evt_csv=private/"DAX_UPDATE_FICTIONAL_CSV.csv"
    replaced=evt_csv.read_text().replace(fake_isin(0),fake_isin(77),1)
    evt_csv.write_text(replaced)
    pack["events"][0]["transcription_sha256"]=hashlib.sha256(evt_csv.read_bytes()).hexdigest()
    file.write_text(json.dumps(pack))
    with pytest.raises(ValueError,match="Unmatched"):
        evaluate(private,file)


def test_duplicated_same_effective_security_changes_block(tmp_path):
    private,file,pack=sample(tmp_path)
    row_data={"action":"REMOVE",**row(0)}
    another=make_source(private,"SAME_EFFECTIVE","2021-09-20",[row_data],
                        published="2021-09-03")
    pack["events"].append(another)
    file.write_text(json.dumps(pack))
    with pytest.raises(ValueError,match="Conflicting"):
        evaluate(private,file)


def test_historical_coverage_must_be_explicit_and_out_of_range_blocks(tmp_path):
    private,file,pack=sample(tmp_path)
    pack["completeness_review"]["coverage_end"]="2021-08-30"
    # Must first remove the effective 2021-09-20 notice from source pack
    # so an unsupported future event cannot be claimed as within coverage.
    pack["events"]=[]
    file.write_text(json.dumps(pack))
    d=evaluate(private,file)
    assert d["anchors"][0]["status"]=="REPLAYED_OPERATOR_ASSERTED_NOT_PIT_CERTIFIED"
    assert d["anchors"][2]["status"]=="BLOCKED_BASELINE_OR_COVERAGE"


def test_duplicate_json_manifest_key_is_not_silently_accepted(tmp_path):
    private,file,_=sample(tmp_path)
    raw=file.read_text()
    raw=raw.replace('"market": "GERMANY"', '"market": "GERMANY", "market": "ITALY"')
    file.write_text(raw)
    with pytest.raises(ValueError,match="Duplicate"):
        evaluate(private,file)


def test_cli_writes_private_only_and_never_overwrites(tmp_path,capsys):
    private,file,_=sample(tmp_path)
    output=private/"PIT_EVENTS_AUDIT.json"
    main(["pit-membership-events","--pack",str(file),
          "--private-root",str(private),
          "--first-anchors","4","--output",str(output)])
    data=json.loads(output.read_text())
    assert data["trade_ready"] is False
    assert data["original_notice_count"]==1
    assert "UNVERIFIED" in capsys.readouterr().out
    with pytest.raises(ValueError,match="NEW"):
        main(["pit-membership-events","--pack",str(file),
              "--private-root",str(private),
              "--first-anchors","4","--output",str(output)])


def test_event_row_order_does_not_change_index_membership(tmp_path):
    private, file, pack = sample(tmp_path)
    original = evaluate(private, file)["anchors"][2]["roster_sha256"]
    csvfile = private/"DAX_UPDATE_FICTIONAL_CSV.csv"
    rows = csvfile.read_text().splitlines()
    # First row is the original strict schema, followed by REMOVE and ADD.
    csvfile.write_text("\n".join([rows[0], rows[2], rows[1]]) + "\n")
    pack["events"][0]["transcription_sha256"] = hashlib.sha256(csvfile.read_bytes()).hexdigest()
    file.write_text(json.dumps(pack))
    changed = evaluate(private, file)["anchors"][2]["roster_sha256"]
    assert changed == original


def test_conflicting_sector_in_removal_cannot_silently_delete_original(tmp_path):
    private, file, pack = sample(tmp_path)
    csvfile = private/"DAX_UPDATE_FICTIONAL_CSV.csv"
    csvfile.write_text(csvfile.read_text().replace("FICT_SECTOR0", "FICT_WRONG", 1))
    pack["events"][0]["transcription_sha256"] = hashlib.sha256(csvfile.read_bytes()).hexdigest()
    file.write_text(json.dumps(pack))
    with pytest.raises(ValueError, match="conflicting"):
        evaluate(private, file)
