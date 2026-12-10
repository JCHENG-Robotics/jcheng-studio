import { useEffect, useState } from "react";
import type { VideoRef } from "./model";

export function LocalClip({ video }: {video: VideoRef}) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);

  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url);
  }, [url]);

  return <div className="qc-local-clip">
    <label>打开本地原片
      <input type="file" accept="video/*" onChange={(event) => {
        const file = event.target.files?.[0];
        if (!file) return;
        setReady(false);
        if (file.name !== video.path.split("/").at(-1)) {
          setError("文件名与当前视角的原片定位不一致。");
          setUrl("");
          return;
        }
        setError("");
        setUrl(URL.createObjectURL(file));
      }}/>
    </label>
    {url && <video key={url} src={url} preload="metadata" controls={ready} playsInline aria-label="本地原片回放"
      onLoadedMetadata={(event) => {
        if (!Number.isFinite(event.currentTarget.duration) || event.currentTarget.duration + .05 < video.end) {
          setError("本地视频时长未覆盖此回合。");
          return;
        }
        event.currentTarget.currentTime = video.start;
        setReady(true);
      }} onError={() => {setError("浏览器无法解码所选视频。"); setReady(false);}}
      onSeeking={(event) => {
        const player = event.currentTarget;
        if (!ready) return;
        if (player.currentTime < video.start - .03) player.currentTime = video.start;
        if (player.currentTime > video.end + .03) player.currentTime = video.end;
      }} onTimeUpdate={(event) => {
        const player = event.currentTarget;
        if (ready && player.currentTime >= video.end) player.pause();
      }}/>}
    {error && <p className="qc-form-note" role="alert">{error}</p>}
  </div>;
}
