import { LogOut, Menu, X } from 'lucide-react';
import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { NavLink, useNavigate } from 'react-router';
import { pagesFor } from '../pages';
import { type Role, useSession } from '../session/useSession';

const ROLE_NAMES: Record<Role, string> = {
    REGULATOR: 'Regulator', MANUFACTURER: 'Manufacturer', DISTRIBUTOR: 'Distributor', PHARMACY: 'Pharmacy',
};
// Tailwind's "lg", where the drawer becomes a fixed column.
const WIDE = 1024;

function MenuContent({ onChoice }: { onChoice?: () => void }) {
    const { user } = useSession();
    const navigate = useNavigate();
    return (
        <>
            <nav aria-label="Pages" className="grid gap-1">
                {pagesFor(user).map(({ path, label, icon: Icon }) => (
                    <NavLink key={path} to={path} onClick={onChoice} className={({ isActive }) =>
                        `flex min-h-11 items-center gap-3 rounded-md px-3 font-medium ${isActive ? 'bg-chosen text-action-dark' : 'text-menu hover:bg-page'}`}>
                        <Icon size={20} aria-hidden/>{label}
                    </NavLink>
                ))}
            </nav>
            <div className="mt-auto border-t border-line px-3 pt-3 text-sm text-quiet">
                <p>{ROLE_NAMES[user.role]}</p>
                <p className="break-words">{user.email}</p>
                <button type="button" className="-ml-3 mt-1 flex min-h-11 cursor-pointer items-center gap-3 rounded-md px-3 text-base font-medium text-menu hover:bg-page"
                    onClick={() => {
                        onChoice?.();
                        void navigate('/sign-out');
                    }}>
                    <LogOut size={20} aria-hidden/>Sign out
                </button>
            </div>
        </>
    );
}

function Drawer({ onClose }: { onClose: () => void }) {
    const ref = useRef<HTMLDialogElement>(null);
    // Not useEffect: it cleans up after React has removed the dialog, too late for the browser to
    // give the focus back to where it was.
    useLayoutEffect(() => {
        const dialog = ref.current!;
        dialog.showModal();
        return () => dialog.close();
    }, []);
    // On a wide window the drawer is not needed, and the page behind it would stay blocked.
    useEffect(() => {
        const check = () => {
            if (window.innerWidth >= WIDE) {
                onClose();
            }
        };
        window.addEventListener('resize', check);
        return () => window.removeEventListener('resize', check);
    }, [onClose]);

    return (
        <dialog
            ref={ref} aria-label="Menu"
            className="m-0 h-dvh max-h-none w-[280px] max-w-[85vw] bg-white text-ink"
            onClose={() => !ref.current?.open && onClose()}
            // A click beside the drawer lands on the dialog itself.
            onClick={event => event.target === ref.current && onClose()}
        >
            <div className="flex min-h-full flex-col px-[14px] py-3">
                <div className="mb-3 flex items-center justify-between pl-3">
                    <span className="text-[21px] font-semibold">MediShield</span>
                    <button type="button" aria-label="Close menu" onClick={onClose}
                        className="grid size-11 cursor-pointer place-items-center rounded-md hover:bg-page">
                        <X size={24} aria-hidden/>
                    </button>
                </div>
                <MenuContent onChoice={onClose}/>
            </div>
        </dialog>
    );
}

export function Shell({ children }: { children: ReactNode }) {
    const [open, setOpen] = useState(false);
    const [close] = useState(() => () => setOpen(false));
    return (
        // On paper only the page itself: see the label sheet.
        <div className="min-h-dvh lg:flex print:block print:min-h-0">
            <header className="flex items-center gap-2 border-b border-line bg-white px-2 py-1.5 lg:hidden print:hidden">
                <button type="button" aria-label="Open menu" aria-haspopup="dialog" onClick={() => setOpen(true)}
                    className="grid size-11 cursor-pointer place-items-center rounded-md hover:bg-page">
                    <Menu size={24} aria-hidden/>
                </button>
                <span className="text-[21px] font-semibold">MediShield</span>
            </header>
            <div className="sticky top-0 hidden h-dvh w-[232px] shrink-0 flex-col overflow-y-auto border-r border-line bg-white px-[14px] py-6 lg:flex print:hidden">
                <p className="px-3 pb-5 text-[21px] font-semibold">MediShield</p>
                <MenuContent/>
            </div>
            {open && <Drawer onClose={close}/>}
            <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-10 lg:py-8 print:p-0">{children}</main>
        </div>
    );
}
