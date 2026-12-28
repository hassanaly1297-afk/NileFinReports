"""Inventory the exact portable archive without extracting or executing its contents.

This is a SHA-256 / component-presence check, not a native vulnerability scanner;
use it with the dependency audit and frozen runtime's --verify-pillow-absent.
"""
import argparse
import hashlib
import json
import re
import stat
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

MAX_FILES = 100_000
MAX_UNCOMPRESSED = 4 * 1024 ** 3
MAX_MANIFEST = 64 * 1024 ** 2
CHUNK = 1024 ** 2


def portable_path(name):
    # A single safe path policy for all supported OSes; never extract here.
    if '\\' in name or '\x00' in name or ':' in name or name.startswith('/'):
        raise ValueError('Unsafe archive path')
    parts = name.split('/')
    if any(not part or part in ('.', '..') or part != part.rstrip(' .') for part in parts):
        raise ValueError('Unsafe archive path')
    return PurePosixPath(name)


def retired_component(path):
    for part in path.parts:
        lower = part.casefold()
        if lower in ('pil', 'pillow', 'pillow.libs', 'pdfplumber', 'reportlab') or lower.startswith(('pillow-', 'pillow_', 'pdfplumber-', 'reportlab-', '_imaging')):
            return True
    return False


def binary_type(head, path):
    if head.startswith(b'\x7fELF'): return 'ELF'
    if head.startswith(b'MZ'): return 'PE'
    if head[:4] in (b'\xfe\xed\xfa\xce', b'\xce\xfa\xed\xfe', b'\xfe\xed\xfa\xcf', b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca'): return 'Mach-O/Fat'
    lower = path.name.casefold()
    if lower.endswith(('.dll', '.exe', '.pyd', '.so', '.dylib')) or '.so.' in lower: return 'native-name/unknown-magic'
    return None


def inspect(archive):
    archive = Path(archive)
    with ZipFile(archive) as z:
        entries = z.infolist()
        if any(info.is_dir() for info in entries):
            # Our generated package contains file entries only; a directory
            # entry cannot bypass duplicate or path policy validation.
            raise ValueError('Unexpected archive directory entry')
        if not entries or len(entries)>MAX_FILES or sum(i.file_size for i in entries)>MAX_UNCOMPRESSED:
            raise ValueError('Archive exceeds inspection budget or is empty')
        names = set(); actual = {}; native = []; components = []; retired = []
        for info in entries:
            path = portable_path(info.filename)
            key = str(path).casefold()
            if key in names: raise ValueError('Duplicate portable archive path')
            names.add(key)
            mode = (info.external_attr >> 16) & 0xffff
            if stat.S_IFMT(mode) not in (0, stat.S_IFREG): raise ValueError('Archive contains special file')
            if retired_component(path): retired.append(str(path))
            if path.parts[-1] == 'METADATA' and len(path.parts)>1 and path.parts[-2].endswith('.dist-info'):
                components.append(path.parts[-2])
            digest = hashlib.sha256()
            size = 0
            with z.open(info) as f:
                head = f.read(4);digest.update(head);size+=len(head)
                while chunk := f.read(CHUNK):
                    digest.update(chunk);size+=len(chunk)
                    if size>info.file_size: raise ValueError('Member exceeds declared size')
            if size!=info.file_size: raise ValueError('Member size mismatch')
            sha=digest.hexdigest();actual[str(path)]=sha
            kind=binary_type(head,path)
            if kind:native.append({'path':str(path),'format':kind,'bytes':size,'sha256':sha})
        if retired:
            raise ValueError('Removed Pillow/related components present: '+', '.join(retired[:10]))
        manifest = z.getinfo('SHA256SUMS.txt')
        if manifest.file_size>MAX_MANIFEST: raise ValueError('Manifest exceeds inspection budget')
        expected = {}
        for line in z.read(manifest).decode('utf-8').splitlines():
            match = re.fullmatch(r'([a-f0-9]{64})  (.+)', line)
            if not match: raise ValueError('Invalid SHA256SUMS line')
            digest,name = match.groups();portable_path(name)
            if name in expected or name=='SHA256SUMS.txt': raise ValueError('Invalid manifest path')
            expected[name]=digest
        if {name:digest for name,digest in actual.items() if name!='SHA256SUMS.txt'} != expected:
            raise ValueError('Portable archive differs from manifest')
    if not native: raise ValueError('No native binaries detected')
    return {'archive':archive.name,'archive_sha256':_file_digest(archive),'files_verified':len(expected),'removed_component_paths':[],'distribution_metadata':sorted(set(components)),'native_files':sorted(native,key=lambda x:x['path']),'native_vulnerability_scan':'NOT_VERIFIED (inventory and integrity only)'}


def _file_digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();report=inspect(args.archive)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f"Verified {report['files_verified']} files; {len(report['native_files'])} native members inventoried (not CVE scanned)")
