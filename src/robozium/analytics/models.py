"""Values shared by the extraction and loading stages."""

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field
from roboz.runtime.persistence import RunStatus


class Header(BaseModel):
    schema_version: Literal[5, 6]
    conversation_id: str = Field(min_length=1)
    agent_name: str = Field(min_length=1)
    started_at: str
    ended_at: str | None = None
    status: RunStatus


@dataclass(frozen=True)
class Document:
    project: str
    source_path: str
    content: bytes
    sha256: str
    header: Header | None


@dataclass
class Ingestion:
    projects: int = 0
    imported: int = 0
    unchanged: int = 0
    skipped_active: int = 0
    interrupted: int = 0
    errors: int = 0
    issues: list[str] = field(default_factory=list)

    def report(self, source: str, reason: str) -> None:
        self.errors += 1
        if len(self.issues) < 5:
            self.issues.append(f"{source}: {reason}")
