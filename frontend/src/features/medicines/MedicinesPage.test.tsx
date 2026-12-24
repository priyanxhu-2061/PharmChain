import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { App } from '../../App';
import { createQueryClient } from '../../api/queryClient';
import { medicine } from '../../test/catalogue';
import { fakeApi, noConnection, person, refusal } from '../../test/fakeApi';

async function open(answers: Parameters<typeof fakeApi>[0] = {}) {
    window.history.replaceState(null, '', '/medicines');
    const server = fakeApi({ 'GET /auth/me': person('MANUFACTURER'), 'GET /medicines': { status: 200, json: [] }, ...answers });
    render(<App client={createQueryClient()}/>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Add medicine' }));
    return { server, user };
}
type User = ReturnType<typeof userEvent.setup>;

async function fill(user: User) {
    await user.type(screen.getByLabelText('Code'), 'PCM-500');
    await user.type(screen.getByLabelText('Brand name'), 'Demo Paracetamol');
    await user.type(screen.getByLabelText('Generic name'), 'Paracetamol');
    await user.type(screen.getByLabelText('Strength'), '500 mg');
    await user.type(screen.getByLabelText('Dosage form'), 'tablet');
}
const add = (user: User) => user.click(screen.getByRole('button', { name: 'Add' }));

test('a medicine is added, the window closes and the list is read again', async () => {
    const { server, user } = await open({ 'POST /medicines': { status: 201, json: medicine() } });
    await fill(user);
    server.answers['GET /medicines'] = { status: 200, json: [medicine()] };
    await add(user);
    await screen.findByText('The medicine is added.');
    expect(screen.queryByRole('dialog')).toBeNull();
    await screen.findByRole('cell', { name: 'PCM-500' });
    expect(server.to('POST /medicines')[0].body).toEqual({
        code: 'PCM-500', brandName: 'Demo Paracetamol', genericName: 'Paracetamol', strength: '500 mg', dosageForm: 'tablet',
    });
    await user.click(screen.getByRole('button', { name: 'Add medicine' }));
    expect(screen.getByLabelText('Code')).toHaveProperty('value', '');
});

test('empty fields are named, and nothing is sent', async () => {
    const { server, user } = await open();
    await user.type(screen.getByLabelText('Code'), '  ');
    await add(user);
    expect(screen.getByText('Enter a code.')).toBeDefined();
    expect(screen.getByText('Enter the dosage form.')).toBeDefined();
    expect(document.activeElement).toBe(screen.getByLabelText('Code'));
    expect(server.to('POST /medicines')).toHaveLength(0);
});

test('a code that is taken is a plain refusal', async () => {
    const { user } = await open({ 'POST /medicines': refusal(409, 'ALREADY_USED') });
    await fill(user);
    await add(user);
    await screen.findByText('Not done');
    expect(screen.getByText('This value is already used. Choose another one.')).toBeDefined();
});

test('a code that is taken after a lost answer was most likely added by the first try', async () => {
    const { server, user } = await open({ 'POST /medicines': noConnection });
    await fill(user);
    await add(user);
    const dialog = within(screen.getByRole('dialog'));
    await dialog.findByText('Outcome not known');
    // What "Ask again" sends must not differ from what is on screen.
    expect(dialog.queryByLabelText('Code')).toBeNull();
    server.answers['POST /medicines'] = refusal(409, 'ALREADY_USED');
    await user.click(dialog.getByRole('button', { name: 'Ask again' }));
    await dialog.findByText('This exists already');
    expect(dialog.queryByText('Not done')).toBeNull();
    // Also when another field was changed in the meantime: the code is what can exist only once.
    await user.type(screen.getByLabelText('Brand name'), ' Forte');
    await add(user);
    await dialog.findByText('This exists already');
    // Another code says nothing about the first try.
    await user.type(screen.getByLabelText('Code'), '-B');
    await add(user);
    await dialog.findByText('Not done');
});
