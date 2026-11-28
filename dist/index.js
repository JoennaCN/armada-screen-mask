const manifest = {"name":"屏幕遮罩"};
const API_VERSION = 2;
const internalAPIConnection = window.__DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit;
if (!internalAPIConnection) {
    throw new Error('[@decky/api]: Failed to connect to the loader as as the loader API was not initialized. This is likely a bug in Decky Loader.');
}
let api;
try {
    api = internalAPIConnection.connect(API_VERSION, manifest.name);
}
catch {
    api = internalAPIConnection.connect(1, manifest.name);
    console.warn(`[@decky/api] Requested API version ${API_VERSION} but the running loader only supports version 1. Some features may not work.`);
}
if (api._version != API_VERSION) {
    console.warn(`[@decky/api] Requested API version ${API_VERSION} but the running loader only supports version ${api._version}. Some features may not work.`);
}
const callable = api.callable;
const definePlugin = (fn) => {
    return (...args) => {
        return fn(...args);
    };
};

/**
 * Mask configuration shared by the panel and the native overlay daemon.
 *
 * Geometry rules (implemented by overlay/overlay.py):
 *  - four independent edge widths, in CSS pixels of the compositor;
 *  - every corner has its own radius, so a corner is rounded exactly when its
 *    own value is non-zero and no other corner changes;
 *  - the mask is the exterior of the inset rounded rectangle, so a corner arc
 *    is always a true circle tangent to both adjacent mask edges and can never
 *    be flattened by the edge bars.
 */
const EDGES = ["top", "right", "bottom", "left"];
const TILT_LIMIT = 2000; // thousandths of one degree
const EDGE_MAX = 240;
const RADIUS_MAX = 240;
const STEP = 1;
const BIG_STEP = 5;
const DEFAULT_CONFIG = {
    language: null,
    tiltMilliDegrees: 0,
    individualTilt: false,
    edgeTilts: null,
    enabled: true,
    adaptive: true,
    referenceWidth: 0,
    referenceHeight: 0,
    guides: false,
    guideInsets: { top: 8, right: 8, bottom: 8, left: 8 },
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    radiusTopLeft: 0,
    radiusTopRight: 0,
    radiusBottomLeft: 0,
    radiusBottomRight: 0,
};
function clampNumber(value, min, max) {
    if (!Number.isFinite(value)) {
        return min;
    }
    return Math.min(max, Math.max(min, value));
}
function snapNumber(value, max) {
    return Math.round(clampNumber(value, 0, max));
}
function readSize(value, max, fallback) {
    const parsed = typeof value === "number" ? value : Number(value);
    if (!Number.isFinite(parsed)) {
        return fallback;
    }
    return snapNumber(parsed, max);
}
function angle(value) {
    return typeof value === "number" && Number.isFinite(value)
        ? Math.round(clampNumber(value, -TILT_LIMIT, TILT_LIMIT)) : 0;
}
function edgeValues(config) {
    const v = config.tiltMilliDegrees;
    return config.edgeTilts ?? { top: v, right: v, bottom: v, left: v };
}
/** Keep stored/remote settings inside the supported range. */
function normalizeConfig(input) {
    const source = (input ?? {});
    // Older builds had one radius for the top pair and one for the bottom pair.
    const legacyTop = source["topRadius"];
    const legacyBottom = source["bottomRadius"];
    const rawInsets = source.guideInsets;
    function inset(side) {
        const value = rawInsets?.[side];
        return typeof value === "number" && Number.isFinite(value)
            ? snapNumber(value, 32) : DEFAULT_CONFIG.guideInsets[side];
    }
    const edges = source.edgeTilts;
    return {
        language: source.language === "zh" || source.language === "en" ? source.language : null,
        individualTilt: source.individualTilt === true,
        tiltMilliDegrees: angle(source.tiltMilliDegrees),
        edgeTilts: edges && typeof edges === "object"
            ? { top: angle(edges.top), right: angle(edges.right), bottom: angle(edges.bottom), left: angle(edges.left) }
            : null,
        enabled: typeof source.enabled === "boolean" ? source.enabled : DEFAULT_CONFIG.enabled,
        adaptive: source.adaptive !== false,
        referenceWidth: readSize(source.referenceWidth, 16384, 0),
        referenceHeight: readSize(source.referenceHeight, 16384, 0),
        guides: source.guides === true,
        guideInsets: { top: inset("top"), right: inset("right"), bottom: inset("bottom"), left: inset("left") },
        top: readSize(source.top, EDGE_MAX, 0),
        right: readSize(source.right, EDGE_MAX, 0),
        bottom: readSize(source.bottom, EDGE_MAX, 0),
        left: readSize(source.left, EDGE_MAX, 0),
        radiusTopLeft: readSize(source.radiusTopLeft ?? legacyTop, RADIUS_MAX, 0),
        radiusTopRight: readSize(source.radiusTopRight ?? legacyTop, RADIUS_MAX, 0),
        radiusBottomLeft: readSize(source.radiusBottomLeft ?? legacyBottom, RADIUS_MAX, 0),
        radiusBottomRight: readSize(source.radiusBottomRight ?? legacyBottom, RADIUS_MAX, 0),
    };
}

const ZH = {
    title: "屏幕遮罩",
    language: "语言",
    transform: "变换",
    scale: "缩放",
    individual: "逐边调节",
    zero: "归零",
    edges: { top: "上边角度", bottom: "下边角度", left: "左边角度", right: "右边角度" },
    tilt: "旋转校正",
    angle: "遮罩角度",
    tiltHint: "正值顺时针，负值逆时针。开启对齐参考线后，沿机身边缘微调。",
    sectionEdges: "黑边遮罩",
    sectionCorners: "圆角",
    sectionOverlay: "全局叠加层",
    enabled: "启用遮罩",
    adaptive: "自适应屏幕尺寸",
    adaptiveHint: "记录校准时的可视画布；换分辨率、横竖屏或不同屏幕比例时自动按轴缩放边距，并保持圆角为正圆。",
    top: "上边距",
    right: "右边距",
    bottom: "下边距",
    left: "左边距",
    topLeftCorner: "左上圆角",
    topRightCorner: "右上圆角",
    bottomLeftCorner: "左下圆角",
    bottomRightCorner: "右下圆角",
    reset: "重置全部",
    resetTitle: "重置遮罩设置",
    resetBody: "旋转角度、四条边距和四个圆角都会恢复为 0，确定吗？",
    hint: "遮罩由独立的 Wayland 叠加层绘制，游戏模式（含游戏画面）、桌面模式都生效；只做视觉遮挡，不拦截触摸或手柄。四个角各自独立；圆弧按相邻边距偏移，单边也会形成圆头。",
    stepHint: "±1 微调，±5 快速调整",
    autostart: "开机自启动",
    autostartHint: "关闭后遮罩立即停止，开机也不再自动启动。",
    status: "叠加层状态",
    screenLabel: "屏幕",
    statusRunning: "运行中",
    statusStopped: "已停止",
    statusMissing: "未安装",
    restart: "重启叠加层",
    guideInsets: { top: "上参考线内移", right: "右参考线内移", bottom: "下参考线内移", left: "左参考线内移" },
    guides: "显示对齐参考线",
    guidesHint: "参考线可分别向内移动，0 表示贴边。距离按当前屏幕短边缩放，仅调整参考线。",
};
const EN = {
    title: "Screen Mask",
    language: "Language",
    transform: "transform",
    scale: "scale",
    individual: "Adjust edges separately",
    zero: "Reset",
    edges: { top: "Top angle", bottom: "Bottom angle", left: "Left angle", right: "Right angle" },
    tilt: "Tilt correction",
    angle: "Mask angle",
    tiltHint: "Positive angles turn clockwise. Enable alignment guides to match the opening to your bezel.",
    sectionEdges: "Bezel mask",
    sectionCorners: "Corners",
    sectionOverlay: "Global overlay",
    enabled: "Enable mask",
    adaptive: "Adapt to screen size",
    adaptiveHint: "Stores the calibrated surface size, scales edges per axis, and keeps corners circular across resolutions, orientations, and aspect ratios.",
    top: "Top edge",
    right: "Right edge",
    bottom: "Bottom edge",
    left: "Left edge",
    topLeftCorner: "Top-left corner",
    topRightCorner: "Top-right corner",
    bottomLeftCorner: "Bottom-left corner",
    bottomRightCorner: "Bottom-right corner",
    reset: "Reset all",
    resetTitle: "Reset mask settings",
    resetBody: "The tilt angle, all four edge widths and corner radii return to zero. Continue?",
    hint: "The mask is drawn by a native Wayland overlay, so it covers game mode (including games) and desktop mode. It is visual only and never eats input. Each corner is independent; the arc is offset by the margins, so a single masked edge still gets a rounded head.",
    stepHint: "±1 fine, ±5 fast",
    autostart: "Start on boot",
    autostartHint: "Turning this off stops the overlay now and at boot.",
    status: "Overlay status",
    screenLabel: "Screen",
    statusRunning: "Running",
    statusStopped: "Stopped",
    statusMissing: "Not installed",
    restart: "Restart overlay",
    guideInsets: { top: "Top guide inset", right: "Right guide inset", bottom: "Bottom guide inset", left: "Left guide inset" },
    guides: "Show alignment guides",
    guidesHint: "Move each guide inward to clear the bezel. Zero follows the mask edge. Distances scale with the short side and apply only to guides.",
};
function isChinese() {
    const languages = [navigator.language, ...(navigator.languages ?? [])];
    return languages.some((language) => (language ?? "").toLowerCase().startsWith("zh"));
}
function resolveLanguage(preference) {
    return preference ?? (isChinese() ? "zh" : "en");
}
function getStrings(language) {
    return language === "zh" ? ZH : EN;
}

const STORAGE_KEY = "armada-screen-mask.config.v1";
const SAVE_DEBOUNCE_MS = 400;
const listeners = new Set();
function readLocal() {
    try {
        const raw = window.localStorage.getItem(STORAGE_KEY);
        if (!raw) {
            return { ...DEFAULT_CONFIG };
        }
        return normalizeConfig(JSON.parse(raw));
    }
    catch {
        return { ...DEFAULT_CONFIG };
    }
}
let config = readLocal();
let saveTimer;
function getConfig() {
    return config;
}
function subscribe(listener) {
    listeners.add(listener);
    return () => {
        listeners.delete(listener);
    };
}
function emit() {
    for (const listener of listeners) {
        listener(config);
    }
}
function writeLocal() {
    try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(config));
    }
    catch {
        // CEF storage can be unavailable right after a cache reset; the backend copy still lands.
    }
}
function scheduleBackendSave() {
    if (saveTimer !== undefined) {
        window.clearTimeout(saveTimer);
    }
    saveTimer = window.setTimeout(() => {
        saveTimer = undefined;
        const save = callable("set_settings");
        const snapshot = config;
        void save(snapshot).then((stored) => {
            if (!stored || typeof stored !== "object") {
                return;
            }
            const anchored = normalizeConfig(stored);
            // Only accept the backend's calibration anchor. Keep any slider changes
            // made while this save was in flight.
            if (config.adaptive &&
                config.referenceWidth === 0 &&
                config.referenceHeight === 0 &&
                anchored.referenceWidth > 0 &&
                anchored.referenceHeight > 0) {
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
function setConfig(patch) {
    config = normalizeConfig({ ...config, ...patch });
    writeLocal();
    emit();
    scheduleBackendSave();
}
function resetConfig() {
    setConfig({ ...DEFAULT_CONFIG, language: config.language });
}
/** Pull the backend copy once at startup; it wins over the local cache. */
async function hydrate() {
    try {
        const load = callable("get_settings");
        const stored = await load();
        if (stored && typeof stored === "object" && Object.keys(stored).length > 0) {
            config = normalizeConfig(stored);
            writeLocal();
            emit();
        }
    }
    catch {
        // No backend (or an older plugin build); the local cache keeps working.
    }
}

const MINUS = "\u2212";
const STATUS_POLL_MS = 4000;
const buttonsRow = {
    display: "flex",
    gap: "6px",
    marginTop: "-4px",
};
const hintStyle = {
    fontSize: "12px",
    lineHeight: 1.5,
    opacity: 0.72,
    paddingBottom: "4px",
};
function StepButton({ label, onPress }) {
    const [focused, setFocused] = SP_REACT.useState(false);
    return (SP_JSX.jsx(DFL.Focusable, { onActivate: onPress, onFocus: () => setFocused(true), onBlur: () => setFocused(false), style: {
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
        }, children: label }));
}
/** Slider plus -5 / -1 / +1 / +5 buttons for one value. */
function SizeControl({ label, value, max, onChange }) {
    const apply = (next) => onChange(snapNumber(next, max));
    return (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.SliderField, { label: label, value: value, min: 0, max: max, step: STEP, showValue: true, onChange: apply }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { style: buttonsRow, children: [SP_JSX.jsx(StepButton, { label: `${MINUS}${BIG_STEP}`, onPress: () => apply(value - BIG_STEP) }), SP_JSX.jsx(StepButton, { label: `${MINUS}${STEP}`, onPress: () => apply(value - STEP) }), SP_JSX.jsx(StepButton, { label: `+${STEP}`, onPress: () => apply(value + STEP) }), SP_JSX.jsx(StepButton, { label: `+${BIG_STEP}`, onPress: () => apply(value + BIG_STEP) })] }) })] }));
}
function TiltControl({ edge, value, strings }) {
    const label = edge ? strings.edges[edge] : strings.angle;
    const readValue = () => edge ? edgeValues(getConfig())[edge] : getConfig().tiltMilliDegrees;
    const apply = (next) => {
        if (edge)
            setConfig({ edgeTilts: { ...edgeValues(getConfig()), [edge]: next } });
        else
            setConfig({ tiltMilliDegrees: next });
    };
    return (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.SliderField, { label: `${label}  ${(value / 1000).toFixed(3)}°`, min: -TILT_LIMIT, max: TILT_LIMIT, step: 1, value: value, onChange: apply }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { style: buttonsRow, children: [-10, -1, 1, 10].map(delta => (SP_JSX.jsx(StepButton, { label: `${delta < 0 ? MINUS : "+"}${Math.abs(delta) / 1000}°`, onPress: () => apply(readValue() + delta) }, delta))) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs(DFL.ButtonItem, { layout: "below", onClick: () => apply(0), children: [strings.zero, " \u00B7 ", label] }) })] }));
}
function useOverlayStatus() {
    const [status, setStatus] = SP_REACT.useState(null);
    const refresh = async () => {
        try {
            const value = await callable("get_overlay_status")();
            setStatus(value);
        }
        catch {
            setStatus(null);
        }
    };
    SP_REACT.useEffect(() => {
        void refresh();
        const timer = window.setInterval(() => void refresh(), STATUS_POLL_MS);
        return () => window.clearInterval(timer);
    }, []);
    return { status, refresh };
}
function Panel() {
    const config = SP_REACT.useSyncExternalStore(subscribe, getConfig);
    const language = resolveLanguage(config.language);
    const strings = getStrings(language);
    const { status, refresh } = useOverlayStatus();
    const toggleAutostart = async (enabled) => {
        const setAutostart = callable("set_overlay_autostart");
        try {
            const result = await setAutostart(enabled);
            if (result?.status) {
                // Refresh from the backend so the poll does not flicker back.
                void refresh();
            }
        }
        finally {
            void refresh();
        }
    };
    const restart = async () => {
        const run = callable("restart_overlay");
        try {
            await run();
        }
        finally {
            void refresh();
        }
    };
    const reset = () => {
        DFL.showModal(SP_JSX.jsx(DFL.ConfirmModal, { strTitle: strings.resetTitle, strDescription: strings.resetBody, strOKButtonText: strings.reset, onOK: () => resetConfig() }));
    };
    const statusText = !status
        ? strings.statusMissing
        : !status.installed
            ? strings.statusMissing
            : status.active
                ? strings.statusRunning
                : strings.statusStopped;
    return (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsxs(DFL.PanelSection, { title: strings.sectionEdges, children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: strings.enabled, checked: config.enabled, onChange: (enabled) => setConfig({ enabled }) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: strings.adaptive, description: strings.adaptiveHint, checked: config.adaptive, onChange: (adaptive) => setConfig({
                                adaptive,
                                referenceWidth: adaptive ? 0 : config.referenceWidth,
                                referenceHeight: adaptive ? 0 : config.referenceHeight,
                            }) }) }), SP_JSX.jsx(SizeControl, { label: strings.top, value: config.top, max: EDGE_MAX, onChange: (top) => setConfig({ top }) }), SP_JSX.jsx(SizeControl, { label: strings.bottom, value: config.bottom, max: EDGE_MAX, onChange: (bottom) => setConfig({ bottom }) }), SP_JSX.jsx(SizeControl, { label: strings.left, value: config.left, max: EDGE_MAX, onChange: (left) => setConfig({ left }) }), SP_JSX.jsx(SizeControl, { label: strings.right, value: config.right, max: EDGE_MAX, onChange: (right) => setConfig({ right }) })] }), SP_JSX.jsxs(DFL.PanelSection, { title: strings.tilt, children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: strings.individual, checked: config.individualTilt, onChange: (individualTilt) => {
                                const current = getConfig();
                                setConfig({ individualTilt, edgeTilts: current.edgeTilts ?? edgeValues(current) });
                            } }) }), config.individualTilt
                        ? EDGES.map(edge => SP_JSX.jsx(TiltControl, { strings: strings, edge: edge, value: edgeValues(config)[edge] }, edge))
                        : SP_JSX.jsx(TiltControl, { strings: strings, value: config.tiltMilliDegrees }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx("div", { style: hintStyle, children: strings.tiltHint }) })] }), SP_JSX.jsxs(DFL.PanelSection, { title: strings.sectionCorners, children: [SP_JSX.jsx(SizeControl, { label: strings.topLeftCorner, value: config.radiusTopLeft, max: RADIUS_MAX, onChange: (radiusTopLeft) => setConfig({ radiusTopLeft }) }), SP_JSX.jsx(SizeControl, { label: strings.bottomLeftCorner, value: config.radiusBottomLeft, max: RADIUS_MAX, onChange: (radiusBottomLeft) => setConfig({ radiusBottomLeft }) }), SP_JSX.jsx(SizeControl, { label: strings.topRightCorner, value: config.radiusTopRight, max: RADIUS_MAX, onChange: (radiusTopRight) => setConfig({ radiusTopRight }) }), SP_JSX.jsx(SizeControl, { label: strings.bottomRightCorner, value: config.radiusBottomRight, max: RADIUS_MAX, onChange: (radiusBottomRight) => setConfig({ radiusBottomRight }) })] }), SP_JSX.jsxs(DFL.PanelSection, { title: strings.sectionOverlay, children: [SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: strings.guides, description: strings.guidesHint, checked: config.guides, onChange: (guides) => setConfig({ guides }) }) }), config.guides && EDGES.map(edge => {
                        const value = config.guideInsets[edge];
                        const surface = status?.screen?.surface;
                        const distance = surface?.[0] && surface?.[1]
                            ? `${Math.round(value * Math.min(surface[0], surface[1]) / 1080)} px`
                            : `${(value * 100 / 1080).toFixed(2)}%`;
                        return (SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.SliderField, { label: `${strings.guideInsets[edge]} · ${distance}`, min: 0, max: 32, step: 1, value: value, onChange: (next) => setConfig({
                                    guideInsets: { ...getConfig().guideInsets, [edge]: next },
                                }) }) }, edge));
                    }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ToggleField, { label: strings.autostart, description: strings.autostartHint, checked: Boolean(status?.enabled), onChange: (enabled) => void toggleAutostart(enabled) }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsxs("div", { style: hintStyle, children: [strings.status, ": ", statusText, status?.screen?.output?.width ? (SP_JSX.jsxs(SP_JSX.Fragment, { children: [SP_JSX.jsx("br", {}), strings.screenLabel, ": ", status.screen.output.width, "\u00D7", status.screen.output.height, status.screen.output.refresh
                                            ? ` @${Math.round(status.screen.output.refresh / 1000)}Hz`
                                            : "", ` (${strings.transform} ${status.screen.output.transform ?? 0}, ${strings.scale} ${status.screen.output.scale ?? 1})`, status.screen.socket ? ` · ${status.screen.socket}` : ""] })) : null, SP_JSX.jsx("br", {}), strings.hint] }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ButtonItem, { layout: "below", onClick: () => void restart(), children: strings.restart }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.ButtonItem, { layout: "below", onClick: reset, children: strings.reset }) }), SP_JSX.jsx(DFL.PanelSectionRow, { children: SP_JSX.jsx(DFL.DropdownItem, { label: strings.language, rgOptions: [{ data: "zh", label: "中文" }, { data: "en", label: "English" }], selectedOption: language, onChange: ({ data }) => {
                                if (data === "zh" || data === "en")
                                    setConfig({ language: data });
                            } }) })] })] }));
}

// The mask is drawn by the native layer-shell daemon (overlay/overlay.py), not
// by this bundle: Decky's JS runs inside Steam's 1x1 SharedJSContext and cannot
// paint over the game or the desktop.
void hydrate();
function PanelTitle() {
    const config = SP_REACT.useSyncExternalStore(subscribe, getConfig);
    return SP_JSX.jsx("div", { children: getStrings(resolveLanguage(config.language)).title });
}
function ScreenMaskIcon() {
    return (SP_JSX.jsxs("svg", { width: "24", height: "24", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "1.7", children: [SP_JSX.jsx("rect", { x: "2.5", y: "4.5", width: "19", height: "15", rx: "2.5" }), SP_JSX.jsx("path", { d: "M6 9.6V8.6a1 1 0 0 1 1-1h1M17 7.6h1a1 1 0 0 1 1 1v1M19 14.4v1a1 1 0 0 1-1 1h-1M7 16.4H6a1 1 0 0 1-1-1v-1" })] }));
}
var index = definePlugin(() => ({
    name: "屏幕遮罩",
    titleView: SP_JSX.jsx(PanelTitle, {}),
    content: SP_JSX.jsx(Panel, {}),
    icon: SP_JSX.jsx(ScreenMaskIcon, {}),
    onDismount() {
        // The overlay is a system service; closing the QAM must not change it.
    },
}));

export { index as default };
//# sourceMappingURL=index.js.map
