import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import { EmptyState, TableSkeleton } from '@/components/common'
import { AppLayout } from '@/layout/AppLayout'

const Dashboard = lazy(() => import('@/pages/Dashboard'))
const AuctionHouse = lazy(() => import('@/pages/AuctionHouse'))
const ItemDetail = lazy(() => import('@/pages/ItemDetail'))
const Professions = lazy(() => import('@/pages/Professions'))
const ProfessionDetail = lazy(() => import('@/pages/ProfessionDetail'))
const Crafting = lazy(() => import('@/pages/Crafting'))
const Materials = lazy(() => import('@/pages/Materials'))
const Farm = lazy(() => import('@/pages/Farm'))
const HistoryPage = lazy(() => import('@/pages/History'))
const SettingsPage = lazy(() => import('@/pages/Settings'))

export default function App() {
  return (
    <Suspense fallback={<TableSkeleton />}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="auction-house" element={<AuctionHouse />} />
          <Route path="items/:itemId" element={<ItemDetail />} />
          <Route path="professions" element={<Professions />} />
          <Route path="professions/:professionId" element={<ProfessionDetail />} />
          <Route path="crafting" element={<Crafting />} />
          <Route path="materials" element={<Materials />} />
          <Route path="farm" element={<Farm />} />
          <Route path="history" element={<HistoryPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="*" element={<EmptyState title="Página não encontrada" description="Use o menu lateral para navegar." />} />
        </Route>
      </Routes>
    </Suspense>
  )
}
