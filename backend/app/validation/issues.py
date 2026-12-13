from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any

ERROR, WARNING, INFO = "error", "warning", "info"


@dataclass(slots=True)
class Issue:
    code: str
    severity: str
    message: str
    field: str | None = None
    details: dict[str, Any] = dataclass_field(default_factory=dict)
