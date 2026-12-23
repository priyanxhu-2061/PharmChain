import { deepStrictEqual, rejects, strictEqual } from 'node:assert';
import { beforeEach, test } from 'node:test';
import { OrganisationContract } from '../src/organisation';
import { FakeLedger } from './fake';
import { ledgerHelpers } from './helpers';

const org = new OrganisationContract();
let ledger: FakeLedger;
const { lastEvent, refused } = ledgerHelpers(() => ledger);
beforeEach(() => { ledger = new FakeLedger(); });

const init = () => ledger.run('RegulatorMSP', c => org.InitLedger(c, ''));
const register = (mspId: string, role: string) => ledger.run(mspId, c => org.RegisterOrganisation(c, role, ''));
const approve = (mspId: string, by = 'RegulatorMSP') => ledger.run(by, c => org.ApproveOrganisation(c, mspId));
const suspend = (mspId: string) => ledger.run('RegulatorMSP', c => org.SuspendOrganisation(c, mspId));
const get = async (mspId: string) => JSON.parse(await ledger.run('PharmacyMSP', c => org.GetOrganisation(c, mspId)));

test('only the regulator can initialise', async () => {
    await rejects(ledger.run('ManufacturerMSP', c => org.InitLedger(c, '')), /^Error: UNAUTHORISED/);
});

test('initialising twice fails', async () => {
    await init();
    await rejects(init(), /^Error: ALREADY_EXISTS/);
});

test('a new organisation starts PENDING', async () => {
    await init();
    await register('ManufacturerMSP', 'MANUFACTURER');
    deepStrictEqual(await get('ManufacturerMSP'),
        { mspId: 'ManufacturerMSP', role: 'MANUFACTURER', status: 'PENDING', labelPublicKey: '' });
    strictEqual(ledger.events.at(-1)?.name, 'OrganisationRegistered');
});

test('an organisation cannot claim another role', async () => {
    await rejects(register('DistributorMSP', 'MANUFACTURER'), /^Error: ROLE_NOT_ALLOWED/);
    await rejects(register('StrangerMSP', 'PHARMACY'), /^Error: ROLE_NOT_ALLOWED/);
});

test('only the regulator approves', async () => {
    await init();
    await register('ManufacturerMSP', 'MANUFACTURER');
    await rejects(approve('ManufacturerMSP', 'ManufacturerMSP'), /^Error: UNAUTHORISED/);
    await rejects(approve('ManufacturerMSP', 'DistributorMSP'), /^Error: UNAUTHORISED/);
});

test('a suspended organisation can be approved again', async () => {
    await init();
    await register('PharmacyMSP', 'PHARMACY');
    await approve('PharmacyMSP');
    await rejects(approve('PharmacyMSP'), /^Error: INVALID_STATE/);
    await suspend('PharmacyMSP');
    strictEqual((await get('PharmacyMSP')).status, 'SUSPENDED');
    await rejects(suspend('PharmacyMSP'), /^Error: INVALID_STATE/);
    await approve('PharmacyMSP');
    strictEqual((await get('PharmacyMSP')).status, 'APPROVED');
});

test('the regulator cannot be suspended', async () => {
    await init();
    await rejects(suspend('RegulatorMSP'), /^Error: INVALID_STATE/);
});

test('a failed call writes nothing', async () => {
    await rejects(ledger.run('RegulatorMSP', async c => {
        await org.InitLedger(c, '');
        throw new Error('later failure');
    }), /later failure/);
    strictEqual(ledger.state.size, 0);
    strictEqual(ledger.events.length, 0);
});

// The regulator record comes only from InitLedger; a PENDING one would block it for good.
test('the regulator cannot register itself', async () => {
    await rejects(register('RegulatorMSP', 'REGULATOR'), /^Error: ROLE_NOT_ALLOWED/);
    await init();
});

test('a label key must be empty or a PEM public key', async () => {
    const pem = '-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEAGb9ECWmEzf6FQbrBZ9w7lshQhqowtrbLDFw4rXAxZuE=\n-----END PUBLIC KEY-----\n';
    const withKey = (key: string) => ledger.run('PharmacyMSP', c => org.RegisterOrganisation(c, 'PHARMACY', key));
    await rejects(withKey('not a key'), /^Error: INVALID_INPUT/);
    await rejects(withKey(pem.replace('MCow', 'MCow'.repeat(600))), /^Error: INVALID_INPUT/);
    await withKey(pem);
    strictEqual((await get('PharmacyMSP')).labelPublicKey, pem);
});

test('a missing or malformed organisation is refused', async () => {
    await init();
    await rejects(approve('PharmacyMSP'), /^Error: NOT_FOUND/);
    await rejects(approve('bad id!'), /^Error: INVALID_INPUT/);
});

test('initialising, approving and suspending announce the organisation', async () => {
    await init();
    deepStrictEqual(lastEvent(), ['LedgerInitialised', { mspId: 'RegulatorMSP' }]);
    await register('PharmacyMSP', 'PHARMACY');
    await approve('PharmacyMSP');
    deepStrictEqual(lastEvent(), ['OrganisationApproved', { mspId: 'PharmacyMSP' }]);
    await suspend('PharmacyMSP');
    deepStrictEqual(lastEvent(), ['OrganisationSuspended', { mspId: 'PharmacyMSP' }]);
});

test('only the regulator suspends', async () => {
    await init();
    await register('ManufacturerMSP', 'MANUFACTURER');
    await approve('ManufacturerMSP');
    for (const by of ['ManufacturerMSP', 'DistributorMSP']) {
        await refused(() => ledger.run(by, c => org.SuspendOrganisation(c, 'ManufacturerMSP')), /^Error: UNAUTHORISED/, by);
    }
});

const KEY = '-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEAGb9ECWmEzf6FQbrBZ9w7lshQhqowtrbLDFw4rXAxZuE=\n-----END PUBLIC KEY-----\n';
const setKey = (mspId: string, key = KEY) => ledger.run(mspId, c => org.SetLabelKey(c, key));
const approved = async (mspId: string, role: string) => {
    await register(mspId, role);
    await approve(mspId);
};

test('each approved organisation can set its own label key once', async () => {
    await init();
    await approved('ManufacturerMSP', 'MANUFACTURER');
    await approved('PharmacyMSP', 'PHARMACY');
    for (const mspId of ['RegulatorMSP', 'ManufacturerMSP']) {
        const before = await get(mspId);
        await setKey(mspId);
        deepStrictEqual(await get(mspId), { ...before, labelPublicKey: KEY });
        deepStrictEqual(lastEvent(), ['LabelKeySet', { mspId }]);
        // Replacing the key would invalidate printed labels.
        await refused(() => setKey(mspId), /^Error: INVALID_STATE/, mspId);
        await refused(() => setKey(mspId, KEY.replace('MCow', 'MCox')), /^Error: INVALID_STATE/, mspId);
    }
    // Nobody else's record changed.
    strictEqual((await get('PharmacyMSP')).labelPublicKey, '');
});

test('a label key given at registration cannot be replaced', async () => {
    await init();
    await ledger.run('PharmacyMSP', c => org.RegisterOrganisation(c, 'PHARMACY', KEY));
    await approve('PharmacyMSP');
    await refused(() => setKey('PharmacyMSP'), /^Error: INVALID_STATE/);
});

test('only an approved organisation can set a label key', async () => {
    await init();
    await refused(() => setKey('PharmacyMSP'), /^Error: UNAUTHORISED/);
    await register('PharmacyMSP', 'PHARMACY');
    await refused(() => setKey('PharmacyMSP'), /^Error: ORG_NOT_APPROVED/);
    await approve('PharmacyMSP');
    await suspend('PharmacyMSP');
    await refused(() => setKey('PharmacyMSP'), /^Error: ORG_NOT_APPROVED/);
});

test('an empty or malformed label key is refused', async () => {
    await init();
    for (const key of ['', 'not a key', KEY.replace('MCow', 'MCow'.repeat(600))]) {
        await refused(() => setKey('RegulatorMSP', key), /^Error: INVALID_INPUT/);
    }
});
