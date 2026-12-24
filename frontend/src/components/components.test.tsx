import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { ApiError } from '../api/client';
import type { Write } from '../api/useWrite';
import { DataTable } from './DataTable';
import { Dialog } from './Dialog';
import { Field } from './Field';
import { Pager } from './Pager';
import { useFormErrors } from './useFormErrors';
import { WaitingForLedger } from './StatusBadge';
import { WriteResult } from './WriteResult';

const list = { rows: undefined, loading: false, error: null, reload: vi.fn() };
const table = (more: object) => (
    <DataTable label="Batches" empty="No batches yet." rowKey={(row: { id: number }) => row.id}
        columns={[{ head: 'Number', cell: row => `B-${row.id}` }]} list={{ ...list, ...more }}/>
);

test('a table shows that it is loading, empty, filled or failed', async () => {
    const reload = vi.fn();
    const { rerender } = render(table({ loading: true }));
    expect(screen.getByRole('status').textContent).toBe('Loading');
    rerender(table({ rows: [] }));
    expect(screen.getByText('No batches yet.')).toBeDefined();
    rerender(table({ rows: [{ id: 1 }, { id: 2 }] }));
    expect(screen.getByRole('table', { name: 'Batches' })).toBeDefined();
    expect(screen.getAllByRole('row').map(row => row.textContent)).toEqual(['Number', 'B-1', 'B-2']);
    rerender(table({ error: new ApiError(503, 'DATABASE_UNAVAILABLE', ''), reload }));
    expect(screen.getByRole('alert').textContent).toMatch(/database does not answer/);
    expect(screen.queryByText('No batches yet.')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(reload).toHaveBeenCalledOnce();
});

test('rows already read stay when reading them again fails, below the error', () => {
    render(table({ rows: [{ id: 1 }], error: new ApiError(500, 'INTERNAL', '') }));
    expect(screen.getByRole('alert')).toBeDefined();
    expect(screen.getByText('B-1')).toBeDefined();
});

test('a page past the end is not called an empty list, and leads back to page 1', async () => {
    const goTo = vi.fn();
    render(table({ rows: [], page: 3, goTo }));
    expect(screen.queryByText('No batches yet.')).toBeNull();
    expect(screen.getByText('This page is empty.')).toBeDefined();
    await userEvent.click(screen.getByRole('button', { name: 'Go to page 1' }));
    expect(goTo).toHaveBeenCalledWith(1);
});

test('the pager moves one page and stops at both ends', async () => {
    const goTo = vi.fn();
    const { rerender } = render(<Pager list={{ page: 1, hasNext: true, goTo }}/>);
    expect(screen.getByRole('button', { name: 'Previous' })).toHaveProperty('ariaDisabled', 'true');
    await userEvent.click(screen.getByRole('button', { name: 'Previous' }));
    expect(goTo).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(goTo).toHaveBeenLastCalledWith(2);
    rerender(<Pager list={{ page: 2, hasNext: false, goTo }}/>);
    expect(screen.getByText('Page 2')).toBeDefined();
    expect(screen.getByRole('button', { name: 'Next' })).toHaveProperty('ariaDisabled', 'true');
    const previous = screen.getByRole('button', { name: 'Previous' });
    await userEvent.click(previous);
    expect(goTo).toHaveBeenLastCalledWith(1);
    // While page 1 is read, nothing is known of a next page. The keyboard must not lose its place.
    rerender(<Pager list={{ page: 1, hasNext: false, goTo }}/>);
    expect(document.activeElement).toBe(previous);
});

test('a list of one page needs no buttons', () => {
    const { container } = render(<Pager list={{ page: 1, hasNext: false, goTo: vi.fn() }}/>);
    expect(container.textContent).toBe('Page 1');
});

test('a dialog has the name of its title and closes with Escape and with its button', async () => {
    const onClose = vi.fn();
    render(<Dialog title="Reject the shipment" onClose={onClose}>text</Dialog>);
    const dialog = screen.getByRole('dialog', { name: 'Reject the shipment' }) as HTMLDialogElement;
    expect(dialog.open).toBe(true);
    dialog.dispatchEvent(new Event('cancel', { cancelable: true }));
    expect(onClose).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(onClose).toHaveBeenCalledTimes(2);
    // Some browsers close it themselves on a second Escape. The page must hear of that too.
    dialog.close();
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(3));
});

test('a field ties its label, hint and error to the input', () => {
    render(<Field label="Reason" hint="At most 200 characters." error="Enter a reason.">{props => <input {...props}/>}</Field>);
    const input = screen.getByLabelText('Reason');
    const described = input.getAttribute('aria-describedby')!.split(' ').map(id => document.getElementById(id)!.textContent);
    expect(described).toEqual(['At most 200 characters.', 'Enter a reason.']);
    expect(input.getAttribute('aria-invalid')).toBe('true');
});

test('the waiting badge has the fixed words and an icon', () => {
    const { container } = render(<WaitingForLedger/>);
    expect(container.textContent).toBe('Waiting for ledger');
    expect(container.querySelector('svg')).not.toBeNull();
});

const write = (more: Partial<Write<unknown>>): Write<unknown> =>
    ({ state: 'idle', submit: vi.fn(), retry: vi.fn(), reset: vi.fn(), ...more });

test('a write shows its outcome in words', async () => {
    const retry = vi.fn();
    const { container, rerender } = render(<WriteResult write={write({})} done="The pack is sold."/>);
    expect(container.textContent).toBe('');
    rerender(<WriteResult write={write({ state: 'committed' })} done="The pack is sold."/>);
    expect(container.textContent).toBe('The pack is sold.');
    rerender(<WriteResult write={write({ state: 'pending' })} done="The pack is sold."/>);
    expect(container.textContent).toMatch(/^Waiting for ledger/);
    expect(container.textContent).not.toContain('sold');
    rerender(<WriteResult write={write({ state: 'refused', error: new ApiError(409, 'ALREADY_SOLD', '') })} done=""/>);
    expect(container.textContent).toMatch(/^Not done.*already been sold/);
    expect(screen.queryByRole('button')).toBeNull();
    rerender(<WriteResult write={write({ state: 'unknown', retry })} done=""/>);
    expect(container.textContent).toMatch(/^Outcome not known/);
    await userEvent.click(screen.getByRole('button', { name: 'Ask again' }));
    expect(retry).toHaveBeenCalledOnce();
});

test.each([['NOT_ON_LEDGER', 409], ['OPERATOR_CHECK_NEEDED', 500]])(
    '%s names whom to ask and offers no question that has the same answer every time', (code, status) => {
        const { container } = render(<WriteResult write={write({ state: 'unknown', error: new ApiError(status, code, '') })} done=""/>);
        expect(container.textContent).toMatch(/^Outcome not known.*tell the operator/);
        expect(container.textContent).not.toMatch(/ask again/i);
        expect(screen.getAllByRole('button').map(button => button.textContent)).toEqual(['I have noted this']);
    });

test('a write that can be repeated says so in its own words, and a pending one can be looked at again', async () => {
    const look = vi.fn();
    const { container, rerender } = render(<WriteResult write={write({ state: 'unknown' })} done="" unclear="Just repeat it."/>);
    expect(container.textContent).toContain('Just repeat it.');
    expect(container.textContent).not.toContain('not done twice');
    rerender(<WriteResult write={write({ state: 'pending' })} done="" onLookAgain={look}/>);
    await userEvent.click(screen.getByRole('button', { name: 'Look again' }));
    expect(look).toHaveBeenCalledOnce();
});

test('an unknown outcome after a new sign-in does not ask for another sign-in', () => {
    const error = new ApiError(401, 'NOT_AUTHENTICATED', '');
    const { container } = render(<WriteResult write={write({ state: 'unknown', error })} done=""/>);
    expect(container.textContent).not.toContain('Sign in to go on');
    expect(screen.getByRole('button', { name: 'Ask again' })).toBeDefined();
});

test('an error goes when its field is changed, and comes back when the form is sent again', async () => {
    function Form() {
        const { form, errors, check } = useFormErrors<'name' | 'kind'>();
        return (
            <form ref={form} noValidate onSubmit={event => {
                event.preventDefault();
                check({ name: 'Enter a name.', kind: 'Choose a kind.' });
            }}>
                <Field label="Name" error={errors.name}>{props => <input {...props}/>}</Field>
                <Field label="Kind" error={errors.kind}>{props => <select {...props}><option>a</option><option>b</option></select>}</Field>
                <button>Send</button>
            </form>
        );
    }
    render(<Form/>);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Send' }));
    await user.type(screen.getByLabelText('Name'), 'x');
    expect(screen.queryByText('Enter a name.')).toBeNull();
    expect(screen.getByLabelText('Name').getAttribute('aria-invalid')).toBeNull();
    expect(screen.getByText('Choose a kind.')).toBeDefined();
    await user.selectOptions(screen.getByLabelText('Kind'), 'b');
    expect(screen.queryByText('Choose a kind.')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Send' }));
    expect(screen.getByText('Enter a name.')).toBeDefined();
    expect(document.activeElement).toBe(screen.getByLabelText('Name'));
});
