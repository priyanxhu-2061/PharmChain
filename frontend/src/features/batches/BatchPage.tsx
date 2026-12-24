import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../../api/client';
import { sentence } from '../../api/errors';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { PageTitle } from '../../components/PageTitle';
import { useSession } from '../../session/useSession';
import { MakePacks } from '../labels/MakePacks';
import { useAllMedicines } from '../medicines/useAllMedicines';
import { BatchDetails } from './BatchDetails';
import type { Batch } from './BatchState';

export function BatchPage() {
    const { id = '' } = useParams();
    const { user } = useSession();
    const batches = useQuery({
        queryKey: ['/batches', id],
        queryFn: async ({ signal }) => (await api<Batch>('GET', `/batches/${encodeURIComponent(id)}`, { signal })).data,
    });
    // The labels name the strength, which a batch does not hold.
    const medicines = useAllMedicines();
    // Counts the sets of packs made here. Each has a MakePacks of its own, so that with the old one
    // everything that held its labels is gone.
    const [set, setSet] = useState({ number: 0, askAtOnce: false });

    const batch = batches.data;
    const medicine = medicines.data?.find(each => each.id === batch?.medicineId);
    const error = batches.error ?? medicines.error;
    const reload = () => {
        void batches.refetch();
        void medicines.refetch();
    };

    if (batch && medicine) {
        if (user.role !== 'MANUFACTURER') {
            return <><PageTitle title={`Batch ${batch.batchNo}`}/><BatchDetails batch={batch} medicine={medicine} onReload={reload}/></>;
        }
        return (
            <MakePacks key={`${id} ${set.number}`} batch={batch} medicine={medicine} onReload={reload}
                again={set.number > 0} askAtOnce={set.askAtOnce}
                onFinished={askAtOnce => setSet(({ number }) => ({ number: number + 1, askAtOnce }))}/>
        );
    }
    return (
        <>
            <PageTitle title="Batch"/>
            {batches.isFetching || medicines.isFetching ? <Loading/> : (
                <Notice tone="error" title="This batch could not be read" action={{ label: 'Try again', run: reload }}>
                    {error ? sentence(error) : 'The medicine of this batch is not in the list of medicines.'} <Link to="/batches" className="font-medium text-action-dark underline">All batches</Link>
                </Notice>
            )}
        </>
    );
}
