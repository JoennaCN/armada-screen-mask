import { callable } from "@decky/api";
import { DEFAULT_CONFIG, normalizeConfig, type MaskConfig } from "./mask";

const STORAGE_KEY = "armada-screen-mask.config.v1";
const SAVE_DEBOUNCE_MS = 400;

type Listener = (config: MaskConfig) => void;

const listeners = new Set<Listener>();

function readLocal(): MaskConfig {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return { ...DEFAULT_CONFIG };
    }
    return normalizeConfig(JSON.parse(raw));
  } catch {
    return { ...DEFAULT_CONFIG };
  }
}

let config: MaskConfig = readLocal();
let saveTimer: number | undefined;

export function getConfig(): MaskConfig {
  return config;
}

export function subscribe(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function emit(): void {
  for (const listener of listeners) {
    listener(config);
  }
}

function writeLocal(): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(config));
  } catch {
    // CEF storage can be unavailable right after a cache reset; the backend copy still lands.
  }
}

function scheduleBackendSave(): void {
  if (saveTimer !== undefined) {
    window.clearTimeout(saveTimer);
  }
  saveTimer = window.setTimeout(() => {
    saveTimer = undefined;
    const save = callable<[MaskConfig], MaskConfig | boolean>("set_settings");
    const snapshot = config;
    void save(snapshot).then((stored) => {
      if (!stored || typeof stored !== "object") {
        return;
      }
      const anchored = normalizeConfig(stored);
      // Only accept the backend's calibration anchor. Keep any slider changes
      // made while this save was in flight.
      if (
        config.adaptive &&
        config.referenceWidth === 0 &&
        config.referenceHeight === 0 &&
        anchored.referenceWidth > 0 &&
        anchored.referenceHeight > 0
      ) {
        config = normalizeConfig({
          ...config,
          referenceWidth: anchored.referenceWidth,
          referenceHeight: anchored.referenceHeight,
        });
        writeLocal();
        emit();
      }
    }).catch(() => undefined);
  }, SAVE_DEBOUNCE_MS);
}

export function setConfig(patch: Partial<MaskConfig>): void {
  config = normalizeConfig({ ...config, ...patch });
  writeLocal();
  emit();
  scheduleBackendSave();
}

export function resetConfig(): void {
  setConfig({ ...DEFAULT_CONFIG, language: config.language });
}

/** Pull the backend copy once at startup; it wins over the local cache. */
export async function hydrate(): Promise<void> {
  try {
    const load = callable<[], Partial<MaskConfig>>("get_settings");
    const stored = await load();
    if (stored && typeof stored === "object" && Object.keys(stored).length > 0) {
      config = normalizeConfig(stored);
      writeLocal();
      emit();
    }
  } catch {
    // No backend (or an older plugin build); the local cache keeps working.
  }
}
