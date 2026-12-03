import json
import sys
from datetime import datetime
from pathlib import Path
from collections import Counter

BASE = Path(__file__).resolve().parent
PROJECT = BASE.parent.parent

sys.path.insert(0, str(PROJECT / "app"))
from knowledge import search_knowledge

QUESTIONS_FILE = BASE / "questions.json"
BASELINE_FILE = BASE / "results" / "retrieval_results.json"
RUNS_DIR = BASE / "results" / "runs"

# Additional targeted regression cases.
REGRESSION_TESTS = [
    {
        "id": "M01",
        "group": "memu",
        "question": "MEmu instances are stuck at 59% after an upgrade.",
        "titles": ["Resolving Emulator and ESB Issues"],
        "version": "new-ui",
    },
    {
        "id": "M02",
        "group": "memu",
        "question": "MEmu gets stuck at 59% when starting.",
        "titles": ["Resolving Emulator and ESB Issues"],
        "version": "new-ui",
    },
    {
        "id": "M03",
        "group": "memu",
        "question": "MEmu stopped opening after a Windows update.",
        "titles": ["Resolving Emulator and ESB Issues"],
        "version": "new-ui",
    },
    {
        "id": "M04",
        "group": "memu",
        "question": "MEmu stopped opening after the recent Evony update.",
        "titles": ["Memu & Bluestacks Issues"],
        "version": "original",
    },
    {
        "id": "A01",
        "group": "adb",
        "question": "How do I find the MEmu ADB port?",
        "titles": ["MEmu Guide"],
        "version": "new-ui",
    },
    {
        "id": "A02",
        "group": "adb",
        "question": "What are the ADB ports for four MEmu instances?",
        "titles": ["MEmu Guide"],
        "version": "new-ui",
    },
    {
        "id": "M05",
        "group": "memu",
        "question": "How do I install and configure MEmu for ESB?",
        "titles": ["MEmu Guide"],
        "version": "new-ui",
    },
    {
        "id": "M06",
        "group": "memu",
        "question": "How do I use ESB with MEmu?",
        "titles": ["MEmu Guide"],
        "version": "new-ui",
    },
    {
        "id": "T01",
        "group": "topic",
        "question": "How do I download and install an ESB update?",
        "titles": ["How to Update"],
        "version": "new-ui",
    },
    {
        "id": "T02",
        "group": "topic",
        "question": "How do I configure LD Player 4 for ESB?",
        "titles": ["LD Player 4 Guide"],
        "version": "original",
    },
    {
        "id": "T03",
        "group": "topic",
        "question": "How do I configure Connection IP when running Bluestacks on another machine?",
        "titles": ["The Connection IP Guide"],
        "version": "original",
    },
    {
        "id": "T04",
        "group": "topic",
        "question": "How do I configure Webshare proxies using the New UI?",
        "titles": ["Proxy Guide"],
        "version": "new-ui",
    },
    {
        "id": "T05",
        "group": "topic",
        "question": "How do I run ESB from the command line in headless mode?",
        "titles": ["Emulator Automation CLI User Guide"],
        "version": "new-ui",
    },
    {
        "id": "T06",
        "group": "topic",
        "question": "How do I use the Remote Dashboard to manage devices, charts and sub-users?",
        "titles": ["How to Use"],
        "version": "new-ui",
    },
]


def load_json(path):
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def ranked_results(question, limit=5):
    results = search_knowledge(question, limit=limit)
    return [
        {
            "rank": rank,
            "id": result.get("id"),
            "title": result.get("title"),
            "version": result.get("version"),
            "score": result.get("score"),
            "confidence": result.get("confidence"),
            "matched_terms": result.get("matched_terms", []),
        }
        for rank, result in enumerate(results, 1)
    ]


def matches_expected(result, titles, version):
    return (
        result.get("title") in titles
        and result.get("version") == version
    )


def evaluate_supported(question, results):
    expected_titles = question["expected_titles"]
    expected_version = question.get("expected_version")

    top1 = bool(
        results
        and matches_expected(
            results[0], expected_titles, expected_version
        )
    )

    top3 = any(
        matches_expected(result, expected_titles, expected_version)
        for result in results[:3]
    )

    return {
        "id": question["id"],
        "category": question["category"],
        "question": question["question"],
        "expected_titles": expected_titles,
        "expected_version": expected_version,
        "top1_match": top1,
        "top3_match": top3,
        "results": results,
    }


def main():
    questions = load_json(QUESTIONS_FILE)
    if questions is None:
        raise FileNotFoundError(QUESTIONS_FILE)

    baseline = load_json(BASELINE_FILE)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = RUNS_DIR / timestamp
    run_dir.mkdir(parents=True, exist_ok=False)

    supported = []
    unsupported = []
    benchmark_failures = []

    print("\nRunning 60-question benchmark...")
    for question in questions:
        results = ranked_results(question["question"])

        if question.get("expected_none"):
            first = results[0] if results else {}
            rejected = (
                not results
                or first.get("confidence") == "low"
            )

            row = {
                "id": question["id"],
                "category": question["category"],
                "question": question["question"],
                "expected_none": True,
                "rejected_by_confidence": rejected,
                "results": results,
            }
            unsupported.append(row)

            if not rejected:
                benchmark_failures.append({
                    "type": "unsupported_not_rejected",
                    **row,
                })
        else:
            row = evaluate_supported(question, results)
            supported.append(row)

            if not row["top1_match"]:
                benchmark_failures.append({
                    "type": "benchmark_top1_miss",
                    **row,
                })

    print("Running targeted regression tests...")
    regression_results = []

    for test in REGRESSION_TESTS:
        results = ranked_results(test["question"])

        top1 = bool(
            results
            and matches_expected(
                results[0], test["titles"], test["version"]
            )
        )
        top3 = any(
            matches_expected(
                result, test["titles"], test["version"]
            )
            for result in results[:3]
        )

        row = {
            **test,
            "top1_match": top1,
            "top3_match": top3,
            "results": results,
        }
        regression_results.append(row)

        if not top1:
            benchmark_failures.append({
                "type": "regression_top1_miss",
                **row,
            })

    top1_count = sum(row["top1_match"] for row in supported)
    top3_count = sum(row["top3_match"] for row in supported)
    unsupported_rejected = sum(
        row["rejected_by_confidence"] for row in unsupported
    )

    regression_top1 = sum(
        row["top1_match"] for row in regression_results
    )
    regression_top3 = sum(
        row["top3_match"] for row in regression_results
    )

    confidence_counts = Counter(
        result["confidence"]
        for row in unsupported
        for result in row["results"][:1]
    )

    baseline_comparison = None
    if baseline:
        baseline_supported = [
            row for row in baseline
            if not row.get("expected_none")
        ]

        baseline_top1 = sum(
            row.get("top1_match", False)
            for row in baseline_supported
        )
        baseline_top3 = sum(
            row.get("top3_match", False)
            for row in baseline_supported
        )

        baseline_comparison = {
            "baseline_file": str(BASELINE_FILE),
            "baseline_supported": len(baseline_supported),
            "baseline_top1": baseline_top1,
            "baseline_top3": baseline_top3,
            "current_top1": top1_count,
            "current_top3": top3_count,
            "top1_change": top1_count - baseline_top1,
            "top3_change": top3_count - baseline_top3,
        }

    summary = {
        "run_timestamp": timestamp,
        "benchmark": {
            "total_questions": len(questions),
            "supported": len(supported),
            "unsupported": len(unsupported),
            "top1_correct": top1_count,
            "top1_accuracy_percent": round(
                100 * top1_count / len(supported), 1
            ) if supported else 0,
            "top3_correct": top3_count,
            "top3_accuracy_percent": round(
                100 * top3_count / len(supported), 1
            ) if supported else 0,
        },
        "unsupported": {
            "rejected": unsupported_rejected,
            "total": len(unsupported),
            "rejection_accuracy_percent": round(
                100 * unsupported_rejected / len(unsupported), 1
            ) if unsupported else 0,
            "top1_confidence_distribution": dict(confidence_counts),
        },
        "regression": {
            "total": len(regression_results),
            "top1_correct": regression_top1,
            "top3_correct": regression_top3,
            "top1_accuracy_percent": round(
                100 * regression_top1 / len(regression_results), 1
            ) if regression_results else 0,
        },
        "baseline_comparison": baseline_comparison,
        "failure_count": len(benchmark_failures),
    }

    complete_results = {
        "benchmark": supported + unsupported,
        "regression": regression_results,
    }

    (run_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (run_dir / "retrieval_results.json").write_text(
        json.dumps(complete_results, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (run_dir / "failures.json").write_text(
        json.dumps(benchmark_failures, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    lines = [
        "EAT SUPPORT AGENT - RETRIEVAL TEST REPORT",
        "=" * 55,
        f"Run: {timestamp}",
        "",
        "60-QUESTION BENCHMARK",
        f"Total: {len(questions)}",
        f"Supported: {len(supported)}",
        f"Unsupported: {len(unsupported)}",
        f"Top-1: {top1_count}/{len(supported)} "
        f"({summary['benchmark']['top1_accuracy_percent']}%)",
        f"Top-3: {top3_count}/{len(supported)} "
        f"({summary['benchmark']['top3_accuracy_percent']}%)",
        "",
        "UNSUPPORTED QUESTION REJECTION",
        f"Rejected: {unsupported_rejected}/{len(unsupported)}",
        f"Top-result confidence: {dict(confidence_counts)}",
        "",
        "TARGETED REGRESSION TESTS",
        f"Top-1: {regression_top1}/{len(regression_results)}",
        f"Top-3: {regression_top3}/{len(regression_results)}",
        "",
        "FAILURES",
        f"Total: {len(benchmark_failures)}",
    ]

    if baseline_comparison:
        lines.extend([
            "",
            "COMPARISON WITH ORIGINAL BASELINE",
            f"Baseline Top-1: {baseline_top1}/{len(baseline_supported)}",
            f"Current Top-1: {top1_count}/{len(supported)}",
            f"Top-1 change: {top1_count - baseline_top1:+}",
            f"Baseline Top-3: {baseline_top3}/{len(baseline_supported)}",
            f"Current Top-3: {top3_count}/{len(supported)}",
            f"Top-3 change: {top3_count - baseline_top3:+}",
        ])

    lines.extend([
        "",
        "REPORT FILES",
        f"Folder: {run_dir}",
        "summary.json",
        "summary.txt",
        "retrieval_results.json",
        "failures.json",
    ])

    (run_dir / "summary.txt").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )

    print("\n" + "\n".join(lines))

    if benchmark_failures:
        print("\n===== FAILED TEST DETAILS =====")
        for failure in benchmark_failures:
            first = (
                failure.get("results", [{}])[0]
                if failure.get("results") else {}
            )
            print(
                f"{failure['type']} | "
                f"{failure.get('id')} | "
                f"expected={failure.get('expected_titles', failure.get('titles'))} "
                f"[{failure.get('expected_version', failure.get('version'))}] | "
                f"actual={first.get('title', 'NO RESULT')} "
                f"[{first.get('version', '-')}] "
                f"confidence={first.get('confidence', '-')}"
            )


if __name__ == "__main__":
    main()
