"""Séance: post-mortem resurrection (spec: .kiro/specs/seance-postmortem).

Task 1: post-mortem listener (SEA-1.1), progress detector (SEA-1.2), bind policy (SEA-4.2).
"""

from necro.seance.bind import DEFAULT_BIND_HOST, resolve_bind_host
from necro.seance.candidates import Candidate, CandidateSource, Hints, candidates
from necro.seance.label import SEANCE_LABEL, is_seance, tomb_state
from necro.seance.listener import PostMortemRecorder, make_server
from necro.seance.loop import Budget, DeviceIO, loop
from necro.seance.progress import ProgressDetector, ProgressReport, Signal, Stage
from necro.seance.seal import (
    CertificateRejected,
    SealedTombError,
    is_certificate_rejection,
    seal_tomb,
)

__all__ = [
    "CertificateRejected",
    "SealedTombError",
    "is_certificate_rejection",
    "seal_tomb",
    "SEANCE_LABEL",
    "is_seance",
    "tomb_state",
    "Budget",
    "DeviceIO",
    "loop",
    "Candidate",
    "CandidateSource",
    "Hints",
    "candidates",
    "DEFAULT_BIND_HOST",
    "PostMortemRecorder",
    "ProgressDetector",
    "ProgressReport",
    "Signal",
    "Stage",
    "make_server",
    "resolve_bind_host",
]
