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

export type PortalUiMode = "PRO" | "SIMPLE";
export type PortalEntryMode = "WEB" | "IM";
export type PortalStatusFilter = "ALL" | "P0" | "LIVE" | "PLANNED";

interface PortalViewContextValue {
  readonly role: RolePerspectiveKey;
  readonly setRole: (next: RolePerspectiveKey) => void;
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

export function PortalViewProvider({ children }: { readonly children: ReactNode }) {
  const [role, setRoleState] = useState<RolePerspectiveKey>(readInitialRole);
  const [uiMode, setUiModeState] = useState<PortalUiMode>(readInitialUiMode);
  const [entryMode, setEntryMode] = useState<PortalEntryMode>("WEB");
  const [statusFilter, setStatusFilter] = useState<PortalStatusFilter>("ALL");
  const [designPromptOpen, setDesignPromptOpen] = useState(false);

  const setRole = useCallback((next: RolePerspectiveKey) => {
    setRoleState(next);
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
      if (!item.roles.includes(role)) return false;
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
    [role, entryMode, statusFilter],
  );

  const value = useMemo<PortalViewContextValue>(
    () => ({
      role,
      setRole,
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
      role,
      setRole,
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
