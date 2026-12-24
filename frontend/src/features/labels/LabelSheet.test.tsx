import { render, screen, within } from '@testing-library/react';
import { expect, test } from 'vitest';
import { batch, labels, medicine } from '../../test/catalogue';
import { LabelSheet } from './LabelSheet';

const show = (count: number, confirmed = true) =>
    render(<LabelSheet labels={labels(count)} medicine={medicine()} batch={batch()} confirmed={confirmed}/>);

test.each([[1, [1]], [10, [10]], [11, [10, 1]], [100, Array(10).fill(10)]])('%i labels fill sheets of ten', (count, sheets) => {
    show(count);
    expect(screen.getAllByRole('list').map(sheet => within(sheet).getAllByRole('listitem').length)).toEqual(sheets);
});

test('a label shows all that is on the drawing', () => {
    show(1);
    const text = screen.getByRole('listitem').textContent;
    const [label] = labels(1);
    for (const part of ['Demo Paracetamol', '500 mg tablet', 'Batch DEMO-001', 'Expires 2099-01-01', label.unitCode,
        `Scratch code${label.scratchCode}`, 'Check this pack at https://localhost:5173/verify']) {
        expect(text).toContain(part);
    }
    // The signed part is in the QR code only.
    expect(text).not.toContain('payload');
    expect(text).not.toContain('NOT CONFIRMED');
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe(`QR code of pack ${label.unitCode}`);
});

test('every label of unconfirmed packs says so', () => {
    show(11, false);
    for (const label of screen.getAllByRole('listitem')) {
        expect(label.textContent).toContain('NOT CONFIRMED, DO NOT USE');
    }
});
