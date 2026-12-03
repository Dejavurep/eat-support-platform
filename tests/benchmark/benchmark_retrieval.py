import json
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, "app")
from knowledge import search_knowledge

BASE = Path(__file__).resolve().parent
QUESTIONS_FILE = BASE / "questions.json"
OUTPUT_FILE = BASE / "results" / "retrieval_results.json"

with QUESTIONS_FILE.open(encoding="utf-8") as f:
    questions = json.load(f)

report = []
supported = []
unsupported = []

for q in questions:
    results = search_knowledge(q["question"], limit=3)

    ranked = []
    for rank, result in enumerate(results, 1):
        ranked.append({
            "rank": rank,
            "id": result.get("id"),
            "title": result.get("title"),
            "version": result.get("version"),
            "score": result.get("score"),
            "confidence": result.get("confidence"),
            "matched_terms": result.get("matched_terms", [])
        })

    expected_titles = q["expected_titles"]
    expected_version = q.get("expected_version")

    if q.get("expected_none"):
        row = {
            "id": q["id"],
            "category": q["category"],
            "question": q["question"],
            "expected_none": True,
            "results": ranked
        }
        unsupported.append(row)
    else:
        def is_match(result):
            return (
                result["title"] in expected_titles
                and result["version"] == expected_version
            )

        top1 = bool(ranked and is_match(ranked[0]))
        top3 = any(is_match(result) for result in ranked)

        row = {
            "id": q["id"],
            "category": q["category"],
            "question": q["question"],
            "expected_titles": expected_titles,
            "expected_version": expected_version,
            "top1_match": top1,
            "top3_match": top3,
            "results": ranked
        }
        supported.append(row)

    report.append(row)

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
with OUTPUT_FILE.open("w", encoding="utf-8") as f:
    json.dump(report, f, indent=2, ensure_ascii=False)

top1_count = sum(row["top1_match"] for row in supported)
top3_count = sum(row["top3_match"] for row in supported)
confidence_counts = Counter(
    (row["results"][0]["confidence"] if row["results"] else "no_result")
    for row in unsupported
)

print("\n===== RETRIEVAL BENCHMARK SUMMARY =====")
print("Total questions:", len(questions))
print("Supported questions:", len(supported))
print("Unsupported questions:", len(unsupported))
print(f"Correct guide at rank 1: {top1_count}/{len(supported)} ({top1_count / len(supported) * 100:.1f}%)")
print(f"Correct guide in top 3:  {top3_count}/{len(supported)} ({top3_count / len(supported) * 100:.1f}%)")

print("\n===== TOP-1 MISSES =====")
for row in supported:
    if not row["top1_match"]:
        first = row["results"][0] if row["results"] else {}
        print(
            f'Q{row["id"]}: expected {row["expected_titles"]} '
            f'[{row["expected_version"]}] | got '
            f'{first.get("title", "NO RESULT")} '
            f'[{first.get("version", "-")}] '
            f'score={first.get("score", "-")} '
            f'confidence={first.get("confidence", "-")}'
        )

print("\n===== UNSUPPORTED QUESTION RESULTS =====")
for row in unsupported:
    first = row["results"][0] if row["results"] else {}
    print(
        f'Q{row["id"]}: {first.get("title", "NO RESULT")} '
        f'[{first.get("version", "-")}] '
        f'score={first.get("score", "-")} '
        f'confidence={first.get("confidence", "-")}'
    )

print("\nUnsupported top-result confidence:", dict(confidence_counts))
print("\nDetailed results saved to:", OUTPUT_FILE)
