"""Actor-based library filing (the former ``scratch`` workflow).

The module is intentionally independent from the rename pipeline: it consumes
folders that already contain a renamed video plus posters / subtitles and only
ever *moves* those folders into ``library / category / actor / work``.
"""

from .recognition import (
    BUILTIN_ACTOR_ALIASES,
    build_lexicon,
    extract_code,
    normalize_key,
    suggest_actors,
)

__all__ = [
    "BUILTIN_ACTOR_ALIASES",
    "build_lexicon",
    "extract_code",
    "normalize_key",
    "suggest_actors",
]
