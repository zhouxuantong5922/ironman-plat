import { useQuery } from "@tanstack/react-query";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useMemo,
  useState,
} from "react";
import { fetchMenuPermissionsOverview } from "../api/rbac";
import {
  type MenuItemSpec,
  type PortalZone,
  ROLE_META,
  type RolePerspectiveKey,
} from "../config/menuManifest";
import { useAuth } from "./AuthContext";

export type PortalUiMode = "PRO" | "SIMPLE";
export type PortalEntryMode = "WEB" | "IM";
export type PortalStatusFilter = "ALL" | "P0" | "LIVE" | "PLANNED";

interface PortalViewContextValue {
  readonly role: RolePerspectiveKey;
  readonly setRole: (next: RolePerspectiveKey) => void;
  /** 是否允许在顶栏自由切换 8 类角色视角预览（仅 admin / it_admin / 开发免登开放；普通员工严格按库内已分配角色合集控制可见菜单） */
  readonly canSwitchRolePerspective: boolean;
  /** 当前用户实际生效的业务域角色集合 */
  readonly effectiveRoleKeys: readonly RolePerspectiveKey[];
  readonly uiMode: PortalUiMode;
  readonly setUiMode: (next: PortalUiMode) => void;
  readonly entryMode: PortalEntryMode;
  readonly setEntryMode: (next: PortalEntryMode) => void;
  readonly statusFilter: PortalStatusFilter;
  readonly setStatusFilter: (next: PortalStatusFilter) => void;
  readonly isItemVisible: (item: MenuItemSpec) => boolean;
  /** 前台统一工作区 (workspace) 与平台支撑后台 (admin) 双区模式切换 */
  readonly portalZone: PortalZone;
  readonly setPortalZone: (next: PortalZone) => void;
  readonly canAccessAdminZone: boolean;
  readonly designPromptOpen: boolean;
  readonly setDesignPromptOpen: (open: boolean) => void;
}

const STORAGE_ROLE_KEY = "ironman_portal_role_perspective";
const STORAGE_UIMODE_KEY = "ironman_portal_ui_mode";
const STORAGE_ZONE_KEY = "ironman_portal_zone";

const BACKEND_ROLE_TO_PERSPECTIVE: Readonly<
  Record<string, RolePerspectiveKey>
> = {
  admin: "it_admin",
  it_admin: "it_admin",
  exec: "exec",
  executive: "exec",
  sales: "sales",
  cs: "cs",
  project: "project",
  eng_tech: "eng_tech",
  rd_center: "rd_center",
  purchase: "purchase",
  warehouse: "warehouse",
  mfg: "mfg",
  qa: "qa",
  finance: "finance",
  hr_admin: "hr_admin",
  mfg_qa: "mfg",
  rd_eng: "eng_tech",
  engineering: "eng_tech",
};

function mapUserRolesToPerspectives(
  roles: readonly string[] | undefined,
): RolePerspectiveKey[] {
  if (!roles || roles.length === 0) return [];
  const mapped: RolePerspectiveKey[] = [];
  for (const raw of roles) {
    const key = BACKEND_ROLE_TO_PERSPECTIVE[raw.trim().toLowerCase()];
    if (key && !mapped.includes(key)) {
      mapped.push(key);
    }
  }
  return mapped;
}

function readInitialRole(): RolePerspectiveKey {
  try {
    const saved = window.localStorage.getItem(STORAGE_ROLE_KEY);
    if (saved && saved in ROLE_META) {
      return saved as RolePerspectiveKey;
    }
  } catch {
    // ignore storage access issues
  }
  return "it_admin";
}

function readInitialUiMode(): PortalUiMode {
  try {
    const saved = window.localStorage.getItem(STORAGE_UIMODE_KEY);
    if (saved === "SIMPLE" || saved === "PRO") {
      return saved;
    }
  } catch {
    // ignore storage access issues
  }
  return "PRO";
}

function readInitialZone(): PortalZone {
  try {
    const saved = window.localStorage.getItem(STORAGE_ZONE_KEY);
    if (saved === "workspace" || saved === "admin") {
      return saved;
    }
  } catch {
    // ignore storage access issues
  }
  return "workspace";
}

const PortalViewContext = createContext<PortalViewContextValue | null>(null);

export function PortalViewProvider({
  children,
}: {
  readonly children: ReactNode;
}) {
  const { user } = useAuth();
  const [previewRole, setPreviewRoleState] =
    useState<RolePerspectiveKey>(readInitialRole);
  const [uiMode, setUiModeState] = useState<PortalUiMode>(readInitialUiMode);
  const [rawZone, setRawZone] = useState<PortalZone>(readInitialZone);
  const [entryMode, setEntryMode] = useState<PortalEntryMode>("WEB");
  const [statusFilter, setStatusFilter] = useState<PortalStatusFilter>("ALL");
  const [designPromptOpen, setDesignPromptOpen] = useState(false);

  const canSwitchRolePerspective = useMemo(() => {
    if (!user) return true;
    if (user.auth_mode === "dev_bypass" || user.is_admin) return true;
    return user.roles.some((r) => {
      const low = r.toLowerCase();
      return low === "admin" || low === "it_admin";
    });
  }, [user]);

  const assignedPerspectives = useMemo(
    () =>
      mapUserRolesToPerspectives(
        user?.effective_role_codes && user.effective_role_codes.length > 0
          ? user.effective_role_codes
          : user?.roles,
      ),
    [user?.effective_role_codes, user?.roles],
  );

  const menuPermsQuery = useQuery({
    queryKey: ["rbac", "menu-permissions"],
    queryFn: fetchMenuPermissionsOverview,
    enabled: Boolean(user),
    staleTime: 30_000,
  });

  const liveRoleMenuSets = useMemo(() => {
    const raw = menuPermsQuery.data?.role_menus;
    if (!raw) return null;
    const out: Partial<Record<RolePerspectiveKey, ReadonlySet<string>>> = {};
    for (const [rk, list] of Object.entries(raw)) {
      if (rk in ROLE_META && Array.isArray(list)) {
        out[rk as RolePerspectiveKey] = new Set(list);
      }
    }
    return out;
  }, [menuPermsQuery.data]);

  const userAllowedMenuSet = useMemo(() => {
    if (!Array.isArray(user?.allowed_menu_ids)) return null;
    return new Set(user.allowed_menu_ids);
  }, [user?.allowed_menu_ids]);

  // 管理员以当前选中的预览视角为准；普通员工取其被赋予（或按钉钉部门自动推断）的第 1 个业务角色作为工作台主标签
  const activeRole: RolePerspectiveKey = canSwitchRolePerspective
    ? previewRole
    : (assignedPerspectives[0] ?? "hr_admin");

  const effectiveRoleKeys = useMemo<readonly RolePerspectiveKey[]>(() => {
    if (canSwitchRolePerspective) {
      return [previewRole];
    }
    return assignedPerspectives;
  }, [canSwitchRolePerspective, previewRole, assignedPerspectives]);

  const setRole = useCallback((next: RolePerspectiveKey) => {
    setPreviewRoleState(next);
    try {
      window.localStorage.setItem(STORAGE_ROLE_KEY, next);
    } catch {
      // ignore
    }
  }, []);

  const setUiMode = useCallback((next: PortalUiMode) => {
    setUiModeState(next);
    try {
      window.localStorage.setItem(STORAGE_UIMODE_KEY, next);
    } catch {
      // ignore
    }
  }, []);

  const canAccessAdminZone = canSwitchRolePerspective;
  const portalZone: PortalZone = canAccessAdminZone ? rawZone : "workspace";

  const setPortalZone = useCallback((next: PortalZone) => {
    setRawZone(next);
    try {
      window.localStorage.setItem(STORAGE_ZONE_KEY, next);
    } catch {
      // ignore
    }
  }, []);

  const isItemVisible = useCallback(
    (item: MenuItemSpec): boolean => {
      if (canSwitchRolePerspective) {
        const dynamicSet = liveRoleMenuSets?.[previewRole];
        if (dynamicSet) {
          if (!dynamicSet.has(item.id)) return false;
        } else if (!item.roles.includes(previewRole)) {
          return false;
        }
      } else if (userAllowedMenuSet) {
        // 后端已按「所属钉钉部门专属菜单 / 角色默认菜单 + 个人特批增减」计算好最终菜单集
        if (!userAllowedMenuSet.has(item.id)) return false;
      } else if (assignedPerspectives.length === 0) {
        if (item.route !== "/") {
          return false;
        }
      } else {
        const hasAnyRole = assignedPerspectives.some((rk) => {
          const dynamicSet = liveRoleMenuSets?.[rk];
          return dynamicSet ? dynamicSet.has(item.id) : item.roles.includes(rk);
        });
        if (!hasAnyRole) return false;
      }

      if (entryMode === "IM" && !item.imVisible && item.id !== "role_home") {
        return false;
      }
      if (statusFilter === "P0") return item.priority === "P0";
      if (statusFilter === "LIVE") {
        return item.status === "LIVE" || item.status === "SPLIT";
      }
      if (statusFilter === "PLANNED") {
        return item.status === "PLANNED" || item.status === "SANDBOX";
      }
      return true;
    },
    [
      canSwitchRolePerspective,
      liveRoleMenuSets,
      previewRole,
      userAllowedMenuSet,
      assignedPerspectives,
      entryMode,
      statusFilter,
    ],
  );

  const value = useMemo<PortalViewContextValue>(
    () => ({
      role: activeRole,
      setRole,
      canSwitchRolePerspective,
      effectiveRoleKeys,
      uiMode,
      setUiMode,
      entryMode,
      setEntryMode,
      statusFilter,
      setStatusFilter,
      isItemVisible,
      portalZone,
      setPortalZone,
      canAccessAdminZone,
      designPromptOpen,
      setDesignPromptOpen,
    }),
    [
      activeRole,
      setRole,
      canSwitchRolePerspective,
      effectiveRoleKeys,
      uiMode,
      setUiMode,
      entryMode,
      statusFilter,
      isItemVisible,
      portalZone,
      setPortalZone,
      canAccessAdminZone,
      designPromptOpen,
    ],
  );

  return (
    <PortalViewContext.Provider value={value}>
      {children}
    </PortalViewContext.Provider>
  );
}

export function usePortalView(): PortalViewContextValue {
  const ctx = useContext(PortalViewContext);
  if (!ctx) {
    throw new Error("usePortalView must be used within PortalViewProvider");
  }
  return ctx;
}
