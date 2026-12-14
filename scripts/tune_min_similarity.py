"""Pick a similarity floor for memory search.

We score the canonical probes at every threshold from 0.00 to 0.60 and recommend the highest
one that still finds the expected memories and leaks nothing a probe said must stay hidden.
Profile facts are left out, because those are added to every prompt anyway.

Usage:  OPENAI_API_KEY=... python scripts/tune_min_similarity.py
"""
from __future__ import annotations

import statistics
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data360 import datasets  # noqa: E402
from data360.config import has  # noqa: E402
from data360.embeddings import OpenAIEmbedder  # noqa: E402
from data360.evaluate import eval_time  # noqa: E402
from data360.memory import MemoryManager, Policy  # noqa: E402
from data360.store import MemoryStore  # noqa: E402
from data360.supabase_store import MIN_SIMILARITY  # noqa: E402

SWEEP = [round(i / 100, 2) for i in range(0, 61)]


# The same question is embedded many times across the sweep. We keep the vectors so we pay for each distinct text once.
class CachedEmbedder:
    def __init__(self, inner):
        self.inner, self.name, self.signature, self.cache = inner, inner.name, inner.signature, {}

    def encode(self, texts):
        missing = [t for t in dict.fromkeys(texts) if t not in self.cache]
        if missing:
            self.cache.update(zip(missing, self.inner.encode(missing)))
        return np.stack([self.cache[t] for t in texts])


# A hit means every expected memory was in the prompt. A leak is a memory the probe said must not come back.
def hit_rate(mm: MemoryManager, probes: list[dict], as_of: str, min_rel: float) -> tuple[float, int]:
    view = mm.with_policy(min_rel=min_rel)
    hits = leaks = 0
    for p in probes:
        ids = view.context(p["learner_id"], p["question"], as_of=as_of).ids_with_sources()
        hits += all(e in ids for e in p["expected_event_ids"])
        leaks += any(e in ids for e in p.get("must_not_return", []))
    return hits / len(probes), leaks


def main() -> None:
    if not has("OPENAI_API_KEY"):
        sys.exit("Set OPENAI_API_KEY first, for example:  OPENAI_API_KEY=... python scripts/tune_min_similarity.py")
    events, probes = datasets.canonical_events(), datasets.canonical_probes()
    now = eval_time(events)
    with tempfile.TemporaryDirectory() as tmp:
        embedder = CachedEmbedder(OpenAIEmbedder())
        mm = MemoryManager(MemoryStore(Path(tmp) / "tune.db"), embedder, Policy(min_rel=0.0))
        mm.load_events(events)
        questions = embedder.encode([p["question"] for p in probes])
        positives, negatives, foreign = [], [], []
        for p, q in zip(probes, questions):
            lid = p["learner_id"]
            profile = {m.memory_id for m in mm.profile(lid, now)}
            current = [m for m in mm.current(lid, now) if m.memory_id not in profile]
            others = [m for m in mm.store.list() if m.learner_id != lid and mm.is_valid(m, now)]
            vecs = mm.store.vectors([m.memory_id for m in current + others])
            for m in current:
                sim = float(np.dot(q, vecs[m.memory_id]))
                (positives if m.memory_id in p["expected_event_ids"] else negatives).append((sim, p["question_id"], m.memory_id))
            foreign += [float(np.dot(q, vecs[m.memory_id])) for m in others]
        if not positives:
            sys.exit("No retrievable expected memories found; nothing to tune.")
        pos = [s for s, _, _ in positives]
        neg = [s for s, _, _ in negatives]
        sweep = {t: hit_rate(mm, probes, now, t) for t in SWEEP}
        best = max(rate for rate, leaks in sweep.values() if leaks == 0)
        recommended = max(t for t, (rate, leaks) in sweep.items() if rate == best and leaks == 0)
        print(f"Embedding model: {embedder.signature}. Probes: {len(probes)}. Evaluation time: {now}.")
        print("Profile facts are injected on every turn, so they are left out of these numbers.\n")
        print(f"Expected memories (should be found):  n={len(pos):3d}  min={min(pos):.3f}  median={statistics.median(pos):.3f}  max={max(pos):.3f}")
        if neg:
            print(f"Same learner, not expected:           n={len(neg):3d}  min={min(neg):.3f}  median={statistics.median(neg):.3f}  max={max(neg):.3f}")
        if foreign:
            print(f"Other learners (never retrieved):     n={len(foreign):3d}  median={statistics.median(foreign):.3f}  max={max(foreign):.3f}")
        weakest = min(positives)
        print(f"\nWeakest expected match: {weakest[2]} for {weakest[1]} at {weakest[0]:.3f}")
        print(f"Recommended min_similarity = {recommended:.2f}  (the highest value from 0.00 to 0.60 that keeps the best "
              f"hit rate, {best:.0%}, with no must-not-return leaks)")
        if neg:
            print(f"Unexpected same-learner memories above it: {sum(s >= recommended for s in neg)} of {len(neg)} "
                  "(the top-3 budget and the recency/importance ranking decide whether they reach the prompt)")
        print("\nTop-3 context hit rate on the probes (profile + retrieved, full ranking):")
        for label, value in [("provisional", MIN_SIMILARITY), ("recommended", recommended), ("no gate", 0.0)]:
            rate, leaks = sweep.get(value) or hit_rate(mm, probes, now, value)
            print(f"  {label:12s} min_similarity={value:.2f}  hit rate={rate:.0%}  must-not-return leaks={leaks}")
        print("\nHit rate by threshold: " + "  ".join(f"{t:.2f}:{sweep[t][0]:.0%}" for t in SWEEP[::5]))
        mm.store.close()


if __name__ == "__main__":
    main()
