"""Offline, hash-verified workspace snapshots. Never replace an existing workspace.

External report folders are references, not copied. Restore to a fresh directory;
only internal managed PDF paths are rebased. No archive extraction is involved.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
from contextlib import closing
from pathlib import Path, PurePosixPath

from . import __version__, collection, workspace

MANIFEST = 'workspace-backup.json'
SETTINGS = ('launcher.json','preferences.json')
MAX_MANIFEST = 16_000_000
MAX_ITEMS = 100_000
MAX_SETTINGS = 1_000_000


def _new_destination(path, source):
    target = Path(path).expanduser().absolute()
    if (target.exists() or target.is_symlink() or '..' in target.parts
            or not target.parent.is_dir()
            or any(collection.linklike(p) for p in (target, *target.parents))
            or source == target or source in target.parents):
        raise ValueError('Choose a new directory outside the source')
    return target


def _file(root, relative):
    # Cross-platform portable names; no traversal, path separators or device names.
    parts=PurePosixPath(relative).parts
    if (not parts or relative != '/'.join(parts)
            or any(x in ('.','..') or '\\' in x or ':' in x or '\x00' in x for x in parts)):
        raise ValueError('Unsafe backup entry')
    p=root.joinpath(*parts)
    if any(collection.linklike(x) for x in (p,*p.parents) if x==root or root in x.parents):
        raise ValueError('Linked backup entry')
    if not p.is_file() or root not in p.resolve().parents:
        raise ValueError('Missing backup entry')
    return p


def _hash(path):
    h=hashlib.sha256();size=0
    with path.open('rb') as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode):raise ValueError('Expected a regular file')
        for block in iter(lambda:f.read(1024*1024),b''):
            size+=len(block);h.update(block)
        after=os.fstat(f.fileno())
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns) or size!=before.st_size:
            raise ValueError('Backup input changed during read')
    return {'bytes':size,'sha256':h.hexdigest()}


def _copy(source,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    expected=_hash(source)
    with source.open('rb') as src, dest.open('xb') as out:
        shutil.copyfileobj(src,out,1024*1024)
    if expected!=_hash(dest) or expected!=_hash(source):
        raise ValueError('Workspace file changed or copy verification failed')
    return expected


def _permitted(relative):
    if relative in (*workspace.NAMES.values(),*SETTINGS):return True
    parts=PurePosixPath(relative).parts
    if len(parts)!=3 or parts[0]!='imported-reports' or not re.fullmatch('[0-9a-f]{64}',parts[1]):
        return False
    try:
        from .report_library import upload_name
        return upload_name(parts[2])==parts[2]
    except ValueError:return False


def _inventory(root):
    """Allow only application-owned paths; unknown files are never copied."""
    names=[v for v in workspace.NAMES.values()]
    names.extend(v for v in SETTINGS if (root/v).exists() or (root/v).is_symlink())
    managed=root/'imported-reports'
    if managed.exists() or managed.is_symlink():
        if collection.linklike(managed) or not managed.is_dir():raise ValueError('Invalid managed report directory')
        for folder in sorted(managed.iterdir()):
            if collection.linklike(folder) or not folder.is_dir():raise ValueError('Unexpected managed report entry')
            for file in sorted(folder.iterdir()):
                name=file.relative_to(root).as_posix()
                if not _permitted(name):raise ValueError('Unexpected managed report path')
                names.append(name)
                if len(names)>MAX_ITEMS:raise ValueError('Too many backup entries')
    return names


def backup(source,destination):
    from .launcher import workspace_lock
    source=collection.checked_root(source)
    dest=_new_destination(destination,source)
    with workspace_lock(source):
        names=_inventory(source)
        dest.mkdir(mode=0o700)
        try:
            entries={}
            for name in names:
                path=_file(source,name)
                kind=next((k for k,v in workspace.NAMES.items() if v==name),None)
                if kind:
                    workspace.copy_verified(path,dest/name,kind)
                    entries[name]=_hash(dest/name)
                else:
                    if name in SETTINGS and path.stat().st_size>MAX_SETTINGS:raise ValueError('Settings exceed size limit')
                    entries[name]=_copy(path,dest/name)
                    if name.startswith('imported-reports/') and entries[name]['sha256']!=PurePosixPath(name).parts[1]:
                        raise ValueError('Managed report digest mismatch')
            manifest={'format':1,'version':__version__,'source':str(source),'files':entries,
                      'external_report_folders':'references only; original files are not copied'}
            with (dest/MANIFEST).open('x',encoding='utf-8') as out:
                json.dump(manifest,out,ensure_ascii=False,indent=2)
            verify(dest)
        except BaseException:
            shutil.rmtree(dest)
            raise
    return {'destination':str(dest),'files':len(entries),'integrity':'ok','external_report_folders':'not copied'}


def verify(source):
    root=collection.checked_root(source)
    manifest_path=_file(root,MANIFEST)
    if manifest_path.stat().st_size>MAX_MANIFEST:raise ValueError('Manifest exceeds size limit')
    data=json.loads(manifest_path.read_text(encoding='utf-8'))
    if (not isinstance(data,dict) or data.get('format')!=1 or not isinstance(data.get('source'),str)
            or not isinstance(data.get('files'),dict) or len(data['files'])>MAX_ITEMS
            or not set(workspace.NAMES.values())<=set(data['files'])):
        raise ValueError('Invalid workspace manifest')
    if set(_inventory(root))!=set(data['files']):raise ValueError('Manifest/file inventory mismatch')
    for name,expected in data['files'].items():
        if not _permitted(name) or _hash(_file(root,name))!=expected:
            raise ValueError('Backup entry failed fingerprint verification')
        if name.startswith('imported-reports/') and expected['sha256']!=PurePosixPath(name).parts[1]:
            raise ValueError('Managed report digest mismatch')
    for kind,name in workspace.NAMES.items():workspace.check_db(root/name,kind)
    return data


def restore(source,destination):
    root=collection.checked_root(source); dest=_new_destination(destination,root)
    data=verify(root)
    dest.mkdir(mode=0o700)
    try:
        for name,expected in data['files'].items():
            if _copy(_file(root,name),dest/name)!=expected:raise ValueError('Manifest changed during restoration')
        # Managed paths must be rebased for an alternate local workspace. Do
        # not authorize new external paths or alter historical evidence.
        old=data['source'].rstrip('/\\')
        # Existing registry stored absolute roots in platform-specific form.
        possible=(old+'/imported-reports',old+'\\imported-reports')
        with closing(sqlite3.connect(dest/workspace.NAMES['registry'])) as con:
            con.execute('PRAGMA trusted_schema=OFF')
            tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'local_locations' in tables:
                for old_root in possible:
                    locs=con.execute('SELECT relative_path,sha256 FROM local_locations WHERE root=?',(old_root,)).fetchall()
                    for relative,digest in locs:
                        name='imported-reports/'+relative
                        if data['files'].get(name,{}).get('sha256')!=digest:
                            raise ValueError('Managed location has no verified backed-up PDF')
                    con.execute('UPDATE local_locations SET root=? WHERE root=?',(str(dest/'imported-reports'),old_root))
            if 'report_folders' in tables:
                # External authorizations must be explicitly reselected on
                # restoration: data/history are kept, filesystem grants are not.
                con.execute('DELETE FROM report_folders')
            con.commit()
        # Do not carry live folder grant forward on a different workspace.
        config=dest/'launcher.json'
        if config.exists():
            obj=json.loads(config.read_text(encoding='utf-8'))
            if not isinstance(obj,dict):raise ValueError('Invalid launcher settings')
            obj.pop('report_folder',None)
            config.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
        workspace.prepare(dest)
        for kind,name in workspace.NAMES.items():workspace.check_db(dest/name,kind)
    except BaseException:
        shutil.rmtree(dest)
        raise
    return {'destination':str(dest),'files':len(data['files']),'integrity':'ok',
            'external_report_folders':'reselect external folders; original data untouched'}
