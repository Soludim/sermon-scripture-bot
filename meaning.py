"""Finds the verse closest in meaning to a sentence, even when the wording is different."""
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

HERE = Path(__file__).parent


class Meaning:
    def __init__(self, bible, threshold=0.68):
        self.threshold = threshold
        self.strict = threshold + 0.07  # lesser-known verses need a closer match
        self.model = ort.InferenceSession(str(HERE / "model/model.onnx"), providers=["CPUExecutionProvider"])
        self.inputs = [i.name for i in self.model.get_inputs()]
        self.tokens = Tokenizer.from_file(str(HERE / "model/tokenizer.json"))
        self.tokens.enable_truncation(128)
        self.refs = [(b, c, v) for b, chapters in bible.data.items()
                     for c, verses in enumerate(chapters, 1) for v in range(1, len(verses) + 1)]
        saved = np.load(HERE / "model/verses.npz")
        # Two sets: the KJV wording and a plain-English wording of every verse.
        self.sets = [saved[k].astype("float32") / float(saved["scale"]) for k in ("kjv", "plain")]

        place = self.place = {ref: i for i, ref in enumerate(self.refs)}
        self.common, wording = [], []
        for line in (HERE / "common_verses.txt").read_text(encoding="utf-8").splitlines():
            if "|" not in line or line.startswith("#"):
                continue
            ref, text = map(str.strip, line.split("|", 1))
            book, _, numbers = ref.rpartition(" ")
            try:
                chapter, verse = map(int, numbers.split(":"))
                self.common.append(place[book, chapter, verse])
                wording.append(self.embed(text))
            except (KeyError, ValueError):
                print(f"common_verses.txt: can't find '{ref}', skipping it")
        self.common = np.array(self.common, dtype=int)
        self.wording = np.array(wording, dtype="float32").reshape(-1, 384)

    def embed(self, text):
        e = self.tokens.encode(text)
        ids, mask = np.array([e.ids]), np.array([e.attention_mask])
        feed = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        out = self.model.run(None, {n: feed[n] for n in self.inputs})[0][0]
        v = (out * mask[0][:, None]).sum(0) / mask.sum()
        return v / np.linalg.norm(v)

    def scores(self, text):
        v = self.embed(text)
        scores = np.maximum(self.sets[0] @ v, self.sets[1] @ v)
        np.maximum.at(scores, self.common, self.wording @ v)
        return scores

    def top(self, text, count):
        scores = self.scores(text)
        return [(self.refs[i], float(scores[i])) for i in np.argsort(-scores)[:count]]

    def best_of(self, text, refs):
        """The best match among a few given verses."""
        scores = self.scores(text)
        at = [self.place[r] for r in refs]
        best = int(np.argmax(scores[at]))
        return refs[best], float(scores[at[best]])

    def closest(self, text):
        """Return (verse, score, score needed to post). 1.0 is identical; unrelated talk is usually under 0.6."""
        scores = self.scores(text)
        best = int(scores.argmax())
        return self.refs[best], float(scores[best]), self.threshold if best in self.common else self.strict
