import { BookMarked, Lock, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge } from "#components/ui/badge";
import { Button } from "#components/ui/button";
import {
  fetchEngineeringPermissionsApi,
  fetchStandardRulesApi,
  upsertStandardRuleApi,
  type EngineeringPermissionProfile,
  type StandardRuleItem,
  type TrackFilter,
} from "../../api/engineering";
import { EngineeringTrackBar } from "./components/EngineeringTrackBar";

export default function StandardsPage() {
  const [profile, setProfile] = useState<EngineeringPermissionProfile | null>(null);
  const [activeTrack, setActiveTrack] = useState<TrackFilter>("ALL");
  const [rules, setRules] = useState<StandardRuleItem[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftJson, setDraftJson] = useState<string>("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const loadRules = async (track: TrackFilter) => {
    const res = await fetchStandardRulesApi({ business_track: track });
    setRules(res.items);
  };

  useEffect(() => {
    void (async () => {
      const p = await fetchEngineeringPermissionsApi();
      setProfile(p);
      setActiveTrack(p.default_track);
      await loadRules(p.default_track);
    })();
  }, []);

  const startEdit = (rule: StandardRuleItem) => {
    setEditingId(rule.id);
    setDraftJson(JSON.stringify(rule.payload, null, 2));
    setMessage(null);
  };

  const handleSave = async (rule: StandardRuleItem) => {
    setSaving(true);
    setMessage(null);
    try {
      const parsed = JSON.parse(draftJson) as Record<string, unknown>;
      await upsertStandardRuleApi({
        rule_type: rule.rule_type,
        business_track: rule.business_track,
        rule_key: rule.rule_key,
        title: rule.title,
        payload: parsed,
        is_active: rule.is_active,
      });
      setEditingId(null);
      setMessage(`已更新规则「${rule.title}」（版本自动 +1）`);
      await loadRules(activeTrack);
    } catch (e) {
      setMessage(`保存失败：${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="space-y-1">
        <div className="text-xs font-medium text-muted-foreground">
          2. 工程技术域 › 标准规范与图块宏库（虚拟规范中枢）
        </div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
          <BookMarked className="size-6 text-purple-600" />
          标准规范与图块宏库（L2 专有资产）
        </h1>
        <p className="text-xs text-muted-foreground">
          承接钉钉“规范组 0 人”的虚拟规范中枢：统一维护合规门禁规则（GB 50370/NFPA 2001）、五维打分权重（25/25/25/15/10）与积木式 ITP/SOP 条目库。仅规范组、产品组、工程中心负责人与管理员可编辑。
        </p>
      </div>

      <EngineeringTrackBar
        profile={profile}
        activeTrack={activeTrack}
        onChangeTrack={(t) => {
          setActiveTrack(t);
          void loadRules(t);
        }}
      />

      {!profile?.can_edit_standards && (
        <div className="flex items-center gap-2 rounded-lg border bg-muted/40 px-3.5 py-2 text-xs text-muted-foreground">
          <Lock className="size-3.5" />
          当前分组为只读浏览权限；如需修改权重或合规门禁，请由规范组 / 产品组 / 管理员操作。
        </div>
      )}

      {message && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 px-3.5 py-2 text-xs text-blue-800">
          {message}
        </div>
      )}

      <div className="grid gap-3">
        {rules.map((r) => (
          <div key={r.id} className="rounded-xl border bg-card p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="outline">{r.rule_type}</Badge>
                <span className="text-sm font-semibold">{r.title}</span>
                <span className="font-mono text-[11px] text-muted-foreground">
                  {r.rule_key} · v{r.version}
                </span>
              </div>
              {profile?.can_edit_standards && editingId !== r.id && (
                <Button size="sm" variant="outline" onClick={() => startEdit(r)}>
                  编辑规则 JSON
                </Button>
              )}
            </div>

            {editingId === r.id ? (
              <div className="mt-3 space-y-2">
                <textarea
                  className="h-56 w-full rounded-lg border bg-muted/20 p-2.5 font-mono text-xs"
                  value={draftJson}
                  onChange={(e) => setDraftJson(e.target.value)}
                />
                <div className="flex justify-end gap-2">
                  <Button size="sm" variant="outline" onClick={() => setEditingId(null)}>
                    取消
                  </Button>
                  <Button size="sm" disabled={saving} onClick={() => void handleSave(r)}>
                    <Save className="mr-1.5 size-3.5" />
                    保存并升版
                  </Button>
                </div>
              </div>
            ) : (
              <pre className="mt-2.5 max-h-48 overflow-auto rounded-lg bg-muted/30 p-2.5 font-mono text-[11px] leading-relaxed">
                {JSON.stringify(r.payload, null, 2)}
              </pre>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
