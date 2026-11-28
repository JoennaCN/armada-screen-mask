import { callable } from "@decky/api";
import {
  ButtonItem,
  ConfirmModal,
  DropdownItem,
  Focusable,
  PanelSection,
  PanelSectionRow,
  SliderField,
  ToggleField,
  showModal,
} from "@decky/ui";
import { useEffect, useState, useSyncExternalStore, type CSSProperties } from "react";
import { BIG_STEP, EDGES, edgeValues, type Edge, EDGE_MAX, RADIUS_MAX, STEP, TILT_LIMIT, snapNumber } from "./mask";
import { getStrings, resolveLanguage, type Strings } from "./i18n";
import { getConfig, resetConfig, setConfig, subscribe } from "./store";

const MINUS = "\u2212";
const STATUS_POLL_MS = 4000;

interface ScreenOutput {
  width?: number;
  height?: number;
  refresh?: number;
  scale?: number;
  transform?: number;
}

interface OverlayStatus {
  installed: boolean;
  enabled: boolean;
  active: boolean;
  autostart: boolean;
  screen?: {
    socket?: string;
    surface?: number[];
    output?: ScreenOutput;
    configured?: boolean;
  };
}

const buttonsRow: CSSProperties = {
  display: "flex",
  gap: "6px",
  marginTop: "-4px",
};

const hintStyle: CSSProperties = {
  fontSize: "12px",
  lineHeight: 1.5,
  opacity: 0.72,
  paddingBottom: "4px",
};

interface StepButtonProps {
  label: string;
  onPress: () => void;
}

function StepButton({ label, onPress }: StepButtonProps) {
  const [focused, setFocused] = useState(false);
  return (
    <Focusable
      onActivate={onPress}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      style={{
        flex: "1 1 0",
        minWidth: "40px",
        height: "30px",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        borderRadius: "4px",
        fontSize: "13px",
        fontWeight: 600,
        color: "#fff",
        background: focused ? "rgba(255, 255, 255, 0.3)" : "rgba(255, 255, 255, 0.12)",
        boxShadow: focused ? "0 0 0 2px #1a9fff" : "none",
        cursor: "pointer",
        userSelect: "none",
        transition: "background 80ms ease-out",
      }}
    >
      {label}
    </Focusable>
  );
}

interface SizeControlProps {
  label: string;
  value: number;
  max: number;
  onChange: (value: number) => void;
}

/** Slider plus -5 / -1 / +1 / +5 buttons for one value. */
function SizeControl({ label, value, max, onChange }: SizeControlProps) {
  const apply = (next: number) => onChange(snapNumber(next, max));
  return (
    <>
      <PanelSectionRow>
        <SliderField
          label={label}
          value={value}
          min={0}
          max={max}
          step={STEP}
          showValue
          onChange={apply}
        />
      </PanelSectionRow>
      <PanelSectionRow>
        <div style={buttonsRow}>
          <StepButton label={`${MINUS}${BIG_STEP}`} onPress={() => apply(value - BIG_STEP)} />
          <StepButton label={`${MINUS}${STEP}`} onPress={() => apply(value - STEP)} />
          <StepButton label={`+${STEP}`} onPress={() => apply(value + STEP)} />
          <StepButton label={`+${BIG_STEP}`} onPress={() => apply(value + BIG_STEP)} />
        </div>
      </PanelSectionRow>
    </>
  );
}

function TiltControl({ edge, value, strings }: { edge?: Edge; value: number; strings: Strings }) {
  const label = edge ? strings.edges[edge] : strings.angle;
  const readValue = () => edge ? edgeValues(getConfig())[edge] : getConfig().tiltMilliDegrees;
  const apply = (next: number) => {
    if (edge) setConfig({ edgeTilts: { ...edgeValues(getConfig()), [edge]: next } });
    else setConfig({ tiltMilliDegrees: next });
  };
  return (
    <>
      <PanelSectionRow>
          <SliderField
            label={`${label}  ${(value / 1000).toFixed(3)}°`}
            min={-TILT_LIMIT} max={TILT_LIMIT} step={1}
            value={value}
            onChange={apply}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <div style={buttonsRow}>
            {[-10, -1, 1, 10].map(delta => (
              <StepButton key={delta}
                label={`${delta < 0 ? MINUS : "+"}${Math.abs(delta) / 1000}°`}
                onPress={() => apply(readValue() + delta)}
              />
            ))}
          </div>
        </PanelSectionRow>
        <PanelSectionRow><ButtonItem layout="below" onClick={() => apply(0)}>{strings.zero} · {label}</ButtonItem></PanelSectionRow>
    </>
  );
}

function useOverlayStatus() {
  const [status, setStatus] = useState<OverlayStatus | null>(null);

  const refresh = async () => {
    try {
      const value = await callable<[], OverlayStatus>("get_overlay_status")();
      setStatus(value);
    } catch {
      setStatus(null);
    }
  };

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), STATUS_POLL_MS);
    return () => window.clearInterval(timer);
  }, []);

  return { status, refresh };
}

export function Panel() {
  const config = useSyncExternalStore(subscribe, getConfig);
  const language = resolveLanguage(config.language);
  const strings = getStrings(language);
  const { status, refresh } = useOverlayStatus();


  const toggleAutostart = async (enabled: boolean) => {
    const setAutostart = callable<[boolean], { ok: boolean; status?: OverlayStatus }>("set_overlay_autostart");
    try {
      const result = await setAutostart(enabled);
      if (result?.status) {
        // Refresh from the backend so the poll does not flicker back.
        void refresh();
      }
    } finally {
      void refresh();
    }
  };

  const restart = async () => {
    const run = callable<[], { ok: boolean; status?: OverlayStatus }>("restart_overlay");
    try {
      await run();
    } finally {
      void refresh();
    }
  };

  const reset = () => {
    showModal(
      <ConfirmModal
        strTitle={strings.resetTitle}
        strDescription={strings.resetBody}
        strOKButtonText={strings.reset}
        onOK={() => resetConfig()}
      />,
    );
  };

  const statusText = !status
    ? strings.statusMissing
    : !status.installed
      ? strings.statusMissing
      : status.active
        ? strings.statusRunning
        : strings.statusStopped;

  return (
    <>
      <PanelSection title={strings.sectionEdges}>
        <PanelSectionRow>
          <ToggleField
            label={strings.enabled}
            checked={config.enabled}
            onChange={(enabled: boolean) => setConfig({ enabled })}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label={strings.adaptive}
            description={strings.adaptiveHint}
            checked={config.adaptive}
            onChange={(adaptive: boolean) => setConfig({
              adaptive,
              referenceWidth: adaptive ? 0 : config.referenceWidth,
              referenceHeight: adaptive ? 0 : config.referenceHeight,
            })}
          />
        </PanelSectionRow>
        <SizeControl
          label={strings.top}
          value={config.top}
          max={EDGE_MAX}
          onChange={(top) => setConfig({ top })}
        />
        <SizeControl
          label={strings.bottom}
          value={config.bottom}
          max={EDGE_MAX}
          onChange={(bottom) => setConfig({ bottom })}
        />
        <SizeControl
          label={strings.left}
          value={config.left}
          max={EDGE_MAX}
          onChange={(left) => setConfig({ left })}
        />
        <SizeControl
          label={strings.right}
          value={config.right}
          max={EDGE_MAX}
          onChange={(right) => setConfig({ right })}
        />
      </PanelSection>

      <PanelSection title={strings.tilt}>
        <PanelSectionRow>
          <ToggleField label={strings.individual} checked={config.individualTilt}
            onChange={(individualTilt: boolean) => {
              const current = getConfig();
              setConfig({ individualTilt, edgeTilts: current.edgeTilts ?? edgeValues(current) });
            }} />
        </PanelSectionRow>
        {config.individualTilt
          ? EDGES.map(edge => <TiltControl strings={strings} key={edge} edge={edge} value={edgeValues(config)[edge]} />)
          : <TiltControl strings={strings} value={config.tiltMilliDegrees} />}
        <PanelSectionRow><div style={hintStyle}>{strings.tiltHint}</div></PanelSectionRow>
      </PanelSection>

      <PanelSection title={strings.sectionCorners}>
        <SizeControl
          label={strings.topLeftCorner}
          value={config.radiusTopLeft}
          max={RADIUS_MAX}
          onChange={(radiusTopLeft) => setConfig({ radiusTopLeft })}
        />
        <SizeControl
          label={strings.bottomLeftCorner}
          value={config.radiusBottomLeft}
          max={RADIUS_MAX}
          onChange={(radiusBottomLeft) => setConfig({ radiusBottomLeft })}
        />
        <SizeControl
          label={strings.topRightCorner}
          value={config.radiusTopRight}
          max={RADIUS_MAX}
          onChange={(radiusTopRight) => setConfig({ radiusTopRight })}
        />
        <SizeControl
          label={strings.bottomRightCorner}
          value={config.radiusBottomRight}
          max={RADIUS_MAX}
          onChange={(radiusBottomRight) => setConfig({ radiusBottomRight })}
        />
      </PanelSection>

      <PanelSection title={strings.sectionOverlay}>
        <PanelSectionRow>
          <ToggleField
            label={strings.guides}
            description={strings.guidesHint}
            checked={config.guides}
            onChange={(guides: boolean) => setConfig({ guides })}
          />
        </PanelSectionRow>
        {config.guides && EDGES.map(edge => {
          const value = config.guideInsets[edge];
          const surface = status?.screen?.surface;
          const distance = surface?.[0] && surface?.[1]
            ? `${Math.round(value * Math.min(surface[0], surface[1]) / 1080)} px`
            : `${(value * 100 / 1080).toFixed(2)}%`;
          return (
            <PanelSectionRow key={edge}>
              <SliderField label={`${strings.guideInsets[edge]} · ${distance}`}
                min={0} max={32} step={1} value={value}
                onChange={(next: number) => setConfig({
                  guideInsets: { ...getConfig().guideInsets, [edge]: next },
                })} />
            </PanelSectionRow>
          );
        })}
        <PanelSectionRow>
          <ToggleField
            label={strings.autostart}
            description={strings.autostartHint}
            checked={Boolean(status?.enabled)}
            onChange={(enabled: boolean) => void toggleAutostart(enabled)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <div style={hintStyle}>
            {strings.status}: {statusText}
            {status?.screen?.output?.width ? (
              <>
                <br />
                {strings.screenLabel}: {status.screen.output.width}×{status.screen.output.height}
                {status.screen.output.refresh
                  ? ` @${Math.round(status.screen.output.refresh / 1000)}Hz`
                  : ""}
                {` (${strings.transform} ${status.screen.output.transform ?? 0}, ${strings.scale} ${status.screen.output.scale ?? 1})`}
                {status.screen.socket ? ` · ${status.screen.socket}` : ""}
              </>
            ) : null}
            <br />
            {strings.hint}
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => void restart()}>
            {strings.restart}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={reset}>
            {strings.reset}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <DropdownItem
            label={strings.language}
            rgOptions={[{ data: "zh", label: "中文" }, { data: "en", label: "English" }]}
            selectedOption={language}
            onChange={({ data }) => {
              if (data === "zh" || data === "en") setConfig({ language: data });
            }}
          />
        </PanelSectionRow>
      </PanelSection>
    </>
  );
}
