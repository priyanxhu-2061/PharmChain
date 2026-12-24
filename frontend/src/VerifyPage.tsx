// Where the QR code of a label leads. It needs no sign-in and must not touch the address, which
// holds the label's content after the "#".
import { PageTitle } from './components/PageTitle';

export function VerifyPage() {
    return (
        <main className="mx-auto max-w-xl px-4 py-10">
            <p className="mb-6 text-[21px] font-semibold">MediShield</p>
            <PageTitle title="Checking packs is not available yet"/>
            <p>This page will check the label of a pack in a later version. Nothing was checked now, and nothing was sent.</p>
            <p className="mt-4">If you have doubts about a medicine, ask your pharmacist before you use it.</p>
        </main>
    );
}
