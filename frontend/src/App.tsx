import { type QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { createBrowserRouter, Navigate, Outlet, type RouteObject, RouterProvider } from 'react-router';
import { BrokenPage } from './components/BrokenPage';
import { NotAPage } from './components/NotAPage';
import { Shell } from './components/Shell';
import { type Page, PAGES, pagesFor } from './pages';
import { RequireRole } from './session/RequireRole';
import { SessionProvider } from './session/SessionProvider';
import { SignOut } from './session/SignOut';
import { useSession } from './session/useSession';
import { VerifyPage } from './VerifyPage';

function FirstPage() {
    const { user } = useSession();
    return <Navigate to={pagesFor(user)[0].path} replace/>;
}

const routesOf = (pages: Page[]): RouteObject[] => [{
    element: <SessionProvider><Shell><Outlet/></Shell></SessionProvider>,
    errorElement: <BrokenPage/>,
    children: [
        { path: '/', element: <FirstPage/> },
        { path: '/sign-out', element: <SignOut/> },
        ...pages.map(({ path, roles, adminOnly, view, detail }) => ({
            path,
            element: <RequireRole roles={roles} adminOnly={adminOnly}><Outlet/></RequireRole>,
            children: [{ index: true, element: view }, ...(detail ? [{ path: detail.path, element: detail.view }] : [])],
        })),
        { path: '*', element: <NotAPage title="This page does not exist">Check the address, or start again.</NotAPage> },
    ],
}];

function Pages({ client, pages }: { client: QueryClient; pages: Page[] }) {
    const [router] = useState(() => createBrowserRouter(routesOf(pages)));
    return <QueryClientProvider client={client}><RouterProvider router={router}/></QueryClientProvider>;
}

export function App({ client, pages = PAGES }: { client: QueryClient; pages?: Page[] }) {
    // Outside the router, which would keep a copy of the whole address. The part after "#" belongs
    // to the label of a pack, and this version has no use for it.
    return /^\/verify\/?$/.test(window.location.pathname) ? <VerifyPage/> : <Pages client={client} pages={pages}/>;
}
