// 서당 대화창 프로필 사진(카톡형). 사진이 없는 스승(원고지 스승 등)은 한자 한 글자 동그라미로 그린다.
const PHOTO: Record<string, string> = { hunjang: 'hunjang', expression: 'expression', structure: 'structure' };

export default function Face({ sp, ch, size = 36 }: { sp: string; ch: string; size?: number }) {
  const photo = PHOTO[sp];
  if (photo) return <img className="face" src={`${import.meta.env.BASE_URL}avatars/${photo}.webp`} alt="" width={size} height={size} style={{ width: size, height: size }} />;
  return <span className={`avatar av-${sp}`} style={{ width: size, height: size, fontSize: Math.round(size * 0.45) }}>{ch}</span>;
}
