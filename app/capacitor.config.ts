import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.josun.essay',
  appName: '조선논술대전',
  webDir: 'dist',
  server: {
    // 시연 서버(http://…:8000)를 부르기 위해 앱도 http로 띄운다(https 앱에서 http 호출은 막힘)
    androidScheme: 'http',
    cleartext: true,
  },
  plugins: {
    // 웹뷰의 fetch를 안드로이드 네이티브 HTTP로 보내 CORS·혼합 콘텐츠 문제를 피한다
    CapacitorHttp: { enabled: true },
    SystemBars: { insetsHandling: 'css' },
  },
};

export default config;
