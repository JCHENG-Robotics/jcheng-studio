"""Index manifest-backed ore images and cache verified PNGs for the review server."""
import colorsys
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile

import numpy as np
from PIL import Image

from .config import STATE, ROOT, site
from .remote import remote

# Verify every source file before including its sample in the published catalog.
IMAGE_INVENTORY = """
import hashlib,json,sys
from datetime import datetime,timezone,timedelta
from pathlib import Path
root=Path(sys.argv[1]).resolve()
groups=[]
for manifest in sorted(root.glob('*/dataset.json')):
    base=manifest.parent
    if base.name.startswith('.') or base.is_symlink() or manifest.is_symlink():
        continue
    data=json.loads(manifest.read_text())
    if data.get('schema_version')!='jcheng.ore_dataset.v1' or data.get('source')!='synthetic':
        continue
    date=datetime.fromisoformat(data['created_at']).astimezone(timezone(timedelta(hours=8))).strftime('%Y%m%d')
    samples=[]
    for row in data['scenes']:
        sample={'label':row['scene_id']}
        for kind in ('image','mask'):
            path=(base/row[kind]).resolve()
            if not path.is_relative_to(base) or path.suffix.lower()!='.png':
                raise ValueError('源图片路径无效')
            sha=hashlib.sha256(path.read_bytes()).hexdigest()
            if sha!=row[kind+'_sha256']:
                raise ValueError('源图像校验失败')
            sample[kind]=sha
            sample[kind+'File']=str(path.relative_to(root))
        samples.append(sample)
    if not samples or len({s['label'] for s in samples})!=len(samples):
        raise ValueError('图像清单为空或场景编号重复')
    groups.append(dict(directory=base.name,sourceId=data['dataset_id'],date=date,samples=samples))
print(json.dumps(groups,ensure_ascii=False))
"""

FETCH_IMAGES = """
import json,sys,tarfile
from pathlib import Path
root=Path(sys.argv[1]).resolve()
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as archive:
    for digest,name in json.load(sys.stdin).items():
        path=(root/name).resolve()
        if not path.is_relative_to(root) or path.suffix.lower()!='.png':
            raise ValueError('Invalid catalog image')
        archive.add(path,arcname=digest,recursive=False)
"""

def write_cache(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as temp:
        temp.write(content)
    Path(temp.name).replace(path)

def cache_samples(rows, cache):
    files={row[kind]:row[kind+'File'] for row in rows for kind in ('image','mask')}
    missing={sha:path for sha,path in files.items() if not (cache/(sha+'.png')).is_file()}
    for sha in files.keys() - missing.keys():
        if hashlib.sha256((cache/(sha+'.png')).read_bytes()).hexdigest() != sha:
            raise ValueError("图像缓存校验失败")
    if missing:
        cache.mkdir(parents=True,exist_ok=True)
        payload=remote(FETCH_IMAGES,stdin=json.dumps(missing).encode())
        with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
            for entry in archive:
                if entry.name not in missing or not entry.isfile():
                    raise ValueError('图像归档与清单不匹配')
                content=archive.extractfile(entry).read()
                if hashlib.sha256(content).hexdigest()!=entry.name:
                    raise ValueError('复制期间图像发生变化')
                with Image.open(io.BytesIO(content)) as img: img.verify()
                write_cache(cache/(entry.name+'.png'),content)
                del missing[entry.name]
        if missing: raise ValueError('归档缺少图像')
    for row in rows:
        sha=row['mask']
        preview=cache/(sha+'.instances.png')
        if preview.is_file(): continue
        with Image.open(cache/(sha+'.png')) as image:
            labels=np.array(image)
        # The source mask stores small integer instance IDs. Give each a visible color.
        ids, inverse = np.unique(labels, return_inverse=True)
        palette = []
        for label in ids:
            if label == 0:
                palette.append((15, 23, 27))
            else:
                hue = (int(label) * 0.61803398875) % 1
                palette.append(tuple(round(255*v) for v in colorsys.hsv_to_rgb(hue, 0.68, 0.95)))
        colors = np.asarray(palette, dtype=np.uint8)[inverse].reshape((*labels.shape, 3))
        out=io.BytesIO()
        Image.fromarray(colors).save(out,format='PNG')
        write_cache(preview,out.getvalue())

def image_groups():
    groups=[]
    for entry in json.loads(remote(IMAGE_INVENTORY)):
        cache_samples(entry['samples'],STATE/'catalog-images')
        samples=[{k:s[k] for k in ('label','image','mask')} for s in entry['samples']]
        date=entry['date']
        groups.append(dict(id=site()['namespace']+':images:'+entry['sourceId'],name=f'{date}_矿区_矿石分拣_合成视觉',
                           date=date,scenario='矿区',task='矿石分拣',source=str(Path(ROOT)/entry['directory']),
                           kind='images',samples=samples,episodes=[]))
    return groups
