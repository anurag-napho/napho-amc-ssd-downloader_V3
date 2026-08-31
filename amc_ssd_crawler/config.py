from dataclasses import dataclass, field, fields
import json
from pathlib import Path

@dataclass
class Config:
    amc_workers: int = 8
    global_http_concurrency: int = 20
    per_domain_concurrency: int = 3
    timeout_seconds: int = 45
    retries: int = 3
    retry_base_seconds: float = 1.5
    max_file_bytes: int = 100 * 1024 * 1024
    max_zip_members: int = 500
    max_zip_member_bytes: int = 100 * 1024 * 1024
    max_zip_uncompressed_bytes: int = 500 * 1024 * 1024
    max_zip_ratio: float = 200.0
    max_nested_zip_depth: int = 1
    max_crawl_pages_per_amc: int = 40
    max_crawl_depth: int = 2
    max_candidates_per_amc: int = 150
    playwright_fallback: bool = True
    respect_robots_txt: bool = True
    parser_timeout_seconds: int = 60
    pdf_max_pages: int = 0  # 0 = all pages
    spreadsheet_max_sheets: int = 0  # 0 = all sheets
    spreadsheet_max_rows: int = 0  # 0 = all rows
    official_websites: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        positive = ["amc_workers","global_http_concurrency","per_domain_concurrency","timeout_seconds","retries","max_file_bytes","max_zip_members","max_zip_member_bytes","max_zip_uncompressed_bytes","max_crawl_pages_per_amc","max_candidates_per_amc","parser_timeout_seconds"]
        for name in positive:
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")
        if self.max_crawl_depth < 0 or self.max_nested_zip_depth < 0:
            raise ValueError("crawl/ZIP depth cannot be negative")

    @classmethod
    def load(cls, path: str | None):
        if not path:
            return cls()
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        allowed = {f.name for f in fields(cls)}
        unknown = set(data) - allowed
        if unknown:
            raise ValueError(f"Unknown config keys: {', '.join(sorted(unknown))}")
        return cls(**data)
