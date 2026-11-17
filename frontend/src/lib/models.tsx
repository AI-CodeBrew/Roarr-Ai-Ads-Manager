import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, type ModelCatalog, type ModelOption } from "./api";

const STORAGE_KEY = "roarr.model";
/** System picks the cheapest suitable chat model. Image/video tools still use their own models. */
export const AUTO_MODEL = "auto";

interface ModelsState {
  catalog: ModelCatalog | null;
  reload: (refresh?: boolean) => void;
  find: (id: string | null | undefined) => ModelOption | undefined;
  /** Last preference: `auto` or a concrete `provider:model`. */
  remembered: () => string | null;
  remember: (id: string) => void;
  /** Label for the picker: Auto, or the concrete model name. */
  labelFor: (id: string | null | undefined) => string;
  /** Concrete model id Auto currently resolves to (for the subtitle). */
  autoResolved: () => string | null;
}

const ModelsContext = createContext<ModelsState | null>(null);

export function ModelsProvider({ children }: { children: ReactNode }) {
  const [catalog, setCatalog] = useState<ModelCatalog | null>(null);

  const reload = useCallback((refresh = false) => {
    api<ModelCatalog>(`/models${refresh ? "?refresh=true" : ""}`).then(setCatalog).catch(console.error);
  }, []);
  useEffect(() => reload(), [reload]);

  const find = useCallback(
    (id: string | null | undefined) =>
      id && id !== AUTO_MODEL ? catalog?.providers.flatMap((p) => p.models).find((m) => m.id === id) : undefined,
    [catalog],
  );

  const remembered = useCallback(() => {
    try {
      return localStorage.getItem(STORAGE_KEY);
    } catch {
      return null;
    }
  }, []);
  const remember = useCallback((id: string) => {
    try {
      localStorage.setItem(STORAGE_KEY, id);
    } catch {
      /* storage unavailable: fine */
    }
  }, []);

  const autoResolved = useCallback(() => catalog?.default ?? null, [catalog]);

  const labelFor = useCallback(
    (id: string | null | undefined) => {
      if (!id || id === AUTO_MODEL) {
        const resolved = catalog?.default ? find(catalog.default)?.name : null;
        return resolved ? `Auto · ${resolved}` : "Auto";
      }
      return find(id)?.name ?? id;
    },
    [catalog, find],
  );

  const value = useMemo(
    () => ({ catalog, reload, find, remembered, remember, labelFor, autoResolved }),
    [catalog, reload, find, remembered, remember, labelFor, autoResolved],
  );
  return <ModelsContext.Provider value={value}>{children}</ModelsContext.Provider>;
}

export function useModels(): ModelsState {
  const ctx = useContext(ModelsContext);
  if (!ctx) throw new Error("useModels outside ModelsProvider");
  return ctx;
}

/**
 * Preference for this chat: user pick → chat's stored preference → remembered → Auto.
 * Returns `auto` or a concrete model id (never null once catalog is loaded).
 */
export function pickModel(state: ModelsState, ...candidates: (string | null | undefined)[]): string {
  for (const id of candidates) {
    if (!id) continue;
    if (id === AUTO_MODEL) return AUTO_MODEL;
    if (state.find(id)?.available) return id;
  }
  const remembered = state.remembered();
  if (remembered === AUTO_MODEL) return AUTO_MODEL;
  if (remembered && state.find(remembered)?.available) return remembered;
  return AUTO_MODEL;
}
