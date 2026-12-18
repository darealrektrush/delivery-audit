"""Compare Delivery Audit reports with a set-based model over short manifests."""

import json
import unittest
from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from delivery_audit import compare, read_manifest

RECORDS = tuple(product(("a", "b"), ("0" * 64, "1" * 64)))


def reference_report(expected, observed):
    """Classify identities using set algebra on the raw rows."""
    left, right = set(expected), set(observed)
    left_ids = {event_id for event_id, _ in left}
    right_ids = {event_id for event_id, _ in right}
    ids = left_ids | right_ids
    conflicts = {
        event_id
        for event_id in ids
        if len({digest for key, digest in left | right if key == event_id}) > 1
    }
    counts = [Counter(key for key, _ in rows) for rows in (expected, observed)]
    distinct = [Counter(key for key, _ in rows) for rows in (left, right)]
    retries = []
    for event_id in sorted(ids):
        before = counts[0][event_id] - distinct[0][event_id]
        after = counts[1][event_id] - distinct[1][event_id]
        if before or after:
            retries.append(
                {"event_id": event_id, "expected": before, "observed": after}
            )

    return {
        "schema_version": 1,
        "matched": len((left_ids & right_ids) - conflicts),
        "missing": sorted(left_ids - right_ids - conflicts),
        "unexpected": sorted(right_ids - left_ids - conflicts),
        "conflicts": sorted(conflicts),
        "repeats": retries,
    }


class ReconciliationExercise(unittest.TestCase):
    def test_every_ordered_pair_of_manifests_up_to_three_rows(self):
        manifests = [
            rows for length in range(4) for rows in product(RECORDS, repeat=length)
        ]
        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.jsonl"
            parsed = []
            for rows in manifests:
                manifest.write_text(
                    "".join(
                        json.dumps({"event_id": event_id, "sha256": digest}) + "\n"
                        for event_id, digest in rows
                    ),
                    encoding="utf-8",
                )
                parsed.append(read_manifest(manifest))

        self.assertEqual(len(manifests) ** 2, 7225)
        for i, expected in enumerate(manifests):
            for j, observed in enumerate(manifests):
                actual = compare(parsed[i], parsed[j])
                reference = reference_report(expected, observed)
                self.assertEqual(actual, reference, (expected, observed))
