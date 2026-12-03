"""Phylactery: coverage scoring of a capture (Soul completeness).

Spec: .kiro/specs/phylactery-coverage (COV-1.1, COV-1.2, COV-1.3, COV-3.1).
"""

from necro.coverage.live import LiveCoverage
from necro.coverage.score import DEFAULT_N, CoverageReport, score

__all__ = ["DEFAULT_N", "CoverageReport", "LiveCoverage", "score"]
