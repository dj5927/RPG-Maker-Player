// Synthetic folder fixtures; use the actual patched Beta74 rpg_projects.h.
#include "rpg_projects.h"
#include "duo-mvmz-owner.h"
#include <cassert>
#include <fstream>
#include <iostream>
#include <unistd.h>
namespace fs=std::filesystem;
using banana::rpg::inspect;
static void put(fs::path root,const char* name) {
    auto p=root/name;fs::create_directories(p.parent_path());std::ofstream(p)<<"fixture";
}
static void web(fs::path p,const char* core){
    put(p,"Index.HTML");put(p,"data/System.json");put(p,"js/plugins.js");put(p,core);
}
int main(){
    auto base=fs::temp_directory_path()/("rpgmp-scanner-"+std::to_string(getpid()));
    fs::create_directories(base);
    auto mv=base/"?? MV";web(mv/"www","js/rpg_core.js");
    auto mz=base/"MZ";web(mz,"js/rmmz_core.js");
    auto nested=base/"App"/"data"/"www";web(nested,"js/rpg_core.js");
    auto xp=base/"XP";put(xp,"Game.ini");put(xp,"Data/Scripts.rxdata");
    auto bad=base/"dual";web(bad,"js/rpg_core.js");put(bad,"js/rmmz_core.js");
    auto duplicate=base/"duplicate";web(duplicate,"js/rpg_core.js");put(duplicate,"js/Plugins.js");
    auto incomplete=base/"incomplete";put(incomplete,"Index.HTML");
    assert(inspect(mv,"mkxp").entry.empty());
    assert(inspect(mv,"mkxp",true).entry=="www/Index.HTML");
    assert(inspect(mz,"mkxp",true).engine=="RPG Maker MZ");
    assert(inspect(base/"App","mkxp",true).entry=="data/www/Index.HTML");
    assert(inspect(xp,"mkxp",true).engine=="RPG Maker XP");
    assert(inspect(bad,"mkxp",true).entry.empty());
    assert(inspect(duplicate,"mkxp",true).entry.empty());
    assert(inspect(incomplete,"mkxp",true).entry.empty());
    assert(banana::rpg::isWebEntry(mv/"www"/"Index.HTML"));
    assert(!banana::rpg::isWebEntry(xp/"Game.ini"));
    std::vector<banana::rpg::Project> found;
    banana::rpg::scan(base,"mkxp",found,"",0,true);
    assert(found.size()==4);
    assert(!banana::duo_mvmz::qualified()); // QA host has no qualification marker.
    fs::remove_all(base);
    std::cout<<"PASS existing MKXP scanner: XP/MV/MZ, nested www, Korean path, ambiguous and duplicate refusal\n";
}
