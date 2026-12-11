import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

home = Path.home()
base = home / '01_Projects/3P1_renew'
frontend = Path(__file__).resolve().parents[2] / 'frontend'
output = Path('outputs/studio-qc-workspace')
catalog = json.loads((frontend / 'src/features/dataset-qc/ecosystem-catalog.json').read_text())
snapshots = json.loads(Path('work/extra-review-snapshots.json').read_text())
archive = base / 'phase1-piperx-absorb/manifest/ums-piper-datasets.sha256'
file_hashes = {path.split('piper_datasets/',1)[1]: digest
               for digest, path in map(str.split, archive.read_text().splitlines())
               if 'piper_datasets/' in path}
thor = home / 'datasets/thor-absorb-20261208'
legacy = base / 'phase0-audit/A17-olddatasets-2026-12-02'
pipeline = base / 'phase0-audit/A18-jcr-mmr-002-pipeline-2026-12-03'
shucai = base / 'phase1-shucai-new-20261206'
def rows(path, delimiter='\t'):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f, delimiter=delimiter))

def digest_file(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def parquet_fingerprints(root):
    fields = ['episode_index','frame_index','timestamp','observation.state','action']
    episodes = defaultdict(list)
    for file in sorted(root.glob('data/*/*.parquet')):
        for row in pq.read_table(file, columns=fields).to_pylist():
            episodes[row['episode_index']].append(row)
    fingerprints = {}
    for episode, frames in episodes.items():
        frames.sort(key=lambda row: row['frame_index'])
        assert [row['frame_index'] for row in frames] == list(range(len(frames)))
        digest = hashlib.sha256()
        for field, dtype in zip(fields[1:], ('<i8','<f4','<f4','<f4'), strict=True):
            digest.update(np.asarray([row[field] for row in frames], dtype=dtype).tobytes())
        fingerprints[episode] = digest.hexdigest()
    return fingerprints

raw_roots = {id: thor/id for id in ('1119','1123-50','1124-100','1127-merged-local')}
raw_roots.update({
    'jcr-mmr-002-20260806-coke-20': shucai/'lerobot/0806-coke-sprite-59',
    'jcr-mmr-002-20260806-sprite-39': shucai/'lerobot/0806-coke-sprite-59',
    'jcr-mmr-002-20260810-coke-140': shucai/'lerobot/0810-coke-140',
    'jcr-mmr-002-20260811-coke-80': shucai/'lerobot/0811-coke-80',
    'jcr-mmr-002-20260812-morning-coke-80': shucai/'lerobot/0812-morning-coke-80',
    'jcr-mmr-002-20260815-coke-1': shucai/'lerobot/0815-coke-1',
})
fingerprints = {root: parquet_fingerprints(root) for root in set(raw_roots.values())}
merged = fingerprints[thor/'1127-merged-local']
source_files = {k.removeprefix('1127/'): digest for k,digest in file_hashes.items() if k.startswith('1127/videos/')}
assert len(source_files) == 4 and all(
    file_hashes['1127-merged-local/'+path] == checksum == digest_file(thor/'1127-merged-local'/path)
    for path, checksum in source_files.items()
)
merged_rows = pq.read_table(next((thor/'1127-merged-local').glob('meta/episodes/*/*.parquet')),
                            columns=['episode_index','length']).to_pylist()
assert [(sum(e['episode_index'] < 86 for e in merged_rows)),
        sum(e['length'] for e in merged_rows if e['episode_index'] < 86)] == [86,44879]
audit = json.loads((home/'文档/ChatGPT/机器人生态建设/KIC-20261208-G2/thor-intake-audit.json').read_text())
lineage = audit['episode_lineage']
backup = audit['archived_recorder_backup']
backup_id = backup['dataset_id']
assert 'sha256:'+file_hashes[backup_id+'/'+backup['raw_state_first_file']['path']] == backup['raw_state_first_file']['sha256']
merged_by_source = {}
for match in lineage['thor_1127_merged_local']:
    ep, = match['matching_episodes']
    assert match['sha256'] == 'sha256:'+merged[ep]
    merged_by_source[match['source_episode']] = ep
assert len(merged_by_source) == 20 and set(merged_by_source.values()) == set(range(86,106))
backup_to_merged = {}
for match in lineage['archived_untrimmed_recorder_backup']:
    ep, = match['matching_episodes']
    target = merged_by_source[match['source_episode']]
    assert match['sha256'] == 'sha256:'+merged[target]
    backup_to_merged[ep] = target

legacy_rows = defaultdict(list)
for row in rows(legacy/'episodes.tsv'):
    legacy_rows[row['dataset']].append(row)
pipeline_rows = defaultdict(list)
for row in rows(pipeline/'episodes.tsv'):
    pipeline_rows[row['dataset']].append(row)
assert len(legacy_rows['0814-16']) == 17 and len(legacy_rows['0815']) == 117
assert '0814-16 ⊂ 0815' in legacy.with_suffix('.md').read_text()
new_0815 = next(r for r in rows(shucai/'manifest/shucai_new_episodes.tsv')
                if r['date']=='20260815' and r['path']=='episode_021')
new_start, new_end = (datetime.fromisoformat(new_0815[k]) for k in ('start','end'))
assert all(not(datetime.fromisoformat(r['start_iso']) <= new_end and
               datetime.fromisoformat(r['end_iso']) >= new_start) for r in legacy_rows['0815'])

legacy_names = dict(zip(
    ['20260812-dualarm-123','20260814-coke-17','20260815-dualarm-117','20260817-coke-29',
     '20260818-coke-sprite-102','20260819-0826-cumulative-181','20260827-0828-bewtr-200','20260827-0831-cumulative-226'],
    ['0813-120-fix','0814-16','0815','0817','0818','0826','0826-200','0902'], strict=True))
pipeline_names = dict(zip(
    ['20261003-dualarm-278','20261012-color-63','20261014-dualarm-64','20261015-dualarm-41','20261109-cookie-22'],
    ['1003','1012-color','1014','1015','1109'], strict=True))
tray = rows(Path('outputs/tray-insertion-179/review-all.csv'), ',')
uncertain = {'piper_20261127_194139': '原始逐回合索引不可读，和同日批次的重叠未核实',
             '1205-20-DAgger': '仅有数据集元数据',
             'rollout_task1_20261203_105046': '仅有数据集元数据',
             'rollout_task1_round0_20261205_132202': '仅有数据集元数据'}

def identity(dataset, episode, count):
    suffix = dataset.removeprefix('jcr-mmr-002-')
    if suffix in legacy_names:
        source = legacy_names[suffix]
        assert len(legacy_rows[source]) == count
        return f'a17:{"0815" if source == "0814-16" else source}:{episode}', '原始采集索引及历史逐回合对照'
    if suffix in pipeline_names:
        source = pipeline_names[suffix]
        assert len(pipeline_rows[source]) == count
        return 'a18:'+pipeline_rows[source][episode]['hash'], '历史逐回合数据指纹'
    if dataset in raw_roots:
        source = snapshots[dataset]['episodes'][episode]['sourceId']
        return 'parquet:'+fingerprints[raw_roots[dataset]][source], '原片对应时间序列与状态动作指纹'
    if dataset in ('1127','1127-20') or dataset == backup_id:
        index = episode if dataset == '1127' else (merged_by_source if dataset == '1127-20' else backup_to_merged).get(episode)
        if index is None:
            return None, '删除前备份中未与合并集匹配，其他同日原片不可读'
        return 'parquet:'+merged[index], '双相机文件指纹及合并清单' if dataset=='1127' else '合并与备份逐回合 SHA-256 对照'
    if dataset in uncertain:
        return None, uncertain[dataset]
    if dataset == '261209_labpick_clean':
        row = tray[episode]
        return f'pcp:{row["原采集批次"]}:{row["原采集回合"]}', '采集批次与原回合索引'
    if dataset == 'own-real-piper_x-20261129-000004':
        file = home/'datasets/jcheng-native'/dataset/'episodes'/f'ep_{episode:04d}'/'frames.jsonl'
        return 'native:'+digest_file(file), '原生逐回合数据指纹'
    raise ValueError(dataset)

ledger = []
catalog_groups = []
for scene, tasks in catalog['scenarios'].items():
    for task in tasks:
        catalog_groups.append((scene, task['name'], task['datasets']))
catalog_groups.append(('归属待确认', '归属待确认', catalog['pending']))
for scene, task, items in catalog_groups:
    for item in items:
        if not item['quantity'].endswith('条回合'):
            continue
        count = int(item['quantity'].split()[0])
        for episode in range(count):
            key, note = identity(item['id'], episode, count)
            ledger.append(dict(datasetId=item['id'], episodeId=episode, scenario=scene, task=task, identity=key, evidence=note))

owners = {}
for row in ledger:
    key = row['identity']
    if key is not None:
        owners.setdefault(key, row)
        row['canonicalDatasetId'] = owners[key]['datasetId']
        row['canonicalEpisodeId'] = owners[key]['episodeId']
assert len(ledger) == 2585
def summarize(records):
    return dict(registered=len(records), independent=sum(row['identity'] is not None and owners[row['identity']] is row for row in records),
                unresolved=sum(row['identity'] is None for row in records),
                duplicates=sum(row['identity'] is not None and owners[row['identity']] is not row for row in records))

def image_count(items):
    return sum(int(item['quantity'].split()[0]) for item in items if item['quantity'].endswith('张图像'))

report = dict(totals=summarize(ledger), scenarios=[], tasks=[])
for scene in dict.fromkeys(s for s,_,_ in catalog_groups):
    report['scenarios'].append(dict(scenario=scene, images=sum(image_count(items) for group, _, items in catalog_groups if group == scene),
                                    **summarize([row for row in ledger if row['scenario']==scene])))
for scene, task, items in catalog_groups:
    report['tasks'].append(dict(scenario=scene, task=task, images=image_count(items),
                                **summarize([row for row in ledger if (row['scenario'],row['task'])==(scene,task)])))
for file, data in [('catalog-dedup-summary.json',report),('catalog-episode-lineage.json',ledger)]:
    (output/file).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False))
