import { useState } from 'react';
import type { Write } from '../api/useWrite';

// A form in a <Dialog>, whose write belongs to the page. So an unclear outcome survives closing the
// window. It closes by itself once the write is answered; the page then shows the WriteResult.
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
    };
}
