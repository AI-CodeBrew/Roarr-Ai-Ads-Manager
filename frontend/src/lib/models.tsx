import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, type ModelCatalog, type ModelOption } from "./api";

const STORAGE_KEY = "kluck.model";

interface ModelsState {
  catalog: ModelCatalog | null;
  reload: (refresh?: boolean) => void;
  find: (id: string | null | undefined) => ModelOption | undefined;
  /** Last model picked by this browser (default for new chats). */
  remembered: () => string | null;
  remember: (id: string) => void;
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
      id ? catalog?.providers.flatMap((p) => p.models).find((m) => m.id === id) : undefined,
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

  // Stable value: consumers re-render only when the catalog actually changes.
  const value = useMemo(() => ({ catalog, reload, find, remembered, remember }), [catalog, reload, find, remembered, remember]);
  return <ModelsContext.Provider value={value}>{children}</ModelsContext.Provider>;
}

export function useModels(): ModelsState {
  const ctx = useContext(ModelsContext);
  if (!ctx) throw new Error("useModels outside ModelsProvider");
  return ctx;
}

/** First usable model among the candidates, else the catalog default. */
export function pickModel(state: ModelsState, ...candidates: (string | null | undefined)[]): string | null {
  for (const id of candidates) if (state.find(id)?.available) return id!;
  return state.catalog?.default ?? null;
}
