import type { Language } from "./mask";

export interface Strings {
  title: string;
  language: string;
  transform: string;
  scale: string;
  individual: string;
  zero: string;
  edges: Record<"top" | "bottom" | "left" | "right", string>;
  tilt: string;
  angle: string;
  tiltHint: string;
  sectionEdges: string;
  sectionCorners: string;
  sectionOverlay: string;
  enabled: string;
  adaptive: string;
  adaptiveHint: string;
  top: string;
  right: string;
  bottom: string;
  left: string;
  topLeftCorner: string;
  topRightCorner: string;
  bottomLeftCorner: string;
  bottomRightCorner: string;
  reset: string;
  resetTitle: string;
  resetBody: string;
  hint: string;
  stepHint: string;
  autostart: string;
  autostartHint: string;
  status: string;
  screenLabel: string;
  statusRunning: string;
  statusStopped: string;
  statusMissing: string;
  restart: string;
  guides: string;
  guidesHint: string;
  guideInsets: Record<"top" | "bottom" | "left" | "right", string>;
}

const ZH: Strings = {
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

const EN: Strings = {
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

function isChinese(): boolean {
  const languages = [navigator.language, ...(navigator.languages ?? [])];
  return languages.some((language) => (language ?? "").toLowerCase().startsWith("zh"));
}

export function resolveLanguage(preference: Language | null): Language {
  return preference ?? (isChinese() ? "zh" : "en");
}

export function getStrings(language: Language): Strings {
  return language === "zh" ? ZH : EN;
}
