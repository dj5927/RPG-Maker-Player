"""Generate separate frontend candidate patch from exact Beta74 source copies."""
from pathlib import Path
import difflib
HERE=Path(__file__).resolve().parent
BASE=HERE.parent/".duolite-qa/duo-beta74"
def change(s,old,new,count=1):
    assert s.count(old)==count,(old,s.count(old),count)
    return s.replace(old,new)
def scanner(s):
    s=change(s,'return id=="mkxp" || id=="easyrpg";','return id=="mkxp" || id=="easyrpg" || id=="mvmz";')
    s=change(s,'inline Project inspect(const fs::path& dir,const std::string& id) {', '''// Exact, case-insensitive folder lookup; a duplicate or symlink is a refusal.
inline fs::path uniquePath(const fs::path& root,const fs::path& relative,bool& invalid) {
    fs::path at=root;
    for(const auto& part:relative) {
        std::error_code ec;
        if(!fs::is_directory(at,ec))return {};
        fs::path next;
        for(fs::directory_iterator it(at,fs::directory_options::skip_permission_denied,ec),end;!ec&&it!=end;it.increment(ec)) {
            if(lower(it->path().filename().string())!=lower(part.string()))continue;
            std::error_code st;
            if(!next.empty()||it->is_symlink(st)||st){invalid=true;return {};}
            next=it->path();
        }
        if(ec||next.empty())return {};
        at=next;
    }
    return at;
}
inline Project webProject(const fs::path& dir,bool& invalid) {
    Project p;
    for(const auto& suffix:{"","www","data/www"}) {
        auto root=*suffix?uniquePath(dir,suffix,invalid):dir;
        if(invalid)return {};
        if(root.empty())continue;
        auto has=[&](const char* q){
            auto f=uniquePath(root,q,invalid);std::error_code ec;
            return !f.empty()&&fs::is_regular_file(f,ec)&&!ec;
        };
        auto index=uniquePath(root,"index.html",invalid);
        std::error_code ec;
        if(index.empty()||!fs::is_regular_file(index,ec)||ec||!has("data/System.json")||!has("js/plugins.js")){
            if(invalid)return {};
            continue;
        }
        bool mv=has("js/rpg_core.js"),mz=has("js/rmmz_core.js");
        if(invalid||(mv&&mz)){invalid=true;return {};}
        if(!mv&&!mz)continue;
        if(!p.entry.empty()){invalid=true;return {};}
        p.entry=index.lexically_relative(dir).generic_string();
        p.engine=mv?"RPG Maker MV":"RPG Maker MZ";
    }
    return p;
}
inline bool isWebEntry(const fs::path& entry) {
    if(lower(entry.filename().string())!="index.html")return false;
    bool invalid=false;
    auto project=webProject(entry.parent_path(),invalid);
    return !invalid&&!project.entry.empty()&&
        (entry.parent_path()/project.entry).lexically_normal()==entry.lexically_normal();
}
inline Project inspect(const fs::path& dir,const std::string& id,bool allowWeb=false) {''')
    s=change(s,'    if(id!="mkxp") return {};','''    if(id!="mkxp") return {};
    if(allowWeb) {
        bool invalid=false;auto web=webProject(dir,invalid);
        if(invalid||(!web.entry.empty()&&!types.empty()))return {};
        if(!web.entry.empty())return web;
    }''')
    s=change(s,'const std::string& rel="",int depth=0) {','const std::string& rel="",int depth=0,bool allowWeb=false) {')
    s=change(s,'auto p=inspect(e.path(),id);','auto p=inspect(e.path(),id,allowWeb);')
    s=change(s,'if(l!="data" && l!="graphics" && l!="audio") scan(root,id,result,next,n.size()>1 && n[0]==\'_\'?0:depth+1);',
       'if(l!="data" && l!="graphics" && l!="audio" && (!allowWeb || l!="www")) scan(root,id,result,next,n.size()>1 && n[0]==\'_\'?0:depth+1,allowWeb);')
    return s
def library(s):
    s=change(s,'#include "rpg_projects.h"','#include "rpg_projects.h"\n#include "duo-mvmz-owner.h"')
    s=change(s,'rpg::scan(dir, def.id, found);','rpg::scan(dir, def.id, found,"",0,detectBoard()=="duolite" && duo_mvmz::session());')
    return s
def main(s):
    s=change(s,'if (sys != "mkxp" && sys != "easyrpg" && sys!="ports"','if (sys != "mkxp" && sys != "easyrpg" && sys!="mvmz" && sys!="ports"')
    s=change(s,'#include "duo-easyrpg-owner.h"','#include "duo-easyrpg-owner.h"\n#include "duo-mvmz-owner.h"')
    s=change(s,'const bool nativeRpg=gameSysId=="mkxp" || gameSysId=="easyrpg";','const bool nativeRpg=gameSysId=="mkxp" || gameSysId=="easyrpg" || gameSysId=="mvmz";')
    # The wait/monitor phase uses shared native RPG controls, but no MKXP text
    # channel or heuristic top menu for MV/MZ. The existing ack protocol is identical.
    s=change(s,'const bool liteEasyRpg=gameSysId=="easyrpg" && banana::detectBoard()=="duolite";',
        'const bool liteRpgOwner=(gameSysId=="easyrpg" || gameSysId=="mvmz") && banana::detectBoard()=="duolite";')
    end=s.index('const bool liteEasyRpg=sd.id=="easyrpg"')
    start=s.index('const bool liteRpgOwner=')
    s=s[:start]+s[start:end].replace('liteEasyRpg','liteRpgOwner')+s[end:]
    s=change(s,'gameSysId = sd.id;','''const bool liteMvmz=sd.id=="mkxp" && banana::detectBoard()=="duolite" && rpg::isWebEntry(rom);
        gameSysId = liteMvmz?"mvmz":sd.id;''')
    s=change(s,'const std::string run = nativeKyuhachi ?','const std::string run = liteMvmz ? duo_mvmz::route : nativeKyuhachi ?')
    s=change(s,'const bool nativeNds=banana::detectBoard()=="duolite" && sd.id=="nds";','''if(liteMvmz && (!duo_mvmz::session() || run!=duo_mvmz::route ||
                !disp.duoEasyRpgReady() || !input.hasTouch(1))) {
            std::lock_guard<std::mutex> l(worker.uiLock);
            ui->setLibrary(lib.currentShelf(),game);
            settingsView.popup("RPG Maker MV/MZ","A qualified upper display and lower touch owner are required.");
            dirty=true;return false;
        }
        const bool liteRpgOwner=liteEasyRpg || liteMvmz;
        const bool nativeNds=banana::detectBoard()=="duolite" && sd.id=="nds";''')
    s=change(s,'run.find("run-rpg") != std::string::npos ||','run.find("run-rpg") != std::string::npos || liteMvmz ||')
    # Replace common owner/display checks only. Do not alter the existing
    # EasyRPG session qualification or specific executable.
    for a,b in [('if(liteEasyRpg || liteKyuhachiTest)','if(liteRpgOwner || liteKyuhachiTest)'),
        ('!liteEasyRpg && !liteKyuhachiTest','!liteRpgOwner && !liteKyuhachiTest'),
        ('(liteEasyRpg||liteKyuhachiTest)','(liteRpgOwner||liteKyuhachiTest)'),
        ('!pspDuoPack && !liteEasyRpg','!pspDuoPack && !liteRpgOwner'),
        ('(liteEasyRpg || liteKyuhachiTest) && !panel','(liteRpgOwner || liteKyuhachiTest) && !panel'),
        ('if(liteEasyRpg) {unlink((pausePath+".ack").c_str());unlink((pausePath+".ack.new").c_str());}',
         'if(liteRpgOwner) {unlink((pausePath+".ack").c_str());unlink((pausePath+".ack.new").c_str());}')]:
        s=change(s,a,b)
    s=change(s,'if (sd.id=="mkxp" && panel && input.hasTouch(1-gameScreen) &&','if (!liteMvmz && sd.id=="mkxp" && panel && input.hasTouch(1-gameScreen) &&')
    s=change(s,'if (sd.id == "mkxp") {','if (!liteMvmz && sd.id == "mkxp") {')
    s=change(s,'else unsetenv("BANANA_DUO_EASYRPG_SESSION");','''else unsetenv("BANANA_DUO_EASYRPG_SESSION");
            if(liteMvmz) {
                const char* identity=duo_mvmz::session();
                if(!identity)_exit(126);
                setenv("BANANA_DUO_MVMZ_SESSION",identity,1);
            } else unsetenv("BANANA_DUO_MVMZ_SESSION");''')
    s=change(s,'if(liteEasyRpg) execl("/usr/libexec/banana/run-rpg-duolite"','if(liteMvmz) execl("/usr/libexec/banana/run-mvmz-duolite","run-mvmz-duolite",rom.c_str(),(char*)nullptr);\n            else if(liteEasyRpg) execl("/usr/libexec/banana/run-rpg-duolite"')
    return s
def settings(s):
    s=change(s,'gSysId=="mkxp"?"mkxp-z SA":"EasyRPG Player SA"','gSysId=="mkxp"?"mkxp-z SA":gSysId=="mvmz"?"RPG Maker MV/MZ SA":"EasyRPG Player SA"')
    # Keep the native RPG dashboard. Do not expose unrelated RGSS settings
    # through the running MV/MZ menu until its own options are implemented.
    s=change(s,'if (key==Key::A) openRunningGameSettings(gTitle,gRomPath,gProjectKey,gSysId,"",true);',
    '''if (key==Key::A && gSysId=="mvmz") { gRpgMenu=false;gRpgPaused=false;return; }
        if (key==Key::A) openRunningGameSettings(gTitle,gRomPath,gProjectKey,gSysId,"",true);''')
    s=change(s,'textFitCentered("Performance settings",false,18,34,COMPACT_LIST_Y+15.5f,530,p.onPick,true);',
        'textFitCentered(gSysId=="mvmz"?"Resume":"Performance settings",false,18,34,COMPACT_LIST_Y+15.5f,530,p.onPick,true);')
    s=change(s,'compactStandaloneHelp("Changes apply only to this game.");','compactStandaloneHelp(gSysId=="mvmz"?"Resume the current game.":"Changes apply only to this game.");')
    return s
out=[]
for name,transform in [("ui/src/rpg_projects.h",scanner),("ui/src/library.cpp",library),("ui/src/main.cpp",main),("ui/src/settings_gamepanel.cpp",settings)]:
    old=(BASE/name).read_text(encoding="utf8")
    new=transform(old)
    out.extend(difflib.unified_diff(old.splitlines(keepends=True),new.splitlines(keepends=True),"a/"+name,"b/"+name))
(HERE/"duo-beta74-mvmz-integration.patch").write_text("".join(out),encoding="utf8")
