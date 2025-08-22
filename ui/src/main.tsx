import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './ui/App'
import { TEMPLATES } from './ui/templates'

// expose to window for App to use
;(window as any).TEMPLATES = TEMPLATES

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
)


