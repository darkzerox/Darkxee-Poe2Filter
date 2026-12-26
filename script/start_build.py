#!/usr/bin/env python3
"""
DZX Filter Build System
======================

Main build script for generating Path of Exile 2 filter files.
This script merges individual filter components into complete filter files
for different platforms and configurations.

Author: Darkxee
License: MIT
"""

import sys
import os
import time
import argparse
import json
import shutil
from pathlib import Path
from typing import List, Dict, Optional

# Add current directory to path for imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

try:
    import merge_file
    from update_market_filter import update_market_filter
    from update_unique_filter import update_unique_filter
    from build_css import filter_to_css
    from build_html import write_html_to_file
except ImportError as e:
    print(f"❌ Error importing required modules: {e}")
    print("Please ensure all required Python files are present in the script directory.")
    sys.exit(1)

# ==============================================================================
# CONFIGURATION
# ==============================================================================

def load_config() -> Dict:
    """Load configuration from config.json"""
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    config_path = project_root / "config.json"
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        print(f"✅ Configuration loaded from {config_path}")
        return config
    except FileNotFoundError:
        print(f"⚠️ Config file not found at {config_path}, using default configuration")
        return get_default_config()
    except json.JSONDecodeError as e:
        print(f"❌ Error parsing config.json: {e}")
        print("Using default configuration")
        return get_default_config()

def get_default_config() -> Dict:
    """Get default configuration if config.json is not available"""
    return {
        "sound_effects": {"available_types": ["type-01"], "default_type": "type-01"},
        "filter_groups": {
            "MAIN_GROUP": [
                "gacha.filter", "crafting.filter", "gold.filter", "uncut_gems.filter", 
                "scroll_of_wisdom.filter", "salvage.filter", "amulets.filter", "belts.filter", 
                "jewel.filter", "ring.filter", "key.filter", "relics.filter", "rune.filter", "soul_core.filter", "waystones.filter", "flasks.filter", 
                "charms.filter", "omen.filter", "currency.filter", "olroths_legacy.filter", "rarity_unique.filter", 
                "rarity_rare.filter", "rarity_magic.filter"
            ],
            "BREACH_GROUP": [
                "gacha.filter", "crafting.filter", "gold.filter", "amulets.filter", 
                "jewel.filter", "ring.filter", "map_breach.filter", "uncut_gems.filter", 
                "scroll_of_wisdom.filter", "salvage.filter", "belts.filter", "key.filter", 
                "relics.filter", "rune.filter", "soul_core.filter", 
                "waystones.filter", "flasks.filter", "charms.filter", "omen.filter", "currency.filter", 
                "olroths_legacy.filter", "rarity_unique.filter", "rarity_rare.filter", "rarity_magic.filter"
            ],
            "TEMPLE_GROUP": [
                "map_temple.filter",
                "mirror_tier.filter",
                "omen.filter",
                "currency.filter"
            ]
        },
        "filter_variants": [
            {"name": "dzx-poe2", "description": "Main filter", "group": "MAIN_GROUP", 
             "platforms": ["pc"], "no_hide_variant": True},
            {"name": "dzx-poe2-breach", "description": "Breach optimized", "group": "BREACH_GROUP", 
             "platforms": ["pc", "ps5"], "no_hide_variant": False},
            {"name": "dzx-poe2-PS5", "description": "PS5 version", "group": "MAIN_GROUP", 
             "platforms": ["ps5"], "no_hide_variant": True},
             {
                "name": "dzx-poe2-temple",
                "description": "Temple optimized",
                "group": "TEMPLE_GROUP",
                "platforms": ["pc","ps5"],    
                "no_hide_variant": False
             }
        ]
    }

# Load configuration
CONFIG = load_config()

# Extract values from config for backwards compatibility
SOUND_EFFECT_TYPES = CONFIG.get("sound_effects", {}).get("available_types", ["type-01"])

# Get filter groups from config
MAIN_GROUP = CONFIG.get("filter_groups", {}).get("MAIN_GROUP", [])
BREACH_GROUP = CONFIG.get("filter_groups", {}).get("BREACH_GROUP", [])
TEMPLE_GROUP = CONFIG.get("filter_groups", {}).get("TEMPLE_GROUP", [])
DONT_RARE_GROUP = CONFIG.get("filter_groups", {}).get("DONT_RARE_GROUP", [])

# Get filter variants from config
def get_filter_variants():
    """Get filter variants from config, converting group names to actual groups"""
    variants = []
    for variant_config in CONFIG.get("filter_variants", []):
        if not variant_config.get("enabled", True):
            continue
            
        variant = variant_config.copy()
        
        # Convert group name to actual group
        group_name = variant.get("group", "MAIN_GROUP")
        if group_name == "MAIN_GROUP":
            variant["group"] = MAIN_GROUP
        elif group_name == "BREACH_GROUP":
            variant["group"] = BREACH_GROUP
        elif group_name == "TEMPLE_GROUP":
            variant["group"] = TEMPLE_GROUP
        elif group_name == "DONT_RARE_GROUP":
            variant["group"] = DONT_RARE_GROUP
        else:
            # If it's already a list, keep it as is
            if isinstance(group_name, list):
                variant["group"] = group_name
            else:
                print(f"⚠️ Unknown group '{group_name}', using MAIN_GROUP")
                variant["group"] = MAIN_GROUP
        
        # Set default sound type if not specified
        if "sound_type" not in variant:
            variant["sound_type"] = CONFIG.get("sound_effects", {}).get("default_type", "type-01")
            
        variants.append(variant)
    
    return variants

FILTER_VARIANTS = get_filter_variants()

# ==============================================================================
# UTILITY FUNCTIONS
# ==============================================================================

def print_banner():
    """Print a nice banner for the build system"""
    banner = """
    ╔═══════════════════════════════════════════════════════════════╗
    ║                     DZX Filter Build System                   ║
    ║                   Path of Exile 2 Item Filters               ║
    ╚═══════════════════════════════════════════════════════════════╝
    """
    print(banner)

def print_step(step: str, description: str):
    """Print a build step with formatting"""
    print(f"\n🔨 {step}: {description}")
    print("─" * 60)

def print_success(message: str):
    """Print success message"""
    print(f"✅ {message}")

def print_error(message: str):
    """Print error message"""
    print(f"❌ {message}")

def print_warning(message: str):
    """Print warning message"""
    print(f"⚠️  {message}")

def validate_filter_files(group: List[str]) -> List[str]:
    """Validate that all filter files exist"""
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    filter_group_path = project_root / "dzx_filter" / "filter_group"
    
    missing_files = []
    for filter_file in group:
        filter_path = filter_group_path / filter_file
        if not filter_path.exists():
            missing_files.append(str(filter_path))
    
    return missing_files

def prepare_directories():
    """Prepare dist directories and copy static assets, and clean up old root files"""
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    
    dist_filter = project_root / "dist" / "filter"
    dist_web = project_root / "dist" / "web"
    
    # Create directories
    dist_filter.mkdir(parents=True, exist_ok=True)
    dist_web.mkdir(parents=True, exist_ok=True)
    
    # Copy soundeffect to dist/filter
    src_sound = project_root / "dzx_filter" / "soundeffect"
    dst_sound = dist_filter / "dzx_filter" / "soundeffect"
    if src_sound.exists():
        if dst_sound.exists():
            shutil.rmtree(dst_sound)
        shutil.copytree(src_sound, dst_sound)
        print("   ✅ Copied soundeffect to dist/filter/")
        
    # Copy web assets to dist/web/dzx_filter
    web_assets = ["images", "fonts", "soundeffect"]
    for asset in web_assets:
        src = project_root / "dzx_filter" / asset
        if src.exists():
            dst = dist_web / "dzx_filter" / asset
            if dst.exists():
                shutil.rmtree(dst)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst)
            print(f"   ✅ Copied {asset} to dist/web/dzx_filter/")
            
    # Clean up old files in root
    try:
        # Delete old .filter files in root
        for old_filter in project_root.glob("*.filter"):
            old_filter.unlink()
            print(f"   🧹 Removed old filter file from root: {old_filter.name}")
            
        # Delete old index.html in root
        old_html = project_root / "index.html"
        if old_html.exists():
            old_html.unlink()
            print("   🧹 Removed old index.html from root")
    except Exception as e:
        print(f"   ⚠️ Warning during cleanup: {e}")

def copy_filters_to_game():
    """Copy compiled filters and sound effects to the game directory"""
    game_path_str = CONFIG.get("build", {}).get("output_game_filter_path")
    if not game_path_str or game_path_str == "/path/to/pathofexile2/filter":
        print("\n   ℹ️ Game filter path not configured, skipping copy to game folder")
        return

    # Expand environment variables like %USERPROFILE%
    game_path_str = os.path.expandvars(game_path_str)
    
    # Check if we are in GitHub Actions or other CI
    if os.environ.get('GITHUB_ACTIONS') == 'true' or os.environ.get('CI') == 'true':
        print("\n   ℹ️ CI environment detected (GitHub Actions), skipping copy to game folder to avoid invalid paths")
        return

    game_path = Path(game_path_str)
    
    # Ensure the path is absolute and valid after expansion
    if not game_path.is_absolute():
        print(f"\n   ⚠️ Expanded path '{game_path}' is not absolute. Skipping copy.")
        return
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    dist_filter = project_root / "dist" / "filter"

    if not dist_filter.exists():
        print_error(f"Source directory {dist_filter} does not exist")
        return

    print_step("Deploying", f"Copying filters to {game_path}")
    
    try:
        # Create game directory if it doesn't exist
        game_path.mkdir(parents=True, exist_ok=True)
        
        # Copy all contents from dist/filter to game_path
        # We use a loop or copytree with dirs_exist_ok=True (Python 3.8+)
        for item in dist_filter.iterdir():
            dest = game_path / item.name
            if item.is_dir():
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)
        
        print_success(f"Successfully copied filters to {game_path}")
    except Exception as e:
        print_error(f"Failed to copy filters to game directory: {e}")

# ==============================================================================
# BUILD FUNCTIONS  
# ==============================================================================

def build_filter_variant(variant: Dict, args: argparse.Namespace) -> bool:
    """Build a specific filter variant"""
    name = variant['name']
    description = variant['description']
    group = variant['group']
    sound_type = variant['sound_type']
    platforms = variant['platforms']
    no_hide_variant = variant.get('no_hide_variant', False)
    
    print(f"\n📦 Building variant: {name}")
    print(f"   Description: {description}")
    print(f"   Platforms: {', '.join(platforms)}")
    print(f"   Files: {len(group)} filter components")
    
    success_count = 0
    total_builds = 0
    
    # Build for each platform
    for platform in platforms:
        is_ps5 = platform == 'ps5'
        
        # Main variant
        output_name = f"{name}" if not is_ps5 or 'PS5' in name else f"{name}-PS5"
        total_builds += 1
        
        print(f"   Building {output_name}.filter...")
        try:
            if merge_file.merge_files_from_array(
                group, output_name, sound_type, 
                removeSoundEffect=is_ps5, hideItem=False
            ):
                success_count += 1
                print(f"   ✅ {output_name}.filter created successfully")
            else:
                print_error(f"Failed to create {output_name}.filter")
        except Exception as e:
            print_error(f"Error building {output_name}.filter: {e}")
        
        # No-hide variant (if enabled)
        if no_hide_variant:
            no_hide_name = f"{output_name}-no-hide" 
            total_builds += 1
            
            print(f"   Building {no_hide_name}.filter...")
            try:
                if merge_file.merge_files_from_array(
                    group, no_hide_name, sound_type,
                    removeSoundEffect=is_ps5, hideItem=True
                ):
                    success_count += 1
                    print(f"   ✅ {no_hide_name}.filter created successfully")
                else:
                    print_error(f"Failed to create {no_hide_name}.filter")
            except Exception as e:
                print_error(f"Error building {no_hide_name}.filter: {e}")
    
    return success_count == total_builds

def build_special_variants(args: argparse.Namespace) -> bool:
    """Build special filter variants from config"""
    print_step("Building Special Variants", "Creating specialized filters")
    
    special_variants = CONFIG.get("special_variants", [])
    if not special_variants:
        print("   No special variants configured")
        return True
    
    success_count = 0
    total_builds = len([v for v in special_variants if v.get("enabled", True)])
    
    for variant in special_variants:
        if not variant.get("enabled", True):
            continue
            
        name = variant.get("name", "unknown")
        description = variant.get("description", "")
        group_raw = variant.get("group", "MAIN_GROUP")
        remove_sounds = variant.get("remove_sounds", False)
        hide_items = variant.get("hide_items", False)
        sound_type = variant.get("sound_type", CONFIG.get("sound_effects", {}).get("default_type", "type-01"))
        
        # Convert group name to actual group
        if isinstance(group_raw, str):
            if group_raw == "MAIN_GROUP":
                group = MAIN_GROUP
            elif group_raw == "BREACH_GROUP":
                group = BREACH_GROUP
            elif group_raw == "TEMPLE_GROUP":
                group = TEMPLE_GROUP
            elif group_raw == "DONT_RARE_GROUP":
                group = DONT_RARE_GROUP
            else:
                print(f"      ⚠️ Unknown group '{group_raw}', using MAIN_GROUP")
                group = MAIN_GROUP
        elif isinstance(group_raw, list):
            group = group_raw
        else:
            group = MAIN_GROUP
        
        print(f"   Building {name}.filter...")
        print(f"      {description}")
        
        try:
            if merge_file.merge_files_from_array(
                group, name, sound_type,
                removeSoundEffect=remove_sounds, 
                hideItem=hide_items
            ):
                success_count += 1
                print(f"   ✅ {name}.filter created successfully")
            else:
                print_error(f"Failed to create {name}.filter")
        except Exception as e:
            print_error(f"Error building {name} variant: {e}")
    
    return success_count == total_builds

def build_css_and_html(args: argparse.Namespace) -> bool:
    """Build CSS styles and HTML preview"""
    success = True
    
    if not args.skip_css:
        print_step("Building CSS", "Generating filter styles")
        try:
            filter_to_css(MAIN_GROUP, "filter_styles.css")
            print_success("CSS file generated successfully")
        except Exception as e:
            print_error(f"Error generating CSS: {e}")
            success = False
    
    if not args.skip_html:
        print_step("Building HTML Preview", "Generating web preview")
        try:
            if write_html_to_file(MAIN_GROUP, "index.html"):
                print_success("HTML preview generated successfully")
            else:
                print_error("Failed to generate HTML preview")
                success = False
        except Exception as e:
            print_error(f"Error generating HTML: {e}")
            success = False
    
    return success

def main():
    """Main build function"""
    parser = argparse.ArgumentParser(
        description="DZX Filter Build System - Generate Path of Exile 2 item filters",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python start_build.py                    # Build all filters
  python start_build.py --skip-css         # Skip CSS generation
  python start_build.py --skip-html        # Skip HTML preview
  python start_build.py --validate-only    # Only validate filter files
        """
    )
    
    parser.add_argument('--skip-css', action='store_true',
                       help='Skip CSS generation')
    parser.add_argument('--skip-html', action='store_true', 
                       help='Skip HTML preview generation')
    parser.add_argument('--validate-only', action='store_true',
                       help='Only validate filter files, do not build')
    parser.add_argument('--verbose', '-v', action='store_true',
                       help='Enable verbose output')
    parser.add_argument('--skip-market', action='store_true',
                       help='Do not refresh market_value.filter and unique/*.filter prices')

    args = parser.parse_args()
    
    # Print banner
    print_banner()
    
    start_time = time.time()
    
    # Prepare directories and clean up
    print_step("Preparation", "Setting up output directories and cleaning up")
    prepare_directories()

    if not args.skip_market and not args.validate_only:
        print_step("Market Prices", "Refreshing market_value.filter from poe.ninja")
        update_market_filter()
        print_step("Unique Prices", "Refreshing unique/*.filter from poe2scout")
        update_unique_filter()

    # Validate filter files
    print_step("Validation", "Checking filter files")
    all_files = list(set(MAIN_GROUP + BREACH_GROUP + TEMPLE_GROUP + DONT_RARE_GROUP))  # Remove duplicates
    missing_files = validate_filter_files(all_files)
    
    if missing_files:
        print_error("Missing filter files:")
        for file in missing_files:
            print(f"   - {file}")
        return 1
    else:
        print_success(f"All {len(all_files)} filter files found")
    
    if args.validate_only:
        print("\n🎉 Validation complete - all files present!")
        return 0
    
    # Build all variants
    print_step("Building Filter Variants", f"Creating {len(FILTER_VARIANTS)} variants")
    
    total_success = 0
    for variant in FILTER_VARIANTS:
        if build_filter_variant(variant, args):
            total_success += 1
    
    # Build special variants
    special_success = build_special_variants(args)
    
    # Build CSS and HTML
    web_success = build_css_and_html(args)
    
    # Summary
    end_time = time.time()
    duration = end_time - start_time
    
    print(f"\n{'='*60}")
    print("📊 BUILD SUMMARY")
    print(f"{'='*60}")
    print(f"✅ Filter variants built: {total_success}/{len(FILTER_VARIANTS)}")
    print(f"✅ Special variants: {'Success' if special_success else 'Failed'}")
    print(f"✅ Web assets: {'Success' if web_success else 'Failed'}")
    print(f"⏱️  Build time: {duration:.2f} seconds")
    
    if total_success == len(FILTER_VARIANTS) and special_success and web_success:
        print("\n🎉 All builds completed successfully!")
        
        # Copy to game directory if configured
        copy_filters_to_game()
        
        return 0
    else:
        print(f"\n⚠️  Some builds failed. Check the output above for details.")
        return 1

# ==============================================================================
# ENTRY POINT
# ==============================================================================

if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n\n⚠️ Build cancelled by user")
        sys.exit(130)
    except Exception as e:
        print_error(f"Unexpected error: {e}")
        if '--verbose' in sys.argv or '-v' in sys.argv:
            import traceback
            traceback.print_exc()
        sys.exit(1)
