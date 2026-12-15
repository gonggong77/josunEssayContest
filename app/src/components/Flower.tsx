// 화원(어사화): 복두(모자) 위로 왼쪽부터 표현(빨강)·구성(파랑)·내용(노랑) 세 꽃줄기.
// 영역 평균이 높을수록 줄기가 길고 꽃이 많다. 모양·색·좌표는 Figma '화원 (어사화 · 빨파노 3줄)'(900×740)을 따른다.
type Pt = [number, number];
type Bez = [Pt, Pt, Pt, Pt];

const COLORS = {
  표현: { fill: '#db5447', line: '#672e26' },
  구성: { fill: '#5980c7', line: '#3a3d53' },
  내용: { fill: '#f5c24d', line: '#705428' },
} as const;

// 모자 쪽(시작)에서 줄기 끝까지의 3차 베지어
const STEMS: { k: keyof typeof COLORS; c: Bez }[] = [
  { k: '표현', c: [[408, 595], [300, 360], [140, 30], [50, 390]] },
  { k: '구성', c: [[450, 595], [450, 200], [470, -40], [555, 130]] },
  { k: '내용', c: [[492, 595], [600, 360], [760, 30], [850, 390]] },
];

const lerp = (a: Pt, b: Pt, t: number): Pt => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
/** 곡선의 0~t 부분만 잘라 낸 베지어(드 카스텔조) */
function head([p0, p1, p2, p3]: Bez, t: number): Bez {
  const a = lerp(p0, p1, t), b = lerp(p1, p2, t), c = lerp(p2, p3, t);
  const d = lerp(a, b, t), e = lerp(b, c, t);
  return [p0, a, d, lerp(d, e, t)];
}
const at = (c: Bez, t: number): Pt => head(c, t)[3];
/** 곡선 위를 길이로 고르게 나눈 점들: 시작에서 from(0~1) 지점부터 끝까지 n개 */
function spread(c: Bez, n: number, from: number): Pt[] {
  const N = 120, pts = Array.from({ length: N + 1 }, (_, i) => at(c, i / N));
  const acc = [0];
  for (let i = 1; i <= N; i++) acc.push(acc[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const total = acc[N];
  return Array.from({ length: n }, (_, i) => {
    const L = total * (n === 1 ? 1 : from + (1 - from) * (i / (n - 1)));
    let j = 1; while (j < N && acc[j] < L) j++;
    const f = (L - acc[j - 1]) / (acc[j] - acc[j - 1] || 1);
    return lerp(pts[j - 1], pts[j], f);
  });
}
const pathOf = ([p0, p1, p2, p3]: Bez) => `M${p0} C${p1} ${p2} ${p3}`;

// 꽃 한 송이(Figma '어사화 꽃' 120×120 기준)
const PETALS: Pt[] = [[60, 33], [86, 52], [76, 82], [44, 82], [34, 52]];
const SHINES: Pt[] = [[55, 20.5], [86, 43.5], [74, 80.5], [36, 80.5], [24, 43.5]];
function Blossom({ x, y, size, k, delay }: { x: number; y: number; size: number; k: keyof typeof COLORS; delay: number }) {
  const { fill, line } = COLORS[k];
  const s = size / 120;
  return (
    // 바깥 g는 자리(SVG transform), 안쪽 g는 피어나는 움직임(CSS transform) — 둘을 한 g에 두면 CSS가 자리를 덮어쓴다
    <g transform={`translate(${x - size / 2} ${y - size / 2}) scale(${s})`}><g className="fl-bloom" style={{ animationDelay: `${delay}s` }}>
      {PETALS.map(([cx, cy], i) => <circle key={`o${i}`} cx={cx} cy={cy} r={23} fill={fill} stroke={line} strokeWidth={4} />)}
      {PETALS.map(([cx, cy], i) => <circle key={`i${i}`} cx={cx} cy={cy} r={19} fill={fill} />)}
      {SHINES.map(([cx, cy], i) => <ellipse key={`s${i}`} cx={cx} cy={cy} rx={4} ry={2.6} fill="#fff" />)}
      <circle cx={60} cy={60} r={12} fill="#fff3cf" stroke={line} strokeWidth={4} />
      <circle cx={60.5} cy={60.5} r={3.5} fill={line} />
    </g></g>
  );
}

const HAT = { fill: '#3f3936', line: '#313233' };

/** fit: 감싼 칸의 크기에 맞춰 줄어든다(비율 유지, 가운데). 없으면 폭 100%(최대 340px). */
export default function Flower({ areas, fit }: { areas: { 표현: number; 구성: number; 내용: number }; fit?: boolean }) {
  return (
    <svg viewBox="0 0 900 740" style={fit ? { position: 'absolute', inset: 0, width: '100%', height: '100%' } : { width: '100%', maxWidth: 340, display: 'block', margin: '0 auto' }} role="img" aria-label="화원: 어사화를 꽂은 복두">
      {STEMS.map(({ k, c }, si) => {
        const avg = Math.max(0, Math.min(3, areas[k]));
        const len = 0.35 + 0.65 * (avg / 3); // 줄기 길이(곡선의 몇 %까지)
        const n = Math.max(1, Math.round(1 + avg * 3)); // 꽃 수 1~10
        const stem = head(c, len);
        return (
          <g key={k}>
            {/* 줄기가 모자에서 뻗어 나가고(그리기), 그 길을 따라 꽃이 차례로 핀다 */}
            <path className="fl-stem" pathLength={1} style={{ animationDelay: `${0.15 + si * 0.12}s` }} d={pathOf(stem)} fill="none" stroke="#3a2a10" strokeWidth={12} strokeLinecap="round" />
            <path className="fl-stem" pathLength={1} style={{ animationDelay: `${0.15 + si * 0.12}s` }} d={pathOf(stem)} fill="none" stroke="#c9a24e" strokeWidth={6} strokeLinecap="round" />
            {spread(stem, n, 0.22).map(([x, y], i) => ( // 모자 위쪽부터 줄기 끝까지 고르게
              <Blossom key={i} x={x + (i % 2 ? 6 : -6)} y={y} size={84 - (14 * i) / Math.max(1, n - 1)} k={k} delay={0.35 + si * 0.12 + (0.55 * i) / Math.max(1, n - 1)} />
            ))}
          </g>
        );
      })}
      {/* 복두(모자 정면): 양 날개 → 윗부분 → 몸통 순서로 겹친다 */}
      <g fill={HAT.fill} stroke={HAT.line} strokeWidth={7}>
        <path transform="translate(291 640)" d="M80.6 9.79 C48.6 -0.21 23.6 -4.21 6.6 5.79 C-6.4 15.79 0.6 41.79 20.6 45.79 C43.6 49.79 63.6 49.79 80.6 47.79 Z" />
        <path transform="translate(528 640)" d="M0 9.79 C32 -0.21 57 -4.21 74 5.79 C87 15.79 80 41.79 60 45.79 C37 49.79 17 49.79 0 47.79 Z" />
        <path transform="translate(398 560)" d="M0 52 L0 26 C0 8.67 8.67 0 26 0 L78 0 C95.33 0 104 8.67 104 26 L104 52 Z" />
        <path transform="translate(362 596)" d="M0 94 L0 42 C0 14 14 0 42 0 L134 0 C162 0 176 14 176 42 L176 94 C117.33 102 58.67 102 0 94 Z" />
      </g>
    </svg>
  );
}
