import '@fontsource-variable/inter'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'

import App from './App'
import './lists/register'
import './entries/register'
import './archive/register'
import './watchers/register'
import './alive/register'
import './checkKeep/register'
import './changes/register'
import './reading/register'
import './notify/register'
import './sharing/register'
import './talk/register'
import './guest/register'
import './addon/register'
import './search/register'
import './tags/register'
import './home/register'
import './quicksave/register'
import './transfer/register'
import './feeds/register'
import './entryguest/register'
import './mcp/register'
import './click/register'
import './rearchive/register'
import './i18n'
import { followSystem } from './lib/theme'
import { bearTranslatedPages } from './lib/translatedPage'
import { AuthProvider } from './state/auth'
import './styles/index.css'

followSystem()
bearTranslatedPages()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
)
