import { Download, Play, ImageOff } from "lucide-react";
import { useState } from "react";
import { api } from "../../lib/api";
import type { LibraryItem } from "../../lib/types";
import { Badge } from "../ui";

/** Image or video preview that degrades to a hint when the codec is missing. */
export function MediaPreview({ item, compact = false }: { item: LibraryItem; compact?: boolean }) {
  const [broken, setBroken] = useState(false);
  const isVideo = item.kind === "video";
  const isImage = item.kind === "image";

  if (!item.exists) {
    return (
      <div className="media-preview is-missing">
        <ImageOff size={20} />
        <span className="muted small">文件已不存在</span>
      </div>
    );
  }

  if (broken) {
    return (
      <div className="media-preview is-missing">
        <Play size={20} />
        <span className="muted small">无法在应用内预览，请用系统播放器打开</span>
      </div>
    );
  }

  if (isImage) {
    return (
      <img
        className={compact ? "media-thumb" : "media-full"}
        src={api.fileStreamUrl(item.path)}
        alt={item.name}
        loading="lazy"
        onError={() => setBroken(true)}
      />
    );
  }

  if (isVideo) {
    return (
      <video
        className={compact ? "media-thumb" : "media-full"}
        src={api.fileStreamUrl(item.path)}
        controls={!compact}
        muted={compact}
        preload={compact ? "metadata" : "metadata"}
        onError={() => setBroken(true)}
      >
        <track kind="captions" />
      </video>
    );
  }

  return (
    <div className="media-preview is-missing">
      <Badge tone="neutral">{item.kind || "文件"}</Badge>
      <span className="muted small">该类型没有内置预览</span>
      <a className="btn btn-ghost btn-sm" href={api.fileStreamUrl(item.path)} download>
        <Download size={13} /> 下载
      </a>
    </div>
  );
}

/** Grid card used by the library page. */
export function LibraryCard({
  item,
  active,
  onSelect,
}: {
  item: LibraryItem;
  active: boolean;
  onSelect: () => void;
}) {
  const meta = [
    item.width && item.height ? `${item.width}×${item.height}` : "",
    item.durationS ? `${item.durationS.toFixed(1)}s` : "",
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <button
      type="button"
      className={active ? "library-card is-active" : "library-card"}
      onClick={onSelect}
      aria-pressed={active}
    >
      <span className="library-card-media">
        {item.kind === "image" ? (
          <img
            src={api.fileThumbUrl(item.path, 512)}
            alt={item.name}
            loading="lazy"
            onError={(event) => {
              (event.currentTarget as HTMLImageElement).style.visibility = "hidden";
            }}
          />
        ) : (
          <span className="library-card-video">
            <Play size={22} />
          </span>
        )}
        {item.favorite && <span className="library-card-fav">★</span>}
      </span>
      <span className="library-card-body">
        <span className="library-card-name" title={item.path}>
          {item.name}
        </span>
        <span className="library-card-meta muted small">{meta || item.kind}</span>
        {item.prompt && <span className="library-card-prompt">{item.prompt}</span>}
      </span>
    </button>
  );
}
