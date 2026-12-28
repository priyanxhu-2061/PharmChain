import type { Schemas } from '../../api/client';
import { DataTable } from '../../components/DataTable';
import { When } from '../../components/When';
import { referenceText, toldTheBuyer, whatWasDone } from './texts';

type Check = Schemas['PackCheckOut'];

// The checks of one pack, the newest first. They came with the pack, so there is nothing to load.
export function CheckList({ checks, more }: { checks: Check[]; more: boolean }) {
    const reference = (check: Check) => <span className="font-mono text-[14.5px] whitespace-nowrap">{referenceText(check.reference)}</span>;
    return (
        <>
            <DataTable label="Checks of this pack" rowKey={each => each.reference} empty="No buyer has checked this pack yet."
                list={{ rows: checks, loading: false, error: null, reload: () => {} }}
                columns={[
                    {
                        // On a phone everything stands below the time: the columns do not fit beside it.
                        head: 'Time',
                        cell: check => (
                            <>
                                <When at={check.checkedAt}/>
                                <div className="grid gap-1 sm:hidden">
                                    <p>{check.device}: {whatWasDone(check.stage, check.codeResult)}</p>
                                    <p>Told: {toldTheBuyer(check.result)}</p>
                                    <p>{reference(check)}</p>
                                </div>
                            </>
                        ),
                    },
                    { head: 'Device', notOnPhone: true, cell: ({ device }) => <span className="whitespace-nowrap">{device}</span> },
                    { head: 'What was done', notOnPhone: true, cell: ({ stage, codeResult }) => whatWasDone(stage, codeResult) },
                    { head: 'What the buyer was told', notOnPhone: true, cell: ({ result }) => toldTheBuyer(result) },
                    { head: 'Reference', notOnPhone: true, cell: reference },
                ]}/>
            {more && <p className="mt-3 text-quiet">Only the newest {checks.length} checks are shown. There are older ones.</p>}
        </>
    );
}
