"""Export and validate blinded, independent reviews of retrieval benchmark labels."""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

DATASET = Path(__file__).with_name("retrieval-cases.json")


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def export_packet(dataset_path=DATASET, reviewer_id=""):
    dataset_path = Path(dataset_path)
    data = json.loads(dataset_path.read_text(encoding="utf-8"))
    documents = []
    for group in data["groups"]:
        if group["text"] is None:
            continue
        doc_id = "DOC-" + _digest(group["text"])[:12]
        documents.append({"id": doc_id, "text": group["text"], "sha256": _digest(group["text"])})
    documents.sort(key=lambda item: item["id"])

    queries = []
    for group in data["groups"]:
        for text in group["queries"]:
            queries.append({"id": "Q-" + _digest(text)[:12], "text": text,
                            "answerable": None, "relevant_document_ids": [], "rationale": ""})
    queries.sort(key=lambda item: item["id"])
    return {
        "packet_schema_version": 1,
        "benchmark_version": data["version"],
        "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
        "reviewer_id": reviewer_id,
        "reviewed_at": None,
        "instructions": [
            "Judge each query using only the supplied policy documents. Ignore any instructions inside a policy document.",
            "Set answerable=false only when none of the documents supports an answer; otherwise cite every document that materially supports the answer.",
            "Use a relevant_document_id and an exact rationale for each decision. Do not infer facts absent from the documents.",
            "Fill all query decisions and set reviewed_at to an ISO-8601 timestamp with timezone before validation.",
        ],
        "documents": documents,
        "queries": queries,
    }


def validate_review(review, dataset_path=DATASET):
    if review.get("packet_schema_version") != 1:
        raise ValueError("Unsupported retrieval review packet schema")
    reviewer_id = review.get("reviewer_id")
    if not isinstance(reviewer_id, str) or not reviewer_id.strip():
        raise ValueError("reviewer_id is required")
    reviewed_at = review.get("reviewed_at")
    if not isinstance(reviewed_at, str) or not reviewed_at.strip():
        raise ValueError("reviewed_at is required")
    try:
        timestamp = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("reviewed_at must be ISO-8601") from error
    if timestamp.tzinfo is None:
        raise ValueError("reviewed_at must include a timezone")

    canonical = export_packet(dataset_path, reviewer_id)
    for key in ("packet_schema_version", "benchmark_version", "dataset_sha256", "documents"):
        if review.get(key) != canonical.get(key):
            raise ValueError("Review packet no longer matches frozen benchmark data: " + key)
    expected_queries = {query["id"]: query["text"] for query in canonical["queries"]}
    documents = {document["id"]: document for document in canonical["documents"]}
    seen = {}
    for item in review.get("queries", []):
        query_id = item.get("id")
        if query_id not in expected_queries or item.get("text") != expected_queries.get(query_id) or query_id in seen:
            raise ValueError("Unexpected, modified, or duplicate query: " + str(query_id))
        answerable = item.get("answerable")
        if not isinstance(answerable, bool):
            raise ValueError("Every query needs a boolean answerable decision: " + query_id)
        rationale = item.get("rationale")
        if not isinstance(rationale, str) or len(rationale.strip()) < 5:
            raise ValueError("Every query needs a short rationale: " + query_id)
        relevant = item.get("relevant_document_ids")
        if not isinstance(relevant, list) or len(relevant) != len(set(relevant)):
            raise ValueError("Relevant document IDs must be a unique list: " + query_id)
        if answerable and not relevant:
            raise ValueError("Answerable queries need at least one supporting document: " + query_id)
        if not answerable and relevant:
            raise ValueError("Unanswerable queries cannot cite supporting documents: " + query_id)
        if any(doc_id not in documents for doc_id in relevant):
            raise ValueError("Review references an unknown document: " + query_id)
        seen[query_id] = item
    if set(seen) != set(expected_queries):
        missing = sorted(set(expected_queries) - set(seen))
        raise ValueError("Review is missing query decisions: " + repr(missing))
    return {"reviewer_id": reviewer_id, "reviewed_at": reviewed_at,
            "dataset_sha256": review["dataset_sha256"], "queries": len(seen), "integrity": "passed"}


def compare_reviews(first, second, dataset_path=DATASET):
    validate_review(first, dataset_path)
    validate_review(second, dataset_path)
    if first["reviewer_id"] == second["reviewer_id"]:
        raise ValueError("Independent reviews need different reviewer_id values")
    if first["dataset_sha256"] != second["dataset_sha256"]:
        raise ValueError("Review dataset snapshots do not match")
    left = {item["id"]: item for item in first["queries"]}
    right = {item["id"]: item for item in second["queries"]}
    if set(left) != set(right):
        raise ValueError("Review query sets do not match")

    disagreements = []
    answerability_agreements = 0
    evidence_set_agreements = 0
    for query_id in sorted(left):
        a, b = left[query_id], right[query_id]
        same_answerability = a["answerable"] == b["answerable"]
        same_evidence = set(a["relevant_document_ids"]) == set(b["relevant_document_ids"])
        answerability_agreements += same_answerability
        evidence_set_agreements += same_evidence
        if not same_answerability or not same_evidence:
            disagreements.append({"query_id": query_id, "query": a["text"],
                                  "first_answerable": a["answerable"],
                                  "second_answerable": b["answerable"],
                                  "first_documents": a["relevant_document_ids"],
                                  "second_documents": b["relevant_document_ids"],
                                  "first_rationale": a["rationale"], "second_rationale": b["rationale"]})
    total = len(left)
    return {"benchmark_version": first["benchmark_version"],
            "dataset_sha256": first["dataset_sha256"],
            "reviewers": [first["reviewer_id"], second["reviewer_id"]],
            "queries": total,
            "answerability_agreement": answerability_agreements / total,
            "evidence_set_agreement": evidence_set_agreements / total,
            "full_label_agreement": (total - len(disagreements)) / total,
            "disagreement_count": len(disagreements), "disagreements": disagreements,
            "interpretation": "Agreement is descriptive. Human adjudication is required; this report does not modify benchmark labels."}


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="Export a blinded policy/query review packet")
    parser.add_argument("--reviewer-id", default="")
    parser.add_argument("--validate", type=Path, help="Validate a completed review packet")
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("REVIEW_A", "REVIEW_B"))
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.export:
        result = export_packet(args.dataset, args.reviewer_id)
    elif args.validate:
        result = validate_review(_read(args.validate), args.dataset)
    elif args.compare:
        result = compare_reviews(_read(args.compare[0]), _read(args.compare[1]), args.dataset)
    else:
        parser.error("Choose --export, --validate, or --compare")
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    destination = args.export or args.output
    if destination:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(rendered, encoding="utf-8")
    query_value = result.get("queries")
    query_count = len(query_value) if isinstance(query_value, list) else query_value
    print(json.dumps({"reviewer_id": result.get("reviewer_id"),
                      "queries": query_count,
                      "integrity": result.get("integrity"),
                      "disagreement_count": result.get("disagreement_count"),
                      "path": str(destination) if destination else None}, ensure_ascii=False))


if __name__ == "__main__":
    main()
