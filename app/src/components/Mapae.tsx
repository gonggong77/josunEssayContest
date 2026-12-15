// 마패: 점수(0~3)를 동·은·금·옥 마패로 보여 준다(말 1~4마리, 옛 마패처럼 세로로 겹쳐 오른쪽으로 달림). 옥패만 빛줄기·별이 반짝인다.
import { useId, useSyncExternalStore } from 'react';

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

// 말 한 마리: 오른쪽을 보고 달리는 말, 0~40 × 0~28 상자 안에 그림. 갈기·꼬리 결과 눈은 따로.
const HORSE = 'M10 11 C15 10 20 10.5 23.5 10 C25 8 26.5 4.5 28.5 2 L29 -0.5 L30.6 1.4 C33 2.4 36.5 5 39.4 8.6 C40.2 9.8 39.2 11 37.8 10.6 C35.6 10.2 33.6 9.8 32 10.6 C30.6 12 30.4 14.4 30.2 16.2 L33.6 18.6 L37.4 21.2 L39.8 21.8 L40.2 23.2 L37.4 23 L33 20.8 L29.4 19.4 L30 23 L29.2 27 L27.6 27.4 L27.8 26.2 L28.2 23 L26.6 20 C22 21 17 21 13.6 19.6 L9.8 22.6 L5 26.2 L2.8 27.6 L2 26.4 L4 25.2 L8 21.2 C7.4 18.8 7.2 16 8 13.6 C5.2 14 2.4 15.6 0 18.6 C0.8 15.6 2.8 12.6 5.6 11.6 C7 11 8.4 11 10 11Z';
const MANE = 'M24.2 9.4 C25.8 7.2 27.2 4.6 28.6 2.4 M7.6 13 C5 14 2.8 15.6 1.2 17.4';

// 패 동그라미(viewBox 0 0 44 48 기준)와 말 무리 배치
const CX = 22, CY = 27, R = 19;
const HS = 0.55, DX = 0.9, DY = 3.4;

/** i번째 말(0이 맨 앞) 위치. 말 무리 전체가 동그라미 가운데 오게 맞춘다. */
function horseAt(i: number, n: number) {
  const w = 40 * HS + DX * (n - 1), h = 28 * HS + DY * (n - 1);
  const x0 = CX - w / 2, y0 = CY + h / 2 - 28 * HS;
  return `translate(${(x0 + DX * i).toFixed(2)} ${(y0 - DY * i).toFixed(2)}) scale(${HS})`;
}

/** 네 꼭지 별: 가운데 (x,y), 꼭지까지 거리 r */
function star(x: number, y: number, r: number) {
  const k = r * 0.28;
  return `M${x} ${y - r} L${x + k} ${y - k} L${x + r} ${y} L${x + k} ${y + k} L${x} ${y + r} L${x - k} ${y + k} L${x - r} ${y} L${x - k} ${y - k}Z`;
}
const STARS: [number, number, number, string][] = [[9, 13, 2.6, '0s'], [37, 17, 2.0, '0.6s'], [34, 41, 2.3, '1.2s']];

/** 사용자가 움직임 줄이기를 켰는지(바뀌면 다시 그림) */
const RM = '(prefers-reduced-motion: reduce)';
function subscribeRM(cb: () => void) {
  if (typeof matchMedia !== 'function') return () => {};
  const m = matchMedia(RM);
  m.addEventListener('change', cb);
  return () => m.removeEventListener('change', cb);
}
const getRM = () => typeof matchMedia === 'function' && matchMedia(RM).matches;
function useReducedMotion() {
  return useSyncExternalStore(subscribeRM, getRM, () => false);
}

export function Mapae({ score, tier, size = 20, title }: { score?: number; tier?: Tier; size?: number; title?: string }) {
  const t = tier ?? tierOf(score ?? 0);
  const c = TIER_COLOR[t];
  const n = tierIndex(t) + 1;
  const jade = t === '옥';
  // 옥패가 한 화면에 여러 개 나와도 id가 겹치지 않게
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '');
  const reduce = useReducedMotion();
  const fillId = `mp-fill-${uid}`, shineId = `mp-shine-${uid}`, clipId = `mp-clip-${uid}`;
  const base = jade ? `url(#${fillId})` : c.base;
  return (
    <svg width={size} height={size} viewBox="0 0 44 48" role="img" aria-label={title ?? `${t}패`} style={{ flex: 'none', verticalAlign: 'middle' }}>
      <title>{title ?? `${t}패`}</title>
      {jade && (
        <defs>
          <radialGradient id={fillId} cx="35%" cy="30%" r="75%">
            <stop offset="0" stopColor="#d9f2e4" />
            <stop offset=".45" stopColor={c.base} />
            <stop offset="1" stopColor="#5f9e80" />
          </radialGradient>
          <linearGradient id={shineId} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#fff" stopOpacity="0" />
            <stop offset=".5" stopColor="#fff" stopOpacity=".75" />
            <stop offset="1" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
          <clipPath id={clipId}><circle cx={CX} cy={CY} r={R} /></clipPath>
        </defs>
      )}
      <rect x="20.5" y="2" width="3" height="7" rx=".8" fill={base} stroke={jade ? c.ring : undefined} strokeWidth={jade ? 0.6 : undefined} />
      <circle cx={CX} cy={CY} r={R} fill={base} stroke={c.ring} strokeWidth="1.6" />
      <circle cx={CX} cy={CY} r="16" fill="none" stroke="#fff" strokeOpacity=".7" />
      {/* 뒤(위) 말부터 그려서 앞(아래) 말이 위에 오게 */}
      {Array.from({ length: n }, (_, k) => n - 1 - k).map(i => (
        <g key={i} transform={horseAt(i, n)}>
          <path d={HORSE} fill="#fffaf2" stroke={c.label} strokeWidth="1.1" strokeLinejoin="round" />
          <path d={MANE} fill="none" stroke={c.label} strokeWidth=".7" strokeLinecap="round" opacity=".55" />
          <circle cx="34" cy="5.8" r=".8" fill={c.label} />
        </g>
      ))}
      {jade && !reduce && (
        <>
          <g clipPath={`url(#${clipId})`}>
            <rect x="-30" y="0" width="16" height="54" fill={`url(#${shineId})`} transform="skewX(-20)">
              <animate attributeName="x" values="-30;70;70" keyTimes="0;.55;1" dur="2.6s" repeatCount="indefinite" />
            </rect>
          </g>
          {STARS.map(([x, y, r, begin]) => (
            <path key={begin} d={star(x, y, r)} fill="#fff" opacity="0">
              <animate attributeName="opacity" values="0;1;0" dur="1.8s" begin={begin} repeatCount="indefinite" />
            </path>
          ))}
        </>
      )}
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
