import tempfile
import unittest
from pathlib import Path

try:
    import torch
    from transformers import DistilBertConfig, DistilBertTokenizerFast
except ImportError:
    torch = None

from review.core import Turn, analyze


@unittest.skipUnless(torch is not None, "Optional ML dependencies are not installed")
class ModelTests(unittest.TestCase):
    def test_local_checkpoint_prefix_and_shap(self):
        from review.ml import Network, Predictor

        torch.set_num_threads(1)
        torch.manual_seed(415)
        config = DistilBertConfig(vocab_size=15, n_layers=1, n_heads=2, dim=16,
                                 hidden_dim=32, dropout=0, attention_dropout=0)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            vocab = directory / "vocab.txt"
            vocab.write_text("\n".join("[PAD] [UNK] [CLS] [SEP] [MASK] speaker 1 2 : the club begins today different tomorrow".split()), encoding="utf-8")
            DistilBertTokenizerFast(vocab_file=str(vocab)).save_pretrained(directory)
            turns = [Turn("a", "the club begins"), Turn("b", "today"), Turn("a", "tomorrow")]
            changed = [*turns[:2], Turn("b", "different tomorrow")]
            for architecture in ("hybrid", "distilbert"):
                with self.subTest(architecture=architecture):
                    network = Network(config, architecture)
                    torch.save({"version": "synthetic-software-test", "architecture": architecture,
                                "threshold": 0.5, "config": config.to_dict(), "state": network.state_dict()},
                               directory / "weights.pt")
                    engine = Predictor(directory)
                    first = analyze(turns, engine)["timeline"]
                    second = analyze(changed, engine)["timeline"]
                    for left, right in zip(first[:2], second[:2]):
                        self.assertAlmostEqual(left["score"], right["score"], places=6)
                        self.assertEqual(left["alert"], right["alert"])
                    attribution = engine.explain(turns[:2])
                    self.assertTrue(attribution)
                    self.assertIn("today", "".join(token["token"] for token in attribution))
