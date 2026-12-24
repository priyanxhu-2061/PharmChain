import { useQuery } from '@tanstack/react-query';
import { Link, Navigate, useParams } from 'react-router';
import { api, type Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import { readUnitCode } from '../../api/unitCode';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { PageTitle } from '../../components/PageTitle';
import { PackSteps } from './PackSteps';

type History = Schemas['HistoryOut'];

function RecordNotice({ matches }: { matches: History['recordMatches'] }) {
    if (matches === null) {
        return <Notice tone="neutral" title="Our record could not be compared with the ledger">This says nothing for or against the pack. Try again later.</Notice>;
    }
    return matches
        ? <Notice tone="success" title="Our record of this pack matches the ledger">The two records say the same.</Notice>
        : (
            <Notice tone="error" title="Our record of this pack DOES NOT MATCH the ledger">
                The two records differ. Keep the pack aside, and tell the operator of MediShield.
            </Notice>
        );
}

function PackHistory({ code }: { code: string }) {
    const { data, error, isFetching, refetch } = useQuery({
        queryKey: ['/units', code, 'history'],
        queryFn: async ({ signal }) => (await api<History>('GET', `/units/${code}/history`, { signal })).data,
    });
    return (
        <>
            <p className="mb-5"><span className="text-sm font-medium text-quiet">Pack</span><br/><code className="font-mono text-[16px] wrap-anywhere">{code}</code></p>
            {/* An old answer is not shown beside an error: the pack may have gone to someone else. */}
            {error && !isFetching && (
                <Notice tone="error" title="The history could not be read" action={{ label: 'Try again', run: () => void refetch() }}>{sentence(error)}</Notice>
            )}
            {(error || !data) && isFetching && <Loading/>}
            {data && !error && (
                <div className="grid gap-5">
                    <RecordNotice matches={data.recordMatches}/>
                    <PackSteps entries={data.entries}/>
                    <div className="grid gap-2 text-sm text-quiet">
                        <p>The times are stated by the organisation that submitted each step. They are not proven. They are shown in the time zone of this computer.</p>
                        <p>The ledger holds what organisations stated. It says nothing about what is physically inside a pack.</p>
                    </div>
                </div>
            )}
        </>
    );
}

export function PackPage() {
    const { code: inAddress = '' } = useParams();
    const code = readUnitCode(inAddress);
    if (code && code !== inAddress) {
        // The rest of a QR text, its signature included, must not stay in the address.
        return <Navigate to={`/packs/${code}`} replace/>;
    }
    return (
        <>
            <PageTitle title="Pack history">
                <Link to="/packs" className="btn btn-secondary">Look up another pack</Link>
            </PageTitle>
            {code ? <PackHistory key={code} code={code}/> : (
                <Notice tone="error" title="This is not a pack code">A pack code has 26 letters and digits.</Notice>
            )}
        </>
    );
}
