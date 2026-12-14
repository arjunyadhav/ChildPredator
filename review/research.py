import argparse
import hashlib
import json
import platform
import random
import statistics
import time
from pathlib import Path

import joblib
import numpy as np
import torch
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import make_pipeline
from sklearn.svm import LinearSVC
from sklearn.metrics import average_precision_score, precision_recall_fscore_support
from transformers import AutoTokenizer, DistilBertModel

from .core import parse
from .ml import Network, Predictor, render_turns


def load_splits(path):
    splits = {key: [] for key in ("train", "validation", "test")}
    participants = {}
    fingerprints = set()
    ids = set()
    with Path(path).open(encoding="utf-8") as file:
        for line in file:
            if not line.strip():
                continue
            row = json.loads(line)
            split = row["split"]
            conversation_id = row["id"]
            if conversation_id in ids:
                raise ValueError("Duplicate conversation ID.")
            ids.add(conversation_id)
            turns = parse("messages.json", json.dumps(row["messages"]).encode())
            fingerprint = hashlib.sha256("\n".join(" ".join(turn.text.casefold().split()) for turn in turns).encode()).digest()
            if fingerprint in fingerprints:
                raise ValueError("Duplicate normalized conversation.")
            fingerprints.add(fingerprint)
            group = row.get("participants", [])
            if not isinstance(group, list) or any(not isinstance(person, str) or not person for person in group):
                raise ValueError("Expected globally namespaced participant IDs.")
            for person in group:
                if participants.setdefault(person, split) != split:
                    raise ValueError("Participant overlaps splits.")
            labels = row["turn_labels"]
            if len(labels) != len(turns) or any(label not in (0, 1, None) for label in labels):
                raise ValueError("Expected 0, 1, or null for every turn.")
            onset = row.get("actionable_onset")
            if onset is not None and (type(onset) is not int or not 1 <= onset <= len(turns)):
                raise ValueError("Actionable onset must be a one-based turn index.")
            splits[split].append((turns, labels, onset))
    for name, rows in splits.items():
        if {label for _, labels, _ in rows for label in labels if label is not None} != {0, 1}:
            raise ValueError(f"{name} requires both negative and positive annotated turns.")
    return splits


def metrics(targets, scores, threshold):
    precision, recall, f1, _ = precision_recall_fscore_support(
        targets, [score >= threshold for score in scores], average="binary", zero_division=0
    )
    return {"precision": float(precision), "recall": float(recall), "f1": float(f1),
            "average_precision": float(average_precision_score(targets, scores))}


def choose_threshold(labels, scores, min_recall=None):
    candidates = [(cut, metrics(labels, scores, cut)) for cut in (i / 100 for i in range(1, 100))]
    if min_recall is None:
        return max(candidates, key=lambda item: (item[1]["f1"], item[0]))[0]
    eligible = [(cut, report) for cut, report in candidates if report["recall"] >= min_recall]
    if not eligible:
        raise ValueError("No threshold meets the requested minimum validation recall.")
    return max(eligible, key=lambda item: (item[1]["precision"], item[1]["recall"], item[0]))[0]


def prefixes(turns):
    texts = render_turns(turns)
    return ["\n".join(texts[:end]) for end in range(1, len(texts) + 1)]


class SvmPredictor:
    def __init__(self, classifier, threshold, version):
        self.classifier = classifier
        self.threshold = threshold
        self.version = version

    def scores(self, turns):
        margins = self.classifier.decision_function(prefixes(turns))
        return (1 / (1 + np.exp(-np.clip(margins, -50, 50)))).tolist()


def train_svm(args, splits):
    features, targets = [], []
    for turns, labels, _ in splits["train"]:
        for text, label in zip(prefixes(turns), labels):
            if label is not None:
                features.append(text)
                targets.append(label)
    classifier = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), max_features=100_000),
                               LinearSVC(random_state=args.seed))
    classifier.fit(features, targets)
    model = SvmPredictor(classifier, 0.5, args.version)
    validation_y, validation_scores = [], []
    for turns, labels, _ in splits["validation"]:
        for label, score in zip(labels, model.scores(turns)):
            if label is not None:
                validation_y.append(label)
                validation_scores.append(score)
    model.threshold = choose_threshold(validation_y, validation_scores, args.min_recall)
    destination = Path(args.checkpoint)
    destination.mkdir(parents=True, exist_ok=True)
    joblib.dump({"classifier": classifier, "threshold": model.threshold, "version": model.version},
                destination / "svm.joblib")
    print(json.dumps({"threshold": model.threshold,
                      "validation": metrics(validation_y, validation_scores, model.threshold)}))


def train(args, splits):
    if args.architecture == "svm":
        return train_svm(args, splits)
    torch.manual_seed(args.seed)
    torch.use_deterministic_algorithms(True)
    rng = random.Random(args.seed)
    tokenizer = AutoTokenizer.from_pretrained(args.base, revision=args.revision)
    encoder = DistilBertModel.from_pretrained(args.base, revision=args.revision)
    network = Network(encoder.config, args.architecture, encoder)
    optimizer = torch.optim.AdamW(network.parameters(), lr=args.lr)
    destination = Path(args.checkpoint)
    destination.mkdir(parents=True, exist_ok=True)
    tokenizer.save_pretrained(destination)
    best = -1.0
    for epoch in range(args.epochs):
        network.train()
        train_rows = rng.sample(splits["train"], len(splits["train"]))
        for turns, labels, _ in train_rows:
            indices = [i for i, label in enumerate(labels) if label is not None]
            if not indices:
                continue
            optimizer.zero_grad()
            values = network.encode(tokenizer, render_turns(turns))
            logits = network.logits(values, indices)
            targets = torch.tensor([labels[i] for i in indices], dtype=torch.float32)
            nn_loss = torch.nn.functional.binary_cross_entropy_with_logits(logits, targets)
            nn_loss.backward()
            optimizer.step()

        network.eval()
        validation_y, validation_scores = [], []
        with torch.inference_mode():
            for turns, labels, _ in splits["validation"]:
                values = network.encode(tokenizer, render_turns(turns))
                scores = network.logits(values).sigmoid().tolist()
                for label, score in zip(labels, scores):
                    if label is not None:
                        validation_y.append(label)
                        validation_scores.append(score)
        threshold = choose_threshold(validation_y, validation_scores, args.min_recall)
        report = metrics(validation_y, validation_scores, threshold)
        print(json.dumps({"epoch": epoch + 1, "threshold": threshold, "validation": report}))
        if report["f1"] > best:
            best = report["f1"]
            torch.save({"state": network.state_dict(), "config": encoder.config.to_dict(),
                        "architecture": args.architecture, "threshold": threshold, "version": args.version},
                       destination / "weights.tmp")
            (destination / "weights.tmp").replace(destination / "weights.pt")
            (destination / "training.json").write_text(json.dumps(
                {"seed": args.seed, "epoch": epoch + 1, "base": args.base, "revision": args.revision,
                 "learning_rate": args.lr, "architecture": args.architecture,
                 "dataset_sha256": hashlib.sha256(Path(args.dataset).read_bytes()).hexdigest(),
                 "validation": report}, indent=2), encoding="utf-8")


def evaluate(args, splits):
    model = (SvmPredictor(**joblib.load(Path(args.checkpoint) / "svm.joblib")) if args.architecture == "svm"
             else Predictor(args.checkpoint))
    labels, scores, delays, latencies, lengths = [], [], [], [], []
    benign = false_alerts = early = missed = onset_count = 0
    for turns, truth, onset in splits["test"]:
        start = time.perf_counter()
        predicted = model.scores(turns)
        latencies.append(1000 * (time.perf_counter() - start))
        lengths.append(len(turns))
        for label, score in zip(truth, predicted):
            if label is not None:
                labels.append(label)
                scores.append(score)
        alerts = [i for i, score in enumerate(predicted, 1) if score >= model.threshold]
        if all(label == 0 for label in truth):
            benign += 1
            false_alerts += len(alerts)
        if onset is not None:
            onset_count += 1
            if not alerts:
                missed += 1
            elif alerts[0] < onset:
                early += 1
            else:
                delays.append(alerts[0] - onset)
    result = metrics(labels, scores, model.threshold)
    result.update(model=model.version, threshold=model.threshold, conversations=len(splits["test"]),
                  annotated_turns=len(labels), positive_turns=sum(labels), benign_conversations=benign,
                  false_alerts_per_benign_conversation=false_alerts / benign if benign else None,
                  annotated_onset_count=onset_count, delay_turns=delays, pre_onset_alerts=early, missed=missed,
                  runtime={"platform": platform.platform(), "processor": platform.processor(), "device": "cpu",
                           "torch_threads": torch.get_num_threads(), "shap_included": False,
                           "conversation_lengths": lengths, "median_ms": statistics.median(latencies),
                           "p95_ms": statistics.quantiles(latencies, n=100, method="inclusive")[94] if len(latencies) >= 20 else None})
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["train", "evaluate"])
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--architecture", choices=["distilbert", "hybrid", "svm"], default="hybrid")
    parser.add_argument("--base", default="distilbert/distilbert-base-uncased")
    parser.add_argument("--revision", default="12040accade4e8a0f71eabdb258fecc2e7e948be")
    parser.add_argument("--seed", type=int, default=415)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--min-recall", type=float,
                        help="During training, maximize validation precision while meeting this recall floor.")
    parser.add_argument("--version", default="research-1")
    parser.add_argument("--output", default="evaluation.json")
    args = parser.parse_args()
    if args.epochs < 1 or args.lr <= 0:
        parser.error("epochs and learning rate must be positive")
    if args.min_recall is not None and (args.command != "train" or not 0 < args.min_recall <= 1):
        parser.error("--min-recall is a training option and must be greater than 0 and at most 1")
    splits = load_splits(args.dataset)
    (train if args.command == "train" else evaluate)(args, splits)


if __name__ == "__main__":
    main()
