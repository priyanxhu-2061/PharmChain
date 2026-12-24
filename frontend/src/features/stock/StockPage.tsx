import { Link } from 'react-router';
import { usePage } from '../../api/usePage';
import { PageTitle } from '../../components/PageTitle';
import { useSession } from '../../session/useSession';
import { useOrganisationName } from '../organisations/useOrganisations';
import { PACK_STATES, type Pack } from '../packs/PackState';
import { whyNotSold } from '../sales/whyNotSold';
import { ROUTES } from '../shipments/routes';
import { ShippingStock } from './ShippingStock';
import { StockList } from './StockList';

// The packs of every organisation, so each row names its holder.
function AllStock({ list }: { list: ReturnType<typeof usePage<Pack>> }) {
    const nameOf = useOrganisationName();
    return <StockList list={list} holder={{ head: 'Held by', cell: ({ ownerMsp }) => nameOf(ownerMsp) }}/>;
}

// The sale page asks before anything is sold. The code travels in the router's state, not in the
// address.
const sellLink = (pack: Pack) => !whyNotSold(pack) && (
    <Link to="/sales" state={{ code: pack.unitCode }} aria-label={`Sell pack ${pack.unitCode}`} className="btn btn-secondary">Sell</Link>
);

export function StockPage() {
    const { user } = useSession();
    // Named as the API names them.
    const list = usePage<Pack>('/units', { status: '', batch_id: '' }, { status: Object.keys(PACK_STATES) });
    const route = ROUTES[user.role];
    if (route) {
        return <ShippingStock list={list} holds={route.holds}/>;
    }
    return (
        <>
            <PageTitle title="Stock"/>
            {user.role === 'REGULATOR' ? <AllStock list={list}/> : <StockList list={list} select={{ head: 'Sell', cell: sellLink }}/>}
        </>
    );
}
