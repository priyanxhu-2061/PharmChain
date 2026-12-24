import { Fragment } from 'react';

// An email address that breaks after "@" and "." where it does not fit, and not within a word.
export function Email({ address }: { address: string }) {
    return address.split(/(?<=[@.])/).map((part, at) => <Fragment key={at}>{at > 0 && <wbr/>}{part}</Fragment>);
}
