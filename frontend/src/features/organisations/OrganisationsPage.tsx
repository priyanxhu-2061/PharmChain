import { useEffect, useState } from 'react';
import { api, type Schemas } from '../../api/client';
import { DataTable } from '../../components/DataTable';
import { canSend, isBusy, SendButton, StepDialog, useStep } from '../../components/decisions';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { PageTitle } from '../../components/PageTitle';
import { RowAction } from '../../components/RowAction';
import { WaitingForLedger } from '../../components/StatusBadge';
import { ROLE_NAMES, type Role, useSession } from '../../session/useSession';
import { OrganisationState } from './OrganisationState';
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
    const [target, setTarget] = useState<{ organisation: Organisation; action: Action } | null>(null);
    const step = useStep<Schemas['StatusChangeOut']>(ORGANISATIONS, key => api('POST', `/organisations/${target?.organisation.id}/${target?.action}`, { key }), () => {});
    const { write, dialog } = step;
    const now = rows?.find(({ id }) => id === target?.organisation.id);
    const words = target && WORDS[target.action];

    // The API does not say in the list that a change is waiting. The ledger has it once the status is
    // the new one.
    const settled = write.state === 'pending' && now?.ledgerStatus === words?.result;
    const { reset } = write;
    useEffect(() => {
        if (settled) {
            reset();
        }
    });
    const isWaiting = ({ id }: Organisation) => write.state === 'pending' && !settled && id === target?.organisation.id;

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
            <PageTitle title="Organisations"/>
            {target && words && (
                <StepDialog title={`${words.verb} ${target.organisation.name}?`} step={step} possible={!!now && actionFor(now) === target.action}
                    done={`${target.organisation.name} ${words.done}`} about={write.state === 'committed' ? undefined : target.organisation.name} onLookAgain={reading.again}>
                    <form className="grid gap-4" onSubmit={event => {
                        event.preventDefault();
                        if (canSend(reading, write)) {
                            write.submit([target.organisation.id, target.action]);
                        }
                    }}>
                        <p>{words.meaning}</p>
                        <SendButton reading={reading} write={write}>{write.state === 'sending' ? words.sending : `${words.verb} ${target.organisation.name}`}</SendButton>
                    </form>
                </StepDialog>
            )}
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
