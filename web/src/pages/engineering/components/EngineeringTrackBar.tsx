import { Lock, ShieldCheck } from "lucide-react";
import { Badge } from "#components/ui/badge";
import type { EngineeringPermissionProfile, TrackFilter } from "../../../api/engineering";

const TRACK_OPTIONS: readonly { value: TrackFilter; label: string }[] = [
  { value: "ALL", label: "全部赛道" },
  { value: "EPC", label: "EPC消防" },
  { value: "STORAGE_CATL", label: "储能-宁德" },
  { value: "STORAGE_NON_CATL", label: "储能-非宁德" },
];

export function trackLabel(track: string): string {
  return TRACK_OPTIONS.find((t) => t.value === track)?.label ?? track;
}

export function EngineeringTrackBar({
  profile,
  activeTrack,
  onChangeTrack,
}: {
  profile: EngineeringPermissionProfile | null;
  activeTrack: TrackFilter;
  onChangeTrack: (track: TrackFilter) => void;
}) {
  const locked = Boolean(profile?.track_locked);
  const allowed = profile?.allowed_tracks ?? ["ALL", "EPC", "STORAGE_CATL", "STORAGE_NON_CATL"];

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-card px-3.5 py-2.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="mr-1 text-xs font-medium text-muted-foreground">业务赛道：</span>
        {TRACK_OPTIONS.map((opt) => {
          const isAllowed = allowed.includes(opt.value);
          const isSelected = activeTrack === opt.value;
          return (
            <button
              key={opt.value}
              type="button"
              disabled={!isAllowed || (locked && !isSelected)}
              onClick={() => onChangeTrack(opt.value)}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition ${
                isSelected
                  ? "border-blue-600 bg-blue-600 text-white"
                  : isAllowed
                    ? "border-border bg-background text-foreground hover:bg-muted"
                    : "cursor-not-allowed border-border/50 bg-muted/30 text-muted-foreground/50"
              }`}
            >
              {locked && isSelected && <Lock className="size-3" />}
              {opt.label}
            </button>
          );
        })}
      </div>

      {profile && (
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <ShieldCheck className="size-3.5 text-emerald-600" />
            分组：<strong className="text-foreground">{profile.matched_group}</strong>
          </span>
          <Badge variant="outline" className="text-[11px]">
            {profile.track_locked ? "赛道已按钉钉分组锁定" : "全赛道可见"}
          </Badge>
          {!profile.sensitive_price_access && (
            <Badge variant="secondary" className="text-[11px]">
              采购底价已脱敏隔离
            </Badge>
          )}
        </div>
      )}
    </div>
  );
}
