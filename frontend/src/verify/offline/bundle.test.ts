import { expect, test } from 'vitest';
import { readBundle } from './bundle';
import { bundle } from './testing';

test('a bundle is read as it is', () => {
    expect(readBundle(JSON.stringify(bundle))).toEqual(bundle);
    const empty = { ...bundle, manufacturers: [], recalledBatches: [] };
    expect(readBundle(JSON.stringify(empty))).toEqual(empty);
});

const [maker] = bundle.manufacturers;
const [batch] = bundle.recalledBatches;
test.each([
    ['nothing', ''], ['half a bundle', JSON.stringify(bundle).slice(0, -2)], ['a web page', '<!doctype html>'], ['null', 'null'], ['a list', '[]'],
    ['an error of the API', '{"code":"LEDGER_UNAVAILABLE","message":"later"}'],
    ...Object.entries({
        'no time': { generatedAt: undefined }, 'a time that is none': { generatedAt: 'yesterday' }, 'a number as time': { generatedAt: 1 },
        'no manufacturers': { manufacturers: undefined }, 'manufacturers that are no list': { manufacturers: { length: 0 } },
        'a manufacturer without a key': { manufacturers: [maker, { ...maker, labelPublicKey: undefined }] },
        'a manufacturer without a name': { manufacturers: [{ ...maker, name: '' }] }, 'null as a manufacturer': { manufacturers: [null] },
        'no recalled batches': { recalledBatches: undefined }, 'recalled batches that are a text': { recalledBatches: 'none' },
        'a recalled batch without a number': { recalledBatches: [batch, { ...batch, batchNo: undefined }] },
        'a recalled batch with a number of another type': { recalledBatches: [{ ...batch, batchNo: 7 }] },
    }).map(([name, change]) => [name, JSON.stringify({ ...bundle, ...change })]),
])('%s is no bundle', (_, text) => {
    expect(readBundle(text)).toBeNull();
});
