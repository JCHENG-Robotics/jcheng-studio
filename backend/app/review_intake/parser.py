"""Parse LeRobot v3 telemetry and indexed views for a single stable source."""
import hashlib
import numpy as np
import pyarrow.parquet as pq
from .config import ROOT as SOURCE

COLUMNS = ["episode_index","frame_index","timestamp","observation.state","action"]

def digest(*arrays):
    value = hashlib.sha256()
    for array in arrays:
        value.update(array.tobytes())
    return value.hexdigest()


def parse(root, name, total):
    path = root/name
    series = {}
    for file in sorted(path.glob("data/*/*.parquet")):
        fields = COLUMNS + (["source.timestamp_ms"] if "source.timestamp_ms" in pq.ParquetFile(file).schema_arrow.names else [])
        table = pq.read_table(file, columns=fields).sort_by([(COLUMNS[0],"ascending"),(COLUMNS[1],"ascending")])
        ids, frames, timestamps = (np.asarray(table[k],dtype=d) for k,d in zip(COLUMNS[:3],("<i8","<i8","<f4")))
        states, actions = (np.asarray(table[k].to_pylist(),dtype="<f4") for k in COLUMNS[3:])
        source_clock = np.asarray(table["source.timestamp_ms"],dtype="<i8") if "source.timestamp_ms" in fields else None
        divisions = [0,*list(np.flatnonzero(np.diff(ids))+1),len(ids)]
        for lo, hi in zip(divisions, divisions[1:]):
            ep = int(ids[lo])
            if ep in series or not np.array_equal(frames[lo:hi],np.arange(hi-lo)):
                raise ValueError("回合帧索引不连续或重复")
            x,y=states[lo:hi],actions[lo:hi]
            # A long exact common interior confirms exports that trim one edge frame.
            shapes = [digest(x,y)]
            if len(x)>60:
                shapes += [digest(x[1:],y[1:]),digest(x[:-1],y[:-1]),digest(x[1:-1],y[1:-1])]
            if source_clock is not None and len(x)>60:
                clock=source_clock[lo:hi]
                if (clock>10**11).all() and len(np.unique(clock))>30:
                    shapes += ["clock:"+digest(clock[i:j]) for i,j in ((0,None),(1,None),(0,-1),(1,-1))]
            series[ep]=(int(hi-lo),digest(frames[lo:hi],timestamps[lo:hi],x,y),shapes)
    results = {}
    for file in sorted(path.glob("meta/episodes/*/*.parquet")):
        for row in pq.read_table(file).to_pylist():
            ep = row["episode_index"]
            frames, fingerprint, shapes = series[ep]
            if frames != row["length"] or ep in results:
                raise ValueError("数据与回合索引不一致")
            views = {}
            for field, start in row.items():
                if field.startswith("videos/") and field.endswith("/from_timestamp"):
                    prefix = field.removesuffix("from_timestamp")
                    end = row[prefix+"to_timestamp"]
                    camera = prefix.split("/")[1]
                    views[camera]={"path":f"{SOURCE}/{name}/{prefix}chunk-{row[prefix+'chunk_index']:03d}/file-{row[prefix+'file_index']:03d}.mp4",
                                   "start":start,"end":end}
            results[ep]={"id":ep,"frames":frames,"fingerprint":fingerprint,"shapes":shapes,
                         "tasks": row.get("tasks") or [],"views":views}
    if len(results)!=total or results.keys()!=series.keys():
        raise ValueError("索引回合数与元数据不一致")
    return [results[k] for k in sorted(results)]
