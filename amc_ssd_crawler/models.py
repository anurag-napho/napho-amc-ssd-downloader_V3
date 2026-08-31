from dataclasses import dataclass, field
from pathlib import Path
from enum import Enum

class ValidationState(str, Enum):
    VALIDATED = "VALIDATED"
    PARTIAL = "PARTIAL"
    INCONCLUSIVE = "INCONCLUSIVE"
    INVALID = "INVALID"

@dataclass
class Candidate:
    amc: str
    source_page: str
    url: str
    context: str = ""
    discovery_method: str = "html"
    score: int = 0

@dataclass
class ValidationResult:
    state: ValidationState
    schemes: list[str] = field(default_factory=list)
    evidence: str = ""
    note: str = ""

@dataclass
class FileRecord:
    amc: str
    source_url: str
    final_url: str
    path: Path
    format: str
    from_zip: bool = False
    zip_source: str = ""
    zip_member: str = ""
    sha256: str = ""
    validation_state: ValidationState = ValidationState.INCONCLUSIVE
    schemes: list[str] = field(default_factory=list)
    evidence: str = ""
    error: str = ""

    @property
    def valid_ssd(self) -> bool:
        return self.validation_state == ValidationState.VALIDATED

@dataclass
class AMCResult:
    amc: str
    expected_schemes: list[str]
    files: list[FileRecord] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    discovery_diagnostics: list[dict] = field(default_factory=list)
