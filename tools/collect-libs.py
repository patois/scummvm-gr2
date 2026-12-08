"""Collect ARM64 shared-library closure, preserving native libc/GPU/ALSA config."""
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

root=Path(sys.argv[1])
output=root/'lib'
output.mkdir(exist_ok=True)
native=re.compile(r'^(?:ld-linux|libc\.|libm\.|libpthread\.|libdl\.|librt\.|libresolv\.|libutil\.|libanl\.|libnss_|libthread_db\.|libEGL|libGL|libGLES|libgbm\.|libdrm)')
def arm_elf(path):
    if not path.is_file(): return False
    with path.open('rb') as stream: header=stream.read(20)
    return header[:4]==b'\x7fELF' and header[5:6]==b'\x01' and header[18:20]==b'\xb7\x00'
queue=deque(p for p in root.rglob('*') if arm_elf(p))
seen=set(); libraries={}
env=dict(os.environ,LD_LIBRARY_PATH=str(output))
while queue:
    binary=queue.popleft()
    if str(binary) in seen: continue
    seen.add(str(binary))
    result=subprocess.run(['ldd',str(binary)],env=env,text=True,capture_output=True,check=True)
    for line in result.stdout.splitlines():
        if '=> not found' in line: raise RuntimeError(f'{binary}: {line}')
        match=re.match(r'\s*(\S+)\s+=>\s+(/\S+)',line)
        if not match: continue
        name,source=match.groups()
        if native.match(name) or name in libraries: continue
        shutil.copy2(source,output/name)
        libraries[name]=source
        queue.append(Path(source))
(root/'bundled-libraries.json').write_text(json.dumps(libraries,sort_keys=True,indent=2)+'\n')
licenses=root/'licenses'; licenses.mkdir(exist_ok=True)
for source in set(libraries.values()) | {'/usr/games/scummvm', '/usr/share/scummvm'}:
    owner=subprocess.run(['dpkg-query','-S',source],text=True,capture_output=True)
    if owner.returncode: continue
    package=owner.stdout.split(': ',1)[0].split(':',1)[0]
    notice=Path('/usr/share/doc')/package/'copyright'
    if notice.is_file(): shutil.copy2(notice,licenses/(package+'.copyright'))
print(f'Bundled {len(libraries)} libraries; native libc and graphics stack retained.')
