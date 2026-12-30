"""Prepare the existing RPG Maker Player RGSS JSON loader environment."""
from pathlib import Path
import player

def for_project(game, data):
    if not game.native:
        raise player.Refused("RGSS profile requested for MV/MZ")
    # No Ruby executable is selected here. The firmware's supervisor owns the
    # ruby18/ruby19/ruby31/ruby32 choice, including its existing retry policy.
    registry=data/"banana"/"rpgmaker"/"_compat"/"patches.json"
    fp=game.fingerprints()
    env={"RPGMP_RGSS_ENGINE":game.engine,"RPGMP_RGSS_GAME_ROOT":str(game.root),
         "RPGMP_PATCH_DB":str(registry)}
    for rel,digest in fp.items():
        if rel.startswith("Data/Scripts."): env["RPGMP_PATCH_SHA_SCRIPTS"]=digest
        if rel.startswith("Data/System."): env["RPGMP_PATCH_SHA_SYSTEM"]=digest
    return env

# Firmware packaging contract: install the repository's shared
# preload/common/rpgmp_rgss_patches.rb under /usr/share/banana/mkxp-compat/
# and load exactly once AFTER BananaScriptCompat.patch_scripts. The parent
# native supervisor remains responsible for leases and menu lifecycle.
