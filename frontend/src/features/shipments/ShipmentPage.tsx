import { useQuery } from '@tanstack/react-query';
import { type ReactNode, useEffect, useRef } from 'react';
import { Link, useParams } from 'react-router';
import { api, ApiError, type Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import { Details } from '../../components/Details';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { PageTitle } from '../../components/PageTitle';
import { When } from '../../components/When';
import { useSession } from '../../session/useSession';
import { useOrganisationName } from '../organisations/useOrganisations';
import { PackLink } from '../packs/PackLink';
import { ACTIONS, type Action, ActionDialog, isNewerThanAnswers, tick, useDecision } from './decisions';
import { ShipmentState } from './ShipmentState';

type Shipment = Schemas['ShipmentDetailOut'];

function ShipmentDetails({ shipment }: { shipment: Shipment }) {
    const { user } = useSession();
    const nameOf = useOrganisationName();
    const { id, fromMsp, toMsp, status, pending, note, decisionReason, createdAt, decidedAt, unitCodes } = shipment;
    const rows: [string, ReactNode][] = [
        ['State', <ShipmentState shipment={shipment}/>],
        ['From', nameOf(fromMsp)],
        ['To', nameOf(toMsp)],
        ['Made', <When at={createdAt}/>],
    ];
    if (decidedAt) {
        rows.push(['Decided', <When at={decidedAt}/>]);
    }
    if (note) {
        rows.push(['Note', <span className="whitespace-pre-line">{note}</span>]);
    }
    if (decisionReason) {
        rows.push([pending ? 'Reason, not on the ledger yet' : 'Reason', <span className="whitespace-pre-line">{decisionReason}</span>]);
    }
    rows.push(['Shipment ID', <span className="font-mono text-[14.5px]">{id}</span>]);
    // The API shows the history of a pack only to its holder and the regulator. The packs stay the
    // sender's until they are accepted. They may have moved on since; then the API says so.
    const holder = status === 'ACCEPTED' ? toMsp : fromMsp;
    const linked = user.role === 'REGULATOR' || user.mspId === holder;
    return (
        <>
            <Details rows={rows}/>
            <h2 className="mt-7 mb-3 text-[19px] font-semibold">{unitCodes.length} {unitCodes.length === 1 ? 'pack' : 'packs'}</h2>
            <ul aria-label="Packs" className="grid gap-x-6 border border-line bg-white px-4 py-3 sm:grid-cols-[repeat(auto-fill,minmax(250px,1fr))] sm:gap-y-2">
                {unitCodes.map(code => (
                    <li key={code}>{linked ? <PackLink code={code}/> : <span className="font-mono text-[14.5px]">{code}</span>}</li>
                ))}
            </ul>
        </>
    );
}

function OneShipment({ id }: { id: string }) {
    const { user } = useSession();
    const { data, error, isFetching, refetch } = useQuery({
        queryKey: ['/shipments', id],
        queryFn: async ({ signal }) => {
            const begun = tick();
            return { begun, shipment: (await api<Shipment>('GET', `/shipments/${encodeURIComponent(id)}`, { signal })).data };
        },
    });
    const shipment = data?.shipment;
    const decisions: Record<Action, ReturnType<typeof useDecision>> = {
        accept: useDecision(id, 'accept'), reject: useDecision(id, 'reject'), cancel: useDecision(id, 'cancel'),
    };
    const writes = Object.values(decisions).map(({ write }) => write);

    // Until it has been read again after an answer, what is on screen is older than that answer.
    const fresh = !!data && isNewerThanAnswers(id, data.begun);
    // As the shipment was last read. A read that failed says nothing, unless the shipment is gone.
    const gone = error instanceof ApiError && error.status === 404;
    const possible = (action: Action) => !!shipment && !gone && shipment.status === 'OPEN' && !shipment.pending
        && user.mspId === (action === 'cancel' ? shipment.fromMsp : shipment.toMsp)
        // The outcome of another decision is open. Nobody may accept and reject at once.
        && ACTIONS.every(other => other === action || !['sending', 'unknown'].includes(decisions[other].write.state));
    const offered = fresh ? ACTIONS.filter(possible) : [];
    const waiting = !!shipment?.pending || (!fresh && writes.some(({ state }) => state === 'pending'));
    const reading = { fresh, failed: !!error && !isFetching, again: () => void refetch() };

    // The button that had the focus goes with the last decision.
    const top = useRef<HTMLDivElement>(null);
    const before = useRef(0);
    useEffect(() => {
        if (before.current && !offered.length && document.activeElement === document.body) {
            top.current?.focus();
        }
        before.current = offered.length;
    }, [offered.length]);

    function lookAgain() {
        // Old answers and their windows go. An unknown outcome stays until it is known.
        for (const { write, dialog } of Object.values(decisions)) {
            if (write.state !== 'sending' && write.state !== 'unknown') {
                write.reset();
                dialog.hide?.();
            }
        }
        void refetch();
    }

    return (
        <>
            <LeaveWarning reason={unsettled(...writes)}/>
            <div ref={top} tabIndex={-1} className="outline-none">
                <PageTitle title={`Shipment ${id.slice(0, 8)}`}>
                    {offered.map(action => (
                        <button key={action} type="button" className={`btn ${action === 'accept' ? '' : 'btn-secondary'}`} onClick={decisions[action].dialog.show}>
                            {decisions[action].words.button}
                        </button>
                    ))}
                </PageTitle>
            </div>
            {error && !isFetching && (
                <div className="mb-5">
                    <Notice tone="error" title={shipment ? 'The newest data could not be read' : 'This shipment could not be read'} action={{ label: 'Try again', run: () => void refetch() }}>
                        {sentence(error)} <Link to="/shipments" className="font-medium text-action-dark underline">All shipments</Link>
                    </Notice>
                </div>
            )}
            {waiting && (
                <div className="mb-5">
                    <Notice tone="waiting" title="Waiting for ledger" action={{ label: 'Look again', run: lookAgain }}>
                        A change of this shipment is not settled yet. Until then nobody can accept, reject or cancel it.
                    </Notice>
                </div>
            )}
            {ACTIONS.map(action => decisions[action].write.state !== 'pending' && (
                <ActionDialog key={action} decision={decisions[action]} packs={shipment?.unitCodes.length ?? 0} possible={possible(action)} reading={reading}/>
            ))}
            {shipment ? <ShipmentDetails shipment={shipment}/> : isFetching && <Loading/>}
        </>
    );
}

export function ShipmentPage() {
    const { id = '' } = useParams();
    // Another shipment starts anew: the requests of this one belong to it alone.
    return <OneShipment key={id} id={id}/>;
}
