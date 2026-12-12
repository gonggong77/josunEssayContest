import { useEffect, useId, useRef } from 'react';
import './IntroGwageo.css';

/* 과거길 인트로: 유생이 옛 지도 위 길을 따라 고을 네 곳을 지나 장원급제하는 약 7초짜리 애니메이션.
   원본 시안은 같은 폴더의 intro_gwageo.html. SKIP이나 "시작하기"를 누르면 onFinish()를 부른다. */

type Props = { onFinish: () => void };

type Station = { x: number; y: number; n: string; t: string; d: string; lx: number; ly: number; ic: string };

const NS = 'http://www.w3.org/2000/svg';
const D = 'M26 304 C70 286 102 284 140 290 C222 298 324 318 300 386 C284 440 122 420 92 492 C66 548 118 602 200 602 C252 602 290 628 326 642';

/* 산줄기(톱니)로 바꿀 꺾은선 */
const RIDGES: [number, number][][] = [
  [[8, 238], [70, 226], [130, 240], [200, 232], [262, 244], [352, 226]],
  [[150, 350], [196, 360], [236, 352]],
  [[214, 468], [262, 482], [316, 470], [356, 494]],
  [[8, 560], [30, 600], [58, 640], [110, 688], [160, 712]],
  [[250, 690], [300, 700], [352, 684]],
  [[12, 410], [34, 380], [30, 350]],
];

/* 물길(겹줄): [경로, 안쪽 굵기] */
const WATERS: [string, number][] = [
  ['M360 450 C320 470 300 520 262 560 C236 588 246 640 236 700 C230 740 250 760 244 780', 3.4],
  ['M0 470 C30 470 50 500 70 530', 2.4],
  ['M360 150 C330 170 334 200 312 214', 2.4],
];

/* 정거장 4곳 (lx·ly: 이름 위치. 유생이 서고 지나가는 자리를 피해 둔다) */
const ST: Station[] = [
  { x: 140, y: 290, n: '첫째 고을', t: '서당 입문', d: '뉴스와 책문에서 고른\n논제를 받아요.', lx: 0, ly: 36, ic: 'M-9 -1 L0 -8 L9 -1 M-6 -2 V7 H6 V-2 M-2 7 V2 H2 V7' },
  { x: 300, y: 386, n: '둘째 고을', t: '원고지에 쓰기', d: '막히면 메모봇에게 묻고,\n손글씨는 사진으로 올려요.', lx: 12, ly: 52, ic: 'M-8 -8 H8 V8 H-8Z M-8 -2.7 H8 M-8 2.7 H8 M-2.7 -8 V8 M2.7 -8 V8' },
  { x: 92, y: 492, n: '셋째 고을', t: '채점', d: '표현·구성·내용을\n항목마다 꼼꼼히 채점받아요.', lx: 50, ly: 5, ic: 'M-8 1 L-3 6 L8 -6' },
  { x: 200, y: 602, n: '넷째 고을', t: '훈장님 수업', d: '약한 부분을\n분야별 스승과 함께 고쳐요.', lx: 0, ly: 36, ic: 'M-10 0 H10 M-4 0 V-6 H4 V0 M-5 3 Q0 9 5 3' },
];

/* 시간표: 걷기 3.9초 + 고을마다 0.6초 멈춤 */
const WALK = 3900;
const PAUSE = 600;

type Seg = { a: number; b: number; walk: true; from: number; to: number } | { a: number; b: number; walk: false; at: number; st: number };

const FONT_URLS = [
  'https://fonts.googleapis.com/css2?family=Gowun+Batang:wght@400;700&family=Gowun+Dodum&display=swap',
  'https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@700&text=%E5%A3%AF%E5%85%83%E5%8F%8A%E7%AC%AC&display=swap',
];

/* 글꼴 CSS를 <head>에 한 번만 넣고, 받아질 때까지(최대 1.5초) 기다린다 */
function loadFonts(): Promise<void> {
  const waits = FONT_URLS.map((href) => {
    let link = document.querySelector<HTMLLinkElement>(`link[data-ig-font="${href}"]`);
    if (!link) {
      link = document.createElement('link');
      link.rel = 'stylesheet';
      link.href = href;
      link.dataset.igFont = href;
      document.head.appendChild(link);
    } else if (link.sheet) {
      return Promise.resolve();
    }
    const l = link;
    return new Promise<void>((res) => {
      l.addEventListener('load', () => res(), { once: true });
      l.addEventListener('error', () => res(), { once: true });
    });
  });
  const ready = Promise.all(waits).then(() => (document.fonts ? document.fonts.ready.then(() => undefined) : undefined));
  const timeout = new Promise<void>((res) => setTimeout(res, 1500));
  return Promise.race([ready, timeout]);
}

const ease = (x: number) => (x < 0.5 ? 2 * x * x : 1 - (-2 * x + 2) ** 2 / 2);

export default function IntroGwageo({ onFinish }: Props) {
  /* 앱 안에서 SVG id가 겹치지 않게 useId로 접두어를 만든다 */
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '');
  const gridId = `ig-grid-${uid}`;
  const roughId = `ig-rough-${uid}`;
  const revealId = `ig-reveal-${uid}`;

  const rootRef = useRef<HTMLDivElement>(null);
  const playRef = useRef<() => void>(() => {});

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const q = <T extends Element>(k: string) => root.querySelector(`[data-ig="${k}"]`) as T;

    const road = q<SVGPathElement>('road');
    const rv = q<SVGPathElement>('rv');
    const mts = q<SVGGElement>('mts');
    const hero = q<SVGGElement>('hero');
    const flip = q<SVGGElement>('flip');
    const bag = q<SVGGElement>('bag');
    const brush = q<SVGGElement>('brush');
    const flower = q<SVGGElement>('flower');
    const cap = q<HTMLDivElement>('cap');
    const capN = q<HTMLElement>('capN');
    const capT = q<HTMLElement>('capT');
    const capD = q<HTMLElement>('capD');
    const skip = q<HTMLButtonElement>('skip');
    const fin = q<HTMLDivElement>('fin');
    const stG = Array.from(root.querySelectorAll<SVGGElement>('[data-ig="st"]'));

    const TOTAL = road.getTotalLength();
    rv.style.strokeDasharray = String(TOTAL);
    rv.style.strokeDashoffset = String(TOTAL);

    /* 산줄기: 꺾은선을 5px마다 오르내리는 톱니로 */
    RIDGES.forEach((pts) => {
      const tmp = document.createElementNS(NS, 'path');
      tmp.setAttribute('d', 'M' + pts.map((p) => p.join(' ')).join(' L'));
      mts.appendChild(tmp);
      const L = tmp.getTotalLength();
      let d = '';
      for (let s = 0, i = 0; s <= L; s += 5, i++) {
        const p = tmp.getPointAtLength(s);
        d += (i ? 'L' : 'M') + p.x.toFixed(1) + ' ' + (p.y - (i % 2 ? 7 : 0)).toFixed(1);
      }
      tmp.setAttribute('d', d);
      tmp.setAttribute('fill', 'rgba(93,107,69,.12)');
    });

    /* 고을마다 길 위에서 가장 가까운 지점 */
    const stL = ST.map((s) => {
      let best = 0;
      let bd = 1e9;
      for (let l = 0; l <= TOTAL; l += 1) {
        const p = road.getPointAtLength(l);
        const dd = (p.x - s.x) ** 2 + (p.y - s.y) ** 2;
        if (dd < bd) {
          bd = dd;
          best = l;
        }
      }
      return best;
    });

    const stops = [...stL, TOTAL];
    const tl: Seg[] = [];
    let t = 0;
    let prev = 0;
    stops.forEach((L, i) => {
      const dur = (WALK * (L - prev)) / TOTAL;
      tl.push({ a: t, b: t + dur, walk: true, from: prev, to: L });
      t += dur;
      if (i < ST.length) {
        tl.push({ a: t, b: t + PAUSE, walk: false, at: L, st: i });
        t += PAUSE;
      }
      prev = L;
    });
    const END = t;

    let start = 0;
    let raf = 0;
    let dir = 1;
    let shown = -1;
    let done = false;

    function place(l: number, bob: number) {
      const p = road.getPointAtLength(l);
      const n = road.getPointAtLength(Math.min(TOTAL, l + 2));
      if (Math.abs(n.x - p.x) > 0.3) dir = n.x >= p.x ? 1 : -1;
      hero.setAttribute('transform', `translate(${p.x.toFixed(1)} ${(p.y - bob).toFixed(1)}) scale(1.45)`);
      flip.setAttribute('transform', `scale(${dir} 1)`);
      rv.style.strokeDashoffset = String(TOTAL - l);
    }
    function reach(i: number) {
      if (shown >= i) return;
      shown = i;
      stG[i].classList.add('on');
      if (i === 0) bag.setAttribute('opacity', '1');
      if (i === 1) brush.setAttribute('opacity', '1');
      capN.textContent = ST[i].n;
      capT.textContent = ST[i].t;
      capD.textContent = ST[i].d;
      cap.classList.add('on');
    }
    function finish() {
      if (done) return;
      done = true;
      cancelAnimationFrame(raf);
      ST.forEach((_, i) => reach(i));
      place(TOTAL, 0);
      hero.classList.remove('walking');
      flower.setAttribute('opacity', '1');
      cap.classList.remove('on');
      skip.hidden = true;
      fin.classList.add('on');
    }
    function frame(now: number) {
      const e = now - start;
      if (e >= END) {
        finish();
        return;
      }
      const s = tl.find((x) => e >= x.a && e < x.b);
      if (!s) {
        finish();
        return;
      }
      if (s.walk) {
        const k = ease((e - s.a) / (s.b - s.a));
        hero.classList.add('walking');
        if (shown >= 0 && k > 0.15 && k < 0.9) cap.classList.remove('on');
        const l = s.from + (s.to - s.from) * k;
        place(l, Math.abs(Math.sin(e / 160)) * 1.6);
        stL.forEach((L, i) => {
          if (l >= L - 0.5 && i > shown) reach(i);
        });
      } else {
        hero.classList.remove('walking');
        place(s.at, 0);
        reach(s.st);
      }
      raf = requestAnimationFrame(frame);
    }
    function play() {
      cancelAnimationFrame(raf);
      done = false;
      shown = -1;
      dir = 1;
      stG.forEach((g) => g.classList.remove('on'));
      [bag, brush, flower].forEach((g) => g.setAttribute('opacity', '0'));
      fin.classList.remove('on');
      cap.classList.remove('on');
      skip.hidden = false;
      place(0, 0);
      if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
        finish();
        return;
      }
      start = performance.now() + 350;
      const wait = (n: number) => {
        if (n < start) {
          raf = requestAnimationFrame(wait);
          return;
        }
        frame(n);
      };
      raf = requestAnimationFrame(wait);
    }
    playRef.current = play;

    /* 글꼴이 받아진 뒤 시작(원본과 같음) */
    let alive = true;
    place(0, 0);
    loadFonts().then(() => {
      if (alive) play();
    });

    return () => {
      alive = false;
      cancelAnimationFrame(raf);
      mts.replaceChildren();
      playRef.current = () => {};
    };
  }, []);

  return (
    <div className="ig-root" ref={rootRef}>
      <svg className="ig-map" viewBox="0 0 360 780" preserveAspectRatio="xMidYMid meet" aria-label="옛 지도 위 과거길">
        <defs>
          <pattern id={gridId} width="40" height="40" patternUnits="userSpaceOnUse">
            <path d="M40 0H0V40" fill="none" stroke="#8a6f45" strokeWidth=".5" opacity=".22" />
          </pattern>
          <filter id={roughId}>
            <feTurbulence baseFrequency=".9" numOctaves={2} seed={3} />
            <feColorMatrix values="0 0 0 0 .45 0 0 0 0 .35 0 0 0 0 .2 0 0 0 .07 0" />
            <feComposite in2="SourceGraphic" operator="in" />
          </filter>
          <mask id={revealId}>
            <path data-ig="rv" d={D} fill="none" stroke="#fff" strokeWidth="12" strokeLinecap="round" />
          </mask>
        </defs>
        <rect width="360" height="780" fill="#efe3c6" />
        <rect width="360" height="780" fill={`url(#${gridId})`} />
        <rect width="360" height="780" filter={`url(#${roughId})`} />
        <g fill="none" stroke="#4f7a8c" strokeLinecap="round">
          {WATERS.map(([d, w], i) => (
            <g key={i}>
              <path d={d} strokeWidth={w + 2.4} />
              <path d={d} stroke="#efe3c6" strokeWidth={w} />
            </g>
          ))}
        </g>
        <g data-ig="mts" fill="none" stroke="#5d6b45" strokeWidth="2.1" strokeLinejoin="round" />
        {/* 제목 */}
        <g transform="translate(180 132)" textAnchor="middle">
          <text className="ig-ttl" y="-6" fontSize="38" fill="#2b2620">조선논술대전</text>
          <text y="26" fontSize="15" fill="#2b2620" fontFamily="Gowun Dodum">붓 한 자루 들고 과거길에 올라요</text>
          <g transform="translate(104 -44) rotate(8)">
            <rect x="-15" y="-15" width="30" height="30" rx="3" fill="#b23a2a" />
            <text y="7" fontSize="19" fill="#f5ecd6" className="ig-ttl">論</text>
          </g>
        </g>
        {/* 길 */}
        <path data-ig="road" d={D} fill="none" stroke="#7b6648" strokeWidth="3" strokeLinecap="round" strokeDasharray="1 8" opacity=".75" />
        <path d={D} fill="none" stroke="#2b2620" strokeWidth="5" strokeLinecap="round" strokeDasharray="9 7" mask={`url(#${revealId})`} />
        <g>
          {ST.map((s) => (
            <g key={s.t} data-ig="st" className="ig-st" transform={`translate(${s.x} ${s.y})`}>
              <circle className="ring" r="18" />
              <circle className="disc" r="18" stroke="#b23a2a" strokeWidth="2.6" />
              <path className="ic" d={s.ic} fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
              <g className="lbl">
                <text x={s.lx} y={s.ly} textAnchor="middle" fontSize="14" fontFamily="Gowun Batang" fontWeight="700" fill="#2b2620" stroke="#efe3c6" strokeWidth="4" paintOrder="stroke">
                  {s.t}
                </text>
              </g>
            </g>
          ))}
        </g>
        {/* 도착 깃발 */}
        <g transform="translate(326 642)">
          <ellipse rx="12" ry="3.5" fill="#2b2620" opacity=".18" />
          <line y1="0" y2="-40" stroke="#2b2620" strokeWidth="2.2" />
          <path d="M1 -40 Q14 -36 24 -38 Q18 -31 24 -24 Q12 -27 1 -25Z" fill="#b23a2a" stroke="#7d221c" strokeWidth="1" />
          <text x="0" y="18" textAnchor="middle" fontSize="12" fill="#2b2620" fontFamily="Gowun Batang" fontWeight="700">급제</text>
        </g>
        {/* 유생 */}
        <g data-ig="hero" className="ig-hero">
          <g data-ig="flip">
            <ellipse cx="0" cy="0" rx="9" ry="2.6" fill="#2b2620" opacity=".2" />
            <g stroke="#2b2620" strokeWidth="2.2" strokeLinecap="round">
              <line className="ig-legL" x1="-2" y1="-4" x2="-2" y2="0" />
              <line className="ig-legR" x1="2" y1="-4" x2="2" y2="0" />
            </g>
            <g data-ig="bag" opacity="0">
              <rect x="-12" y="-17" width="8" height="8" rx="1.5" fill="#3f6c8e" stroke="#2b2620" strokeWidth=".8" />
              <path d="M-11 -17 L-6 -13" stroke="#f5ecd6" strokeWidth=".8" />
            </g>
            <path d="M-6 -16 Q0 -18 6 -16 L8 -3 Q0 -1 -8 -3Z" fill="#f8f3e6" stroke="#2b2620" strokeWidth="1.1" />
            <path d="M0 -16 L-2 -9 M-6 -9 H6" stroke="#2b2620" strokeWidth=".8" fill="none" />
            <g data-ig="brush" opacity="0">
              <line x1="6" y1="-11" x2="13" y2="-19" stroke="#7a4f2a" strokeWidth="1.6" />
              <path d="M13 -19 l2.5 -3.5 l-.6 3.2z" fill="#2b2620" />
            </g>
            <circle cy="-21" r="5" fill="#f1d3b0" stroke="#2b2620" strokeWidth=".9" />
            <circle cx="2.2" cy="-21.5" r=".8" fill="#2b2620" />
            <path d="M-3 -18 L-4 -14 M3 -18 L4 -14" stroke="#2b2620" strokeWidth=".5" />
            <ellipse cy="-25.5" rx="11.5" ry="2.4" fill="#2b2620" opacity=".9" />
            <path d="M-4 -26 Q-4 -32 0 -32 Q4 -32 4 -26Z" fill="#2b2620" />
            <g data-ig="flower" opacity="0" fill="none" strokeWidth="1.1">
              <path d="M2 -31 Q10 -42 20 -36" stroke="#5d6b45" />
              <path d="M-2 -31 Q-10 -42 -20 -36" stroke="#5d6b45" />
              <g fill="#e0607a" stroke="none">
                <circle cx="8" cy="-38" r="1.8" />
                <circle cx="14" cy="-39" r="1.8" />
                <circle cx="20" cy="-36" r="2" />
                <circle cx="-8" cy="-38" r="1.8" />
                <circle cx="-14" cy="-39" r="1.8" />
                <circle cx="-20" cy="-36" r="2" />
              </g>
              <g fill="#f2c94c" stroke="none">
                <circle cx="11" cy="-39.5" r="1.3" />
                <circle cx="-11" cy="-39.5" r="1.3" />
              </g>
            </g>
          </g>
        </g>
      </svg>

      <div className="ig-cap" data-ig="cap" aria-live="polite">
        <small data-ig="capN" />
        <b data-ig="capT" />
        <span data-ig="capD" />
      </div>

      <button className="ig-skip" data-ig="skip" type="button" onClick={onFinish}>
        SKIP
      </button>

      <div className="ig-fin" data-ig="fin">
        <div className="ig-hong">
          <p>壯元及第</p>
        </div>
        <h2>글솜씨가 늘어<br />장원급제!</h2>
        <p className="ig-s">이제 내 차례예요.<br />논제를 받으러 가 볼까요?</p>
        <button className="ig-go" type="button" onClick={onFinish}>
          시작하기
        </button>
        <button className="ig-again" type="button" onClick={() => playRef.current()}>
          한 번 더 보기
        </button>
      </div>
    </div>
  );
}
