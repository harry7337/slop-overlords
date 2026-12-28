from dataclasses import dataclass
from typing import Optional


class DiscoveryError(Exception):
    """A recoverable problem with a provider or media file."""


@dataclass(frozen=True)
class Candidate:
    provider: str
    title: str
    page_url: str
    media_url: str = ""
    rights: str = "review"
    license: str = ""
    credit: str = ""
    note: str = ""
    size_bytes: Optional[int] = None
    silent: bool = False
    license_url: str = ""
    description: str = ""
    duration: Optional[float] = None
