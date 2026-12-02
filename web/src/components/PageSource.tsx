import { api } from "../lib/api";
import { t } from "../lib/i18n";
import type { BBox, ResultView } from "../types";

interface Props {
  result: ResultView;
  page: number;
  bbox: BBox | null;
  /** How much wider than the box the page is shown: 1 fits its width, 2 shows half of it. */
  zoom?: number;
  height: number;
  label: string;
}

/** A window on a page of the statement with one amount in a yellow box: the trace of every number (CIPW-65). */
export function PageSource({ result, page, bbox, zoom = 1, height, label }: Props) {
  const size = result.page_sizes[String(page)];
  if (!size) return <div className="source-window empty-source" style={{ height }}>{t("The image of page {page} is not available.", { page })}</div>;
  const [w, h] = size;
  const cx = bbox ? (bbox.x0 + bbox.x1) / 2 / w : 0.5;
  const cy = bbox ? (bbox.y0 + bbox.y1) / 2 / h : 0.3;
  const left = Math.min(Math.max(cx * 100 - 50 / zoom, 0), 100 - 100 / zoom);
  const pad = 2;
  return (
    <div className="source-window" style={{ height }}>
      <div
        className="source-page"
        style={{
          width: `${zoom * 100}%`,
          aspectRatio: `${w} / ${h}`,
          transform: `translate(-${left}%, calc(${height / 2}px - ${cy * 100}%))`,
        }}
      >
        <img src={api.pageUrl(result.id, page)} alt={label} />
        {bbox && (
          <span
            className="source-box"
            aria-hidden="true"
            style={{
              left: `${((bbox.x0 - pad) / w) * 100}%`,
              top: `${((bbox.y0 - pad) / h) * 100}%`,
              width: `${((bbox.x1 - bbox.x0 + 2 * pad) / w) * 100}%`,
              height: `${((bbox.y1 - bbox.y0 + 2 * pad) / h) * 100}%`,
            }}
          />
        )}
      </div>
    </div>
  );
}
