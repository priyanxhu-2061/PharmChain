import { useEffect, useRef, useState } from 'react';
import { api, type Schemas } from '../../api/client';
import { operatorDecides } from '../../api/useWrite';
import { DataTable } from '../../components/DataTable';
import { canSend, isBusy, SendButton, StepDialog, useStep } from '../../components/decisions';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { PageTitle } from '../../components/PageTitle';
import { RowAction } from '../../components/RowAction';
import { WaitingForLedger } from '../../components/StatusBadge';
import { useFocusWhenLost } from '../../components/useFocusWhenLost';
import { ROLE_NAMES, type Role, useSession } from '../../session/useSession';
import { OrganisationState } from './OrganisationState';
import { StillWaiting } from './StillWaiting';
import { type Organisation, ORGANISATIONS, useOrganisationsReading } from './useOrganisations';

type Action = 'approve' | 'suspend';

const WORDS: Record<Action, { verb: string; sending: string; done: string; result: string; meaning: string }> = {
    approve: {
        verb: 'Approve', sending: 'Approving', done: 'is approved.', result: 'APPROVED',
        meaning: 'It can then do its part again: register, send, accept or sell packs. You can suspend it later.',
    },
    suspend: {
        verb: 'Suspend', sending: 'Suspending', done: 'is suspended.', result: 'SUSPENDED',
        meaning: 'It can then no longer register, send, accept or sell packs, and nobody can send packs to it. Its users can still sign in. You can approve it again later.',
    },
};

interface Change {
    organisation: Organisation;
    action: Action;
}
// "waiting": for the ledger. If not, an operator must look at it, and the user knows. "seen": a fresh
// list has shown the wanted status since.
interface Kept extends Change {
    waiting: boolean;
    seen: boolean;
}
const contentOf = ({ organisation, action }: Change) => [organisation.id, action];

// changeStatus in chaincode/src/organisation.ts. Nobody can suspend the regulator, which would leave
// no one to approve anybody. Nothing is offered for a status that is not known.
function actionFor({ role, ledgerStatus }: Organisation): Action | null {
    if (role === 'REGULATOR') {
        return null;
    }
    return ledgerStatus === 'APPROVED' ? 'suspend' : ledgerStatus === 'PENDING' || ledgerStatus === 'SUSPENDED' ? 'approve' : null;
}

export function OrganisationsPage() {
    const { user } = useSession();
    const { value: rows, error, isFetching, reading } = useOrganisationsReading();
    // The one that was last asked about. Its request may still be open.
    const [target, setTarget] = useState<Change | null>(null);
    // The same for the request itself, which can go out before React has drawn the new target.
    const asked = useRef('');
    const step = useStep<Schemas['StatusChangeOut']>(ORGANISATIONS, key => api('POST', asked.current, { key }), () => {});
    const { write, dialog } = step;
    const now = rows?.find(({ id }) => id === target?.organisation.id);
    const words = target && WORDS[target.action];

    const send = (change: Change) => {
        setTarget(change);
        asked.current = `/organisations/${change.organisation.id}/${change.action}`;
        write.submit(contentOf(change));
    };

    // The changes whose key is still needed, by the ID of the organisation, whatever is asked about
    // others meanwhile. The API does not say in the list that a change is waiting.
    const [kept, setKept] = useState<Record<string, Kept>>({});
    const waiting = Object.values(kept).filter(change => change.waiting);
    const isWaiting = ({ id }: Organisation) => !!kept[id]?.waiting;
    useEffect(() => {
        const next = { ...kept };
        const id = target?.organisation.id ?? '';
        const forOperator = write.state === 'unknown' && operatorDecides(write.error);
        if (target && write.state === 'pending') {
            next[id] = { ...target, waiting: true, seen: false };
            dialog.close();
            write.reset();
        } else if (target && forOperator && next[id]?.waiting !== false) {
            next[id] = { ...target, waiting: false, seen: false };
        } else if (write.state === 'committed' || write.state === 'refused') {
            // Asked again, and answered.
            delete next[id];
        }
        for (const [each, change] of Object.entries(next)) {
            const now = rows?.find(row => row.id === each)?.ledgerStatus;
            const seen = change.seen || (reading.fresh && now === WORDS[change.action].result);
            if (seen && forOperator && each === id) {
                // Its notice stays until the user has noted it.
                next[each] = { ...change, seen };
            } else if (seen) {
                // The ledger has had it. The key goes too: the same change later is a new one.
                delete next[each];
                write.forget(contentOf(change));
            }
        }
        if (JSON.stringify(next) !== JSON.stringify(kept)) {
            setKept(next);
        }
    });
    // "Look again" and "Ask again" go with what was waiting.
    const top = useFocusWhenLost(waiting.map(({ organisation }) => organisation.id).join());

    const status = (organisation: Organisation) => isWaiting(organisation) ? <WaitingForLedger/> : <OrganisationState status={organisation.ledgerStatus}/>;
    const button = (organisation: Organisation) => {
        const action = actionFor(organisation);
        return action && (
            <RowAction label={WORDS[action].verb} name={`${WORDS[action].verb} ${organisation.name}`} ready={reading.fresh && !isBusy(write) && !isWaiting(organisation)}
                onClick={() => {
                    setTarget({ organisation, action });
                    dialog.show();
                }}/>
        );
    };
    return (
        <>
            <LeaveWarning reason={unsettled(write)}/>
            <div ref={top} tabIndex={-1} className="outline-none"><PageTitle title="Organisations"/></div>
            {target && words && (
                <StepDialog title={`${words.verb} ${target.organisation.name}?`} step={step} possible={!!now && actionFor(now) === target.action}
                    done={`${target.organisation.name} ${words.done}`} about={write.state === 'committed' ? undefined : target.organisation.name}>
                    <form className="grid gap-4" onSubmit={event => {
                        event.preventDefault();
                        if (canSend(reading, write)) {
                            send(target);
                        }
                    }}>
                        <p>{words.meaning}</p>
                        <SendButton reading={reading} write={write}>{write.state === 'sending' ? words.sending : `${words.verb} ${target.organisation.name}`}</SendButton>
                    </form>
                </StepDialog>
            )}
            <StillWaiting changes={waiting.map(change => ({ ...change.organisation, wanted: WORDS[change.action].result }))} busy={isBusy(write)}
                onLookAgain={reading.again} onAskAgain={id => send(kept[id])}/>
            <DataTable label="Organisations" rowKey={({ id }) => id} empty="No organisations yet."
                list={{ rows, error, loading: !rows && isFetching, reload: reading.again }}
                columns={[
                    // On a phone the status stands below the name, which would otherwise break within a word.
                    { head: 'Name', cell: organisation => <><p className="wrap-anywhere">{organisation.name}</p><div className="mt-1 sm:hidden">{status(organisation)}</div></> },
                    { head: 'Status', notOnPhone: true, cell: status },
                    { head: 'Kind', notOnPhone: true, cell: ({ role }) => ROLE_NAMES[role as Role] ?? role },
                    ...(user.role === 'REGULATOR' ? [{ head: 'Change', cell: button }] : []),
                ]}/>
            {rows?.some(({ ledgerStatus }) => ledgerStatus === null) && (
                <p className="mt-3 text-sm text-quiet">Not known: the ledger did not answer, or has no record of this organisation.</p>
            )}
        </>
    );
}
