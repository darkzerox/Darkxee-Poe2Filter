#!/usr/bin/env python3
"""
Generate the unique-item filter groups from poe2scout prices.

Fetches current unique prices of the latest PoE2 trade league from
api.poe2scout.com and rewrites ``dzx_filter/filter_group/unique/<category>.filter``
with S-D tiers. A filter can only match BaseType, so each base gets the tier of the
most valuable unique on it; anything below the lowest tier falls through to
unique/fallback.filter (normal) or unique/hide_unpriced.filter (dont-rare).

Settings live under ``unique_value`` in config.json. When poe2scout cannot be
reached the existing files are left untouched, so a build never breaks offline.

Usage:
    python script/update_unique_filter.py
    python script/update_unique_filter.py --league Standard
"""

import argparse
import json
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from update_market_filter import TierStyle, quote

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
UNIQUE_DIR = PROJECT_ROOT / "dzx_filter" / "filter_group" / "unique"
API_ROOT = "https://api.poe2scout.com/poe2"
# Game data export; poe2scout base names are not always valid BaseTypes and the game rejects the filter.
BASE_ITEMS_URL = "https://repoe-fork.github.io/poe2/base_items.min.json"
USER_AGENT = "dzx-filter-poe2-builder"
SOUND = '"dzx_filter/soundeffect/type-01/unique.mp3" 100'
TOP_SOUND = '"dzx_filter/soundeffect/type-01/unique_top.wav" 100'
TOP_TIERS = ("S", "A")

DEFAULT_SETTINGS: Dict = {
    "enabled": True,
    "league": "auto",
    "min_quantity": 5,
    "tiers": [{"name": "S", "min_divine": 50.0}],
    "exclude": [],
}

# poe2scout category -> file title. Untiered uniques fall through to unique/fallback.filter
# (or unique/hide_unpriced.filter in the dont-rare variant).
CATEGORIES: Dict[str, str] = {
    "accessory": "Unique Accessories (เครื่องประดับ Unique)",
    "armour": "Unique Armour (เกราะ Unique)",
    "flask": "Unique Flasks & Charms (ขวดและเครื่องราง Unique)",
    "jewel": "Unique Jewels (อัญมณี Unique)",
    "map": "Unique Maps / Precursor Tablets (แผนที่ Unique)",
    "weapon": "Unique Weapons (อาวุธ Unique)",
    "sanctum": "Unique Sanctum Research (ของ Sanctum Unique)",
}

_RED = ("238 238 238", "53 13 13 255", "216 64 64")
_BROWN = ("175 96 37 255", "175 96 37 255", "53 13 13 255")
# Same colour language as the previous hand-made unique files; `sound` holds the PlayAlertSound args.
TIER_STYLES: Dict[str, TierStyle] = {
    "S": TierStyle(45, *_RED, "Red", "0 Red Star", "6 200"),
    "A": TierStyle(43, *_RED, "Red", "0 Red Star", "6 200"),
    "B": TierStyle(40, *_RED, "Red", "0 Red Star", "6 200"),
    "C": TierStyle(40, *_BROWN, "Red Temp", "1 Brown Star", "3 200"),
    "D": TierStyle(38, *_BROWN, "Brown Temp", "1 Brown Star", "3 200"),
}


@dataclass(frozen=True)
class UniqueItem:
    name: str
    base: str
    divine: float
    quantity: int


def load_settings() -> Dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)
    settings = dict(DEFAULT_SETTINGS)
    settings.update(config.get("unique_value", {}))
    return settings


def fetch_json(path: str, params: Optional[Dict] = None):
    url = API_ROOT + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_valid_bases() -> Set[str]:
    request = urllib.request.Request(BASE_ITEMS_URL, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        bases = json.load(response)
    return {b["name"] for b in bases.values() if b.get("release_state") != "unreleased"}


def validate_bases(items: List[UniqueItem], valid: Set[str]) -> Tuple[List[UniqueItem], List[UniqueItem]]:
    """Map poe2scout base names onto game BaseTypes; return (kept, dropped)."""
    kept, dropped = [], []
    for item in items:
        # poe2scout says "Abyss Precursor Tablet", the game says "Abyss Tablet".
        base = item.base.replace(" Precursor Tablet", " Tablet")
        if base in valid:
            kept.append(replace(item, base=base))
        else:
            dropped.append(item)
    return kept, dropped


def resolve_league(requested: str) -> Tuple[str, float]:
    """Return (league, exalted per divine); 'auto' picks the current softcore league."""
    leagues = fetch_json("/Leagues")
    if requested == "auto":
        league = next(l for l in leagues if l["IsCurrent"] and not l["Value"].startswith("HC "))
    else:
        league = next(l for l in leagues if l["Value"] == requested)
    return league["Value"], float(league["DivinePrice"])


def fetch_category(league: str, category: str, ex_per_divine: float) -> List[UniqueItem]:
    path = "/Leagues/{}/Uniques/ByCategory".format(urllib.parse.quote(league))
    items, page, pages = [], 1, 1
    while page <= pages:
        data = fetch_json(path, {"category": category, "page": page, "perPage": 250})
        pages = data["Pages"]
        for raw in data["Items"]:
            if raw.get("CurrentPrice") is None:
                continue
            items.append(UniqueItem(
                name=raw["Name"],
                base=raw["Type"],
                divine=float(raw["CurrentPrice"]) / ex_per_divine,
                quantity=int(raw.get("CurrentQuantity") or 0),
            ))
        page += 1
    return items


def assign_tiers(items: List[UniqueItem], settings: Dict) -> Dict[str, List[UniqueItem]]:
    """Bucket each BaseType, by its most valuable unique, into the highest tier it reaches."""
    tiers = sorted(settings["tiers"], key=lambda t: t["min_divine"], reverse=True)
    excluded = set(settings["exclude"])
    buckets: Dict[str, List[UniqueItem]] = {t["name"]: [] for t in tiers}
    seen = set()
    for item in sorted(items, key=lambda i: (-i.divine, i.name)):
        if item.base in seen or item.name in excluded or item.quantity < settings["min_quantity"]:
            continue
        for tier in tiers:
            if item.divine >= tier["min_divine"]:
                buckets[tier["name"]].append(item)
                seen.add(item.base)
                break
    return buckets


def price_label(divine: float, ex_per_divine: float) -> str:
    return "{:.1f}d".format(divine) if divine >= 1 else "{:.0f}ex".format(divine * ex_per_divine)


def style_lines(style: TierStyle, sound: str = SOUND) -> List[str]:
    return [
        "  SetFontSize {}".format(style.font_size),
        "  SetTextColor " + style.text,
        "  SetBorderColor " + style.border,
        "  SetBackgroundColor " + style.background,
        "  PlayAlertSound " + style.sound,
        "  PlayEffect " + style.effect,
        "  MinimapIcon " + style.minimap,
        "  CustomAlertSound " + sound,
    ]


def render(category: str, league: str, ex_per_divine: float, settings: Dict,
           buckets: Dict[str, List[UniqueItem]]) -> str:
    title = CATEGORIES[category]
    lines = [
        "#------------------------------------------------------------------------------",
        "# " + title,
        "#------------------------------------------------------------------------------",
        "# Auto-generated, do not edit by hand. Source: poe2scout.com, league: " + league,
        "# 1 Divine = {:.0f} Exalted. Regenerate: python script/update_unique_filter.py".format(ex_per_divine),
        "# Tune tiers and exclusions under \"unique_value\" in config.json",
        "",
    ]
    for tier in sorted(settings["tiers"], key=lambda t: t["min_divine"], reverse=True):
        group = buckets[tier["name"]]
        if not group:
            continue
        labels = ["{} {}".format(i.name, price_label(i.divine, ex_per_divine)) for i in group]
        lines += [
            "#--------------------------------",
            "# Tier {}: {}+ Divine".format(tier["name"], tier["min_divine"]),
            "#--------------------------------",
        ]
        lines += ["# " + " | ".join(labels[n:n + 5]) for n in range(0, len(labels), 5)]
        lines += [
            "Show",
            "  Rarity Unique",
            "  BaseType == " + " ".join(quote(i.base) for i in sorted(group, key=lambda i: i.base)),
        ] + style_lines(TIER_STYLES[tier["name"]], TOP_SOUND if tier["name"] in TOP_TIERS else SOUND) + [""]
    return "\n".join(lines)


def update_unique_filter(league_override: Optional[str] = None) -> bool:
    """Regenerate the unique filters. Returns False, keeping the old files, on any fetch error."""
    settings = load_settings()
    if not settings["enabled"]:
        print("ℹ️ Unique value filter disabled in config.json")
        return True
    unknown = [t["name"] for t in settings["tiers"] if t["name"] not in TIER_STYLES]
    if unknown:
        raise ValueError("No style for unique tiers: " + ", ".join(unknown))

    try:
        league, ex_per_divine = resolve_league(league_override or settings["league"])
        prices = {c: fetch_category(league, c, ex_per_divine) for c in CATEGORIES}
        valid_bases = fetch_valid_bases()
    except Exception as e:  # network, HTTP or payload errors: keep last good files
        print("⚠️ poe2scout unavailable ({}), keeping existing unique filters".format(e))
        return False

    dropped: List[UniqueItem] = []
    for category, items in prices.items():
        prices[category], lost = validate_bases(items, valid_bases)
        dropped += lost
    if dropped:
        print("⚠️ Skipped uniques whose base is not a game BaseType: " + ", ".join(
            "{} ({})".format(i.name, i.base) for i in dropped))

    # Render everything before writing so a bad payload cannot leave a half-updated set.
    outputs = {c: render(c, league, ex_per_divine, settings, assign_tiers(items, settings))
               for c, items in prices.items()}
    for category, text in outputs.items():
        (UNIQUE_DIR / (category + ".filter")).write_text(text, encoding="utf-8")
    total = sum(len(items) for items in prices.values())
    print("✅ unique filters updated from {} prices ({} uniques priced)".format(league, total))
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate unique/*.filter from poe2scout prices")
    parser.add_argument("--league", help="League name; overrides config (default: auto)")
    args = parser.parse_args()
    return 0 if update_unique_filter(args.league) else 1


if __name__ == "__main__":
    sys.exit(main())
