"""Shared ingestion-pipeline result types used by jobs/services so that
per-company failures are tracked (and summarized) instead of silently
dropped or allowed to crash the whole run.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class CompanyProcessingStatus(str, Enum):
    SUCCESS = "SUCCESS"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


@dataclass(slots=True)
class IngestionSummary:
    attempted: int = 0
    succeeded: int = 0
    partial: int = 0
    failed: int = 0

    def record(self, status: CompanyProcessingStatus) -> None:
        self.attempted += 1
        if status == CompanyProcessingStatus.SUCCESS:
            self.succeeded += 1
        elif status == CompanyProcessingStatus.PARTIAL:
            self.partial += 1
        else:
            self.failed += 1

    def as_report(self) -> str:
        return (
            f"Companies attempted: {self.attempted}\n"
            f"Succeeded: {self.succeeded}\n"
            f"Partial data: {self.partial}\n"
            f"Failed: {self.failed}"
        )
