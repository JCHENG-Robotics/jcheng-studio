"""Build the active Studio catalog strictly from the current shared source."""
import collections
import fcntl
import hashlib
import json
import os
import re
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import CATALOG, HOST, ROOT, STATE, atomic_json, site
from .remote import PROBE, metadata, remote
from app.dataset_review import review_source

# Site-specific batch names, routing tables and notes live in a versioned
# config file (deployment override via STUDIO_REVIEW_SITE_CONFIG), not code.
_SITE_CONFIG_PATH = Path(
    os.environ.get("STUDIO_REVIEW_SITE_CONFIG")
    or Path(__file__).resolve().parents[3] / "configs" / "review_intake_site.json"
)
SITE = json.loads(_SITE_CONFIG_PATH.read_text(encoding="utf-8"))["shared_source"]
MERGED = SITE["merged_batch"]
TRAY = tuple(SITE["tasks"]["tray"])
BOTTLE = tuple(SITE["tasks"]["bottle"])
CARTON = tuple(SITE["tasks"]["carton"])
HANDOFF = tuple(SITE["tasks"]["handoff"])
NOTES = dict(SITE["notes"])
_VERIFIED_ROUTES = dict(SITE["verified_routes"])
_TASK_BY_KIND = {"tray": TRAY, "bottle": BOTTLE, "carton": CARTON, "handoff": HANDOFF}


def route(name, tags, verified):
    if verified:
        kind = _VERIFIED_ROUTES.get(name)
        if kind is not None:
            return _TASK_BY_KIND[kind]
    tasks = ' '.join(tags).lower()
    if SITE["carton_keyword"] in tasks:
        return CARTON
    if SITE["bottle_keyword"] in tasks:
        return BOTTLE
    if tags == [SITE["tray_single_tag"]]:
        return TRAY
    # Source names supply context when episode tags are generic.
    fields = re.split(r'[-_/ ]+', name)
    if any(t in fields for t in SITE["handoff_name_tokens"]):
        return HANDOFF
    hints = SITE["tray_name_hints"]
    if hints["scene"] in fields and any(t in fields for t in hints["tokens"]):
        return TRAY
    for i, field in enumerate(fields[:-1]):
        if field in SITE["name_scenes"]:
            task = fields[i+1]
            if task and not task.isdigit() and SITE["unverified_marker"] not in task:
                return (SITE["scene_alias"].get(field, field), task)
    return tuple(SITE["unclassified"])
def sha(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def load(path,default):
    return json.loads(path.read_text()) if path.exists() else default
def batch_date(name, year):
    match = re.match(r'^([0-9]{8}|[0-9]{4})(?:-([0-9]{8}|[0-9]{4}))?(?=$|[-_/ ])', name)
    if not match:
        return '日期待核'
    start, end = match.groups()
    try:
        if len(start) == 4:
            start = str(year) + start
        first = datetime.strptime(start, '%Y%m%d')
        if not end:
            return start
        if len(end) == 4:
            end = str(first.year + (end < start[4:])) + end
        if datetime.strptime(end, '%Y%m%d') >= first:
            return start + '-' + end
    except ValueError:
        pass
    return '日期待核'

def run():
    from .images import image_groups
    from .parser import parse
    config = site()
    cachefile=STATE/'shared-source-parser-cache.json'
    proof=load(STATE/'review-source-proofs.json',{})
    with (STATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        inventory=json.loads(metadata("inventory"))
        images=image_groups()
        if not inventory and not images: raise ValueError('共享目录未返回任何数据集，保留上次成功目录')
        cache=load(cachefile,{})
        if cache.get('binding') != [HOST, ROOT, config['namespace']]: cache={}
        stored=cache.get('parsed',{})
        rows={r['name']:r for r in inventory}
        changed=[n for n,r in rows.items() if stored.get(n,{}).get('revision')!=r['revision']]
        if changed:
            with tempfile.TemporaryDirectory() as folder:
                root=Path(folder)
                with (root/'data.tar').open('wb') as out:
                    metadata("telemetry", stdin=json.dumps(changed).encode(), stdout=out)
                with tarfile.open(root/'data.tar') as archive:archive.extractall(root,filter='data')
                for n in changed:
                    r=rows[n]
                    if time.time()-r['mtime']<SITE["new_batch_stability_s"] and proof.get(n)!=sha([r['revision'],r['videos']]):
                        raise ValueError('等待新批次稳定')
                    stored[n]=dict(revision=r['revision'],episodes=parse(root,n,r['total']))
        media={n+'/'+p:info for n,r in rows.items() for p,info in r['videos'].items()}
        durations=cache.get('durations',{})
        needed=[p for p,info in media.items() if durations.get(p,[None])[0]!=info]
        if needed:
            probed=json.loads(remote(PROBE,python=config["python"],stdin=json.dumps(needed).encode(),timeout=240))
            for p in needed:durations[p]=[media[p],probed[p]]
        if changed or needed:
            if inventory!=json.loads(metadata("inventory")):raise ValueError('扫描时源数据发生变化')
        verified={n for n,r in rows.items() if proof.get(n)==sha([r['revision'],r['videos']])}
        folded={}
        for first, second in SITE["fold_same_verified"]:
            if {first, second} <= verified:
                folded[second] = first
        merged_rule = SITE["fold_merged"]
        merged_sources = list(merged_rule["sources"])
        if {*merged_sources, MERGED} <= verified:
            originals=[e['fingerprint'] for n in merged_sources for e in stored[n]['episodes']]
            if originals!=[e['fingerprint'] for e in stored[MERGED]['episodes']]: raise ValueError('合并数据指纹不一致')
            folded.update({n: MERGED for n in merged_sources})
        yearfile = STATE/'shared-source-years.json'
        years = load(yearfile, {})
        current_year = datetime.now().year
        legacy_ids = load(STATE/'legacy-review-group-ids.json', {})
        groups=[];batches=[]
        for n,r in rows.items():
            parsed=stored[n]['episodes']
            if len(parsed)!=r['total']: raise ValueError('回合计数与源不一致')
            batches.append({'source':str(Path(ROOT)/n),'new':0 if n in folded else len(parsed),
                            'held':0,'duplicate':len(parsed) if n in folded else 0,'includedIn':folded.get(n)})
            if n in folded:continue
            by_task=collections.defaultdict(list)
            for raw in parsed:
                views={}
                for cam,v in raw['views'].items():
                    p=str(Path(v['path']).relative_to(ROOT))
                    sig,duration=durations[p]
                    if not 0<=v['start']<v['end']<=duration+0.1: raise ValueError(f'录像区间越界 {p} #{raw["id"]} {v["end"]} / {duration}')
                    views[cam]={**v,'fileStat':sig}
                if not views:raise ValueError(f'{n} 没有录像')
                ep_id=raw['id']; source=n;source_id=ep_id
                if n==MERGED:
                    sources = merged_rule["sources"]
                    threshold = int(merged_rule["threshold"])
                    source, source_id = (
                        (sources[0], ep_id)
                        if ep_id < threshold
                        else (sources[1], ep_id - threshold)
                    )
                scene,task=route(n,raw['tasks'],n in verified)
                fingerprint=sha([raw['fingerprint'],views])
                by_task[scene,task].append(dict(id=ep_id,sourceBatch=source,sourceEpisode=source_id,
                    batchId=source,batchName=source,frames=raw['frames'],fingerprint=fingerprint,tasks=raw['tasks'],views=views))
            for (scene,task),episodes in by_task.items():
                date = batch_date(n, years.setdefault(n, SITE["notes_year"] if n in NOTES else current_year))
                lemon = SITE["lemon_tea"]
                note = (
                    lemon["label"]
                    if (n, task) == (lemon["batch"], lemon["task"])
                    else NOTES.get(n, n.replace('/', '-').replace('_', '-'))
                )
                if n not in verified and n in NOTES:note='版本待复核-'+n.replace('/','-').replace('_','-')
                label=f'{date}_{scene}_{task}_{note}'
                # Keep review links for previously unclassified, unsplit sources.
                group_id = config['namespace']+':'+n+':'+task
                if len(by_task)==1:
                    group_id = legacy_ids.get(str(Path(ROOT)/n), group_id)
                groups.append(dict(id=group_id,name=label,date=date,scenario=scene,task=task,
                                   source=str(Path(ROOT)/n),episodes=episodes))
        groups.extend(images)
        image_batches=[dict(source=g['source'],new=0,held=0,duplicate=0,images=len(g['samples'])) for g in images]
        batches.extend(image_batches)
        groups.sort(key=lambda g:(g['scenario'],g['task'],g['date'],g['name']))
        if len({g['name'] for g in groups})!=len(groups): raise ValueError('目录存在重名')
        stamp=datetime.now(timezone.utc).isoformat()
        public=dict(catalogMode='shared-source-v1',scannedAt=stamp,sourceHost=HOST,sourceRoot=ROOT,error=None,
                    batches=batches,groups=groups,waiting=[])
        atomic_json(yearfile, years)
        atomic_json(cachefile,dict(binding=[HOST,ROOT,config['namespace']],parsed={n:stored[n] for n in rows},durations={p:durations[p] for p in media}))
        atomic_json(STATE/'shared-dataset-inventory.json',dict(host=HOST,root=ROOT,scannedAt=stamp,
                    batches=[dict(path=n,episodes=r['total'],hasVideos=bool(r['videos']),format='v3.0',includedIn=folded.get(n)) for n,r in rows.items()] + [dict(path=Path(g['source']).name,episodes=0,images=len(g['samples']),hasVideos=False,format='jcheng.ore_dataset.v1') for g in images]))
        review_source.verify(public)
        atomic_json(CATALOG,public)
        print(json.dumps({'datasets':len(groups),'episodes':sum(len(g['episodes']) for g in groups),'sources':len(rows)+len(images),'images':sum(len(g['samples']) for g in images),'folded':folded},ensure_ascii=False))
if __name__=='__main__':
    started = time.time_ns()
    try:
        run()
    except Exception:
        catalog = CATALOG
        if catalog.is_file():
            with (STATE/'lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                previous=load(catalog,{})
                if catalog.stat().st_mtime_ns < started and previous.get('catalogMode')=='shared-source-v1':
                    previous['error']='本次共享源扫描失败，已暂停派发'
                    atomic_json(catalog,previous)
        raise
