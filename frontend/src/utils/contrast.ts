/**
 * WCAG 2.2 AA contrast ratio computation and Slate & Terracotta token pair verification.
 */

export const PALETTE_TOKENS = {
  chalk: "#F2EFEA",
  chalkDeep: "#E8E3DB",
  surface: "#FFFFFF",
  slate: "#2E3440",
  slateSoft: "#4B5566",
  terracotta: "#B9572F",
  terracottaHover: "#9E4825",
  terracottaTint: "#FBE9E1",
  onTerracotta: "#FFFFFF",
  stone: "#A9A39A",
  success: "#4F7A5A",
  warning: "#8A5A12",
  priority: "#9B1C31",
} as const;

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace("#", "");
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  return [r, g, b];
}

function relativeLuminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastRatio(fgHex: string, bgHex: string): number {
  const l1 = relativeLuminance(fgHex);
  const l2 = relativeLuminance(bgHex);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return Number(((lighter + 0.05) / (darker + 0.05)).toFixed(2));
}

export interface TokenPairSpec {
  name: string;
  fg: string;
  bg: string;
  minRatio: number;
}

export const USED_TEXT_TOKEN_PAIRS: TokenPairSpec[] = [
  { name: "slate on chalk", fg: PALETTE_TOKENS.slate, bg: PALETTE_TOKENS.chalk, minRatio: 4.5 },
  { name: "slate on surface", fg: PALETTE_TOKENS.slate, bg: PALETTE_TOKENS.surface, minRatio: 4.5 },
  { name: "slateSoft on chalk", fg: PALETTE_TOKENS.slateSoft, bg: PALETTE_TOKENS.chalk, minRatio: 4.5 },
  { name: "slateSoft on surface", fg: PALETTE_TOKENS.slateSoft, bg: PALETTE_TOKENS.surface, minRatio: 4.5 },
  { name: "white on terracotta button", fg: PALETTE_TOKENS.onTerracotta, bg: PALETTE_TOKENS.terracotta, minRatio: 4.5 },
  { name: "white on terracottaHover", fg: PALETTE_TOKENS.onTerracotta, bg: PALETTE_TOKENS.terracottaHover, minRatio: 4.5 },
  { name: "terracotta on surface", fg: PALETTE_TOKENS.terracotta, bg: PALETTE_TOKENS.surface, minRatio: 4.5 },
  { name: "terracotta large text on chalk (>=3:1)", fg: PALETTE_TOKENS.terracotta, bg: PALETTE_TOKENS.chalk, minRatio: 3.0 },
  { name: "white on success sage", fg: "#FFFFFF", bg: PALETTE_TOKENS.success, minRatio: 4.5 },
  { name: "warning ochre on chalk", fg: PALETTE_TOKENS.warning, bg: PALETTE_TOKENS.chalk, minRatio: 4.5 },
  { name: "white on priority crimson", fg: "#FFFFFF", bg: PALETTE_TOKENS.priority, minRatio: 4.5 },
];
