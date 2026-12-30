# Install this hook at the end of the qualified BananaOS MKXP
# compatibility preload, only after its own built-in patch pass.
# Fixed firmware-owned path; never load executable contents from a JSON file.
if ENV['BANANA_MKXP_SCRIPT_PATCHES'] != 'off' &&
   ENV['RPGMP_RGSS_GAME_ROOT'] && ENV['RPGMP_PATCH_DB']
  begin
    load '/usr/share/banana/mkxp-compat/rpgmp_rgss_patches.rb'
  rescue LoadError => e
    warn '[RPGMP] optional game profile loader unavailable: ' + e.message
  end
end
