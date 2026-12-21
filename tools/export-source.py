"""Export only this conversion's source and build recipes, without build outputs."""
import argparse,hashlib,io,json,tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PROJECT='scummvm-gr2'
DIRECTORIES={'tools','target','tests','host','hardware','config','docs'}
ROOTFILES={'download.sh','prepare-build.sh','BUILDING.md','BUILD_VALIDATION.txt','install.py','BUILDING.md','BUILD_VALIDATION.txt','install.py','README.txt','README.md','AGENTS.md','build-bundle.sh','remote-install.sh','remote-start.sh','remote-update-input.sh','install-game.sh','VALIDATION.txt','upstream.json','Dockerfile','.dockerignore','.gitignore','build.sh','build-container.sh','package.sh','LICENSE','LICENSE.txt'}
SUFFIXES={'.py','.sh','.h','.cpp','.c','.json','.txt','.md','.xml','.conf','.ini','.patch','.exp'}
SCREENSHOTS = {'docs/screenshots/library.png', 'docs/screenshots/graphics.png', 'docs/screenshots/keyboard.png'}
def export(output):
 if output.exists():raise ValueError('Output already exists: '+str(output))
 files=[]
 for path in sorted(ROOT.rglob('*')):
  parts=path.relative_to(ROOT).parts
  if any(part in ('__pycache__','.git') for part in parts):continue
  selected=(len(parts)==1 and parts[0] in ROOTFILES) or (parts[0] in DIRECTORIES and path.suffix in SUFFIXES)
  screenshot=path.relative_to(ROOT).as_posix() in SCREENSHOTS
  if not (selected or screenshot) or path.is_dir():continue
  if path.is_symlink():raise ValueError('Source export does not follow links: '+str(path))
  data=path.read_bytes()
  if screenshot and not data.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Invalid screenshot: '+str(path))
  if not screenshot and b'\0' in data:raise ValueError('Binary file in source selection: '+str(path))
  files.append((path.relative_to(ROOT).as_posix(),data,path.stat().st_mode&0o755))
 hashes={name:hashlib.sha256(data).hexdigest() for name,data,_ in files}
 files.append(('SOURCE-SHA256.json',(json.dumps(hashes,indent=2,sort_keys=True)+'\n').encode(),0o644))
 output.parent.mkdir(parents=True,exist_ok=True)
 with output.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as archive:
  for name,data,mode in files:
   info=tarfile.TarInfo(PROJECT+'/'+name);info.size=len(data);info.mode=mode;archive.addfile(info,io.BytesIO(data))
 print(str(output)+': '+str(len(hashes))+' source files')
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path);export(p.parse_args().output)
