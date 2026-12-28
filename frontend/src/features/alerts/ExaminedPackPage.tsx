import { type ReactNode, useId } from 'react';
import { Link, Navigate, useParams } from 'react-router';
import { ApiError, type Schemas } from '../../api/client';
import { sentence } from '../../api/errors';
import { useReading } from '../../api/reading';
import { readUnitCode } from '../../api/unitCode';
import { useSteps } from '../../components/decisions';
import { Details } from '../../components/Details';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { Loading } from '../../components/Loading';
import { Notice } from '../../components/Notice';
import { PageTitle } from '../../components/PageTitle';
import { When } from '../../components/When';
import { CloseDialog, OpenDialog, useClosing, useOpening } from '../cases/decisions';
import { EarlierCases } from '../cases/EarlierCases';
import { FoundOut, useFindingOut } from '../cases/lostAnswer';
import { Person } from '../cases/Person';
import { useOrganisationName } from '../organisations/useOrganisations';
import { AlertList } from './AlertList';
import { CheckList } from './CheckList';
import { NO_PROOF, SCORE_NOTE, SINCE_CASE } from './texts';

type Pack = Schemas['ExaminedPackOut'];
const LINK = 'font-medium text-action-dark underline';

function Section({ title, children }: { title: string; children: ReactNode }) {
    const id = useId();
    return (
        <section aria-labelledby={id} className="min-w-0">
            <h2 id={id} className="mb-3 text-[21px] font-semibold">{title}</h2>
            {children}
        </section>
    );
}

function PackDetails({ pack }: { pack: Pack }) {
    const nameOf = useOrganisationName();
    const { sale, usedAt } = pack;
    return (
        <Details rows={[
            ['Medicine', `${pack.brandName} ${pack.strength} ${pack.dosageForm}`],
            ['Generic name', pack.genericName],
            ['Manufacturer', nameOf(pack.manufacturerMsp)],
            ['Batch', <Link to={`/batches/${pack.batchId}`} className={LINK}>{pack.batchNo}</Link>],
            ['Expires', pack.expiryDate],
            // Null also while the ledger has not confirmed them. So the page does not say that there was none.
            ['Sold', sale ? <>{nameOf(sale.pharmacyMsp)}, <When at={sale.soldAt}/></> : 'No confirmed sale'],
            ['Scratch code used', usedAt ? <When at={usedAt}/> : 'No confirmed use'],
            ['History', <Link to={`/packs/${pack.unitCode}`} className={LINK}>Show where this pack has been</Link>],
        ]}/>
    );
}

function Why({ alerts, afterCase }: { alerts: Pack['openAlerts']; afterCase: boolean }) {
    if (!alerts.length) {
        return (
            <div className="grid gap-3">
                <p className="border border-line bg-white px-4 py-4">This pack has no open alerts. You can still open a case, for example after a call from a buyer or a pharmacy.</p>
                {/* The checks below name devices too. */}
                <p className="text-sm text-quiet">{NO_PROOF}</p>
            </div>
        );
    }
    // The same in all open alerts of a pack.
    const score = alerts[0].anomalyScore;
    return (
        <div className="grid gap-3">
            {/* The checks below hold older ones too, so the numbers would not fit them. */}
            {afterCase && <p>{SINCE_CASE}</p>}
            <AlertList label="Open alerts" alerts={alerts}/>
            <p className="text-sm text-quiet">{NO_PROOF}</p>
            <div className="border border-line bg-white px-4 py-3">
                <p><span className="font-medium">Anomaly score:</span> <span>{score === null ? 'Not worked out' : score.toFixed(2)}</span></p>
                <p className="text-sm text-quiet">{SCORE_NOTE}</p>
            </div>
        </div>
    );
}

function ExaminedPack({ code }: { code: string }) {
    const { value: pack, error, isFetching, reading } = useReading<Pack>(code, ['/alerts', code], `/alerts/${encodeURIComponent(code)}`);
    const openCase = pack?.cases.find(({ status }) => status === 'OPEN');
    const lastClosed = pack?.cases.find(({ status }) => status === 'CLOSED');
    const opening = useOpening(code);
    const closing = useClosing(code);
    const { found, forget, unclear } = useFindingOut(opening, closing, pack, reading);
    // A read that failed says nothing, unless the pack is gone.
    const gone = error instanceof ApiError && error.status === 404;
    const { possible, offered, top } = useSteps({ open: unclear.opening, close: unclear.closing }, reading, false, name =>
        !!pack && !gone && (name === 'open' ? pack.onLedger && !openCase : !!openCase));

    return (
        <>
            <LeaveWarning reason={unsettled(opening.write, closing.write)}/>
            <div ref={top} tabIndex={-1} className="outline-none">
                <PageTitle title="Checks of a pack">
                    {offered.includes('open') && (
                        <button type="button" className="btn" onClick={() => {
                            forget();
                            closing.write.reset();
                            opening.dialog.show();
                        }}>Open a case</button>
                    )}
                    {offered.includes('close') && openCase && (
                        <button type="button" className="btn" onClick={() => {
                            forget();
                            opening.write.reset();
                            closing.show(openCase.id);
                        }}>Close the case</button>
                    )}
                    <Link to="/alerts" className="btn btn-secondary">All alerts</Link>
                </PageTitle>
            </div>
            <p className="mb-5"><span className="text-sm font-medium text-quiet">Pack</span><br/><code className="font-mono text-[16px] wrap-anywhere">{code}</code></p>
            {error && reading.failed && (
                <div className="mb-5">
                    <Notice tone="error" title={pack ? 'The newest data could not be read' : 'This pack could not be read'} action={{ label: 'Try again', run: reading.again }}>{sentence(error)}</Notice>
                </div>
            )}
            {found && <FoundOut found={found}/>}
            <OpenDialog opening={unclear.opening} possible={possible('open')} reading={reading}/>
            <CloseDialog closing={unclear.closing} possible={possible('close') && openCase?.id === closing.caseId} reading={reading}/>
            {pack ? (
                <div className="grid gap-7">
                    {openCase && (
                        <Notice tone="neutral" title="A case is open">
                            Opened by <Person email={openCase.openedBy}/>, <When at={openCase.openedAt}/>.
                        </Notice>
                    )}
                    {!pack.onLedger && <Notice tone="waiting" title="Waiting for ledger">The ledger has not confirmed this pack yet. Until then no case can be opened.</Notice>}
                    {lastClosed?.decision === 'SUSPECTED_COPY' && (
                        <Notice tone="warning" title="The last case ended with “Suspected copy”">
                            No recall is asked for by itself. <Link to="/recalls" state={{ batchId: pack.batchId }} className={LINK}>Ask for a recall of batch {pack.batchNo}</Link>
                        </Notice>
                    )}
                    <div className="grid items-start gap-7 xl:grid-cols-2">
                        <Section title={pack.openAlerts.length ? 'Why it is listed' : 'Alerts'}><Why alerts={pack.openAlerts} afterCase={!!lastClosed}/></Section>
                        <Section title="The pack"><PackDetails pack={pack}/></Section>
                    </div>
                    <Section title="Checks by buyers"><CheckList checks={pack.checks} more={pack.moreChecks}/></Section>
                    {lastClosed && <Section title="Earlier cases"><EarlierCases cases={pack.cases} alerts={pack.settledAlerts}/></Section>}
                </div>
            ) : isFetching && <Loading/>}
        </>
    );
}

export function ExaminedPackPage() {
    const { code: inAddress = '' } = useParams();
    const code = readUnitCode(inAddress);
    if (code && code !== inAddress) {
        return <Navigate to={`/alerts/${code}`} replace/>;
    }
    if (!code) {
        return (
            <>
                <PageTitle title="Checks of a pack"><Link to="/alerts" className="btn btn-secondary">All alerts</Link></PageTitle>
                <Notice tone="error" title="This is not a pack code">A pack code has 26 letters and digits.</Notice>
            </>
        );
    }
    // Another pack starts anew: the requests of this one belong to it alone.
    return <ExaminedPack key={code} code={code}/>;
}
