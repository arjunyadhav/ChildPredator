import threading
import time
from pathlib import Path

import torch
from torch import nn
from transformers import AutoTokenizer, DistilBertConfig, DistilBertModel


def render_turns(turns):
    aliases = {}
    return [f"Speaker {aliases.setdefault(turn.speaker, len(aliases) + 1)}: {turn.text}" for turn in turns]


class Network(nn.Module):
    def __init__(self, config, architecture, encoder=None):
        super().__init__()
        if architecture not in {"distilbert", "hybrid"}:
            raise ValueError("Unsupported model architecture.")
        self.architecture = architecture
        self.encoder = encoder if encoder is not None else DistilBertModel(config)
        self.sequence = nn.LSTM(config.dim, 96, batch_first=True, bidirectional=True) if architecture == "hybrid" else None
        self.head = nn.Linear(192 if self.sequence else config.dim, 1)

    def encode(self, tokenizer, texts):
        batches = []
        for start in range(0, len(texts), 16):
            inputs = tokenizer(texts[start:start + 16], padding=True, truncation=True, max_length=128, return_tensors="pt")
            batches.append(self.encoder(**inputs.to(next(self.parameters()).device)).last_hidden_state[:, 0])
        return torch.cat(batches)

    def logits(self, embeddings, indices=None):
        if self.sequence is None:
            values = embeddings if indices is None else embeddings[indices]
            return self.head(values).squeeze(-1)
        selected = range(len(embeddings)) if indices is None else indices
        # Each bidirectional pass sees its own prefix. Both directions contribute
        # via the final hidden states, including the backward summary of the prefix.
        values = []
        for index in selected:
            _, (hidden, _) = self.sequence(embeddings[:index + 1].unsqueeze(0))
            values.append(torch.cat((hidden[-2, 0], hidden[-1, 0])))
        return self.head(torch.stack(values)).squeeze(-1)


class Predictor:
    mode = "trained model"

    def __init__(self, checkpoint):
        checkpoint = Path(checkpoint)
        payload = torch.load(checkpoint / "weights.pt", map_location="cpu", weights_only=True)
        self.version = payload["version"]
        self.threshold = float(payload["threshold"])
        if not 0 <= self.threshold <= 1:
            raise ValueError("Checkpoint has an invalid threshold.")
        self.tokenizer = AutoTokenizer.from_pretrained(checkpoint, local_files_only=True, use_fast=True)
        self.network = Network(DistilBertConfig.from_dict(payload["config"]), payload["architecture"])
        self.network.load_state_dict(payload["state"])
        self.network.eval()
        self.explanation_lock = threading.Lock()

    @torch.inference_mode()
    def scores(self, turns):
        embeddings = self.network.encode(self.tokenizer, render_turns(turns))
        return self.network.logits(embeddings).sigmoid().tolist()

    @torch.inference_mode()
    def review_scores(self, turns):
        embeddings = self.network.encode(self.tokenizer, render_turns(turns))
        scores = self.network.logits(embeddings).sigmoid().tolist()
        links = {}
        if self.network.sequence is None:
            return scores, links
        normalized = nn.functional.normalize(embeddings)
        for index, score in enumerate(scores):
            if index == 0 or score < self.threshold:
                continue
            similarity = normalized[:index] @ normalized[index]
            candidates = similarity.topk(min(4, index)).indices.tolist()
            prefix = embeddings[:index + 1]
            contributions = []
            for earlier in candidates:
                shortened = torch.cat((prefix[:earlier], prefix[earlier + 1:]))
                without = self.network.logits(shortened, [index - 1]).sigmoid().item()
                if score - without >= 0.01:
                    contributions.append((score - without, earlier + 1))
            links[index] = [turn for _, turn in sorted(contributions, reverse=True)[:3]]
        return scores, links

    def explain(self, prefix):
        if not self.explanation_lock.acquire(blocking=False):
            raise TimeoutError
        try:
            import numpy as np
            import shap

            deadline = time.monotonic() + 15
            texts = render_turns(prefix)
            last = texts[-1]
            # Mask the selected message's tokens while holding its earlier turns and speaker fixed.
            with torch.inference_mode():
                prior = self.network.encode(self.tokenizer, texts[:-1]) if len(texts) > 1 else None

            def predict(variants):
                if time.monotonic() > deadline:
                    raise TimeoutError
                masked = [last.split(": ", 1)[0] + ": " + str(text) for text in variants]
                with torch.inference_mode():
                    embeddings = self.network.encode(self.tokenizer, masked)
                    values = []
                    for embedding in embeddings:
                        current = embedding.unsqueeze(0)
                        if prior is not None:
                            current = torch.cat((prior, current))
                        values.append(self.network.logits(current, [len(current) - 1]).sigmoid().item())
                if time.monotonic() > deadline:
                    raise TimeoutError
                return np.asarray(values)

            message = prefix[-1].text
            explainer = shap.Explainer(predict, shap.maskers.Text(self.tokenizer), algorithm="partition")
            result = explainer([message], max_evals=64, batch_size=4)[0]
            ranked = sorted(zip(result.data, result.values), key=lambda item: abs(float(item[1])), reverse=True)
            return [{"token": str(token), "contribution": float(value)} for token, value in ranked if str(token).strip()][:20]
        finally:
            self.explanation_lock.release()
