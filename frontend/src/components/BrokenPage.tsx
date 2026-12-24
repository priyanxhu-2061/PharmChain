import { PageTitle } from './PageTitle';

// Shown when a page fails while it is drawn. It says nothing of the cause, which can quote data.
// A plain link, because only loading the application anew surely clears the fault.
export function BrokenPage() {
    return (
        <main className="mx-auto max-w-xl px-4 py-10">
            <p className="mb-6 text-[21px] font-semibold">MediShield</p>
            <PageTitle title="This page could not be shown"/>
            <p className="mb-6">Something went wrong in the application. If you had just sent something, look for it in the lists before you enter it again.</p>
            <a href="/" className="btn">Start again</a>
        </main>
    );
}
