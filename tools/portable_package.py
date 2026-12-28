"""Package the existing frozen runtime, never a source-only substitute."""
import argparse
import hashlib
from pathlib import Path
import shutil
from zipfile import ZipFile, ZIP_DEFLATED

def package(runtime, target, platform, launcher=None):
    runtime, target=Path(runtime),Path(target)
    executable='NileFinReports.exe' if platform=='windows' else 'NileFinReports'
    if not (runtime/executable).is_file():
        raise ValueError('Missing frozen executable')
    start={'windows':'START FOR WINDOWS.vbs','linux':'START FOR LINUX.sh','macos':'START FOR MACOS.command'}[platform]
    project=Path(__file__).resolve().parents[1]
    target.mkdir(parents=True,exist_ok=False)
    shutil.copytree(runtime,target/'runtime')
    for name in (start,'START HERE.md','LICENSE','THIRD_PARTY_NOTICES.md'):
        shutil.copy2(project/name,target/name)
    if launcher:
        if platform!='windows' or not Path(launcher).is_file():raise ValueError('Missing Windows launcher executable')
        shutil.copy2(launcher,target/'START FOR WINDOWS.exe')
    sums=''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(target).as_posix()}\n'
                 for p in sorted(target.rglob('*')) if p.is_file())
    (target/'SHA256SUMS.txt').write_text(sums,encoding='utf-8')
    archive=target.with_suffix('.zip')
    with ZipFile(archive,'w',ZIP_DEFLATED) as z:
        for p in sorted(target.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(target))
    with ZipFile(archive) as z:
        if z.testzip() is not None:raise ValueError('Corrupt archive')
    return archive

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('runtime');p.add_argument('target');p.add_argument('platform',choices=['windows','linux','macos']);p.add_argument('--launcher')
    a=p.parse_args();print(package(a.runtime,a.target,a.platform,a.launcher))
