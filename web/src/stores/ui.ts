import { create } from "zustand";
import { persist } from "zustand/middleware";

interface UiState {
  sidebarCollapsed: boolean;
  reduceMotion: boolean;
  logFontSize: number;
  wizardDismissed: boolean;
  logPaused: boolean;
  toggleSidebar: () => void;
  setSidebarCollapsed: (value: boolean) => void;
  setReduceMotion: (value: boolean) => void;
  setLogFontSize: (value: number) => void;
  dismissWizard: () => void;
  resetWizard: () => void;
  setLogPaused: (value: boolean) => void;
}

export const useUiStore = create<UiState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      reduceMotion: false,
      logFontSize: 12,
      wizardDismissed: false,
      logPaused: false,
      toggleSidebar: () => set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),
      setSidebarCollapsed: (value) => set({ sidebarCollapsed: value }),
      setReduceMotion: (value) => set({ reduceMotion: value }),
      setLogFontSize: (value) => set({ logFontSize: Math.min(14, Math.max(11, value)) }),
      dismissWizard: () => set({ wizardDismissed: true }),
      resetWizard: () => set({ wizardDismissed: false }),
      setLogPaused: (value) => set({ logPaused: value }),
    }),
    {
      name: "tela-ui",
      version: 1,
      partialize: (state) => ({
        sidebarCollapsed: state.sidebarCollapsed,
        reduceMotion: state.reduceMotion,
        logFontSize: state.logFontSize,
        wizardDismissed: state.wizardDismissed,
      }),
    },
  ),
);
