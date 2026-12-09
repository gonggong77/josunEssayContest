import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { App as Native } from '@capacitor/app'

// 안드로이드 뒤로 버튼: 이전 화면으로, 첫 화면이면 앱 닫기
Native.addListener('backButton', ({ canGoBack }) => (canGoBack ? history.back() : Native.exitApp()))

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
