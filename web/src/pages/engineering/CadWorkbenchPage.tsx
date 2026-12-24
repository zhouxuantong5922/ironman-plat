import { FolderLock, Layers, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge } from "#components/ui/badge";
import {
  fetchEngineeringPermissionsApi,
  type EngineeringPermissionProfile,
  type TrackFilter,
} from "../../api/engineering";
import { EngineeringTrackBar } from "./components/EngineeringTrackBar";

export default function CadWorkbenchPage() {
  const [profile, setProfile] = useState<EngineeringPermissionProfile | null>(null);
  const [activeTrack, setActiveTrack] = useState<TrackFilter>("ALL");

  useEffect(() => {
    void (async () => {
      const p = await fetchEngineeringPermissionsApi();
      setProfile(p);
      setActiveTrack(p.default_track);
    })();
  }, []);

  return (
    <div className="flex flex-col gap-4">
      <div className="space-y-1">
        <div className="text-xs font-medium text-muted-foreground">
          2. 工程技术域 › 工程图纸协同与自动出图（规划中）
        </div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
          <Layers className="size-6 text-sky-600" />
          工程图纸协同与参数化自动出图工作台
          <Badge variant="outline">规划中</Badge>
        </h1>
        <p className="text-xs text-muted-foreground">
          承接锁定选型快照，对接中望 CAD 属性块图块宏与群晖 NAS 七级受控文控目录，实现集装箱消防管网/电气原理图参数化驱动与图纸版本唯一受控。
        </p>
      </div>

      <EngineeringTrackBar
        profile={profile}
        activeTrack={activeTrack}
        onChangeTrack={setActiveTrack}
      />

      <div className="grid gap-4 md:grid-cols-3">
        <div className="rounded-xl border bg-card p-4">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold">
            <Layers className="size-4 text-sky-600" />
            1. 参数化 CAD / 电气宏引擎
          </div>
          <p className="text-xs leading-relaxed text-muted-foreground">
            读取已锁定选型快照的防护区容积、喷头数量、泄压口尺寸与控制器型号，通过中望 CAD 属性块宏自动生成设备布置图、管网轴测图及弱电接线端子图。
          </p>
        </div>

        <div className="rounded-xl border bg-card p-4">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold">
            <FolderLock className="size-4 text-amber-600" />
            2. 群晖 NAS 七级受控文控
          </div>
          <p className="text-xs leading-relaxed text-muted-foreground">
            按「项目号 / 赛道 / 阶段 / 专业」自动落盘受控目录；外发图纸自动叠加 30s 动态水印与版本二维码，彻底杜绝车间按旧版图纸误装配。
          </p>
        </div>

        <div className="rounded-xl border bg-card p-4">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold">
            <ShieldCheck className="size-4 text-emerald-600" />
            3. 图纸 ➔ BOM 一致性硬闸口
          </div>
          <p className="text-xs leading-relaxed text-muted-foreground">
            出图完成自动提取属性块明细与「工程 BOM 审校与 ECN」交叉校验，验证组签审冻结后方可推送下游采购域与生产制造域。
          </p>
        </div>
      </div>
    </div>
  );
}
