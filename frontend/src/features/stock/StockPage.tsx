import { usePage } from '../../api/usePage';
import { PageTitle } from '../../components/PageTitle';
import { useSession } from '../../session/useSession';
import { useOrganisationName } from '../organisations/useOrganisations';
import { PACK_STATES, type Pack } from '../packs/PackState';
import { ROUTES } from '../shipments/routes';
import { ShippingStock } from './ShippingStock';
import { StockList } from './StockList';

// The packs of every organisation, so each row names its holder.
function AllStock({ list }: { list: ReturnType<typeof usePage<Pack>> }) {
    const nameOf = useOrganisationName();
    return <StockList list={list} holder={{ head: 'Held by', cell: ({ ownerMsp }) => nameOf(ownerMsp) }}/>;
}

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
            {user.role === 'REGULATOR' ? <AllStock list={list}/> : <StockList list={list}/>}
        </>
    );
}
