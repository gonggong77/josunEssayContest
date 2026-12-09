// 화원: 화병에 표현(빨강)·구성(파랑)·내용(노랑) 세 꽃가지. 영역 평균이 높을수록 꽃이 많고 가지가 길다.
const COLORS = { 표현: ['#d2493a', '#9e2d22'], 구성: ['#4a69a8', '#2c4579'], 내용: ['#e9b23f', '#b98316'] } as const;

function flower(x: number, y: number, r: number, c: readonly [string, string], key: string) {
  const petals = [0, 72, 144, 216, 288].map(a => {
    const rad = (a - 90) * Math.PI / 180;
    return <circle key={a} cx={x + Math.cos(rad) * r * 0.62} cy={y + Math.sin(rad) * r * 0.62} r={r * 0.52} fill={c[0]} stroke={c[1]} strokeWidth={0.8} />;
  });
  return <g key={key}>{petals}<circle cx={x} cy={y} r={r * 0.3} fill="#fff3d6" stroke={c[1]} strokeWidth={0.6} /></g>;
}

export default function Flower({ areas }: { areas: { 표현: number; 구성: number; 내용: number } }) {
  const branches: { k: keyof typeof COLORS; end: [number, number]; ctrl: [number, number] }[] = [
    { k: '표현', end: [42, 70], ctrl: [70, 40] },
    { k: '내용', end: [152, 18], ctrl: [140, 90] },
    { k: '구성', end: [262, 70], ctrl: [240, 30] },
  ];
  const base: [number, number] = [150, 205];
  return (
    <svg viewBox="0 0 300 260" style={{ width: '100%', maxWidth: 320, display: 'block', margin: '0 auto' }} role="img" aria-label="화원">
      {branches.map(b => {
        const avg = Math.max(0, Math.min(3, areas[b.k]));
        const len = 0.35 + 0.65 * (avg / 3); // 가지 길이
        const n = Math.max(1, Math.round(1 + avg * 3)); // 꽃 수 1~10
        const P = (t: number) => {
          const tt = t * len;
          const x = (1 - tt) ** 2 * base[0] + 2 * (1 - tt) * tt * b.ctrl[0] + tt ** 2 * b.end[0];
          const y = (1 - tt) ** 2 * base[1] + 2 * (1 - tt) * tt * b.ctrl[1] + tt ** 2 * b.end[1];
          return [x, y];
        };
        const pts = Array.from({ length: 24 }, (_, i) => P(i / 23));
        const d = 'M' + pts.map(p => p.join(',')).join(' L');
        return (
          <g key={b.k}>
            <path d={d} fill="none" stroke="#6b4b2a" strokeWidth={3} strokeLinecap="round" />
            {Array.from({ length: n }, (_, i) => {
              const t = 0.35 + 0.65 * ((i + 1) / n);
              const [x, y] = P(t);
              const off = (i % 2 ? 1 : -1) * 7;
              return flower(x + off, y + (i % 2 ? 3 : -3), 9 + (i === n - 1 ? 1.5 : 0), COLORS[b.k], `${b.k}${i}`);
            })}
          </g>
        );
      })}
      <path d="M118 200 Q112 178 132 176 L168 176 Q188 178 182 200 Q196 232 170 240 L130 240 Q104 232 118 200 Z" fill="#3b3330" />
      <ellipse cx="150" cy="242" rx="58" ry="9" fill="#2c2623" />
      <ellipse cx="150" cy="177" rx="20" ry="4" fill="#5a4d47" />
    </svg>
  );
}
