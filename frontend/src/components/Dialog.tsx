import { X } from 'lucide-react';
import { type ReactNode, useId, useLayoutEffect, useRef } from 'react';

// A window over the page, open as long as it is rendered. The browser keeps the keyboard inside
// and returns the focus afterwards. Without onClose the user cannot dismiss it.
export function Dialog({ title, onClose, children }: { title: string; onClose?: () => void; children: ReactNode }) {
    const ref = useRef<HTMLDialogElement>(null);
    const titleId = useId();
    // Not useEffect: it cleans up after React has removed the dialog, too late for the browser to
    // give the focus back to where it was.
    useLayoutEffect(() => {
        const dialog = ref.current!;
        dialog.showModal();
        return () => dialog.close();
    }, []);

    return (
        <dialog
            ref={ref} aria-labelledby={titleId}
            className="m-auto w-[calc(100%-2rem)] max-w-[480px] rounded-md bg-white p-6 text-ink"
            // Escape. The parent closes the window by no longer rendering it.
            onCancel={event => {
                event.preventDefault();
                onClose?.();
            }}
            // Some browsers close it all the same on a second Escape.
            onClose={() => {
                if (ref.current?.open) {
                    return;
                }
                if (onClose) {
                    onClose();
                } else {
                    ref.current?.showModal();
                }
            }}
        >
            <div className="mb-3 flex items-start justify-between gap-4">
                <h2 id={titleId} className="min-w-0 wrap-anywhere text-[21px] font-semibold">{title}</h2>
                {onClose && (
                    <button type="button" aria-label="Close" onClick={onClose}
                        className="-mt-2 -mr-3 grid size-11 shrink-0 cursor-pointer place-items-center rounded-md hover:bg-chosen">
                        <X size={20} aria-hidden/>
                    </button>
                )}
            </div>
            {children}
        </dialog>
    );
}
