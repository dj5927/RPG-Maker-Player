#pragma once
// Candidate owner readiness check. The production marker is not distributed by
// the development branch. It requires separate device and package qualification.
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <cstring>
namespace banana::duo_mvmz {
inline constexpr char signature[]="duolite-mvmz-owner-v1";
inline constexpr char route[]="/usr/libexec/banana/run-mvmz-duolite %ROM%";
inline bool qualified() {
    constexpr char path[]="/etc/banana/duolite-mvmz-owner-qualified";
    constexpr char marker[]="duolite-mvmz-owner-v1\n";
    int f=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
    if(f<0)return false;
    struct stat s{};struct statvfs v{};char bytes[sizeof marker]={};
    const bool ok=!fstat(f,&s)&&S_ISREG(s.st_mode)&&s.st_uid==0&&!(s.st_mode&022)&&
        !fstatvfs(f,&v)&&(v.f_flag&ST_RDONLY)&&s.st_size==sizeof marker-1&&
        read(f,bytes,sizeof bytes)==sizeof marker-1&&!memcmp(bytes,marker,sizeof marker-1);
    close(f);
    return ok && access("/usr/libexec/banana/run-mvmz-duolite",X_OK)==0;
}
}
