"""Select a newer upstream ScummVM tree, independent of Debian's source version."""
import argparse
import json
from pathlib import Path
from source_inputs import select

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('cache', type=Path)
for key in ('version', 'ref', 'source-archive', 'source-url', 'source-sha256'): p.add_argument('--'+key)
a = p.parse_args()
ref = a.ref or ('v'+a.version if a.version else 'v2.7.0')
root, record = select('scummvm/scummvm', a.cache / 'inputs', ref,
                       a.source_archive, a.source_url, a.source_sha256)
(a.cache / 'selection.json').write_text(json.dumps(record, indent=2)+'\n')
print(root)
