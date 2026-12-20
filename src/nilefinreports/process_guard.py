"""Best-effort platform discovery; enforced socket denial on supported Linux.
NOT full filesystem isolation. Requires explicit trust even when active.
"""
import ctypes
import ctypes.util
import errno
import sys


def deny_network():
    if sys.platform!='linux': return False
    lib=ctypes.util.find_library('seccomp')
    if not lib: return False
    s=ctypes.CDLL(lib,use_errno=True)
    s.seccomp_init.argtypes=[ctypes.c_uint32];s.seccomp_init.restype=ctypes.c_void_p
    s.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];s.seccomp_syscall_resolve_name.restype=ctypes.c_int
    s.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint];s.seccomp_rule_add.restype=ctypes.c_int
    s.seccomp_load.argtypes=[ctypes.c_void_p];s.seccomp_load.restype=ctypes.c_int
    s.seccomp_release.argtypes=[ctypes.c_void_p];s.seccomp_release.restype=None
    ctx=s.seccomp_init(0x7fff0000) # SCMP_ACT_ALLOW
    if not ctx: raise RuntimeError('Cannot initialize seccomp')
    try:
        action=0x00050000 | errno.EPERM # SCMP_ACT_ERRNO
        for name in ('socket','socketpair','connect','bind','listen','accept','accept4','sendto','recvfrom','sendmsg','recvmsg','sendmmsg','recvmmsg','socketcall','io_uring_setup','io_uring_enter','io_uring_register'):
            nr=s.seccomp_syscall_resolve_name(name.encode('ascii'))
            if nr<0: continue
            if s.seccomp_rule_add(ctx,action,nr,0)!=0: raise RuntimeError('Cannot configure seccomp network denial')
        if s.seccomp_load(ctx)!=0: raise RuntimeError('Cannot enforce seccomp network denial')
    finally: s.seccomp_release(ctx)
    return True


def child_environment():
    """Avoid passing API keys and unrelated secrets to external OCR programs."""
    import os
    allowed=('PATH','LANG','LC_ALL','LC_CTYPE','SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR','TESSDATA_PREFIX','PYTHONPATH','VIRTUAL_ENV','COVERAGE_PROCESS_CONFIG')
    return {k:v for k,v in os.environ.items() if k.upper() in allowed}


def cap_resource(kind, ceiling):
    """Tighten a POSIX resource limit without raising inherited soft/hard caps.

    macOS and supervised processes can inherit smaller limits. Never request
    a soft value above the existing hard value or relax a pre-existing cap.
    """
    import resource
    soft, hard = resource.getrlimit(kind)
    bounded = min([ceiling] + [v for v in (soft, hard) if v != resource.RLIM_INFINITY])
    resource.setrlimit(kind, (bounded, bounded))
    return bounded

def ocr_resource_limits():
    """Report limits actually enforced; macOS may reject kernel limit changes.

    This is for explicitly trusted documents only. Linux fails closed on a
    refused cap. macOS reports unsupported caps instead of misrepresenting
    them as enforced; the caller still imposes page/pixel/file and time bounds.
    """
    import os
    if os.name != 'posix':
        return {'status':'unavailable','applied':{},'unavailable':['posix_resource_limits']}
    import resource
    limits={'core':(resource.RLIMIT_CORE,0),
            'file_size':(resource.RLIMIT_FSIZE,64*1024**2),
            'address_space':(resource.RLIMIT_AS,2*1024**3),
            'cpu_seconds':(resource.RLIMIT_CPU,600)}
    applied={}; unavailable=[]
    for name,(kind,ceiling) in limits.items():
        try:
            applied[name]=cap_resource(kind,ceiling)
        except (ValueError,OSError):
            if sys.platform!='darwin':
                raise
            # Darwin may reject hard cap changes; retain the inherited hard
            # ceiling and lower the soft cap where the OS permits it.
            try:
                soft,hard=resource.getrlimit(kind)
                bounded=min([ceiling]+[v for v in (soft,hard) if v!=resource.RLIM_INFINITY])
                if soft!=resource.RLIM_INFINITY and soft<=ceiling:
                    applied[name]=soft
                else:
                    resource.setrlimit(kind,(bounded,hard))
                    applied[name]=bounded
            except (ValueError,OSError):
                unavailable.append(name)
    return {'status':'partial' if unavailable else 'applied','applied':applied,'unavailable':unavailable}
