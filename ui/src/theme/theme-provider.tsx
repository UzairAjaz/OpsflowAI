import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export type ThemePreset =
  | "obsidian-lime"
  | "midnight-violet"
  | "cobalt-command"
  | "system";

export type ThemeMode = "dark" | "light";

export type ThemeOption = {
  id: ThemePreset;
  label: string;
  description: string;
  preview: string[];
  eyebrow?: string;
};

export const THEME_OPTIONS: ThemeOption[] = [
  {
    id: "cobalt-command",
    label: "Cobalt Command",
    description:
      "Blue and cyan enterprise palette for calm, high-signal operations.",
    preview: ["#050914", "#38BDF8", "#A5F3FC"],
    eyebrow: "System default",
  },
  {
    id: "obsidian-lime",
    label: "Obsidian & Acid Lime",
    description:
      "True-black obsidian, deep zinc surfaces, and acid-lime brand accents.",
    preview: ["#000000", "#A3E635", "#FAFAFA"],
  },
  {
    id: "midnight-violet",
    label: "Midnight Violet",
    description:
      "Deep midnight surfaces with violet accents for a classic mission-control feel.",
    preview: ["#080A12", "#A78BFA", "#DDD6FE"],
  },
  {
    id: "system",
    label: "Follow System",
    description:
      "Follows your operating system's light or dark mode using the Cobalt Command palette.",
    preview: ["#050914", "#38BDF8", "#A5F3FC"],
    eyebrow: "Auto light/dark",
  },
];

export const DEFAULT_THEME_PRESET: ThemePreset = "cobalt-command";
export const DEFAULT_THEME_MODE: ThemeMode = "dark";
const PRESET_STORAGE_KEY = "opsflow-theme-preset";
const MODE_STORAGE_KEY = "opsflow-theme";

const THEME_COLORS: Record<ThemePreset, Record<ThemeMode, string>> = {
  "cobalt-command": { dark: "#050914", light: "#f8fafc" },
  "obsidian-lime": { dark: "#000000", light: "#fafafa" },
  "midnight-violet": { dark: "#080a12", light: "#fcfbff" },
  system: { dark: "#050914", light: "#f8fafc" },
};

type ThemeContextValue = {
  /** Resolved light/dark mode used by the document and toasts. */
  theme: ThemeMode;
  /** Explicit or system-following preset selected by the user. */
  preset: ThemePreset;
  /** True when the selected preset follows the OS color scheme. */
  isSystem: boolean;
  isDark: boolean;
  setPreset: (preset: ThemePreset) => void;
  setTheme: (mode: ThemeMode) => void;
  toggle: () => void;
};

const ThemeContext = createContext<ThemeContextValue | null>(null);

function isThemePreset(value: string | null): value is ThemePreset {
  return THEME_OPTIONS.some((option) => option.id === value);
}

function readStoredPreset(): ThemePreset {
  if (typeof window === "undefined") return DEFAULT_THEME_PRESET;
  try {
    const stored = window.localStorage.getItem(PRESET_STORAGE_KEY);
    return isThemePreset(stored) ? stored : DEFAULT_THEME_PRESET;
  } catch {
    return DEFAULT_THEME_PRESET;
  }
}

function readStoredMode(): ThemeMode {
  if (typeof window === "undefined") return DEFAULT_THEME_MODE;
  try {
    const stored = window.localStorage.getItem(MODE_STORAGE_KEY);
    return stored === "light" || stored === "dark"
      ? stored
      : DEFAULT_THEME_MODE;
  } catch {
    return DEFAULT_THEME_MODE;
  }
}

function readSystemDark(): boolean {
  if (typeof window === "undefined" || !window.matchMedia) return true;
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function applyDocumentTheme(preset: ThemePreset, mode: ThemeMode): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.classList.toggle("dark", mode === "dark");
  root.style.colorScheme = mode;
  root.dataset.theme = preset;
  const metaThemeColor = document.querySelector<HTMLMetaElement>(
    'meta[name="theme-color"]',
  );
  if (metaThemeColor) {
    metaThemeColor.content = THEME_COLORS[preset][mode];
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preset, setPresetState] = useState<ThemePreset>(readStoredPreset);
  const [mode, setModeState] = useState<ThemeMode>(readStoredMode);
  const [systemDark, setSystemDark] = useState<boolean>(readSystemDark);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (event: MediaQueryListEvent) => {
      setSystemDark(event.matches);
    };
    media.addEventListener?.("change", onChange);
    return () => media.removeEventListener?.("change", onChange);
  }, []);

  const resolvedMode: ThemeMode =
    preset === "system" ? (systemDark ? "dark" : "light") : mode;

  useEffect(() => {
    applyDocumentTheme(preset, resolvedMode);
    try {
      window.localStorage.setItem(PRESET_STORAGE_KEY, preset);
      if (preset !== "system") {
        window.localStorage.setItem(MODE_STORAGE_KEY, mode);
      }
    } catch {
      // Storage may be unavailable in restricted browser contexts.
    }
  }, [preset, mode, resolvedMode]);

  const value = useMemo<ThemeContextValue>(() => {
    function setPreset(next: ThemePreset) {
      if (preset === "system" && next !== "system") {
        setModeState(resolvedMode);
      }
      setPresetState(next);
    }

    function setTheme(nextMode: ThemeMode) {
      if (preset === "system") {
        setPresetState(DEFAULT_THEME_PRESET);
      }
      setModeState(nextMode);
    }

    return {
      theme: resolvedMode,
      preset,
      isSystem: preset === "system",
      isDark: resolvedMode === "dark",
      setPreset,
      setTheme,
      toggle: () => setTheme(resolvedMode === "dark" ? "light" : "dark"),
    };
  }, [preset, resolvedMode]);

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (!context) {
    throw new Error("useTheme must be used within a ThemeProvider");
  }
  return context;
}

export function initializeTheme(): void {
  applyDocumentTheme(readStoredPreset(), resolveInitialMode());
}

function resolveInitialMode(): ThemeMode {
  const preset = readStoredPreset();
  return preset === "system"
    ? readSystemDark()
      ? "dark"
      : "light"
    : readStoredMode();
}
