import { sentence } from '../api/errors';
import { canSendAgain, type Write } from '../api/useWrite';
import { Notice } from './Notice';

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
                    {/* Still on screen after the sign-in, when "sign in to go on" is no longer true. */}
                    {canSendAgain(error) ? 'Your sign-in had ended or changed. Once you are signed in, send this again.' : sentence(error)}
                </Notice>
            );
        case 'unknown':
            return (
                <Notice tone="warning" title="Outcome not known" action={{ label: 'Ask again', run: retry }}>
                    {sentence(error)} This may or may not have been done. Ask again to find out: it is not done twice.
                </Notice>
            );
        default:
            return null;
    }
}
