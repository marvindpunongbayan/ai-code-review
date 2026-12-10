"""AI code review for GitLab merge requests and GitHub pull requests."""

__version__ = "0.1.0"

from .cli import main
from .config import Config, ConfigError
from .diffs import FileDiff, build_block, make_batches
from .providers import GitHub, GitLab, NotApplicable, Provider, PullInfo

__all__ = [
    "Config",
    "ConfigError",
    "FileDiff",
    "GitHub",
    "GitLab",
    "NotApplicable",
    "Provider",
    "PullInfo",
    "__version__",
    "build_block",
    "main",
    "make_batches",
]
