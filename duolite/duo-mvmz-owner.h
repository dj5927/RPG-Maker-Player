#pragma once
// Candidate owner readiness check. The production marker is not distributed by
// the development branch. It requires separate device and package qualification.
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <cstring>
#include <cerrno>
#include "duo-easyrpg-owner.h"
namespace banana::duo_mvmz {
inline constexpr char signature[]="duolite-mvmz-owner-v1";
inline constexpr char test_signature[]="duolite-mvmz-owner-test-v1";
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
inline bool ownerTest() {
    struct stat s{};
    if(lstat("/etc/banana/update-enabled",&s)==0||errno!=ENOENT)return false;
    return duo_easyrpg::ownerTestMarker("/etc/banana/owner-local-test-only","duolite-owner-local-sd-test-not-ota-v1.0\n") &&
           duo_easyrpg::ownerTestMarker("/etc/banana/duolite-mvmz-owner-test","duolite-mvmz-owner-test-v1\n") &&
           access("/usr/libexec/banana/run-mvmz-duolite",X_OK)==0;
}
inline const char* session() {
    if(qualified())return signature;
    if(ownerTest())return test_signature;
    return nullptr;
}
}
