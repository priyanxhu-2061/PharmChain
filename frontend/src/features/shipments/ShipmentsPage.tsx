import { Link, useSearchParams } from 'react-router';
import type { Schemas } from '../../api/client';
import { usePage } from '../../api/usePage';
import { type Column, DataTable } from '../../components/DataTable';
import { PageTitle } from '../../components/PageTitle';
import { Pager } from '../../components/Pager';
import { When } from '../../components/When';
import { useSession } from '../../session/useSession';
import { useOrganisationName } from '../organisations/useOrganisations';
import { ShipmentState } from './ShipmentState';

type Shipment = Schemas['ShipmentOut'];
const DIRECTIONS: Record<string, string> = { in: 'Incoming', out: 'Outgoing' };

function ShipmentList({ filters, empty }: { filters: Record<string, string>; empty: string }) {
    const list = usePage<Shipment>('/shipments', filters, { direction: Object.keys(DIRECTIONS) });
    const nameOf = useOrganisationName();
    const { direction } = list.filters;
    const from: Column<Shipment> = { head: 'From', cell: ({ fromMsp }) => nameOf(fromMsp) };
    const to: Column<Shipment> = { head: 'To', cell: ({ toMsp }) => nameOf(toMsp) };
    return (
        <>
            <DataTable label="Shipments" list={list} rowKey={({ id }) => id} empty={empty} columns={[
                {
                    // A shipment has no number, so the beginning of its ID stands for it.
                    head: 'Shipment', mono: true,
                    cell: ({ id }) => <Link to={`/shipments/${id}`} className="inline-block py-[11px] text-action-dark underline sm:py-0">{id.slice(0, 8)}</Link>,
                },
                { head: 'State', cell: shipment => <ShipmentState shipment={shipment}/> },
                // The own organisation is in every row, so only the regulator needs both.
                ...(direction === 'in' ? [from] : direction === 'out' ? [to] : [from, to]),
                { head: 'Made', cell: ({ createdAt }) => <When at={createdAt}/> },
                { head: 'Decided', cell: ({ decidedAt }) => decidedAt && <When at={decidedAt}/> },
            ]}/>
            <Pager list={list}/>
        </>
    );
}

// Links and not ARIA tabs: each has an address of its own, and opens in the usual ways.
function Directions({ now }: { now: string }) {
    return (
        <nav aria-label="Direction of the shipments" className="mb-5 flex gap-1 border-b border-line">
            {Object.entries(DIRECTIONS).map(([direction, name]) => (
                <Link key={direction} to={`/shipments?direction=${direction}`} aria-current={direction === now ? 'page' : undefined}
                    className={`-mb-px flex min-h-11 items-center border-b-[3px] px-4 font-medium ${direction === now ? 'border-action text-action-dark' : 'border-transparent text-menu hover:bg-chosen'}`}>
                    {name}
                </Link>
            ))}
        </nav>
    );
}

function OwnShipments() {
    const { user } = useSession();
    // Nobody can ship to a manufacturer.
    const usual = user.role === 'MANUFACTURER' ? 'out' : 'in';
    const wanted = useSearchParams()[0].get('direction') ?? '';
    const direction = Object.hasOwn(DIRECTIONS, wanted) ? wanted : usual;
    return (
        <>
            <Directions now={direction}/>
            <ShipmentList key={direction} filters={{ direction: usual }}
                empty={direction === 'out' ? 'No shipments from your organisation yet.' : 'No shipments to your organisation yet.'}/>
        </>
    );
}

export function ShipmentsPage() {
    const { user } = useSession();
    return (
        <>
            <PageTitle title="Shipments"/>
            {/* The regulator sends and receives nothing: the API refuses a direction. */}
            {user.role === 'REGULATOR' ? <ShipmentList filters={{}} empty="No shipments yet."/> : <OwnShipments/>}
        </>
    );
}
