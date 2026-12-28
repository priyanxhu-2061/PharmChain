// Every page of the signed-in application, in the order of the menu. The menu, the check of the
// role and the first page of each role (its first entry) are all read from this one table.
// It hides what a role may not do, for convenience only: the API and the contract decide.
import { Bell, Box, Building2, Clock, FolderOpen, type LucideIcon, ShoppingCart, TriangleAlert, Truck, User } from 'lucide-react';
import type { ReactNode } from 'react';
import { AlertsPage } from './features/alerts/AlertsPage';
import { ExaminedPackPage } from './features/alerts/ExaminedPackPage';
import { BatchesPage } from './features/batches/BatchesPage';
import { BatchPage } from './features/batches/BatchPage';
import { CasesPage } from './features/cases/CasesPage';
import { MedicinesPage } from './features/medicines/MedicinesPage';
import { OrganisationsPage } from './features/organisations/OrganisationsPage';
import { FindPackPage } from './features/packs/FindPackPage';
import { PackPage } from './features/packs/PackPage';
import { RecallPage } from './features/recalls/RecallPage';
import { RecallsPage } from './features/recalls/RecallsPage';
import { SalesPage } from './features/sales/SalesPage';
import { ShipmentPage } from './features/shipments/ShipmentPage';
import { ShipmentsPage } from './features/shipments/ShipmentsPage';
import { StockPage } from './features/stock/StockPage';
import { UsersPage } from './features/users/UsersPage';
import type { Role, SessionUser } from './session/useSession';

export interface Page {
    path: string;
    label: string;
    icon: LucideIcon;
    roles: Role[];
    adminOnly?: boolean;
    view: ReactNode;
    // One entry of the list, such as /batches/:id.
    detail?: { path: string; view: ReactNode };
}

const ALL: Role[] = ['MANUFACTURER', 'DISTRIBUTOR', 'PHARMACY', 'REGULATOR'];

export const PAGES: Page[] = [
    { path: '/medicines', label: 'Medicines', icon: Box, roles: ['MANUFACTURER'], view: <MedicinesPage/> },
    {
        path: '/batches', label: 'Batches', icon: Box, roles: ['MANUFACTURER', 'REGULATOR'], view: <BatchesPage/>,
        detail: { path: ':id', view: <BatchPage/> },
    },
    { path: '/stock', label: 'Stock', icon: Box, roles: ALL, view: <StockPage/> },
    {
        path: '/shipments', label: 'Shipments', icon: Truck, roles: ALL, view: <ShipmentsPage/>,
        detail: { path: ':id', view: <ShipmentPage/> },
    },
    { path: '/sales', label: 'Sales', icon: ShoppingCart, roles: ['PHARMACY'], view: <SalesPage/> },
    {
        path: '/recalls', label: 'Recalls', icon: TriangleAlert, roles: ALL, view: <RecallsPage/>,
        detail: { path: ':id', view: <RecallPage/> },
    },
    {
        path: '/alerts', label: 'Alerts', icon: Bell, roles: ['REGULATOR'], view: <AlertsPage/>,
        detail: { path: ':code', view: <ExaminedPackPage/> },
    },
    { path: '/cases', label: 'Cases', icon: FolderOpen, roles: ['REGULATOR'], view: <CasesPage/> },
    {
        path: '/packs', label: 'Pack history', icon: Clock, roles: ALL, view: <FindPackPage/>,
        detail: { path: ':code', view: <PackPage/> },
    },
    { path: '/organisations', label: 'Organisations', icon: Building2, roles: ALL, view: <OrganisationsPage/> },
    { path: '/users', label: 'Users', icon: User, roles: ALL, adminOnly: true, view: <UsersPage/> },
];

export const pagesFor = (user: SessionUser) =>
    PAGES.filter(({ roles, adminOnly }) => roles.includes(user.role) && (!adminOnly || user.isAdmin));
