import argparse
import hashlib
import io
import json
import math
import re
import zipfile
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from xml.etree import ElementTree as ET

from review.core import INDICATORS

LINK = re.compile(r"https?://", re.I)
FEATURES = ["messages", "conversations", "mean_chars", "question_fraction", "link_fraction",
            "secrecy_fraction", "private_channel_fraction", "pressure_fraction"]


def load(archive, split):
    with zipfile.ZipFile(archive) as outer:
        entry = next(name for name in outer.namelist() if f"-{split}-corpus-" in name)
        with zipfile.ZipFile(io.BytesIO(outer.read(entry))) as corpus:
            names = corpus.namelist()
            labels = next(name for name in names if name.endswith("problem1.txt") or "-predators-" in name)
            positives = set(corpus.read(labels).decode().split())
            stats = defaultdict(lambda: [0] * len(FEATURES))
            with corpus.open(next(name for name in names if name.endswith(".xml"))) as xml:
                events = ET.iterparse(xml, events=("start", "end"))
                _, root = next(events)
                speakers = set()
                for event, node in events:
                    if event != "end":
                        continue
                    if node.tag == "message":
                        author = node.findtext("author")
                        if author:
                            body = node.findtext("text") or ""
                            row = stats[author]
                            row[0] += 1
                            row[2] += len(body)
                            row[3] += "?" in body
                            row[4] += bool(LINK.search(body))
                            for index, pattern in enumerate(INDICATORS.values(), 5):
                                row[index] += bool(pattern.search(body))
                            speakers.add(author)
                        node.clear()
                    elif node.tag == "conversation":
                        for author in speakers:
                            stats[author][1] += 1
                        speakers.clear()
                        root.clear()
            return stats, positives


def buckets(row):
    count = row[0]
    return [int(math.log2(count)), int(math.log2(row[1])),
            min(9, row[2] // count // 20),
            *(min(9, 10 * value // count) if value * 10 >= count else int(value > 0)
              for value in row[3:])]


def fit(rows):
    counts = [[Counter() for _ in FEATURES] for _ in range(2)]
    totals = [0, 0]
    for row, label in rows:
        totals[label] += 1
        for counter, value in zip(counts[label], buckets(row)):
            counter[value] += 1
    tables = []
    defaults = []
    for negative, positive in zip(*counts):
        values = negative.keys() | positive.keys()
        ratio = math.log((totals[0] + len(values) + 1) / (totals[1] + len(values) + 1))
        defaults.append(ratio)
        tables.append({str(v): ratio + math.log((positive[v] + 1) / (negative[v] + 1)) for v in values})
    return {"features": FEATURES, "log_odds": math.log(totals[1] / totals[0]), "tables": tables, "unseen": defaults}


def score(model, row):
    return model["log_odds"] + sum(table.get(str(value), default)
        for table, value, default in zip(model["tables"], buckets(row), model["unseen"]))


def metrics(tp, fp, positives):
    return {"true_alerts": tp, "false_alerts": fp, "missed_positives": positives - tp,
            "precision": tp / (tp + fp) if tp + fp else 0.0, "recall": tp / positives,
            "f1": 2 * tp / (tp + fp + positives)}


def choose_threshold(scored):
    positives = sum(label for _, label in scored)
    best = (-1.0, 0.0)
    tp = fp = 0
    for cutoff, rows in groupby(sorted(scored, reverse=True), key=lambda row: row[0]):
        for _, label in rows:
            tp += label
            fp += 1 - label
        best = max(best, (metrics(tp, fp, positives)["f1"], cutoff))
    return best[1]


def evaluate(model, rows):
    scored = [(score(model, row), label) for row, label in rows]
    positives = sum(label for _, label in scored)
    alerts = [label for value, label in scored if value >= model["threshold"]]
    return {"participants": len(scored), "positives": positives,
            **metrics(sum(alerts), len(alerts) - sum(alerts), positives)}


def main():
    parser = argparse.ArgumentParser(description="Train a participant-level PAN12 baseline")
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    args = parser.parse_args()
    train, train_positive = load(args.archive, "training")
    test, test_positive = load(args.archive, "test")
    shared = train.keys() & test.keys()
    fitting, validation = [], []
    for author, row in train.items():
        if author in shared:
            continue
        key = hashlib.sha256(f"pan12-v1:{author}".encode()).digest()
        destination = validation if key[0] < 51 else fitting
        destination.append((row, int(author in train_positive)))
    model = fit(fitting)
    model["threshold"] = choose_threshold([(score(model, row), label) for row, label in validation])
    report = {"dataset": "PAN12", "unit": "participant", "fit_participants": len(fitting),
              "fit_positives": sum(label for _, label in fitting), "shared_ids_excluded_from_training": len(shared),
              "threshold": model["threshold"], "validation": evaluate(model, validation),
              "official_test": evaluate(model, [(row, int(author in test_positive)) for author, row in test.items()])}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    args.model.write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
