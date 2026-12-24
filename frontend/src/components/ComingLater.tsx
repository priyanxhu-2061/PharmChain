import { PageTitle } from './PageTitle';

// Stands in for pages that are not built yet.
export function ComingLater({ title }: { title: string }) {
    return (
        <>
            <PageTitle title={title}/>
            <p>This page comes in a later step.</p>
        </>
    );
}
