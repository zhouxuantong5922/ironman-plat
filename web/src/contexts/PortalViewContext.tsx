import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useMemo,
  useState,
} from "react";
import {
  type MenuItemSpec,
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
  readonly designPromptOpen: boolean;
  readonly setDesignPromptOpen: (open: boolean) => void;
}

const STORAGE_ROLE_KEY = "ironman_portal_role_perspective";
const STORAGE_UIMODE_KEY = "ironman_portal_ui_mode";

const BACKEND_ROLE_TO_PERSPECTIVE: Readonly<
  Record<string, RolePerspectiveKey>
> = {
  admin: "it_admin",
  it_admin: "it_admin",
  exec: "exec",
  executive: "exec",
  purchase: "purchase",
  sales: "sales",
  project: "project",
  mfg_qa: "mfg_qa",
  finance: "finance",
  rd_eng: "rd_eng",
  engineering: "rd_eng",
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
    () => mapUserRolesToPerspectives(user?.roles),
    [user?.roles],
  );

  // 管理员以当前选中的预览视角为准；普通员工取其被赋予的第 1 个业务角色作为主视角标签，同时合并全部被赋予角色的菜单可见权
  const activeRole: RolePerspectiveKey = canSwitchRolePerspective
    ? previewRole
    : (assignedPerspectives[0] ?? "rd_eng");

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

  const isItemVisible = useCallback(
    (item: MenuItemSpec): boolean => {
      if (canSwitchRolePerspective) {
        if (!item.roles.includes(previewRole)) return false;
      } else if (assignedPerspectives.length === 0) {
        // 仅拥有初始默认 member 角色、尚未分配具体业务域角色的新员工，仅开放门户首页与总图
        if (item.route !== "/" && item.route !== "/blueprint") {
          return false;
        }
      } else {
        const hasAnyRole = assignedPerspectives.some((rk) =>
          item.roles.includes(rk),
        );
        if (!hasAnyRole) return false;
      }

      if (entryMode === "IM" && !item.imVisible && item.id !== "blueprint") {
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
      previewRole,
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
