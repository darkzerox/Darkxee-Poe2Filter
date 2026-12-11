#!/usr/bin/env python3
"""
Generate the market-value filter group from poe.ninja prices.

Fetches the current exchange prices of the latest PoE2 trade league from
poe.ninja, keeps the items worth at least the lowest configured tier, and
writes them as tiered Show blocks to ``dzx_filter/filter_group/market_value.filter``.

Settings live under ``market_value`` in config.json. When poe.ninja cannot be
reached the existing file is left untouched, so a build never breaks offline.

Usage:
    python script/update_market_filter.py
    python script/update_market_filter.py --league Standard
"""

import argparse
import json
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
API_ROOT = "https://poe.ninja/poe2/api"
USER_AGENT = "dzx-filter-poe2-builder"
SOUND_DIR = "dzx_filter/soundeffect/type-01"

DEFAULT_SETTINGS: Dict = {
    "enabled": True,
    "league": "auto",
    "output_file": "market_value.filter",
    "types": ["Currency"],
    "min_volume": 1.0,
    "tiers": [{"name": "S", "min_divine": 1.0}],
    "exclude": [],
}


@dataclass(frozen=True)
class MarketItem:
    name: str
    category: str
    divine: float
    volume: float


@dataclass(frozen=True)
class TierStyle:
    font_size: int
    text: str
    border: str
    background: str
    effect: str
    minimap: str
    sound: str


# Styles reuse the colour language of the hand-made groups (soul_core.filter).
TIER_STYLES: Dict[str, TierStyle] = {
    "S": TierStyle(45, "232 231 171", "232 37 97", "232 37 97", "Red", "0 Red Star", "special_currency.mp3"),
    "A": TierStyle(42, "13 228 217", "42 250 233", "5 46 84", "Blue", "0 Blue Star", "currency.mp3"),
    "B": TierStyle(38, "13 228 217", "42 250 233", "5 46 84", "Blue Temp", "1 Blue Circle", "currency.mp3"),
}


def load_settings() -> Dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = json.load(f)
    settings = dict(DEFAULT_SETTINGS)
    settings.update(config.get("market_value", {}))
    return settings


def fetch_json(path: str, params: Optional[Dict[str, str]] = None) -> Dict:
    url = API_ROOT + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def resolve_league(requested: str) -> str:
    """Return the requested league, or for 'auto' the current softcore challenge league."""
    if requested != "auto":
        return requested
    leagues = fetch_json("/data/index-state")["economyLeagues"]
    for league in leagues:
        if not league["hardcore"] and not league["isPrivate"] and league["name"] != "Standard":
            return league["name"]
    return "Standard"


def fetch_items(league: str, item_type: str) -> List[MarketItem]:
    data = fetch_json("/economy/exchange/current/overview", {"league": league, "type": item_type})
    by_id = {item["id"]: item for item in data.get("items", [])}
    items = []
    for line in data.get("lines", []):
        meta = by_id.get(line["id"])
        if meta is None or line.get("primaryValue") is None:
            continue
        items.append(MarketItem(
            name=meta["name"],
            category=meta.get("category", item_type),
            divine=float(line["primaryValue"]),
            volume=float(line.get("volumePrimaryValue") or 0.0),
        ))
    return items


def assign_tiers(items: List[MarketItem], settings: Dict) -> Dict[str, List[MarketItem]]:
    """Bucket items by the highest tier whose divine threshold they reach."""
    tiers = sorted(settings["tiers"], key=lambda t: t["min_divine"], reverse=True)
    excluded = set(settings["exclude"])
    buckets: Dict[str, List[MarketItem]] = {t["name"]: [] for t in tiers}
    seen = set()
    for item in sorted(items, key=lambda i: (-i.divine, i.name)):
        # Names with brackets (e.g. "Uncut Skill Gem (Level 20)") are not BaseTypes.
        if item.name in seen or item.name in excluded or "(" in item.name:
            continue
        if item.volume < settings["min_volume"]:
            continue
        for tier in tiers:
            if item.divine >= tier["min_divine"]:
                buckets[tier["name"]].append(item)
                seen.add(item.name)
                break
    return buckets


def quote(name: str) -> str:
    return '"' + name.replace('"', "") + '"'


def render(league: str, settings: Dict, buckets: Dict[str, List[MarketItem]]) -> str:
    lines = [
        "#------------------------------------------------------------------------------",
        "# Market Value (auto-generated, do not edit by hand)",
        "#------------------------------------------------------------------------------",
        "# Source: poe.ninja/poe2/economy, league: " + league,
        "# Regenerate: python script/update_market_filter.py (runs on every build)",
        "# Tune tiers, item types and exclusions under \"market_value\" in config.json",
        "",
    ]
    for tier in sorted(settings["tiers"], key=lambda t: t["min_divine"], reverse=True):
        names = sorted(item.name for item in buckets[tier["name"]])
        if not names:
            continue
        style = TIER_STYLES[tier["name"]]
        lines += [
            "#--------------------------------",
            "# Tier {}: {}+ Divine".format(tier["name"], tier["min_divine"]),
            "#--------------------------------",
            "Show",
            "  BaseType == " + " ".join(quote(n) for n in names),
            "  SetFontSize {}".format(style.font_size),
            "  SetTextColor " + style.text,
            "  SetBorderColor " + style.border,
            "  SetBackgroundColor " + style.background,
            "  PlayEffect " + style.effect,
            "  MinimapIcon " + style.minimap,
            '  CustomAlertSound "{}/{}" 100'.format(SOUND_DIR, style.sound),
            "",
        ]
    return "\n".join(lines)


def update_market_filter(league_override: Optional[str] = None) -> bool:
    """Regenerate the market filter. Returns False, keeping the old file, on any fetch error."""
    settings = load_settings()
    if not settings["enabled"]:
        print("ℹ️ Market value filter disabled in config.json")
        return True
    unknown = [t["name"] for t in settings["tiers"] if t["name"] not in TIER_STYLES]
    if unknown:
        raise ValueError("No style for market tiers: " + ", ".join(unknown))

    output = PROJECT_ROOT / "dzx_filter" / "filter_group" / settings["output_file"]
    try:
        league = resolve_league(league_override or settings["league"])
        items: List[MarketItem] = []
        for item_type in settings["types"]:
            items += fetch_items(league, item_type)
    except Exception as e:  # network, HTTP or payload errors: keep last good file
        print("⚠️ poe.ninja unavailable ({}), keeping existing {}".format(e, output.name))
        return False

    buckets = assign_tiers(items, settings)
    output.write_text(render(league, settings, buckets), encoding="utf-8")
    counts = ", ".join("{}={}".format(name, len(group)) for name, group in buckets.items())
    print("✅ {} updated from {} prices ({} items priced; {})".format(output.name, league, len(items), counts))
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate market_value.filter from poe.ninja prices")
    parser.add_argument("--league", help="League name; overrides config (default: auto)")
    args = parser.parse_args()
    return 0 if update_market_filter(args.league) else 1


if __name__ == "__main__":
    sys.exit(main())
