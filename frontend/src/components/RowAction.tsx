// A button in the row of a list. Not "disabled" while nothing may be done, and not taken away: it
// would lose the keyboard's focus.
export function RowAction({ label, name, ready, onClick }: { label: string; name: string; ready: boolean; onClick: () => void }) {
    return <button type="button" className="btn btn-secondary" aria-label={name} aria-disabled={!ready} onClick={() => ready && onClick()}>{label}</button>;
}
