// A bundle and signed labels, for the tests of the check without a connection.
import vectors from '../../../../docs/label-vectors.json';

export const [ascii, devanagari, decomposed] = vectors.vectors.map(({ payload, signature, invalidSignature, publicKey, fields }) => {
    const content = Buffer.from(payload).toString('base64url');
    return { fields, publicKey, label: `${content}.${signature}`, forged: `${content}.${invalidSignature}` };
});

export const bundle = {
    generatedAt: '2026-12-20T08:20:00.123456Z',
    manufacturers: [
        { mspId: 'OtherMSP', name: 'Other Medicines', labelPublicKey: 'not used here' },
        { mspId: 'ManufacturerMSP', name: 'Himal Medicines', labelPublicKey: ascii.publicKey },
    ],
    recalledBatches: [{ mspId: 'ManufacturerMSP', medicineCode: 'PCM500', batchNo: 'ANOTHER-1' }],
};

export const recalling = ({ mspId, medicineCode, batchNo }: typeof ascii.fields) =>
    ({ ...bundle, recalledBatches: [...bundle.recalledBatches, { mspId, medicineCode, batchNo }] });
