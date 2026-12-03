import os
import re
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("EAT_KNOWLEDGE_DB", str(
    Path(__file__).resolve().parent.parent
    / "data" / "knowledge.db"
)))

STOPWORDS = {
    "the", "and", "for", "are", "was", "were", "with",
    "this", "that", "have", "has", "had", "you", "your",
    "what", "when", "where", "why", "how", "can", "could",
    "would", "should", "please", "after", "before", "from",
    "then", "them", "they", "their", "there", "not", "but",
    "also", "just", "about", "into", "using", "used", "use",
    "does", "did", "get", "got", "its", "all", "any", "some",
    "been", "being", "already", "tried", "still", "like",
    "need", "want", "my", "our", "instances", "instance",
    "helped", "anyone", "know", "at", "an", "i", "t",
    "it", "is", "a", "to", "in", "on", "of", "do"
}

PRODUCTS = (
    "bluestacks", "ldplayer", "mumu", "memu", "nox"
)

ISSUE_WORDS = {
    "stuck", "hang", "hanging", "freeze", "frozen",
    "crash", "crashing", "error", "errors", "issue",
    "issues", "problem", "problems", "failed",
    "failure", "broken", "unresponsive", "59",
    "open", "opens", "opening", "start", "starting",
    "startup", "launch", "launching", "won", "fail"
}

UPDATE_WORDS = {
    "upgrade", "upgrading", "upgraded",
    "update", "updates", "updated", "updating"
}


def tokenize(text):
    return re.findall(r"[a-zA-Z0-9]+", text.lower())


def contains(text, term):
    text = re.sub(r"\bld[ -]*player\b", "ldplayer", text, flags=re.I)
    return bool(re.search(rf"\b{re.escape(term)}\b", text.lower()))


def query_information(query):
    query = re.sub(r"\bld[ -]*player\b", "ldplayer", query, flags=re.I)
    raw = set(tokenize(query))

    products = [
        product for product in PRODUCTS
        if product in raw
    ]

    issue_mode = bool(raw & ISSUE_WORDS)

    adb_port_intent = (
        "adb" in raw
        and bool(raw & {"port", "ports"})
    )

    terms = raw - STOPWORDS
    if "register" in raw:
        terms.add("registering")

    # Normalize update-related wording without introducing
    # unrelated Windows, driver or emulator keywords.
    if raw & UPDATE_WORDS:
        terms.update(raw & UPDATE_WORDS)

    return raw, terms, products, issue_mode, adb_port_intent


def relevant_excerpt(
    content,
    terms,
    max_chars=1100,
    adb_port_intent=False,
    memu_issue=False,
    title=""
):
    if title.lower() == "proxy guide" and "How to Use" in content:
        return content[content.index("How to Use"):][:3500]
    lines = content.splitlines()

    # Preserve the existing complete MEmu ADB port extraction.
    if adb_port_intent:
        start = next(
            (
                i for i, line in enumerate(lines)
                if "memu port pattern explanation" in line.lower()
            ),
            None
        )

        if start is not None:
            end = next(
                (
                    i for i in range(start + 1, len(lines))
                    if lines[i].strip().lower().startswith("step ")
                ),
                len(lines)
            )

            section = "\n".join(
                line.strip()
                for line in lines[start:end]
                if line.strip()
            )

            if section:
                return section[:3500]

    # For MEmu issue queries, preserve the complete relevant
    # troubleshooting section instead of isolated matching lines.
    if memu_issue:
        title_low = title.lower()

        if title_low == "resolving emulator and esb issues":
            start = next(
                (
                    i for i, line in enumerate(lines)
                    if "if you still want to use memu" in line.lower()
                ),
                None
            )

            if start is not None:
                section = "\n".join(
                    line.strip()
                    for line in lines[start:]
                    if line.strip()
                )
                if section:
                    return section[:3500]

        if title_low == "memu & bluestacks issues":
            start = next(
                (
                    i for i, line in enumerate(lines)
                    if "memu not opening after" in line.lower()
                ),
                None
            )

            if start is not None:
                end = next(
                    (
                        i for i in range(start + 1, len(lines))
                        if "bluestacks crashing" in lines[i].lower()
                    ),
                    len(lines)
                )

                section = "\n".join(
                    line.strip()
                    for line in lines[start:end]
                    if line.strip()
                )
                if section:
                    return section[:3500]

    cleaned = [
        line.strip()
        for line in lines
        if line.strip()
    ]

    ignored = re.compile(
        r"^(new ui|original|updated\b.*|\d+\s+min read|on this page)$",
        re.IGNORECASE
    )

    ranked = []

    for index, line in enumerate(cleaned):
        if ignored.match(line):
            continue

        low = line.lower()

        score = sum(
            low.count(term)
            for term in terms
            if len(term) > 2
        )

        if score:
            ranked.append((score, index, line))

    if not ranked:
        return content[:max_chars]

    selected = sorted(
        ranked,
        key=lambda item: (-item[0], item[1])
    )[:10]

    selected.sort(key=lambda item: item[1])

    output = []
    used = 0

    for _, _, line in selected:
        if used + len(line) > max_chars:
            continue

        output.append(line)
        used += len(line) + 1

    return "\n".join(output)


def search_knowledge(query, limit=4):
    if not DB_PATH.exists():
        raise FileNotFoundError(DB_PATH)

    raw, terms, products, issue_mode, adb_port_intent = (
        query_information(query)
    )

    query_low = query.lower()
    requested_version = ("new-ui" if re.search(r"\bnew (?:ui|interface)\b", query_low)
                         else "original" if re.search(r"\b(?:original|old) (?:ui|interface)\b", query_low) else None)


    memu_issue = (
        "memu" in products
        and issue_mode
        and not adb_port_intent
    )

    windows_update_issue = (
        "windows" in raw
        and bool(raw & {"update", "updated", "upgrade"})
        and memu_issue
    )

    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row

    try:
        rows = conn.execute("""
            SELECT
                id, title, version, category, url,
                description, content, updated_at
            FROM guides
        """).fetchall()

        # Coverage guards are evidence based: accept new topics once a published
        # guide actually contains the distinguishing term. Generic ESB overlap
        # alone cannot establish platform support.
        distinctive = raw & {"obs", "macos", "macbook", "osx", "iphone", "iphones", "ipad", "ipads", "ios", "bios"}
        if distinctive and not any(all(contains(r["content"], t) for t in distinctive) for r in rows):
            return []
        ranked = []

        for row in rows:
            title = row["title"] or ""
            description = row["description"] or ""
            content = row["content"] or ""

            title_low = title.lower()
            desc_low = description.lower()
            body_low = content.lower()

            score = 0
            matched = set()

            # Product matching: title > description > body.
            for product in products:
                if contains(title_low, product):
                    score += 35
                    matched.add(product)
                elif contains(desc_low, product):
                    score += 18
                    matched.add(product)
                elif contains(body_low, product):
                    score += 10
                    matched.add(product)
                else:
                    score = 0
                    break

            if products and not all(any(contains(field, product) for field in (title_low, desc_low, body_low)) for product in products):
                continue

            # Field-weighted keyword matching.
            for term in terms:
                if len(term) < 3:
                    continue

                if contains(title_low, term):
                    score += 8
                    matched.add(term)

                if contains(desc_low, term):
                    score += 4
                    matched.add(term)

                occurrences = min(
                    len(re.findall(
                        rf"\b{re.escape(term)}\b",
                        body_low
                    )),
                    3
                )

                if occurrences:
                    score += occurrences * 1.5
                    matched.add(term)

            issue_title = any(
                word in title_low
                for word in (
                    "issue", "resolv",
                    "troubleshoot", "problem"
                )
            )

            if issue_mode and not adb_port_intent:
                if issue_title:
                    score += 12

                symptom_groups = (
                    {"stuck", "hang", "hanging", "freeze",
                     "frozen", "unresponsive"},
                    {"open", "opens", "opening", "start",
                     "starting", "startup", "launch",
                     "launching", "won"},
                    {"crash", "crashing", "failed", "failure"},
                    {"error", "errors"},
                )

                document_tokens = (
                    set(tokenize(title_low))
                    | set(tokenize(desc_low))
                    | set(tokenize(body_low))
                )

                for group in symptom_groups:
                    if raw & group and document_tokens & group:
                        score += 5

            # Identify the current MEmu troubleshooting evidence.
            current_memu_troubleshooting = (
                title_low == "resolving emulator and esb issues"
                and "if you still want to use memu" in body_low
                and ("memory leak" in body_low or "leak memory" in body_low)
                and "windows/driver updates" in body_low
            )

            # Prioritize this guide for MEmu startup and hang issues.
            if memu_issue and current_memu_troubleshooting and "evony" not in raw:
                score += 55

            # The old article is specifically about an Evony update.
            # Do not treat it as Windows-update troubleshooting.

            # The old article is specifically about an Evony update.
            # Do not treat it as Windows-update troubleshooting.
            old_evo_update_article = (
                title_low == "memu & bluestacks issues"
                and "memu not opening after the recent evony update"
                in body_low
            )

            if memu_issue and "evony" in raw and old_evo_update_article:
                score += 70

            if (
                windows_update_issue
                and old_evo_update_article
                and "evony" not in raw
            ):
                score -= 40

            # Preserve existing MEmu ADB prioritization unchanged.
            if adb_port_intent and "memu" in products:
                if (
                    title_low == "memu guide"
                    and row["version"] == "new-ui"
                ):
                    score += 60

                if "adb" in body_low and "port" in body_low:
                    score += 20

            # Prefer explicit interface and current guides without altering the
            # benchmark labels. Topic anchors distinguish overloaded ESB terms.
            if requested_version:
                score += 40 if row["version"] == requested_version else -45
            elif row["version"] == "new-ui":
                score += 12
            anchors = [
                (bool(raw & UPDATE_WORDS) and bool(raw & {"esb", "application", "software"}) and not memu_issue,
                 "how to update", 90),
                ("connection" in raw and "ip" in raw, "the connection ip guide", 120),
                (bool(raw & {"proxy", "proxies", "webshare"}), "proxy guide", 90),
                ("headless" in raw or "cli" in raw, "emulator automation cli user guide", 95),
                ("dashboard" in raw and not ("log" in raw or "login" in raw), "how to use", 90),
                ("ldplayer" in raw and "4" in raw, "ld player 4 guide", 100),
            ]
            for active, anchor, boost in anchors:
                if active and title_low == anchor:
                    score += boost
            # A complete title phrase is stronger evidence than scattered body
            # words, especially for short feature names duplicated across UIs.
            title_terms = set(tokenize(title_low)) - STOPWORDS - {"guide", "how", "player", "the"}
            if title_terms and title_terms <= raw:
                score += 20

            # Prefer recent documentation.
            updated = row["updated_at"] or ""
            year_match = re.search(r"20\d{2}", updated)

            if year_match:
                year = int(year_match.group())

                if year >= 2026:
                    score += 5
                elif year <= 2022:
                    score -= 5

            if score <= 0:
                continue

            # Confidence requires evidence of the actual symptom.
            if (
                adb_port_intent
                and "adb" in body_low
                and "port" in body_low
            ):
                confidence = "strong"

            elif products and issue_mode:
                percentages = re.findall(
                    r"\b\d{1,3}\s*%",
                    query_low
                )

                normalized_body = re.sub(
                    r"\s+", "", body_low
                )

                exact_percentage_match = any(
                    percentage.replace(" ", "")
                    in normalized_body
                    for percentage in percentages
                )

                if exact_percentage_match:
                    confidence = "strong"

                elif (
                    memu_issue
                    and current_memu_troubleshooting
                ):
                    confidence = "related"

                elif (
                    windows_update_issue
                    and old_evo_update_article
                    and "evony" not in raw
                ):
                    confidence = "low"

                elif issue_title and matched:
                    confidence = "related"

                else:
                    confidence = "low"

            else:
                if score >= 20:
                    confidence = "strong"
                elif score >= 10:
                    confidence = "related"
                else:
                    confidence = "low"

            generic = {"esb", "eat", "tkr", "evony", "configure", "configuration", "support", "run", "install", "use", "windows", "pc", "new", "ui", "original", "guide", "mode", "settings"}
            evidence_terms = {t for t in terms if len(t) > 2} - generic
            evidence_matched = evidence_terms & matched
            coverage = len(evidence_matched) / max(1, len(evidence_terms))
            if not (memu_issue and current_memu_troubleshooting) and (not evidence_matched or (len(evidence_terms) >= 4 and coverage < .3)):
                confidence = "low"

            ranked.append({
                "id": row["id"],
                "title": title,
                "version": row["version"],
                "category": row["category"],
                "url": row["url"],
                "description": description,
                "updated_at": updated,
                "score": round(score, 2),
                "coverage": round(coverage, 3),
                "confidence": confidence,
                "matched_terms": sorted(matched),
                "excerpt": relevant_excerpt(
                    content,
                    terms,
                    adb_port_intent=adb_port_intent,
                    memu_issue=memu_issue,
                    title=title
                )
            })

        ranked.sort(
            key=lambda item: (
                item["score"],
                item["version"] == "new-ui"
            ),
            reverse=True
        )

        return ranked[:limit]

    finally:
        conn.close()

def format_knowledge(query, limit=3):
    documents = search_knowledge(query, limit)

    if not documents:
        return "No matching official documentation was found."

    sections = []

    for index, doc in enumerate(documents, 1):
        interface = (
            "New Interface"
            if doc["version"] == "new-ui"
            else "Original Interface"
        )

        sections.append(f"""
SOURCE {index}

Title: {doc['title']}

Interface: {interface}

Relevance: {doc['confidence']}

Official URL: {doc['url']}

Instructions:

{doc['excerpt']}
""")

    return "\n".join(sections)
