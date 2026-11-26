import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { Toaster } from 'sonner'
import { TooltipProvider } from '@/components/ui/overlays'
import App from './App'
import './index.css'
import { applyTheme } from './layout/AppLayout'

// Apply the last theme immediately (avoids a flash before settings load)
try {
  applyTheme(localStorage.getItem('forge-theme') ?? 'dark')
} catch {
  applyTheme('dark')
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
        <Toaster theme="dark" position="bottom-right" richColors closeButton toastOptions={{ style: { background: 'var(--surface-3)', border: '1px solid var(--border-strong)', color: 'var(--text)' } }} />
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
)
