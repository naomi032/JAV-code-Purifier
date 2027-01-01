"""Pure actor-name recognition helpers.

The recogniser is deliberately order-agnostic: a folded folder name is
searched for any known alias, regardless of whether the sequence number,
actor and title appear in the expected order.  Matching is lexical only and
never touches the network.

What helps recognition
----------------------
* NFKC + case folding handles full-width / half-width spellings.
* Katakana is folded to hiragana, so ``大槻ヒビキ`` and ``大槻ひびき`` agree.
* Common Japanese / Chinese glyph variants are mapped to one spelling.
* Spaces, punctuation and long-vowel marks are ignored.
* A small editable seed lexicon covers well-known stage-name variants such as
  ``大槻ひびき`` / ``大槻响``.  Users can add their own aliases in the UI.
* A bounded fuzzy match tolerates a small typo or missing long-vowel mark.

There is no way to infer every Chinese transliteration from a kana-only name
offline, so aliases are an explicit, user-extendable part of the design.
"""

from __future__ import annotations

import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..core.rules import FC2_CODE_RE, find_code, format_code

# Traditional / Japanese shinjitai forms → a common simplified spelling.  Both
# the library folder and the file/folder name pass through this table, so the
# direction only needs to be consistent.
_VARIANT_TABLE = str.maketrans(
    {
        "響": "响",
        "澤": "泽",
        "沢": "泽",
        "橋": "桥",
        "櫻": "樱",
        "桜": "樱",
        "國": "国",
        "廣": "广",
        "邊": "边",
        "邉": "边",
        "辺": "边",
        "濱": "滨",
        "浜": "滨",
        "島": "岛",
        "嶋": "岛",
        "黒": "黑",
        "髙": "高",
        "齊": "齐",
        "齋": "斋",
        "龍": "龙",
        "瀬": "濑",
        "瀨": "濑",
        "戶": "户",
        "戸": "户",
        "亞": "亚",
        "愛": "爱",
        "結": "结",
        "優": "优",
        "華": "华",
        "葉": "叶",
        "實": "实",
        "穂": "穗",
        "彌": "弥",
        "壽": "寿",
        "條": "条",
        "縣": "县",
        "藝": "艺",
        "氣": "气",
        "凜": "凛",
        "姫": "姬",
        "歩": "步",
        "渉": "涉",
        "恵": "惠",
        "絵": "绘",
        "園": "园",
    }
)

# Curated seed lexicon.  Values are aliases; the dictionary key is the
# canonical display/folder name when the actor is not yet in the library.
# Users can extend profiles without editing this file.
BUILTIN_ACTOR_ALIASES: Dict[str, Tuple[str, ...]] = {
    "葵つかさ": ("葵司", "葵つかさ", "Aoi Tsukasa"),
    "明日花キララ": ("明日花绮罗", "明日花綺羅", "明日花キララ", "Asuka Kirara"),
    "天海つばさ": ("天海翼", "天海つばさ", "Amami Tsubasa"),
    "相沢みなみ": ("相泽南", "相澤南", "相沢みなみ", "Aizawa Minami"),
    "伊藤舞雪": ("伊藤舞雪", "Ito Mayuki"),
    "大槻ひびき": ("大槻响", "大槻響", "大槻ひびき", "大槻ヒビキ", "Otsuki Hibiki", "Ootsuki Hibiki"),
    "河北彩花": ("河北彩花", "河北彩伽", "Kawakita Saika"),
    "風間ゆみ": ("风间由美", "風間由美", "風間ゆみ", "Kazama Yumi"),
    "君島みお": ("君岛美绪", "君島美緒", "君島みお", "Kimishima Mio"),
    "黒川すみれ": ("黑川堇", "黒川すみれ", "Kurokawa Sumire"),
    "小早川怜子": ("小早川玲子", "小早川怜子", "Kobayakawa Reiko"),
    "佐山愛": ("佐山爱", "佐山愛", "Sayama Ai"),
    "桜空もも": ("樱空桃", "櫻空桃", "桜空もも", "Sakura Momo"),
    "篠田ゆう": ("筱田优", "篠田優", "篠田ゆう", "Shinoda Yuu"),
    "白木優子": ("白木优子", "白木優子", "Shiraki Yuko"),
    "神宮寺ナオ": ("神宫寺奈绪", "神宮寺奈緒", "神宮寺ナオ", "Jinguji Nao"),
    "水野朝陽": ("水野朝阳", "水野朝陽", "Mizuno Asahi"),
    "武藤あやか": ("武藤彩香", "武藤あやか", "Muto Ayaka"),
    "桃乃木かな": ("桃乃木香奈", "桃乃木かな", "Momonogi Kana"),
    "深田えいみ": ("深田咏美", "深田詠美", "深田えいみ", "Fukada Eimi"),
    "三上悠亜": ("三上悠亚", "三上悠亞", "三上悠亜", "Mikami Yua"),
    "森沢かな": ("森泽佳奈", "森澤佳奈", "森沢かな", "Morisawa Kana"),
    "波多野結衣": ("波多野结衣", "波多野結衣", "Hatano Yui"),
    "橋本ありな": ("桥本有菜", "橋本有菜", "橋本ありな", "Hashimoto Arina"),
    "吉沢明歩": ("吉泽明步", "吉澤明步", "吉沢明歩", "Yoshizawa Akiho"),
    "翔田千里": ("翔田千里", "Shoda Chisato"),
}


def _fold_katakana(text: str) -> str:
    chars: List[str] = []
    for char in text:
        code = ord(char)
        if 0x30A1 <= code <= 0x30F6:  # full-size katakana → hiragana
            chars.append(chr(code - 0x60))
        else:
            chars.append(char)
    return "".join(chars)


def normalize_key(value: Any) -> str:
    """Return a punctuation-free, script-folded comparison key."""

    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = text.translate(_VARIANT_TABLE)
    text = _fold_katakana(text)
    result: List[str] = []
    for char in text:
        # Spaces, middle dots, hyphens and the long-vowel mark are separators
        # for name matching, not meaningful name content.
        if char in {"ー", "ｰ", "・", "･", "·"}:
            continue
        category = unicodedata.category(char)
        if category[0] in ("L", "N"):
            result.append(char)
    return "".join(result)


def extract_code(name: str) -> Optional[str]:
    """Extract the standard code, or ``None`` when the name has no code."""

    fc2 = FC2_CODE_RE.search(name)
    if fc2 is not None:
        return "FC2-PPV-" + fc2.group(1)
    match = find_code(name)
    if match is not None:
        return format_code(match, pad_digits=True)
    return None


def _seed_groups() -> List[Tuple[str, Tuple[str, ...]]]:
    groups: List[Tuple[str, Tuple[str, ...]]] = []
    for canonical, aliases in BUILTIN_ACTOR_ALIASES.items():
        values: List[str] = []
        seen = set()
        for value in (canonical,) + tuple(aliases):
            key = normalize_key(value)
            if key and key not in seen:
                values.append(value)
                seen.add(key)
        groups.append((canonical, tuple(values)))
    return groups


def _dedupe_aliases(canonical: str, aliases: Iterable[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for value in [canonical] + [str(alias) for alias in aliases]:
        text = value.strip()
        key = normalize_key(text)
        if not text or len(key) < 2 or key in seen:
            continue
        result.append(text)
        seen.add(key)
    return result


def build_lexicon(
    profiles: Iterable[Dict[str, Any]] = (),
    include_builtin: bool = True,
) -> List[Dict[str, Any]]:
    """Merge SQLite profiles with the built-in aliases.

    A profile that already represents a seeded actor (for example because the
    user's library calls her ``大槻响`` instead of ``大槻ひびき``) inherits all
    seed aliases.  The profile's own display name stays authoritative, which
    prevents creating a duplicate folder under the seed's spelling.
    """

    seeds = _seed_groups()
    used_seeds = set()
    result: List[Dict[str, Any]] = []

    for profile in profiles:
        name = str(profile.get("name") or "").strip()
        key = normalize_key(name)
        if not key:
            continue
        aliases = [str(alias) for alias in (profile.get("aliases") or [])]
        profile_keys = {key} | {normalize_key(alias) for alias in aliases}
        for index, (_canonical, seed_aliases) in enumerate(seeds):
            seed_keys = {normalize_key(alias) for alias in seed_aliases}
            if profile_keys & seed_keys:
                aliases.extend(seed_aliases)
                used_seeds.add(index)
        entry = {
            "name": name,
            "category": str(profile.get("category") or ""),
            "aliases": _dedupe_aliases(name, aliases),
            "known": True,
        }
        result.append(entry)

    if include_builtin:
        for index, (canonical, aliases) in enumerate(seeds):
            if index in used_seeds:
                continue
            result.append(
                {
                    "name": canonical,
                    "category": "",
                    "aliases": _dedupe_aliases(canonical, aliases),
                    "known": False,
                }
            )
    return result


def _fuzzy_alias_score(alias_key: str, haystack: str) -> float:
    """Best bounded-window similarity, or 0 when the alias is too different."""

    if len(alias_key) < 3 or len(haystack) < 3:
        return 0.0
    if len(alias_key) > len(haystack) + 2:
        return 0.0
    matcher = SequenceMatcher(None, alias_key, haystack, autojunk=False)
    block = matcher.find_longest_match(0, len(alias_key), 0, len(haystack))
    if block.size < max(1, len(alias_key) - 2):
        return 0.0
    best = 0.0
    # The best window almost always starts where the matching block aligns
    # with the alias.  Trying only a few offsets around that alignment keeps
    # the search cheap even with a large actor lexicon.
    base = block.b - block.a
    for window_length in range(max(2, len(alias_key) - 2), min(len(haystack), len(alias_key) + 2) + 1):
        for start in range(max(0, base - 2), min(base + 3, len(haystack) - window_length + 1)):
            if start > block.b or start + window_length < block.b + block.size:
                continue
            ratio = SequenceMatcher(
                None, alias_key, haystack[start : start + window_length], autojunk=False
            ).ratio()
            if ratio > best:
                best = ratio
    if best < 0.78:
        return 0.0
    # Keep accepted fuzzy suggestions in the same confidence band as medium
    # candidates; exact (1.0) always ranks above them.
    return min(0.9, 0.78 + 0.12 * (best - 0.78) / 0.22)


def suggest_actors(
    name: str,
    profiles: Iterable[Dict[str, Any]] = (),
    *,
    include_builtin: bool = True,
    lexicon: Optional[List[Dict[str, Any]]] = None,
    limit: int = 5,
) -> Dict[str, Any]:
    """Return ranked actor candidates for an arbitrary folder name.

    The whole name is searched, so the code / actor / title fields may appear
    in any order.  No candidate means the work needs a manual actor or a new
    category; the result never forces a low-confidence guess into a move.
    """

    haystack = normalize_key(name)
    entries = lexicon if lexicon is not None else build_lexicon(profiles, include_builtin)
    candidates: List[Dict[str, Any]] = []
    if haystack:
        for entry in entries:
            best_score = 0.0
            best_alias = ""
            for alias in entry.get("aliases", []):
                alias_key = normalize_key(alias)
                if len(alias_key) < 2:
                    continue
                if alias_key in haystack:
                    score = 1.0
                else:
                    score = _fuzzy_alias_score(alias_key, haystack)
                if score > best_score:
                    best_score = score
                    best_alias = str(alias)
            if best_score <= 0.0:
                continue
            candidates.append(
                {
                    "name": entry["name"],
                    "category": entry.get("category") or "",
                    "known": bool(entry.get("known", False)),
                    "score": round(best_score, 3),
                    "matched": best_alias,
                    "confidence": "high" if best_score >= 0.95 else "medium" if best_score >= 0.78 else "low",
                }
            )

    # More specific (longer) aliases break ties between identical exact hits.
    candidates.sort(
        key=lambda item: (
            -item["score"],
            -len(normalize_key(item["matched"])),
            item["name"],
        )
    )
    candidates = candidates[: max(1, int(limit))]
    ambiguous = (
        len(candidates) > 1
        and candidates[0]["score"] >= 0.78
        and candidates[1]["score"] >= 0.78
        and (candidates[0]["score"] - candidates[1]["score"]) < 0.08
    )
    return {"candidates": candidates, "ambiguous": ambiguous, "best": candidates[0] if candidates else None}
