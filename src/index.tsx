import { definePlugin } from "@decky/api";
import { Panel } from "./panel";
import { useSyncExternalStore } from "react";
import { getStrings, resolveLanguage } from "./i18n";
import { getConfig, subscribe, hydrate } from "./store";

// The mask is drawn by the native layer-shell daemon (overlay/overlay.py), not
// by this bundle: Decky's JS runs inside Steam's 1x1 SharedJSContext and cannot
// paint over the game or the desktop.
void hydrate();

function PanelTitle() {
  const config = useSyncExternalStore(subscribe, getConfig);
  return <div>{getStrings(resolveLanguage(config.language)).title}</div>;
}

function ScreenMaskIcon() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
      <rect x="2.5" y="4.5" width="19" height="15" rx="2.5" />
      <path d="M6 9.6V8.6a1 1 0 0 1 1-1h1M17 7.6h1a1 1 0 0 1 1 1v1M19 14.4v1a1 1 0 0 1-1 1h-1M7 16.4H6a1 1 0 0 1-1-1v-1" />
    </svg>
  );
}

export default definePlugin(() => ({
  name: "屏幕遮罩",
  titleView: <PanelTitle />,
  content: <Panel />,
  icon: <ScreenMaskIcon />,
  onDismount() {
    // The overlay is a system service; closing the QAM must not change it.
  },
}));
