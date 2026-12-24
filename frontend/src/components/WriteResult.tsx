import { sentence } from '../api/errors';
import { canSendAgain, operatorDecides, type Write } from '../api/useWrite';
import { Notice } from './Notice';

// In place of "sign in to go on", which is still on screen after the sign-in.
const SIGNED_IN_ANEW = 'Your sign-in had ended or changed.';

// What became of a write, for every form alike. "done" says what is now true.
export function WriteResult({ write: { state, error, retry }, done }: { write: Write<unknown>; done: string }) {
    switch (state) {
        case 'committed':
            return <Notice tone="success" title={done}/>;
        case 'pending':
            return (
                <Notice tone="waiting" title="Waiting for ledger">
                    The ledger has not confirmed this yet. Do not enter it again: the list shows when it is settled.
                </Notice>
            );
        case 'refused':
            return (
                <Notice tone="error" title="Not done" action={canSendAgain(error) ? { label: 'Send again', run: retry } : undefined}>
                    {canSendAgain(error) ? `${SIGNED_IN_ANEW} Once you are signed in, send this again.` : sentence(error)}
                </Notice>
            );
        case 'unknown':
            // The server would repeat this answer for ever, so there is nothing to ask it.
            if (operatorDecides(error)) {
                return <Notice tone="warning" title="Outcome not known">{sentence(error)}</Notice>;
            }
            return (
                <Notice tone="warning" title="Outcome not known" action={{ label: 'Ask again', run: retry }}>
                    {canSendAgain(error) ? SIGNED_IN_ANEW : sentence(error)} This may or may not have been done. Ask again to find out: it is not done twice.
                </Notice>
            );
        default:
            return null;
    }
}
