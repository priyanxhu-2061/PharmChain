import type { Schemas } from '../../api/client';
import { Details } from '../../components/Details';
import { When } from '../../components/When';
import { AlertList } from '../alerts/AlertList';
import { type Case, CaseState } from './CaseState';
import { Person } from './Person';

// The closed cases of one pack, the newest first, each with the alerts that were settled with it.
export function EarlierCases({ cases, alerts }: { cases: Case[]; alerts: Schemas['AlertOut'][] }) {
    return (
        <div className="grid gap-5">
            {cases.filter(({ status }) => status === 'CLOSED').map(each => {
                const settled = alerts.filter(({ caseId }) => caseId === each.id);
                return (
                    <article key={each.id} aria-label={`Case closed with ${each.decision}`}>
                        <Details rows={[
                            ['Decision', <CaseState {...each}/>],
                            // As text: React writes no HTML from it.
                            ['Reason', <span className="whitespace-pre-line">{each.notes}</span>],
                            ['Closed', each.closedBy && each.closedAt && <><Person email={each.closedBy}/>, <When at={each.closedAt}/></>],
                            ['Opened', <><Person email={each.openedBy}/>, <When at={each.openedAt}/></>],
                            ['Alerts settled with it', settled.length ? `${settled.length}, listed below` : 'None'],
                        ]}/>
                        {settled.length > 0 && <div className="-mt-px"><AlertList label="Alerts settled with this case" alerts={settled}/></div>}
                    </article>
                );
            })}
        </div>
    );
}
