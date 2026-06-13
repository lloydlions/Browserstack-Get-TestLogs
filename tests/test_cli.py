from __future__ import annotations

import unittest

from bs_get_evidence.artifacts import ArtifactName
from bs_get_evidence.cli import parse_artifact_filter


class CliTests(unittest.TestCase):
    def test_parse_artifact_filter_defaults_to_all(self) -> None:
        selected = parse_artifact_filter([])

        self.assertIn(ArtifactName.LOGS, selected)
        self.assertIn(ArtifactName.VIDEO, selected)
        self.assertIn(ArtifactName.NETWORK, selected)
        self.assertIn(ArtifactName.SCREENSHOTS, selected)

    def test_parse_artifact_filter_allows_comma_separated_values(self) -> None:
        selected = parse_artifact_filter(["video,logs"])

        self.assertEqual(selected, {ArtifactName.VIDEO, ArtifactName.LOGS})

    def test_parse_artifact_filter_rejects_unknown_artifact(self) -> None:
        with self.assertRaises(ValueError):
            parse_artifact_filter(["unknown"])


if __name__ == "__main__":
    unittest.main()

