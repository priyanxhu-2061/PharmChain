import { type ReactNode, useLayoutEffect, useRef, useState } from 'react';
import type { Write } from '../api/useWrite';
import { Dialog } from './Dialog';
import { WriteResult } from './WriteResult';

// The window for a form, whose write belongs to the page. So an unclear outcome survives closing it.
// It closes by itself once the write is answered.
export function useWriteDialog(write: Write<unknown>, clearForm: () => void, openAtFirst = false) {
    const [open, setOpen] = useState(openAtFirst);
    const { state } = write;
    const answered = state === 'committed' || state === 'pending';
    return {
        shown: open && !answered,
        show() {
            if (answered) {
                clearForm();
            }
            if (state !== 'sending' && state !== 'unknown') {
                write.reset();
            }
            setOpen(true);
        },
        // Not while it is being sent: the page would not show that.
        hide: state === 'sending' ? undefined : () => {
            if (state === 'refused') {
                write.reset();
            }
            setOpen(false);
        },
        // Not possible any more. What became of the last request stays in the page.
        close: () => setOpen(false),
        // After an outcome that only an operator can settle, once the user has noted it.
        startAnew() {
            write.reset();
            clearForm();
            setOpen(false);
        },
    };
}

// The window with the form (children) and what became of the write; while the window is closed, the
// result alone, in the page.
export function WriteDialog({ title, write, dialog, done, about, unclear, impossible, words, children }: {
    title: string; write: Write<unknown>; dialog: ReturnType<typeof useWriteDialog>; done: string; children: ReactNode;
    // As in WriteResult. "about" is left out in the window, whose title names it.
    about?: string; unclear?: ReactNode; impossible?: boolean; words?: Record<string, string>;
}) {
    const { state } = write;
    const inside = useRef<HTMLDivElement>(null);
    // A disabled field loses the focus to the page behind. So it goes to the window while sending,
    // and after a refusal to the button that sends again.
    useLayoutEffect(() => {
        if (state === 'sending') {
            inside.current?.focus({ preventScroll: true });
        } else if (state === 'refused') {
            inside.current?.querySelector<HTMLElement>('form button:not([type="button"])')?.focus();
        }
    }, [state]);
    const result = (
        <WriteResult write={write} done={done} inForm={dialog.shown} onNoted={dialog.startAnew}
            about={dialog.shown ? undefined : about} unclear={unclear} impossible={impossible} words={words}/>
    );
    if (!dialog.shown) {
        return <div className="mb-5 empty:hidden">{result}</div>;
    }
    return (
        <Dialog title={title} onClose={dialog.hide}>
            {/* No form while the outcome is not known: "Ask again" repeats what was sent, and that must
                not differ from what is on screen. For the same reason nothing can be typed while it
                is being sent. */}
            <div ref={inside} tabIndex={-1} className="outline-none">
                {state === 'unknown' ? result : <>
                    <fieldset disabled={state === 'sending'} className="min-w-0">{children}</fieldset>
                    <div className="mt-4 empty:hidden">{result}</div>
                </>}
            </div>
        </Dialog>
    );
}
