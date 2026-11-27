import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from evaluation.retrieval_review import DATASET, compare_reviews, export_packet, validate_review


def complete_review(reviewer_id, change_first=False):
    packet = export_packet(reviewer_id=reviewer_id)
    packet["reviewed_at"] = "2026-11-26T12:00:00Z"
    source = json.loads(DATASET.read_text(encoding="utf-8"))
    doc_ids = {doc["text"]: doc["id"] for doc in packet["documents"]}
    query_ids = {query["text"]: query for query in packet["queries"]}
    for group in source["groups"]:
        for text in group["queries"]:
            query = query_ids[text]
            query["answerable"] = group["text"] is not None
            query["relevant_document_ids"] = [doc_ids[group["text"]]] if group["text"] is not None else []
            query["rationale"] = "The cited policy text directly addresses the query." if group["text"] else "No provided policy contains evidence for this query."
    if change_first:
        query = packet["queries"][0]
        if query["answerable"]:
            query["answerable"] = False
            query["relevant_document_ids"] = []
        else:
            query["answerable"] = not query["answerable"]
            query["relevant_document_ids"] = [packet["documents"][0]["id"]]
    return packet


def test_blind_packet_hides_group_split_and_gold_labels():
    packet = export_packet(reviewer_id="reviewer-a")
    assert len(packet["queries"]) == 36
    assert len(packet["documents"]) == 10
    encoded = json.dumps(packet, ensure_ascii=False)
    assert '"split"' not in encoded
    assert '"groups"' not in encoded
    assert '"answerable": true' not in encoded
    assert '"answerable": false' not in encoded
    assert all(item["answerable"] is None and item["relevant_document_ids"] == [] for item in packet["queries"])


def test_valid_complete_review_and_independent_comparison():
    first = complete_review("reviewer-a")
    second = complete_review("reviewer-b")
    assert validate_review(first)["queries"] == 36
    result = compare_reviews(first, second)
    assert result["full_label_agreement"] == 1
    assert result["disagreement_count"] == 0
    result = compare_reviews(first, complete_review("reviewer-c", change_first=True))
    assert result["disagreement_count"] == 1
    assert "does not modify benchmark labels" in result["interpretation"]


def test_review_requires_complete_slots_valid_rationale_and_document_mapping():
    packet = complete_review("reviewer-a")
    with pytest.raises(ValueError, match="missing query decisions"):
        validate_review({**packet, "queries": packet["queries"][:-1]})
    packet = complete_review("reviewer-a")
    packet["queries"][0]["rationale"] = ""
    with pytest.raises(ValueError, match="short rationale"):
        validate_review(packet)
    packet = complete_review("reviewer-a")
    answerable = next(item for item in packet["queries"] if item["answerable"])
    answerable["relevant_document_ids"] = ["DOC-invalid"]
    with pytest.raises(ValueError, match="unknown document"):
        validate_review(packet)
    packet = complete_review("reviewer-a")
    unanswerable = next(item for item in packet["queries"] if not item["answerable"])
    unanswerable["relevant_document_ids"] = [packet["documents"][0]["id"]]
    with pytest.raises(ValueError, match="cannot cite supporting documents"):
        validate_review(packet)


def test_changed_source_snapshot_or_query_is_rejected():
    packet = complete_review("reviewer-a")
    packet["documents"][0]["text"] += "修改"
    with pytest.raises(ValueError, match="documents"):
        validate_review(packet)
    packet = complete_review("reviewer-a")
    packet["queries"][0]["text"] += "修改"
    with pytest.raises(ValueError, match="modified"):
        validate_review(packet)


def test_reviews_must_be_independent_and_use_same_snapshot():
    first = complete_review("reviewer-a")
    with pytest.raises(ValueError, match="different reviewer_id"):
        compare_reviews(first, copy.deepcopy(first))
    second = complete_review("reviewer-b")
    second["dataset_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="dataset_sha256"):
        compare_reviews(first, second)


def test_cli_exports_packet_without_labels():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "review.json"
        result = subprocess.run([sys.executable, "-m", "evaluation.retrieval_review", "--export", str(path),
                                 "--reviewer-id", "reviewer-cli"], cwd=Path(__file__).parents[1],
                                capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        assert result.returncode == 0, result.stderr
        packet = json.loads(path.read_text(encoding="utf-8"))
        assert packet["reviewer_id"] == "reviewer-cli"
        assert len(packet["queries"]) == 36
        assert '"split"' not in path.read_text(encoding="utf-8")
