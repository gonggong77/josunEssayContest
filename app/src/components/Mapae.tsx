// 마패: 점수(0~3)를 동·은·금·옥 마패로 보여 준다(말 1~4마리). Figma '마패' 컴포넌트와 같은 그림.
export type Tier = '동' | '은' | '금' | '옥';

const TIERS: Tier[] = ['동', '은', '금', '옥'];
export const TIER_COLOR: Record<Tier, { base: string; ring: string; label: string }> = {
  동: { base: '#B06A40', ring: '#7E4524', label: '#8A4B28' },
  은: { base: '#C9CCD1', ring: '#7C818A', label: '#6B7079' },
  금: { base: '#E2B43F', ring: '#A9791E', label: '#A87414' },
  옥: { base: '#7DB596', ring: '#3F7A59', label: '#3F7A59' },
};

/** 평균 점수 → 마패. 반올림하되 딱 .5는 아래로(0.5→동, 1.5→은, 2.5→금). */
export function tierOf(score: number): Tier {
  return score <= 0.5 ? '동' : score <= 1.5 ? '은' : score <= 2.5 ? '금' : '옥';
}
export const tierIndex = (t: Tier) => TIERS.indexOf(t);

const HORSE = 'M28.65 75.25C28.65 73.9 30 73.45 31.8 73.45H36.75C37.65 72.1 38.55 70.975 39.9 70.525L40.8 70.3L41.25 71.425L42.8251 72.325L43.275 73.675L41.925 74.125L40.8 73.675C40.125 74.575 39.675 75.475 39.675 76.375V82H38.775L38.46 77.95H37.875V82H36.975L36.75 77.725H31.8L31.35 82H30.45V78.175L30 82H29.1C28.875 80.2 28.65 78.85 28.65 77.05V75.25ZM28.65 74.8C27.3 75.25 26.625 77.05 26.175 79.3H27.075C27.525 77.95 27.975 76.825 28.65 76.375V74.8Z';

export function Mapae({ score, tier, size = 20, title }: { score?: number; tier?: Tier; size?: number; title?: string }) {
  const t = tier ?? tierOf(score ?? 0);
  const c = TIER_COLOR[t];
  const n = tierIndex(t) + 1;
  return (
    <svg width={size} height={size} viewBox="0 0 120 120" role="img" aria-label={title ?? `${t}패`} style={{ flex: 'none', verticalAlign: 'middle' }}>
      <title>{title ?? `${t}패`}</title>
      <rect x="56" y="0" width="8" height="14" rx="2" fill={c.ring} />
      <circle cx="60" cy="65" r="51" fill={c.base} stroke={c.ring} strokeWidth="6" />
      <circle cx="60" cy="65" r="41" fill="none" stroke="#fff" strokeOpacity=".7" strokeWidth="2" />
      <path d="M30 83H90" stroke="#fff" strokeOpacity=".85" strokeWidth="2.5" strokeLinecap="round" />
      {Array.from({ length: n }, (_, i) => <path key={i} d={HORSE} fill="#fff" transform={`translate(${17 * i + (4 - n) * 8.5} 0)`} />)}
    </svg>
  );
}

/** 마패 + "옥패" 이름 */
export function MapaeLabel({ score, size = 40, fontSize = 18 }: { score: number; size?: number; fontSize?: number }) {
  const t = tierOf(score);
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flex: 'none' }}>
      <Mapae tier={t} size={size} />
      <b className="serif" style={{ color: TIER_COLOR[t].label, fontSize }}>{t}패</b>
    </span>
  );
}
